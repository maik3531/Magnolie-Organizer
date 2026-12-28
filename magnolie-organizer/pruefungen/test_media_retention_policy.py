"""Existing-store saved policy and bounded local maintenance, no phone grants."""
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
from magnolie_media_retention import NativeMediaRetention,saved_book_retention,maintain_native_media_trash
from magnolie_media_retention import NativeMediaBackupCopyPermit
from magnolie_media_trash import NativeMediaRetentionPermit
from magnolie_media_trash_ui import NativeMediaTrashUi
from magnolie_file_transfer import TransferError
from magnolie_native_book_json import book_hash,canonical_book
from test_file_authenticated_desktop import native,bind
from test_file_desktop_receive import receiving
from test_photo_mappings import mappings
from test_media_trash import trash,prepare,paths
from test_save_restore_boundary import native as gui_native,Probe,fixture_data


def book(days):return dict(einstellungen=dict(papierkorb=dict(an=True,tage=days)))


def decimal_book(days):
    value=book(days)
    value['zeichnung']={'punkte':[{'x':12.5,'y':-0.125}],'zoom':1e-6}
    return value


@pytest.fixture
def first_adoption_trash(trash):
    # receiving deliberately supplies an already adopted saved book for actual
    # version-copy workers. Only these first-adoption tests need the state BEFORE
    # that adoption. Remove its synthetic derived row, not any production guard,
    # saved book, trash history, mappings or connection permissions.
    with NativeMediaRetention(str(root(trash))) as policy:
        with policy._transaction():
            policy._db.execute('DELETE FROM meta WHERE key=?',(policy.KEY,))
        assert policy._read() is None
    return trash

def test_media_copy_activity_blocks_cleanup_without_blocking_saved_book_writer(receiving):
    directory=receiving[3]._authority.binding.native_directory
    with NativeMediaRetention(directory) as copy,NativeMediaRetention(directory) as cleanup,NativeMediaRetention(directory) as writer:
        with copy.active_copy_permit(lambda:True) as active:
            assert active is not None and active.require_current() is True
            assert not copy._db.in_transaction
            with cleanup.permit() as permit:assert permit is None
            writer.pause()
            with pytest.raises(ValueError,match='lease_changed'):active.require_current()
        with pytest.raises(ValueError,match='activity_ended'):active.require_current()
        with cleanup.activity(exclusive=True) as exclusive:assert exclusive() is True

def test_exclusive_media_maintenance_holds_new_copy_and_releases_on_exception(receiving):
    directory=receiving[3]._authority.binding.native_directory
    with NativeMediaRetention(directory) as maintenance,NativeMediaRetention(directory) as copy:
        with pytest.raises(RuntimeError,match='explicit worker interruption'):
            with maintenance.permit() as permit:
                assert permit is not None
                with pytest.raises(ValueError,match='maintenance_busy'):
                    with copy.active_copy_permit(lambda:True):pytest.fail('Copy admitted during exclusive maintenance')
                raise RuntimeError('explicit worker interruption')
        with copy.active_copy_permit(lambda:True) as permit:assert permit.require_current() is True

def test_native_media_activity_is_cross_process_and_shared_copies_remain_nonblocking(receiving):
    import subprocess
    directory=receiving[3]._authority.binding.native_directory
    script='''
import sys
sys.path.insert(0,sys.argv[1])
from magnolie_media_retention import NativeMediaRetention
with NativeMediaRetention(sys.argv[2]) as policy:
    with policy.activity(exclusive=sys.argv[3]=='exclusive') as lease:
        print('held' if lease is None else 'admitted')
'''
    def child(mode):
        result=subprocess.run([sys.executable,'-c',script,str(Path(__file__).parents[1]/'bin'),directory,mode],
            text=True,capture_output=True,timeout=10,check=True)
        return result.stdout.strip()
    with NativeMediaRetention(directory) as policy:
        with policy.activity() as lease:
            assert lease() is True and child('shared')=='admitted' and child('exclusive')=='held'
        assert child('exclusive')=='admitted'
        with policy.activity(exclusive=True) as lease:
            assert lease() is True and child('shared')=='held'
        assert child('shared')=='admitted'


def test_native_media_activity_preserves_other_sqlite_connections_and_legacy_flock(receiving):
    import subprocess
    from magnolie_media_retention import NativeMediaActivity

    directory = receiving[3]._authority.binding.native_directory
    database = Path(directory) / 'phone.db'
    script = '''
import fcntl
import sys

with open(sys.argv[1], 'rb+') as database:
    try:
        if sys.argv[2] == 'flock':
            fcntl.flock(database, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            fcntl.lockf(database, fcntl.LOCK_EX | fcntl.LOCK_NB, 510, (1 << 30) + 2)
    except BlockingIOError:
        print('held')
    else:
        print('unlocked')
'''

    def try_lock(kind):
        return subprocess.check_output([sys.executable, '-I', '-S', '-c', script, str(database), kind],
                                       text=True, timeout=5).strip()

    connection = sqlite3.connect(database)
    try:
        assert connection.execute('PRAGMA journal_mode').fetchone() == ('wal',)
        connection.execute('BEGIN')
        connection.execute('SELECT count(*) FROM meta').fetchone()
        assert try_lock('sqlite') == 'held'
        with NativeMediaActivity(directory) as guard:
            with guard.activity() as lease:
                assert lease() is True
                assert try_lock('flock') == 'held'
            assert try_lock('flock') == 'unlocked'
        assert connection.in_transaction
        assert try_lock('sqlite') == 'held'
    finally:
        connection.close()


