"""Real phone-change publication keeps immutable original/earlier save history."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import os
import struct
import sys

import pytest

sys.path.insert(0,str(Path(__file__).parents[1]/'bin'))
from magnolie_file_transfer import TransferError
from magnolie_photo_mappings import PhotoMappingAssociation,photo_version_path
from magnolie_transfer_job_index import ProtectedTransferJobIndex
from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving,reconnect,chunk
from test_file_desktop_album_worker import prepared,phone_batches,ALBUM
from test_file_desktop_sources import ready_source,request
from test_file_desktop_media import media,dispatch,send_offer
from test_file_desktop_photo_review import end_normal_source


def cycle(fixture,full,data=b'hello',**options):
    connection=fixture[3]
    with phone_batches(fixture,[full],insertion_witness=True,content=data,**options) as (chunks,saved,_,_,errors):
        worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
        assert worker.join(40),worker.progress()
        assert not errors
        return worker.progress(),tuple(chunks),tuple(saved)


def changed(full,char,data):
    return replace(full,source_id=char*32,transfer_id=char*32,files=(replace(full.files[0],id=char*32,
        size=len(data),sha256=sha256(data).hexdigest()),),total_bytes=len(data))


def test_one_way_equal_size_photo_version_rescan_and_independent_pc_edit(receiving,tmp_path):
    connection,target=receiving[3:]
    base=prepared(receiving)[0]
    base=replace(base,files=(replace(base.files[0],path='Camera/photo.bmp'),))
    association=PhotoMappingAssociation('c'*64,sha256(b'worker-photo-0').hexdigest(),'images')

    # ManifestFile carries path, size and digest, not mtime. Freeze the synthetic
    # source before each offer; only the peer side of the transfer is simulated.
    stamp=1_700_000_000_000_000_000
    def source(label,pixel):
        path=tmp_path/label/base.files[0].path
        path.parent.mkdir(parents=True)
        header=struct.pack('<2sIHHI',b'BM',62,0,0,54)+struct.pack('<IiiHHIIiiII',40,2,1,1,24,0,8,0,0,0,0)
        path.write_bytes(header+pixel+b'\x11\x22\x33\x00\x00')
        os.utime(path,ns=(stamp,stamp))
        assert (path.name,path.stat().st_size,path.stat().st_mtime_ns)==('photo.bmp',62,stamp)
        return path.read_bytes()

    first=source('original',b'\x00\x00\xff')
    second=source('version',b'\x00\x00\x28')
    crop=source('pc',b'\x14\x96\x00')
    assert len({sha256(data).digest() for data in (first,second,crop)})==3

    def files():
        return {str(p.relative_to(target)):(p.stat().st_ino,p.stat().st_mtime_ns,p.read_bytes())
                for p in target.rglob('*') if p.is_file()}

    def evidence(*records):
        snapshot,(head,)=connection._mappings.lookup((association,))
        assert head==records[-1]
        by_owner={record.job_owner:record for record in records}
        receipts={}
        protection=connection._authority.protection
        with connection._catalog.inspect_jobs() as (parent,jobs):
            assert len(jobs)==len(by_owner)==len(records)
            for job in jobs:
                record=by_owner[job.owner]
                assert job.reserved_bytes==0
                assert connection._mappings.lookup_saved((association,),(record.receipt_sha256,))[1]==(record,)
                with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,lambda:None,
                        protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                    connection._verify_completed_mapping_job(index,job,index.media_history)
                    receipt,=index.saved_receipts()
                    assert receipt.file_id==record.source_file_id
                    assert receipt.protected_record_sha256==record.receipt_sha256
                    receipts[job.owner]=(receipt,index.saved_mapping_receipt())
        return snapshot,receipts

    def publish(char,data):
        full=changed(base,char,data)
        state,chunks,saved=cycle(receiving,full,data)
        assert state['state']=='complete' and state['saved_files']==1,state
        assert chunks==(full.files[0].id,) and len(saved)==1
        _,(record,)=connection._mappings.lookup((association,))
        assert (record.saved_size,record.saved_sha256)==(len(data),sha256(data).hexdigest())
        assert (target/record.relative_path).read_bytes()==data
        return full,record

    _,original=publish('a',first)
    assert original.relative_path==base.files[0].path
    before=files()
    assert set(before)=={original.relative_path}
    _,initial=evidence(original)
    full,current=publish('c',second)
    assert current.relative_path==photo_version_path(association,full.files[0])
    assert current.receipt_sha256!=original.receipt_sha256
    published=files()
    assert set(published)=={original.relative_path,current.relative_path}
    assert published[original.relative_path]==before[original.relative_path]
    history=evidence(original,current)
    assert history[1][original.job_owner]==initial[original.job_owner]

    def rescan(char,data,expected):
        unchanged=files()
        state,chunks,saved=cycle(receiving,changed(base,char,data),data)
        assert state['state']==expected and state['saved_files']==0,state
        assert not chunks and not saved
        assert files()==unchanged and evidence(original,current)==history
        return state

    assert rescan('d',second,'complete')['known_files']==1
    latest=target/current.relative_path
    assert latest.resolve().is_relative_to(tmp_path.resolve()) and not latest.is_symlink()
    stat=latest.stat()
    latest.write_bytes(crop)
    os.utime(latest,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    assert files()[current.relative_path]==(stat.st_ino,stat.st_mtime_ns,crop)
    rescan('e',second,'complete')
    third=source('conflict',b'\x01\x02\x03')
    conflict,=rescan('f',third,'conflicts')['conflicts']
    assert conflict.decision=='conflict_edit_edit'


@pytest.mark.parametrize(('change','decision'),[
    ('clean',None),('older_edit','pause_unknown'),('latest_edit','conflict_edit_edit'),
    ('latest_missing','pause_unconfirmed_absence'),('latest_replaced','conflict_unmanaged_target'),
    ('latest_equal','confirm_equal_content'),('older_missing','pause_unconfirmed_absence'),
    ('older_replaced','conflict_unmanaged_target'),('identity_unknown','conflict_unproven_source_identity'),
    ('intermediate',None),('intermediate_edit','conflict_edit_edit')])
def test_reverted_phone_content_must_not_hide_the_current_pc_version(receiving,change,decision):
    connection,target=receiving[3:]
    full=prepared(receiving)[0]
    association=PhotoMappingAssociation('c'*64,sha256(b'worker-photo-0').hexdigest(),'images')
    def publish(letter,data):
        state,chunks,saved=cycle(receiving,changed(full,letter,data),data)
        assert state['state']=='complete' and state['saved_files']==1 and len(chunks)==len(saved)==1,state
        _,(record,)=connection._mappings.lookup((association,))
        assert record.saved_sha256==sha256(data).hexdigest() and (target/record.relative_path).read_bytes()==data
        return record

    root=publish('a',b'hello')
    returning=b'prior' if change.startswith('intermediate') else b'hello'
    original=publish('b',returning) if change.startswith('intermediate') else root
    latest=publish('c',b'world')
    assert latest.job_owner!=original.job_owner and latest.relative_path!=original.relative_path
    old=target/original.relative_path
    head=target/latest.relative_path
    def edit(path,content):
        before=path.stat()
        path.write_bytes(content)
        os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns))
        after=path.stat()
        assert (after.st_ino,after.st_mtime_ns,after.st_size)==(before.st_ino,before.st_mtime_ns,before.st_size)
    if change=='older_edit':edit(old,b'local')
    if change in ('latest_edit','intermediate_edit'):edit(head,b'local')
    if change=='latest_equal':edit(head,b'hello')
    if change.endswith(('_missing','_replaced')):
        path=old if change.startswith('older_') else head
        moved=path.rename(path.with_name('kept-outside-mapping'))
        if change.endswith('_replaced'):
            path.write_bytes(moved.read_bytes());path.chmod(0o600)
            assert path.stat().st_ino!=moved.stat().st_ino

    versions=(root,original,latest) if original!=root else (root,latest)
    def evidence():
        files={str(p.relative_to(target)):(p.stat().st_ino,p.stat().st_mtime_ns,p.read_bytes())
            for p in target.rglob('*') if p.is_file()}
        mapping=connection._mappings.lookup((association,))
        assert mapping[1]==(latest,)
        for item in versions:
            assert connection._mappings.lookup_saved((association,),(item.receipt_sha256,))[1]==(item,)
        return files,mapping,connection._catalog.jobs()
    before=evidence()
    # The phone reverted B to A. A matching historical receipt alone cannot
    # show whether B has meanwhile been edited, replaced or moved on the PC.
    for letter in ('d','e'):
        offer=changed(full,letter,returning)
        with phone_batches(receiving,[offer],insertion_witness=change!='identity_unknown',content=returning) as (chunks,saved,_,_,errors):
            worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
            assert worker.join(40) and not errors,worker.progress()
            state=worker.progress()
        assert not chunks and not saved and state['saved_files']==0 and evidence()==before,state
        if decision is None:
            assert state['state']=='complete' and state['known_files']==1 and not state['conflicts'],state
        else:
            assert state['state']=='conflicts' and state['known_files']==0,state
            conflict,=state['conflicts']
            owner=original if change.startswith('older_') else latest
            assert conflict.decision==decision and conflict.original_job_owner==owner.job_owner


def test_relocation_original_lookup_uses_exact_historical_root_not_version_head(receiving):
    connection=receiving[3];full=prepared(receiving)[0]
    assert cycle(receiving,full)[0]['state']=='complete'
    _,(original,),_=connection._mappings.candidate_page('images')
    assert cycle(receiving,changed(full,'c',b'new version'),b'new version')[0]['state']=='complete'
    snapshot,(latest,)=connection._mappings.lookup((original.association,))
    assert latest!=original and latest.association==original.association
    before=tuple((path.relative_to(receiving[4]),path.read_bytes()) for path in receiving[4].rglob('*') if path.is_file())
    outputs=receiving[2].send.call_count
    lookup=connection._mappings._lookup_relocation_originals
    assert lookup((original.protected_record_sha256,))==(snapshot,(original,))
    for selected in ((latest.protected_record_sha256,),
            (original.protected_record_sha256,'0'*64),
            (original.protected_record_sha256,original.protected_record_sha256)):
        with pytest.raises(TransferError,match='original_mapping_required'):lookup(selected)
    assert connection._mappings.lookup((original.association,))==(snapshot,(latest,))
    assert tuple((path.relative_to(receiving[4]),path.read_bytes()) for path in receiving[4].rglob('*') if path.is_file())==before
    assert receiving[2].send.call_count==outputs


def test_changed_phone_versions_publish_without_replacement_and_preserve_all_receipts_and_pc_crops(receiving):
    connection=receiving[3];target=receiving[4];full=prepared(receiving)[0]
    state,chunks,saved=cycle(receiving,full)
    assert state['state']=='complete' and len(chunks)==len(saved)==1,state
    association=PhotoMappingAssociation('c'*64,sha256(b'worker-photo-0').hexdigest(),'images')
    _,(original,)=connection._mappings.lookup((association,))
    original_blob=connection._mappings._db.execute('SELECT payload FROM mappings WHERE association=?',(association.key,)).fetchone()[0]
    original_target=target/full.files[0].path;before=(original_target.stat().st_ino,original_target.read_bytes())
    evidence=[]
    for char,data in (('c',b'world'),('d',b'again')):
        full=changed(full,char,data)
        state,chunks,saved=cycle(receiving,full,data)
        assert state['state']=='complete' and len(chunks)==len(saved)==1,state
        _,(current,)=connection._mappings.lookup((association,))
        path=target/photo_version_path(association,full.files[0])
        assert path.read_bytes()==data and current.relative_path==str(path.relative_to(target))
        assert (original_target.stat().st_ino,original_target.read_bytes())==before
        assert connection._mappings._db.execute('SELECT payload FROM mappings WHERE association=?',(association.key,)).fetchone()[0]==original_blob
        _,(old,)=connection._mappings.lookup_saved((association,),(original.receipt_sha256,))
        assert old==original
        evidence.append((current,path,path.stat().st_ino,data))
        # A fresh scan of the same frozen content is metadata-only.
        repeat=changed(full,'e' if char=='c' else 'f',data)
        state,chunks,saved=cycle(receiving,repeat,data)
        assert state['state']=='complete' and state['known_files']==1 and not chunks and not saved,state
    assert connection._mappings.read().count==4 # Immutable root + 2 versions + separate head.
    for record,path,inode,data in evidence:
        assert (path.stat().st_ino,path.read_bytes())==(inode,data)
        _,(old,)=connection._mappings.lookup_saved((association,),(record.receipt_sha256,))
        assert old==record
    protection=connection._authority.protection
    with connection._catalog.inspect_jobs() as (parent,jobs):
        assert len(jobs)==3 and all(job.reserved_bytes==0 for job in jobs)
        for job in jobs:
            with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,lambda:None,
                    protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                connection._verify_completed_mapping_job(index,job,index.media_history)
                if job.owner!=original.job_owner:assert index.media_history.version_parents
    latest=evidence[-1][1];latest.write_bytes(b'PC crop of latest phone version')
    latest_before=(latest.stat().st_ino,latest.read_bytes())
    state,chunks,saved=cycle(receiving,changed(full,'2',b'again'),b'again')
    assert state['state']=='complete' and not chunks and not saved,state
    assert (latest.stat().st_ino,latest.read_bytes())==latest_before
    state,chunks,saved=cycle(receiving,changed(full,'3',b'other'),b'other')
    assert state['state']=='conflicts' and not chunks and not saved,state
    assert state['conflicts'][0].decision=='conflict_edit_edit'
    assert (latest.stat().st_ino,latest.read_bytes())==latest_before
    assert (original_target.stat().st_ino,original_target.read_bytes())==before


@pytest.mark.parametrize('edit_before_resume',[False,True],ids=['unchanged_parent','edited_parent'])
def test_version_clean_stop_resumes_only_with_exact_current_parent(receiving,edit_before_resume):
    connection=receiving[3];full=prepared(receiving)[0]
    assert cycle(receiving,full)[0]['state']=='complete'
    original=receiving[4]/full.files[0].path;before=(original.stat().st_ino,original.read_bytes())
    full=changed(full,'c',b'world')
    with phone_batches(receiving,[full],insertion_witness=True,content=b'world',block_chunk=True) as (_,saved,entered,release,errors):
        worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
        # Wait for native review and stage setup, not for stop or resume.
        assert entered.wait(20),worker.progress()
        job=connection._run.job
        history=connection._run.receiver._index.media_history
        assert history.version_parents and history.wire()['format']==3
        worker.stop();release.set();assert worker.join(20),worker.progress()
        assert not saved and not errors and worker.progress()['state']=='canceled',worker.progress()
    assert (original.stat().st_ino,original.read_bytes())==before
    assert connection._run is None and job.owner in {item.owner for item in connection._catalog.jobs()}
    events=connection._catalog._registry.attempts(connection._catalog.jobs())
    assert [(value['operation'],value['owner']) for value,_ in events]==[('closed',job.owner)]
    ready_source(receiving)
    req=request(receiving,'media_page');reply=media(req,job.accepted.manifest)
    reply['body']['page']['insertion_witness']=True
    reply['body']['page']['entries'][0]['photo_id']=history.entries[0].photo_id
    dispatch(receiving,reply)
    offered,result=send_offer(receiving,job.accepted.manifest);dispatch(receiving,result)
    if edit_before_resume:
        edit=b'local edit before original version resume'
        original.write_bytes(edit)
        jobs=connection._catalog.jobs();mapping=connection._mappings.read()
        outputs=receiving[2].send.call_count
        with pytest.raises(TransferError, match='^file_desktop_photo_version_parent_edited$'):
            connection.resume_pending_offer(connection.issue_receive_action(),offered['message_id'],job.owner)
        assert connection._run is None and receiving[2].send.call_count==outputs
        assert connection._catalog.jobs()==jobs and connection._catalog._registry.attempts(jobs)==events
        assert connection._mappings.read()==mapping and (original.stat().st_ino,original.read_bytes())==(before[0],edit)
        assert not list(receiving[4].glob('Versionen/**/*.jpg'))
        return
    connection.resume_pending_offer(connection.issue_receive_action(),offered['message_id'],job.owner)
    assert connection._run.job.owner==job.owner and connection._run.receiver._index.media_history==history
    assert connection._run.receiver._publisher is not None
    events=connection._catalog._registry.attempts(connection._catalog.jobs())
    assert [value['operation'] for value,_ in events]==['closed','consumed']
    while True:
        req=connection.request_next_chunk()
        if req is None:break
        dispatch(receiving,chunk(req,b'world'))
    connection.publish_received(connection.issue_receive_action())
    connection.finish_saved_receive(connection.issue_receive_action(),retire_cache=True)
    end_normal_source(receiving)
    association=PhotoMappingAssociation(history.source_epoch,history.entries[0].photo_id,history.media_type)
    _,(current,)=connection._mappings.lookup((association,))
    assert (receiving[4]/current.relative_path).read_bytes()==b'world'
    assert (original.stat().st_ino,original.read_bytes())==before
    assert len(connection._catalog.jobs())==2 and all(job.reserved_bytes==0 for job in connection._catalog.jobs())


def test_existing_version_target_is_not_adopted_or_overwritten_and_original_head_stays_unchanged(receiving):
    connection=receiving[3];full=prepared(receiving)[0]
    assert cycle(receiving,full)[0]['state']=='complete'
    association=PhotoMappingAssociation('c'*64,sha256(b'worker-photo-0').hexdigest(),'images')
    snapshot,records=connection._mappings.lookup((association,));full=changed(full,'c',b'world')
    path=receiving[4]/photo_version_path(association,full.files[0]);path.parent.mkdir(mode=0o700,parents=True)
    path.write_bytes(b'world');before=(path.stat().st_ino,path.read_bytes())
    state,_,saved=cycle(receiving,full,b'world')
    assert state['state']=='held' and not saved,state
    assert (path.stat().st_ino,path.read_bytes())==before
    assert connection._mappings.lookup((association,))==(snapshot,records)
    assert (receiving[4]/'Camera/0.jpg').read_bytes()==b'hello'


def test_restart_uses_immutable_receipts_for_original_and_version_without_republication(receiving,monkeypatch):
    connection=receiving[3];full=prepared(receiving)[0]
    assert cycle(receiving,full)[0]['state']=='complete'
    assert cycle(receiving,changed(full,'c',b'world'),b'world')[0]['state']=='complete'
    association=PhotoMappingAssociation('c'*64,sha256(b'worker-photo-0').hexdigest(),'images')
    snapshot,records=connection._mappings.lookup((association,));jobs=connection._catalog.jobs()
    before={path.relative_to(receiving[4]):(path.stat().st_ino,path.read_bytes()) for path in receiving[4].rglob('*') if path.is_file()}
    with reconnect(receiving) as fresh:
        reopened=fresh[3]
        assert reopened._mappings.lookup((association,))==(snapshot,records)
        def forbidden(*args,**kwargs):pytest.fail('Historical version recovery reopened publication/cache/source')
        monkeypatch.setattr(reopened._mappings,'commit_saved_history',forbidden)
        for job in jobs:
            evidence=reopened.recover_saved_confirmation(reopened.issue_receive_action(),job.owner)
            assert evidence.owner==job.owner
        assert reopened._run is None
        assert [call.args[0]['kind'] for call in fresh[2].send.call_args_list]==['file_transfer.saved']*2
    assert {path.relative_to(receiving[4]):(path.stat().st_ino,path.read_bytes()) for path in receiving[4].rglob('*') if path.is_file()}==before


def test_mixed_new_photo_and_changed_version_share_real_batch_without_replacing_old_target(receiving):
    connection=receiving[3];full=prepared(receiving)[0]
    assert cycle(receiving,full)[0]['state']=='complete'
    first=changed(full,'c',b'world');new=replace(first.files[0],id='d'*32,path='Camera/new.jpg')
    mixed=replace(first,files=(first.files[0],new),total_bytes=10)
    photos={'Camera/0.jpg':sha256(b'worker-photo-0').hexdigest(),'Camera/new.jpg':sha256(b'worker-new-photo').hexdigest()}
    state,chunks,saved=cycle(receiving,mixed,b'world',photo_ids=photos)
    assert state['state']=='complete' and state['saved_files']==2 and len(chunks)==2 and len(saved)==1,state
    assert (receiving[4]/'Camera/0.jpg').read_bytes()==b'hello'
    assert (receiving[4]/'Camera/new.jpg').read_bytes()==b'world'
    assert connection._mappings.read().count==4
    repeat=replace(mixed,source_id='e'*32,transfer_id='e'*32)
    state,chunks,saved=cycle(receiving,repeat,b'world',photo_ids=photos)
    assert state['state']=='complete' and state['known_files']==2 and not chunks and not saved,state


def test_pc_edit_during_version_download_is_held_before_publication_or_head_advance(receiving):
    connection=receiving[3];full=prepared(receiving)[0]
    assert cycle(receiving,full)[0]['state']=='complete'
    before=connection._mappings.read();target=receiving[4]/full.files[0].path
    version=changed(full,'c',b'world')
    with phone_batches(receiving,[version],insertion_witness=True,content=b'world',block_chunk=True) as (_,saved,entered,release,errors):
        worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
        assert entered.wait(10),worker.progress()
        target.write_bytes(b'concurrent PC edit must survive');inode=target.stat().st_ino
        release.set();assert worker.join(20),worker.progress()
        assert not errors and worker.progress()['state']=='held' and not saved,worker.progress()
        assert worker.progress()['error']=='file_desktop_photo_version_parent_edited'
    assert target.read_bytes()==b'concurrent PC edit must survive' and target.stat().st_ino==inode
    assert connection._mappings.read()==before and not list(receiving[4].glob('Versionen/**/*.jpg'))


@pytest.mark.parametrize('outcome',['intent_only','completed_move','independent_receive','version_alias','folder_completed',
    'folder_then_book_save','folder_then_same_bytes_save','folder_then_same_bytes_restore','folder_then_restore_and_save',
    'folder_then_replaced_target','folder_then_replaced_mapping'])
def test_photo_review_and_version_publication_respect_the_original_relocation_owner(receiving,outcome):
    _review_relocation(receiving,outcome)


def test_completed_animation_after_native_queue_save(request,tmp_path,monkeypatch):
    from modul_laden import quellmodul_laden
    from test_save_restore_boundary import Probe
    import magnolie_optional_phone as features
    import magnolie_telefon as phone

    for key in ('HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_RUNTIME_DIR','XDG_STATE_HOME'):
        directory=tmp_path/key
        directory.mkdir(mode=0o700)
        monkeypatch.setenv(key,str(directory))
    monkeypatch.setenv('XDG_DATA_HOME',str(tmp_path))
    monkeypatch.setenv('DBUS_SESSION_BUS_ADDRESS','unix:path=/nonexistent-save-test-bus')
    app=quellmodul_laden('magnolie_animation_queue_save',Path(__file__).resolve().parents[1]/'bin/magnolie-organizer')
    monkeypatch.setattr(app,'GTK_OK',False)
    monkeypatch.setattr(app,'PROGRAMM_NAME','')
    monkeypatch.setattr(features,'available',lambda feature:feature=='photo_sync')
    assert Path(app.daten_verzeichnis())==tmp_path

    # Construct the existing receiver in the actual desktop subdirectory.
    # Never alias, move or replace a live phone database.
    init=phone.PhoneService.__init__
    def desktop_service(self,root,*args,**kwargs):
        assert Path(root)==tmp_path/'telephone'
        init(self,str(tmp_path/'telefon'),*args,**kwargs)
    with monkeypatch.context() as setup:
        setup.setattr(phone.PhoneService,'__init__',desktop_service)
        fixture=request.getfixturevalue('receiving')
    assert Path(fixture[3]._authority.binding.native_directory)==tmp_path/'telefon'

    def queue_save(previous,edited):
        reply=Probe(app,previous).save(336,edited)
        assert reply['ok'],reply

    _review_relocation(fixture,'folder_then_book_save',queue_save)


def _review_relocation(receiving,outcome,queue_save=None):
    from contextlib import closing
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from magnolie_media_relocation_record import MediaRelocationRecord, RelocationFileWitness, bind_relocation_selection
    from magnolie_media_retention import NativeMediaRetention
    from test_media_relocation_record import ANIMATED

    connection=receiving[3];root=receiving[4];authority=connection._authority
    seed=prepared(receiving)[0]
    path='Camera/saved.gif';options={};version=None
    if outcome=='version_alias':
        baseline=changed(replace(seed,files=(replace(seed.files[0],path='Camera/baseline.gif'),)),'1',ANIMATED)
        assert cycle(receiving,baseline,ANIMATED)[0]['state']=='complete'
        _,(prior,),_=connection._mappings.candidate_page('images')
        version=changed(baseline,'c',ANIMATED+b'phone edit')
        path=photo_version_path(prior.association,version.files[0])
        options['photo_ids']={path:sha256(b'different original on phone').hexdigest()}
    full=changed(replace(seed,files=(replace(seed.files[0],path=path),)),'a',ANIMATED)
    kinds={path:'animation'}
    state,chunks,saved=cycle(receiving,full,ANIMATED,media_kinds=kinds,**options)
    assert state['state']=='complete' and len(chunks)==len(saved)==1,state
    snapshot,mappings,_=connection._mappings.candidate_page('images')
    mapping,=(entry for entry in mappings if entry.relative_path==path)
    prefs=connection._preferences.read();jobs=connection._catalog.jobs()
    old=root/mapping.relative_path;new=root/'Animationen'/mapping.relative_path
    if outcome.startswith('folder_'):
        from magnolie_media_relocation_record import (MissingGifTargetDraft, bind_gif_relocation_folder_plan,
            inspect_relocation_target_parents)
        relative=str(new.relative_to(root))
        with NativeMediaRetention(authority.binding.native_directory) as book:
            saved_book=book.saved_book_version()
        parents=inspect_relocation_target_parents(mapping.destination,relative,lambda:True)
        member=MissingGifTargetDraft('4'*32,saved_book,prefs.version,mapping.protected_record_sha256,
            mapping.destination,mapping.relative_path,mapping.parent_keys,relative,parents,
            RelocationFileWitness(mapping.file_key,len(ANIMATED),sha256(ANIMATED).hexdigest()))
        plan=bind_gif_relocation_folder_plan((member,),mapping.destination)
        def selected():return connection._mappings.lookup((mapping.association,))==(snapshot,(mapping,))
        with closing(ProtectedRelocationOwner(authority)) as owner, closing(ProtectedMediaRelocationJournal(authority)) as journal:
            owner._move_after_confirmed_gif_folder_creation(owner._issue_confirmed_action(selected),journal,plan,mapping.destination)
        with reconnect(receiving) as fresh:
            reopened=fresh[3];prepared(fresh)
            observed,=reopened._inspect_gif_relocation_recovery(reopened.issue_receive_action())
            assert observed.state=='moved' and not observed.grants_write_authority
            state,chunks,saved=cycle(fresh,changed(full,'b',ANIMATED),ANIMATED,media_kinds=kinds)
            assert state['state']=='complete' and state['known_files']==1 and not chunks and not saved,state
            assert reopened._mappings.lookup((mapping.association,))==(snapshot,(mapping,))
            if outcome!='folder_completed':
                from magnolie_media_retention import saved_book_retention
                from magnolie_telefon import canonical, strict_json
                native_root=Path(reopened._authority.binding.native_directory)
                book_path=native_root.parent/'daten.json'
                original_bytes=book_path.read_bytes()
                changed_book=strict_json(original_bytes)
                if outcome=='folder_then_book_save':
                    changed_book['relocation_regression_fixture']='unrelated book edit'

                def replace_book(raw):
                    # The normal writer replaces the native file atomically.
                    # Identical bytes must not hide a different native inode.
                    previous_inode=book_path.stat().st_ino
                    temporary=book_path.with_name('fixture-book-replacement')
                    temporary.write_bytes(raw);temporary.chmod(0o600);temporary.replace(book_path)
                    assert book_path.stat().st_ino!=previous_inode

                restoring=outcome in ('folder_then_same_bytes_restore','folder_then_restore_and_save')
                if restoring:
                    # An archive/external restore bypasses the ordinary-save
                    # boundary even when its bytes are exactly the same.
                    replace_book(original_bytes)
                if queue_save is not None:
                    prior_inode=book_path.stat().st_ino
                    queue_save(strict_json(original_bytes),changed_book)
                    assert book_path.stat().st_ino!=prior_inode
                    assert strict_json(book_path.read_bytes())==changed_book
                    with NativeMediaRetention(native_root) as book:
                        assert book.saved_book_version()!=saved_book
                elif outcome!='folder_then_same_bytes_restore':
                    with saved_book_retention(native_root,changed_book) as publication:
                        replace_book(canonical(changed_book) if outcome=='folder_then_book_save' else original_bytes)
                    assert not publication
                    with NativeMediaRetention(native_root) as book:assert book.saved_book_version()!=saved_book
                if outcome!='folder_then_book_save':assert book_path.read_bytes()==original_bytes

                expected_mappings=(snapshot,(mapping,))
                if outcome=='folder_then_replaced_target':
                    # Preserve the real original and substitute the same bytes
                    # at the selected target; a byte match is not its identity.
                    preserved=new.with_name('preserved-original.gif');new.rename(preserved)
                    new.write_bytes(ANIMATED);new.chmod(0o600)
                    assert new.stat().st_ino!=mapping.file_key[1]
                elif outcome=='folder_then_replaced_mapping':
                    # Even a valid re-sealing of the same synthetic mapping
                    # cannot replace the exact historical receipt selected for
                    # this move. Keep the mapping store internally authenticated
                    # so this is not merely a corrupt-database test.
                    store=reopened._mappings
                    replacement=store._protect(mapping.wire(),'mapping/'+mapping.association.key)
                    with store._db:
                        store._db.execute('UPDATE mappings SET payload=? WHERE association=?',
                            (replacement,mapping.association.key))
                        count,digest=store._rows_digest()
                        replaced_owner=store._protect(dict(revision=snapshot.revision+1,count=count,
                            mappings_sha256=digest,pairing_epoch=store._peer().pairing_epoch),'owner')
                        store._db.execute('UPDATE owner SET payload=? WHERE id=1',(replaced_owner,))
                    expected_mappings=store.lookup((mapping.association,))
                    assert expected_mappings[1][0].wire()==mapping.wire()
                    assert expected_mappings[1][0].protected_record_sha256!=mapping.protected_record_sha256

                continued=outcome in ('folder_then_book_save','folder_then_same_bytes_save')
                state,chunks,saved=cycle(fresh,changed(full,'c',ANIMATED),ANIMATED,media_kinds=kinds)
                assert state['state']==('complete' if continued else 'held'),state
                if continued:assert state['known_files']==1,state
                assert not chunks and not saved and reopened._mappings.lookup((mapping.association,))==expected_mappings

                # Reconstruct the native connection after the save/restore.
                # Neither the positive continuity nor a broken chain may rely
                # solely on a live object's in-memory state.
                with reconnect(fresh) as restarted:
                    current=restarted[3];prepared(restarted)
                    state,chunks,saved=cycle(restarted,changed(full,'d',ANIMATED),ANIMATED,media_kinds=kinds)
                    assert state['state']==('complete' if continued else 'held'),state
                    if continued:assert state['known_files']==1,state
                    assert not chunks and not saved
                    assert current._mappings.lookup((mapping.association,))==expected_mappings
                    if continued:
                        observed,=current._inspect_gif_relocation_recovery(current.issue_receive_action())
                        assert observed.state=='moved' and not observed.grants_write_authority
                        other_path='Camera/independent-after-save.jpg';other_bytes=b'independent new photo'
                        other=changed(replace(full,files=(replace(full.files[0],path=other_path),)),'e',other_bytes)
                        state,chunks,saved=cycle(restarted,other,other_bytes,media_kinds={other_path:'image'},
                            photo_ids={other_path:sha256(b'independent photo after book save').hexdigest()})
                        assert state['state']=='complete' and state['saved_files']==1 and len(chunks)==len(saved)==1,state
                        assert (root/other_path).read_bytes()==other_bytes
                        assert current._mappings.lookup((mapping.association,))[1]==(mapping,)
        assert not old.exists() and new.read_bytes()==ANIMATED
        if outcome=='folder_then_replaced_target':
            assert preserved.read_bytes()==ANIMATED and preserved.stat().st_ino==mapping.file_key[1]
            assert new.stat().st_ino!=mapping.file_key[1]
        else:assert new.stat().st_ino==mapping.file_key[1]
        return
    target_chain=tuple(reversed(new.parents[:len(new.relative_to(root).parts)]))
    assert target_chain[0]==root
    # mkdir(parents=True) uses the host umask for intermediate parents, not
    # the requested leaf mode. Create each synthetic parent explicitly.
    for parent in target_chain[1:]:parent.mkdir(mode=0o700)
    def key(path):
        info=path.stat();return info.st_dev,info.st_ino
    target_parents=tuple(key(parent) for parent in target_chain)
    with NativeMediaRetention(authority.binding.native_directory) as book:
        record=MediaRelocationRecord('4'*32,'0'*64,book.saved_book_version(),prefs.version,
            mapping.protected_record_sha256,key(root),mapping.parent_keys,target_parents,
            mapping.relative_path,str(new.relative_to(root)),RelocationFileWitness(mapping.file_key,len(ANIMATED),sha256(ANIMATED).hexdigest()))
    selection=bind_relocation_selection((record,),occupied=());confirmed=selection[0].selection_sha256
    def current():
        return connection._mappings.lookup((mapping.association,))==(snapshot,(mapping,)) and connection._catalog.jobs()==jobs
    with closing(ProtectedRelocationOwner(authority)) as owner, closing(ProtectedMediaRelocationJournal(authority)) as journal:
        action=owner._issue_confirmed_action(current)
        if outcome!='intent_only':owner._move_original_animation_selection(action,journal,selection,mapping.destination,confirmed)
        else:owner.record_confirmed_intent(action,selection,mapping.destination,confirmed)

    state,chunks,saved=cycle(receiving,changed(full,'b',ANIMATED),ANIMATED,media_kinds=kinds,**options)
    assert not chunks and not saved and current(),state
    if outcome=='intent_only':
        assert state['state']=='held' and state['error']=='photo_relocation_original_checkpoint_required',state
        assert old.read_bytes()==ANIMATED and not new.exists()
        return
    assert state['state']=='complete' and state['known_files']==1,state
    assert not old.exists() and new.read_bytes()==ANIMATED and key(new)==mapping.file_key
    if outcome=='version_alias':
        state,chunks,saved=cycle(receiving,version,ANIMATED+b'phone edit')
        assert state['state']=='held' and state['error']=='photo_relocation_aliased_target_held',state
        assert not chunks and not saved and current()
        assert not old.exists() and new.read_bytes()==ANIMATED and key(new)==mapping.file_key
        assert (root/prior.relative_path).read_bytes()==ANIMATED
        return
    if outcome=='independent_receive':
        def offer(path,marker):
            synthetic=b'other original'
            modified=changed(replace(full,files=(replace(full.files[0],path=path),)),marker,synthetic)
            return cycle(receiving,modified,synthetic,media_kinds={path:'image'},
                photo_ids={path:sha256(path.encode()).hexdigest()})
        before=connection._catalog.jobs()
        for path,marker in (('Camera/SAVED.GIF','d'),('Animationen/Camera/saved.gif','e')):
            state,chunks,saved=offer(path,marker)
            assert state['state']=='held' and state['error']=='photo_relocation_aliased_target_held',state
            assert not chunks and not saved and connection._catalog.jobs()==before
        state,chunks,saved=offer('Camera/other.jpg','f')
        assert state['state']=='complete' and len(chunks)==len(saved)==1,state
        assert (root/'Camera/other.jpg').read_bytes()==b'other original'
        assert not old.exists() and new.read_bytes()==ANIMATED and key(new)==mapping.file_key
        assert connection._mappings.lookup((mapping.association,))[1]==(mapping,)
        return
    incoming=ANIMATED+b'synthetic phone version'
    version=changed(full,'c',incoming)
    with phone_batches(receiving,[version],insertion_witness=True,content=incoming,block_chunk=True,
            media_kinds=kinds) as (chunks,saved,entered,release,errors):
        worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
        try:
            # This setup includes three protected reviews and stage creation.
            # The offer and the in-flight chunk keep their real wire deadlines.
            assert entered.wait(35),worker.progress()
            new.write_bytes(b'concurrent saved GIF edit')
        finally:release.set()
        assert worker.join(30),worker.progress()
        assert not errors and not saved and worker.progress()['state']=='held',worker.progress()
        assert worker.progress()['error']=='file_desktop_photo_version_parent_edited'
    assert not old.exists() and new.read_bytes()==b'concurrent saved GIF edit' and key(new)==mapping.file_key
    assert connection._mappings.lookup((mapping.association,))==(snapshot,(mapping,))
    assert not list(root.glob('Versionen/**/*.gif'))