def root(trash):
    directory=Path(trash[0][0].store.root)
    book_file=directory.parent/'daten.json'
    if not book_file.exists():
        from magnolie_telefon import canonical
        book_file.write_bytes(canonical(book(0)));book_file.chmod(0o600)
    return directory


def test_no_native_store_or_key_is_created_for_saving_settings(tmp_path):
    missing=tmp_path/'missing'
    with saved_book_retention(str(missing),book(7)) as result:assert result=={}
    assert not missing.exists()
    existing=tmp_path/'existing';existing.mkdir(mode=0o700)
    with saved_book_retention(str(existing),book(7)):pass
    assert list(existing.iterdir())==[]
    assert maintain_native_media_trash(str(missing))==0 and not missing.exists()

def test_foreground_restore_witness_does_not_block_other_phone_writes_and_is_not_cleanup_authority(receiving):
    directory=receiving[3]._authority.binding.native_directory
    with NativeMediaRetention(directory) as reader,NativeMediaRetention(directory) as writer:
        with reader.active_copy_permit(lambda:True) as permit:
            assert type(permit) is NativeMediaBackupCopyPermit and type(permit) is not NativeMediaRetentionPermit
            assert not permit.grants_write_authority and permit.require_current() is True
            assert not reader._db.in_transaction
            # This write would fail/busy if the restoration held BEGIN IMMEDIATE
            # for the duration of a large video copy.
            writer.pause()
            with pytest.raises(TransferError,match='lease_changed'):permit.require_current()
        with reader.active_copy_permit(lambda:True) as permit:assert permit is None

def test_foreground_restore_witness_allows_long_video_but_expires_and_checks_native_lock(receiving,monkeypatch):
    import magnolie_media_retention as module
    from types import SimpleNamespace
    directory=receiving[3]._authority.binding.native_directory;clock=[100.0];unlocked=[True]
    monkeypatch.setattr(module,'time',SimpleNamespace(monotonic=lambda:clock[0]))
    with NativeMediaRetention(directory) as policy:
        with policy.active_copy_permit(lambda:unlocked[0]) as permit:
            clock[0]+=61;assert permit.require_current() is True
            unlocked[0]=False
            with pytest.raises(TransferError,match='lease_changed'):permit.require_current()
            unlocked[0]=True
            with pytest.raises(TransferError,match='lease_changed'):permit.require_current()
        unlocked[0]=True
        with policy.active_copy_permit(lambda:unlocked[0]) as permit:
            clock[0]+=policy.MAX_ACTIVE_COPY_SECONDS
            with pytest.raises(TransferError,match='lease_changed'):permit.require_current()

def test_foreground_restore_witness_rejects_changed_actual_book_bytes_without_policy_publication(receiving):
    directory=receiving[3]._authority.binding.native_directory
    with NativeMediaRetention(directory) as policy:
        with policy.active_copy_permit(lambda:True) as permit:
            path=Path(directory).parent/'daten.json';path.write_bytes(path.read_bytes()+b' ')
            with pytest.raises(TransferError,match='lease_changed'):permit.require_current()


def test_policy_is_absent_until_commit_then_persists_and_is_encrypted(first_adoption_trash):
    trash=first_adoption_trash
    directory=root(trash)
    with NativeMediaRetention(str(directory)) as policy:
        with policy.permit() as permit:assert permit is None
        with saved_book_retention(str(directory),book(7)):
            with policy.permit() as permit:assert permit is None
            from magnolie_telefon import canonical
            (directory.parent/'daten.json').write_bytes(canonical(book(7)))
        with policy.permit() as permit:assert permit.require_current()==7
        blob=policy._db.execute('SELECT value FROM meta WHERE key=?',(policy.KEY,)).fetchone()[0]
        assert b'book_sha256' not in blob and b'"days"' not in blob
    with NativeMediaRetention(str(directory)) as reopened:
        with reopened.permit() as permit:assert permit.require_current()==7


def test_failed_book_save_leaves_old_positive_retention_paused(trash):
    directory=str(root(trash))
    with saved_book_retention(directory,book(7)):pass
    with pytest.raises(OSError,match='native save failed'):
        with saved_book_retention(directory,book(0)):raise OSError('native save failed')
    with NativeMediaRetention(directory) as policy:
        with policy.permit() as permit:assert permit is None


def test_postcommit_policy_error_is_repair_pending_not_a_failed_book_save(trash,monkeypatch):
    directory=str(root(trash));committed=[]
    def fail(*_args):raise OSError('derived publication failed')
    monkeypatch.setattr(NativeMediaRetention,'publish_saved',fail)
    with saved_book_retention(directory,book(7)) as result:committed.append(True)
    assert committed==[True] and result=={'repair_error':'OSError'}
    with NativeMediaRetention(directory) as policy:
        with policy.permit() as permit:assert permit is None


def test_stale_save_token_and_invalid_days_cannot_reenable_cleanup(trash):
    with NativeMediaRetention(str(root(trash))) as policy:
        old=policy.pause();new=policy.pause()
        with pytest.raises(TransferError,match='superseded'):policy.publish_saved(old,book(7))
        for days in (True,False,7.0,0.0,7.5,'7',1,-1,None):
            with pytest.raises(TransferError,match='saved_setting_required'):policy.publish_saved(new,book(days))
        with policy.permit() as permit:assert permit is None
        policy.publish_saved(new,book(0))
        with policy.permit() as permit:assert permit.require_current()==0


def test_cross_owner_writer_lease_serializes_setting_change_before_byte_release(trash):
    directory=str(root(trash))
    with saved_book_retention(directory,book(7)):pass
    with NativeMediaRetention(directory) as first,NativeMediaRetention(directory) as second:
        second._db.execute('PRAGMA busy_timeout=0')
        with first.permit() as permit:
            with pytest.raises(sqlite3.OperationalError,match='locked'):second.pause()
            assert permit.require_current()==7
        token=second.pause();second.publish_saved(token,book(0))
        with first.permit() as permit:assert permit.require_current()==0


def test_tampered_policy_is_held_and_never_overwritten_by_save(trash):
    directory=str(root(trash))
    with saved_book_retention(directory,book(7)):pass
    with NativeMediaRetention(directory) as policy:
        with policy._db:
            policy._db.execute('UPDATE meta SET value=? WHERE key=?',(b'broken-authentication',policy.KEY))
        with pytest.raises(Exception):policy.pause()
        with pytest.raises(Exception):
            with policy.permit():pytest.fail('Corrupt policy admitted cleanup')
        assert policy._db.execute('SELECT value FROM meta WHERE key=?',(policy.KEY,)).fetchone()==(b'broken-authentication',)


def test_ui_list_stays_read_only_and_independent_maintenance_respects_saved_days(trash):
    owner=trash[4];owner._wall_clock_ms=lambda:1_600_000_000_000
    snapshot,entry=prepare(trash);original,payload=paths(trash,entry)
    snapshot,entry=owner.trash(owner.issue_action(),snapshot,entry.operation,lambda:True)
    directory=str(root(trash));sent=trash[0][2].send.call_count
    ui=NativeMediaTrashUi(directory,lambda:True)
    request=dict(cmd='medien_papierkorb',request_id='retention_fixture_01',action='list')
    assert ui.handle(request)['total']==1
    assert maintain_native_media_trash(directory)==0 # Saved 0 is not a default grant.
    with saved_book_retention(directory,book(0)):pass
    assert ui.handle(request)['total']==1 and payload.read_bytes()==b'hello'
    with saved_book_retention(directory,book(7)):pass
    assert ui.handle(request)['total']==1 and payload.read_bytes()==b'hello'
    assert maintain_native_media_trash(directory)==1
    assert ui.handle(request)['total']==0 and not payload.exists() and not original.exists()
    assert (original.parent/('.magnolie-purge-'+entry.operation)/'payload').stat().st_size==0
    assert trash[0][2].send.call_count==sent


def test_maintenance_guard_withdrawal_holds_bytes_and_never_uses_phone_consent(trash):
    owner=trash[4];owner._wall_clock_ms=lambda:1_600_000_000_000
    snapshot,entry=prepare(trash);original,payload=paths(trash,entry)
    owner.trash(owner.issue_action(),snapshot,entry.operation,lambda:True)
    directory=str(root(trash))
    with saved_book_retention(directory,book(7)):pass
    with pytest.raises(TransferError,match='native_ui_changed'):maintain_native_media_trash(directory,lambda:False)
    assert payload.read_bytes()==b'hello' and not original.exists()


def test_other_native_book_replacement_or_edit_cannot_inherit_cached_retention(trash):
    directory=root(trash);path=directory.parent/'daten.json'
    with saved_book_retention(str(directory),book(7)):pass
    replacement=path.with_name('fixture-replacement')
    replacement.write_bytes(path.read_bytes());replacement.chmod(0o600);replacement.replace(path)
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(TransferError,match='book_changed'):
            with policy.permit():pytest.fail('Changed native book reused old policy')
    with saved_book_retention(str(directory),book(0)):pass
    with NativeMediaRetention(str(directory)) as policy:
        with policy.permit() as permit:assert permit.require_current()==0


def test_missing_key_beside_existing_database_cannot_skip_pre_save_pause(trash):
    directory=root(trash)
    with saved_book_retention(str(directory),book(7)):pass
    key=directory/'storage.key';held=directory/'fixture-held-key';key.rename(held)
    try:
        with pytest.raises(FileNotFoundError):
            with saved_book_retention(str(directory),book(0)):pytest.fail('Save skipped required retention pause')
    finally:held.rename(key)


def test_actual_save_worker_publishes_only_after_commit_and_reports_derived_failure(gui_native,monkeypatch):
    import json
    from types import MethodType
    import magnolie_optional_phone
    from magnolie_personal_actor_store import NativeBookOwnerScope
    from magnolie_telefon import PhoneStore
    m=gui_native;directory=Path(m.daten_verzeichnis())/'telefon'
    PhoneStore(str(directory),'Synthetic policy writer') # Explicit fixture only.
    monkeypatch.setattr(magnolie_optional_phone,'available',lambda feature:feature=='photo_sync')
    monkeypatch.setattr(m,'erinnerungsdaten_schreiben',lambda **_kwargs:True)
    data=fixture_data('preserved note');data['einstellungen']['papierkorb']={'an':True,'tage':7}
    data['zeichnung']=decimal_book(7)['zeichnung']
    m.speichere_text(json.dumps(data));probe=Probe(m,data)
    probe._gesperrt=probe._wirklich_beenden=False
    probe._ladefehler='';probe._daten_dek_kennung=None
    probe._notes_actor_book_owner=NativeBookOwnerScope()
    probe._notes_actor_book_owner.set_ready(True)
    for name in ('_telefon_actor_buchbindung','_telefon_actor_buchnachweis'):
        setattr(probe,name,MethodType(getattr(m.Fenster,name),probe))
    for serial,x in enumerate((12.5,12.75),1):
        data['zeichnung']['punkte'][0]['x']=x
        result=probe.save(serial,data)
        assert result['ok'] and result['committed'] and not result['repairPending']
        assert result['fehler']==''
        saved=json.loads(Path(m.daten_datei()).read_text())
        assert canonical_book(saved)==canonical_book(data)
        actor=probe._telefon_actor_buchnachweis()
        assert actor is not None and actor['sha256']==result['standSha256']
        assert (actor['book_source'],actor['sequence'])==probe._notes_actor_saved_data[:2]
        with NativeMediaRetention(str(directory)) as policy:
            assert policy._read()['book_sha256']==probe._notes_actor_saved_data[2]==book_hash(saved)
            with policy.permit() as permit:assert permit.require_current()==7
        probe._aktuelle_daten['zeichnung']['punkte'][0]['x']=x+0.125
        assert probe._telefon_actor_buchnachweis() is None
        probe._aktuelle_daten['zeichnung']['punkte'][0]['x']=x
        assert probe._telefon_actor_buchnachweis()==actor
    data['einstellungen']['papierkorb']['tage']=0
    def fail(*_args):raise OSError('derived publication failed')
    monkeypatch.setattr(NativeMediaRetention,'publish_saved',fail)
    result=probe.save(3,data)
    assert result['ok'] and result['committed'] and result['repairPending']
    assert 'OSError' in result['fehler']
    assert canonical_book(json.loads(Path(m.daten_datei()).read_text()))==canonical_book(data)
    with NativeMediaRetention(str(directory)) as policy:
        with policy.permit() as permit:assert permit is None


@pytest.mark.parametrize('encrypted',[False,True])
def test_native_save_worker_keeps_relocation_read_continuity_but_restore_breaks_it(gui_native,monkeypatch,encrypted):
    import copy
    import json
    from types import MethodType
    import magnolie_optional_phone
    from magnolie_telefon import PhoneStore
    m=gui_native;directory=Path(m.daten_verzeichnis())/'telefon'
    PhoneStore(str(directory),'Synthetic relocation save boundary')
    monkeypatch.setattr(magnolie_optional_phone,'available',lambda feature:feature=='photo_sync')
    monkeypatch.setattr(m,'erinnerungsdaten_schreiben',lambda **_kwargs:True)
    data=fixture_data('original note');data['einstellungen']['papierkorb']={'an':True,'tage':7}
    probe=Probe(m,data);probe._gesperrt=probe._wirklich_beenden=False;probe._ladefehler=''
    probe._kennwort='Synthetic relocation password' if encrypted else ''
    if encrypted:
        raw,probe._daten_dek,probe._daten_dek_kennung,probe._daten_umschlag=m.daten_huelle_anlegen(
            json.dumps(data),probe._kennwort)
    else:raw=json.dumps(data)
    probe._vielleicht_verschluesseln=MethodType(m.Fenster._vielleicht_verschluesseln,probe)
    m.speichere_text(raw)
    path=Path(m.daten_datei());owner_digest='b'*64
    def decode(text):
        return json.loads(m.daten_entschluesseln(text,probe._kennwort) if encrypted else text)
    with NativeMediaRetention(directory) as policy:
        assert policy.adopt_existing_saved(decode)
        original=policy.saved_book_version()
        with policy._transaction():policy._pin_relocation_book(original,owner_digest)
    snapshot=m.journal_snapshot_erzeugen(data,'manual',kennwort=probe._kennwort,basis=m.daten_verzeichnis())
    previous=original
    for serial,label in enumerate(('original note','unrelated edited note'),1):
        data=copy.deepcopy(data);data['notizen'][0]['text']=label
        before=path.stat().st_ino
        result=probe.save(serial,data)
        assert result['ok'] and result['committed'] and not result['repairPending'],result
        assert path.stat().st_ino!=before and decode(path.read_text())==data
        with NativeMediaRetention(directory) as policy:
            current=policy.saved_book_version()
            assert current!=previous and policy._relocation_book_version(original,owner_digest)==current
        previous=current
    # Execute the real snapshot restore boundary, then the real save worker.
    # A later ordinary save must not reconnect an obsolete relocation anchor.
    m.Fenster._journal_wiederherstellen(probe,snapshot['snapshotId'])
    restored=next(value for name,value in reversed(probe.responses) if name=='App.journalWiederhergestellt')
    assert restored['ok'] and restored['committed'],restored
    with NativeMediaRetention(directory) as policy:
        with pytest.raises(TransferError,match='book_changed'):
            policy._relocation_book_version(original,owner_digest)
    result=probe.save(3,copy.deepcopy(probe._aktuelle_daten))
    assert result['ok'] and result['committed'] and not result['repairPending'],result
    with NativeMediaRetention(directory) as policy:
        assert policy.saved_book_version()!=previous
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,owner_digest)


@pytest.mark.parametrize('case',['same_size','longer','read_error','large_utf8','off'])
def test_media_receipt_checks_committed_writer_bytes(gui_native,monkeypatch,case):
    import json
    import os
    import magnolie_optional_phone
    from magnolie_telefon import PhoneStore

    m=gui_native
    directory=Path(m.daten_verzeichnis())/'telefon'
    PhoneStore(str(directory),'Synthetic in-place save')
    monkeypatch.setattr(magnolie_optional_phone,'available',
                        lambda feature:feature=='photo_sync' and case!='off')
    monkeypatch.setattr(m,'erinnerungsdaten_schreiben',lambda **kwargs:True)
    data=fixture_data('initial')
    data['einstellungen']['papierkorb']={'an':True,'tage':7}
    m.speichere_text(json.dumps(data))
    path=Path(m.daten_datei())
    probe=Probe(m,data)
    probe._gesperrt=probe._wirklich_beenden=False
    probe._ladefehler=''
    with NativeMediaRetention(directory) as policy:
        assert policy.adopt_existing_saved()
        original=policy.saved_book_version()
        with policy._transaction():policy._pin_relocation_book(original,'c'*64)

    data['notizen'][0]['text']='ä水🌿'*100000 if case=='large_utf8' else 'ordinary edit'
    # Probe.save escapes non-ASCII; exercise the real queue with literal UTF-8.
    payload=json.dumps(data,ensure_ascii=False)
    raw=payload.encode('utf-8')
    renamed=[]
    reads=[]
    rename=os.replace
    pread=os.pread
    def identity(info):
        return info.st_dev,info.st_ino
    def after_replace(source,destination,*args,**kwargs):
        result=rename(source,destination,*args,**kwargs)
        if os.fspath(destination)==str(path):
            renamed.append(identity(path.stat()))
            assert path.read_bytes()==raw
            if case in ('same_size','longer'):
                other=raw.replace(b'"tage": 7',b'"tage": 0')
                assert other!=raw
                if case=='longer':
                    other=raw+b' '
                path.write_bytes(other)
        return result
    def read(fd,count,offset):
        if renamed and identity(os.fstat(fd))==renamed[0]:
            reads.append((offset,count))
            if case=='read_error':
                raise OSError('synthetic media readback failure')
        return pread(fd,count,offset)
    monkeypatch.setattr(os,'replace',after_replace)
    monkeypatch.setattr(os,'pread',read)
    probe._speicher_auftraege.put((1,payload,None))
    probe._speicher_auftraege.put(None)
    m.Fenster._speicher_lauf(probe)
    result=next(value for name,value in reversed(probe.responses) if name=='App.gespeichert')
    assert result['ok'] and result['committed'],result
    assert renamed==[identity(path.stat())]
    saved=path.read_bytes()
    if case=='same_size':
        assert len(saved)==len(raw) and json.loads(saved)['einstellungen']['papierkorb']['tage']==0
    elif case=='longer':
        assert saved==raw+b' '
    else:
        assert saved==raw
    if case=='off':
        assert not reads and not result['repairPending']
        return
    with NativeMediaRetention(directory) as policy:
        if case=='large_utf8':
            assert not result['repairPending'],result
            assert len(reads)>1 and max(count for _,count in reads)<=256*1024
            assert policy._read()['book_sha256']==book_hash(data)
            assert policy._relocation_book_version(original,'c'*64)==policy.saved_book_version()!=original
            with policy.permit() as permit:assert permit.require_current()==7
        else:
            assert policy._read()['days'] is None
            with pytest.raises(TransferError):policy._relocation_book_version(original,'c'*64)
            with policy.permit() as permit:assert permit is None
            assert result['repairPending'],result
            if case=='read_error':assert reads


@pytest.mark.parametrize('fault',['different','identical','lost_receipt','after_replace'])
def test_book_replaced_between_worker_commit_and_policy_publication(gui_native,monkeypatch,fault):
    import json
    import os
    import magnolie_optional_phone
    from magnolie_telefon import PhoneStore
    from test_media_book_continuity import replace_book
    m=gui_native;directory=Path(m.daten_verzeichnis())/'telefon'
    PhoneStore(str(directory),'Synthetic postcommit replacement')
    monkeypatch.setattr(magnolie_optional_phone,'available',lambda feature:feature=='photo_sync')
    monkeypatch.setattr(m,'erinnerungsdaten_schreiben',lambda **kwargs:True)
    data=fixture_data('initial');data['einstellungen']['papierkorb']={'an':True,'tage':7}
    probe=Probe(m,data);probe._gesperrt=probe._wirklich_beenden=False;probe._ladefehler=''
    m.speichere_text(json.dumps(data));path=Path(m.daten_datei())
    with NativeMediaRetention(directory) as policy:
        assert policy.adopt_existing_saved()
        original=policy.saved_book_version()
        with policy._transaction():policy._pin_relocation_book(original,'b'*64)
    publish=NativeMediaRetention.publish_saved
    replaced=[]
    def replace_primary():
        assert json.loads(path.read_bytes())==data
        replace_book(path,canonical_book(book(0)) if fault=='different' else path.read_bytes())
        replaced.append(True)
    if fault=='lost_receipt':
        save=m.speichere_text
        def lose_receipt(text):
            save(text)
            replace_primary()
            raise OSError('synthetic directory sync failure')
        monkeypatch.setattr(m,'speichere_text',lose_receipt)
    if fault=='after_replace':
        rename=os.replace
        def swap_after_rename(source,destination,*args,**kwargs):
            rename(source,destination,*args,**kwargs)
            if destination==str(path) and not replaced:
                replace_primary()
        monkeypatch.setattr(os,'replace',swap_after_rename)
    def restore_then_publish(self,*args,**kwargs):
        if fault in ('different','identical'):replace_primary()
        return publish(self,*args,**kwargs)
    monkeypatch.setattr(NativeMediaRetention,'publish_saved',restore_then_publish)
    data['notizen'][0]['text']='ordinary edit'
    result=probe.save(1,data)
    assert replaced==[True] and result['ok'] and result['committed'],result
    with NativeMediaRetention(directory) as policy:
        with pytest.raises(TransferError):policy._relocation_book_version(original,'b'*64)
        assert policy._read()['days'] is None
    assert result['repairPending']


def test_actual_automatic_session_runs_native_maintenance_before_source_discovery(trash):
    from types import SimpleNamespace
    import threading
    from magnolie_file_desktop_connection import NativePhotoDesktopSession
    owner=trash[4];owner._wall_clock_ms=lambda:1_600_000_000_000
    snapshot,entry=prepare(trash);original,payload=paths(trash,entry)
    owner.trash(owner.issue_action(),snapshot,entry.operation,lambda:True)
    directory=str(root(trash))
    with saved_book_retention(directory,book(7)):pass
    session=object.__new__(NativePhotoDesktopSession)
    session.connection=SimpleNamespace(_authority=SimpleNamespace(binding=SimpleNamespace(native_directory=directory)),
        _closed=threading.Event(),_source_catalog=None,_media_transport=None)
    session._lock=threading.RLock();session._stop=threading.Event();session._video_enabled=False
    session._disable_pending=False;session._video_disable_pending=False;session._pending_mode=None
    session._state='albums';session._running=True;session._automatic_paused=False;session._shared_automatic=False
    session._error=None
    session._sync_activity=lambda active:None;session._notify=lambda:None;session._ensure_timer=lambda:None
    discovered=[]
    def discover(media_type):
        assert not payload.exists() # Cleanup precedes any new source READ/job.
        discovered.append(media_type);session._albums=[]
    session._discover=discover
    session._run('automatic',None)
    assert discovered==['images'] and not session._running and session._state!='held',session._error
    assert not original.exists() and (original.parent/('.magnolie-purge-'+entry.operation)/'payload').stat().st_size==0


@pytest.mark.parametrize(('size','expected'),[(1,16),(30*1024*1024,13)])
def test_maintenance_preserves_existing_operation_and_byte_bounds(tmp_path,monkeypatch,size,expected):
    from contextlib import contextmanager
    from types import SimpleNamespace
    import magnolie_media_retention as module
    from magnolie_media_trash import NativeMediaRetentionPermit
    entries=[SimpleNamespace(state='trashed',operation=str(index),mapping=SimpleNamespace(saved_size=size),
        expired=lambda days,now:True) for index in range(20)]
    completed=[]
    class Owner:
        def read(self):return object(),entries
        def _wall_clock_ms(self):return 1_800_000_000_000
        def issue_action(self):return object()
        def purge_expired(self,action,snapshot,operation,permit):
            completed.append(operation);return object(),SimpleNamespace(state='purged')
    @contextmanager
    def owner(*_args):yield Owner()
    class Policy:
        def __init__(self,*_args):pass
        def __enter__(self):return self
        def __exit__(self,*_args):pass
        def adopt_existing_saved(self,**_kwargs):return False
        @contextmanager
        def permit(self,current):yield NativeMediaRetentionPermit(7,lambda:7)
    monkeypatch.setattr(module,'NativeMediaRetention',Policy)
    monkeypatch.setattr(NativeMediaTrashUi,'_scopes',lambda self:('fixture',))
    monkeypatch.setattr(NativeMediaTrashUi,'_owner',owner)
    assert maintain_native_media_trash(str(tmp_path))==expected and len(completed)==expected


@pytest.mark.parametrize('days',[0,7])
def test_initial_automatic_maintenance_adopts_actual_saved_days_without_another_save(first_adoption_trash,days):
    trash=first_adoption_trash
    owner=trash[4];owner._wall_clock_ms=lambda:1_600_000_000_000
    snapshot,entry=prepare(trash);original,payload=paths(trash,entry)
    owner.trash(owner.issue_action(),snapshot,entry.operation,lambda:True)
    saved=decimal_book(days)
    directory=root(trash);(directory.parent/'daten.json').write_bytes(canonical_book(saved))
    assert maintain_native_media_trash(str(directory))==(1 if days else 0)
    assert payload.exists()==(days==0) and not original.exists()
    with NativeMediaRetention(str(directory)) as policy:
        assert policy._read()['book_sha256']==book_hash(saved)


def test_adoption_never_revives_a_failed_save_pause_and_rejects_raced_book(first_adoption_trash):
    trash=first_adoption_trash
    import json
    directory=root(trash);path=directory.parent/'daten.json'
    path.write_text(json.dumps(book(7)))
    with NativeMediaRetention(str(directory)) as policy:
        def race(raw):
            path.write_text(json.dumps(book(0)));return json.loads(raw)
        with pytest.raises(TransferError,match='lease_changed'):policy.adopt_existing_saved(race)
        with policy.permit() as permit:assert permit is None
        token=policy.pause()
        assert not policy.adopt_existing_saved()
        with policy.permit() as permit:assert permit is None
        policy.publish_saved(token,book(0))


@pytest.mark.parametrize('encrypted',[False,True])
def test_actual_native_load_unlock_helper_adopts_saved_book_not_mutable_ui_data(gui_native,monkeypatch,encrypted):
    import json
    from types import SimpleNamespace
    import magnolie_optional_phone
    from magnolie_telefon import PhoneStore
    m=gui_native;directory=Path(m.daten_verzeichnis())/'telefon'
    PhoneStore(str(directory),'Synthetic first adoption')
    monkeypatch.setattr(magnolie_optional_phone,'available',lambda feature:feature=='photo_sync')
    password='Synthetic fixture password' if encrypted else ''
    saved=decimal_book(0)
    m.speichere_text(m.daten_text_erzeugen(saved,password or None))
    scheduled=[]
    probe=SimpleNamespace(_gesperrt=False,_ladefehler='',_kennwort=password,_aktuelle_daten=book(7),
        _medien_backup_wartung_planen=lambda:scheduled.append(True))
    with NativeMediaRetention(str(directory)) as policy:
        if encrypted:
            assert not policy.adopt_existing_saved() # No unattended decrypt/default days.
    m.Fenster._medien_papierkorb_aufbewahrung_laden(probe)
    assert scheduled==[True]
    with NativeMediaRetention(str(directory)) as policy:
        assert policy._read()['book_sha256']==book_hash(saved)
        with policy.permit() as permit:assert permit.require_current()==0


@pytest.mark.parametrize('number',[float('nan'),float('inf'),float('-inf')])
def test_nonfinite_book_cannot_publish_or_adopt_a_retention_policy(first_adoption_trash,number):
    import json
    directory=root(first_adoption_trash);saved=decimal_book(7)
    saved['zeichnung']['punkte'][0]['x']=number
    (directory.parent/'daten.json').write_text(json.dumps(saved))
    with NativeMediaRetention(str(directory)) as policy:
        for decoder in (None,json.loads):
            with pytest.raises(ValueError):policy.adopt_existing_saved(decoder)
            assert policy._read() is None
        token=policy.pause()
        with pytest.raises(ValueError):policy.publish_saved(token,saved)
        assert policy._read()['days'] is None
        with policy.permit() as permit:assert permit is None


@pytest.mark.parametrize('raw',[
    b'{"einstellungen":{"papierkorb":{"tage":7,"tage":0}}}',
    b'{"einstellungen":{"papierkorb":{"tage":7}},"zeichnung":{"x":1e400}}',
    b'{"einstellungen":{"papierkorb":{"tage":7}},"zeichnung":',
])
def test_invalid_saved_book_is_not_adopted(first_adoption_trash,raw):
    directory=root(first_adoption_trash)
    (directory.parent/'daten.json').write_bytes(raw)
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(ValueError):policy.adopt_existing_saved()
        assert policy._read() is None
        with policy.permit() as permit:assert permit is None


@pytest.mark.parametrize('days',[True,False,7.0,0.0,7.5])
def test_adoption_keeps_retention_days_integer_only(first_adoption_trash,days):
    directory=root(first_adoption_trash)
    (directory.parent/'daten.json').write_bytes(canonical_book(decimal_book(days)))
    with NativeMediaRetention(str(directory)) as policy:
        assert not policy.adopt_existing_saved()
        assert policy._read() is None
        with policy.permit() as permit:assert permit is None


@pytest.fixture
def activity_directory(tmp_path):
    directory = tmp_path / 'fixture'
    directory.mkdir(mode=0o700)
    key = directory / 'storage.key'
    database = directory / 'phone.db'
    for path, data in ((key, bytes(range(32))), (database, b'synthetic lock target')):
        path.write_bytes(data)
        path.chmod(0o600)
    return directory


def test_activity_high_status_fd(activity_directory, monkeypatch):
    import fcntl
    import os
    import resource
    import magnolie_media_retention as module

    limit, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
    if limit != resource.RLIM_INFINITY and limit <= 1024:
        pytest.skip('no descriptor above FD_SETSIZE available')
    popen = module.subprocess.Popen

    def high_stdout(*args, **kwargs):
        child = popen(*args, **kwargs)
        try:
            with child.stdout as low:
                high = fcntl.fcntl(low, fcntl.F_DUPFD_CLOEXEC, 1024)
                child.stdout = os.fdopen(high, 'rb')
            return child
        except BaseException:
            child.stdin.close()
            child.kill()
            child.wait()
            raise

    with module.NativeMediaActivity(activity_directory) as guard:
        monkeypatch.setattr(module.subprocess, 'Popen', high_stdout)
        with guard.activity(exclusive=True) as require:
            assert guard._locker.stdout.fileno() >= 1024
            assert require() is True
        assert guard._locker is None


def test_activity_parent_loss_with_duplicate_writer(activity_directory, monkeypatch, tmp_path):
    import fcntl
    import os
    import subprocess
    import magnolie_media_retention as module

    # Simulate reparenting only inside the helper so pytest can always reap it.
    lost = tmp_path / 'parent-gone'
    prefix = f"""
import os
original_ppid = os.getppid
os.getppid = lambda: 0 if os.path.exists({str(lost)!r}) else original_ppid()
"""
    monkeypatch.setattr(module, '_ACTIVITY_LOCKER', prefix + module._ACTIVITY_LOCKER)
    with module.NativeMediaActivity(activity_directory) as guard:
        with guard.activity(exclusive=True) as require:
            child = guard._locker
            with os.fdopen(os.dup(child.stdin.fileno()), 'wb') as copy:
                child.stdin.close()
                # A full parent-check interval alone must not end the activity.
                with pytest.raises(subprocess.TimeoutExpired):
                    child.wait(timeout=1.5)
                with (activity_directory / 'phone.db').open('rb+') as probe:
                    with pytest.raises(BlockingIOError):
                        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    lost.touch()
                    assert child.wait(timeout=5) == 0
                    assert not copy.closed
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with pytest.raises(TransferError, match='media_retention_activity_ended'):
                        require()


@pytest.mark.parametrize('point', ['admission', 'yield', 'lease'])
@pytest.mark.parametrize('event', ['stable', 'withdraw', 'database', 'key', 'close', 'exit'])
def test_activity_rechecks_original_after_callback(activity_directory, point, event):
    import fcntl
    import subprocess
    from magnolie_media_retention import NativeMediaActivity

    directory = activity_directory
    key = directory / 'storage.key'
    database = directory / 'phone.db'
    when = {'admission': 1, 'yield': 2, 'lease': 3}[point]
    calls = []
    helpers = []
    observations = []

    def exclusive():
        script = """
import sys, fcntl
with open(sys.argv[1], 'rb+') as target:
    try:
        fcntl.flock(target, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('held')
    else:
        print('free')
"""
        return subprocess.check_output([sys.executable, '-I', '-S', '-B', '-c', script, str(database)],
                                       text=True, timeout=5).strip()

    with NativeMediaActivity(directory) as guard:
        def current():
            calls.append(guard._activity_held)
            if guard._locker is not None and guard._locker not in helpers:
                helpers.append(guard._locker)
            if len(calls) != when:
                return True
            if event == 'withdraw':
                return False
            if event in ('database', 'key'):
                target = database if event == 'database' else key
                original = target.rename(directory / 'original')
                target.write_bytes(original.read_bytes())
                target.chmod(0o600)
                assert target.stat().st_ino != original.stat().st_ino
            elif event == 'close':
                guard.close()
            elif event == 'exit' and point != 'admission':
                assert exclusive() == 'held'
                guard._locker.stdin.close()
                assert guard._locker.wait(timeout=5) == 0
                assert exclusive() == 'free'
            return True

        def use():
            with guard.activity(current, exclusive=True) as require:
                assert require is not None
                observations.append('issued')
                assert require() is True
                observations.append('accepted')
                if event == 'stable':
                    assert exclusive() == 'held'

        if event == 'exit' and point == 'admission':
            with database.open('rb+') as other:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with guard.activity(current, exclusive=True) as blocked:
                    assert blocked is None
                assert calls == [False] and not observations
                assert exclusive() == 'held'
        elif event == 'stable':
            use()
            assert calls == [False, True, True] and observations == ['issued', 'accepted']
        else:
            with pytest.raises(TransferError) as err:
                use()
            if event == 'withdraw':
                assert str(err.value) == 'media_retention_lease_changed'
            assert observations == ([] if point != 'lease' else ['issued'])
            assert calls == [False, True, True][:when]
        assert not guard._activity_held and guard._locker is None
        assert all(child.poll() is not None for child in helpers)
        assert exclusive() == 'free'
