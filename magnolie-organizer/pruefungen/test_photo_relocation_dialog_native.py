"""Real GTK response and private preparation in an isolated synthetic profile."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import sys
from time import monotonic_ns

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
from magnolie_file_transfer import TransferError
from magnolie_media_relocation_record import (MissingGifTargetDraft, bind_gif_relocation_folder_plan,
    bind_relocation_selection, inspect_relocation_target_parents)
from magnolie_photo_destination import NativePhotoDestinationAction
from magnolie_photo_relocation_dialog import _confirm_gif_folder_plan, _confirm_gif_relocation_selection
from test_media_relocation_record import ANIMATED, GIF_FRAME, native_fixture, record
from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving, reconnect
from test_media_source_pc import pc, source, mappings


def _received_gif(h):
    import magnolie_file_sources as sources
    from test_file_desktop_sources import ALBUM, CATALOG, response
    from test_file_desktop_media import manifest
    from test_file_desktop_album_worker import phone_batches
    from test_media_source_connection import dispatch
    c=h.connection
    fixture=h.service,h.peer,h.channel,c,Path(h.preferences.read().policy.destination.path)
    for op,kind,fields in (
            ('status',sources.RESULT,dict(revision=2,enabled=True,associated=True,repair_pending=False,kinds=['camera'])),
            ('discover',sources.CATALOG,dict(page=dict(format=1,catalog_id=CATALOG,after=0,next_cursor=None,
                coverage='full_images',proves_deletion=False,albums=[dict(album_id=ALBUM,kind='camera',
                    display_name='Camera',visible_images=1,needs_choice=False)])))):
        mid=c.request_source(c.issue_receive_action(),op)
        req=h.wire.receive()
        assert req['message_id']==mid and req['kind']==sources.REQUEST
        dispatch(h,h.service,response(req,kind,version='b'*64,**fields))
    seed=manifest(fixture)
    item=replace(seed.files[0],id='a'*32,path='Camera/old.gif',size=len(ANIMATED),sha256=sha256(ANIMATED).hexdigest())
    batch=replace(seed,transfer_id='a'*32,source_id='a'*32,files=(item,),total_bytes=len(ANIMATED))
    with phone_batches(fixture,[batch],media_kinds={item.path:'animation'},content=ANIMATED,wire=h.wire) as (_,saved,_,_,errors):
        worker=c.start_album_worker(c.issue_receive_action(),ALBUM,True)
        assert worker.join(40) and worker.progress()['state']=='complete',worker.progress()
        assert not errors and len(saved)==1
    _,records,_=c._mappings.candidate_page('images')
    mapping,=(m for m in records if m.source_file_id==item.id)
    return mapping


@pytest.mark.parametrize('stage',['pc_cache','pc_offer','mapped_after_recheck'])
def test_gif_move_requires_idle_source(pc,native,monkeypatch,stage):
    late=stage=='mapped_after_recheck'
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from test_media_source_pc_connection import small_source,prepare,completed_pc_send
    from test_media_source_connection import composition,agree
    from test_media_source_worker import warm_metadata
    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    with composition(pc,native[0]) as h:
        small_source(h);warm_metadata(h,h.service);agree(h,h.service,receive=True)
        c=h.connection;mapping=_received_gif(h)
        choices=((mapping.association,mapping.protected_record_sha256),)
        root=Path(mapping.destination.path);original=root/mapping.relative_path;target=root/'Animationen'/mapping.relative_path
        target.parent.parent.mkdir(mode=0o700);target.parent.mkdir(mode=0o700)
        preview=c._preview_gif_relocation_selection
        selection=preview(c.issue_receive_action(),choices)
        policy=h.preferences.read();binding=c._receive_binding();jobs=c._catalog.jobs();snapshot=c._mappings.read()
        parent=Gtk.Window();parent.show()
        def respond():
            dialog,=(w for w in Gtk.Window.list_toplevels() if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
            dialog.response(Gtk.ResponseType.YES);return False
        try:
            GLib.idle_add(respond)
            action=NativePhotoDestinationAction(c,lambda:monotonic_ns()//1_000_000,native_current=parent.get_visible)
            yes=_confirm_gif_relocation_selection(parent,selection,action,c)
            cached=[]
            def recheck(*args,**kwargs):
                result=preview(*args,**kwargs)
                cached.append(c.prepare_media_source(c.issue_receive_action(),policy,*choices[0]))
                return result
            if late:
                monkeypatch.setattr(c,'_preview_gif_relocation_selection',recheck)
            else:
                cached.append(prepare(h))
                if stage=='pc_offer':completed_pc_send(h,h.service,cached[0],complete=False)
                assert c._receive_binding()==binding and c._collection_preparation_active()
                with pytest.raises(TransferError,match='^file_desktop_receive_already_active$'):
                    preview(c.issue_receive_action(),choices)
            with pytest.raises(TransferError,match='^file_desktop_receive_already_active$'):
                c._move_confirmed_gif_relocation(yes,choices)
            with pytest.raises(TransferError,match='native_confirmation_ended'):
                c._move_confirmed_gif_relocation(yes,choices)
        finally:parent.destroy()
        assert original.read_bytes()==ANIMATED and not target.exists()
        assert h.preferences.read()==policy and c._receive_binding()==binding
        assert c._catalog.jobs()==jobs and c._mappings.read()==snapshot
        with closing(ProtectedRelocationOwner(c._authority)) as owner:assert owner.read_intent() is None
        with closing(ProtectedMediaRelocationJournal(c._authority)) as journal:assert not journal.read().associated
        source_owner=c._media_source if late else c._media_pc_source
        with source_owner.prepared_cache(cached[0].manifest.source_id) as reader:
            assert reader.read_chunk(0)==(ANIMATED if late else h.raw)


def _confirmation_listing(dialog,Gtk):
    def walk(widget):
        yield widget
        if isinstance(widget,Gtk.Container):
            for child in widget.get_children():yield from walk(child)
    listing,=(widget for widget in walk(dialog.get_content_area()) if isinstance(widget,Gtk.TreeView))
    return list(map(tuple,listing.get_model())),listing.get_tooltip_column(),listing.get_selection().get_mode()


@pytest.mark.parametrize('response',['yes','no','close','revoked','expired','destroy_parent','revoked_after_yes','expired_after_yes'])
def test_native_gif_dialog_is_one_shot_default_no_and_requires_live_yes(response):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk

    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    parent=Gtk.Window();parent.show()
    assert parent.get_mapped()
    owner=object();active=[True];now=[1];observed=[]
    action=NativePhotoDestinationAction(owner,lambda:now[0],native_current=lambda:active[0])
    member=replace(record(),source='Camera/clip & more.gif',target='Animationen/Camera/clip & more.gif')
    selection=bind_relocation_selection((member,),occupied=())
    listings=[]

    def respond():
        dialogs=[window for window in Gtk.Window.list_toplevels()
            if isinstance(window,Gtk.MessageDialog) and window.get_transient_for() is parent]
        dialog,=dialogs
        observed.append((dialog.get_modal(),dialog.get_default_widget() is dialog.get_widget_for_response(Gtk.ResponseType.NO)))
        listings.append(_confirmation_listing(dialog,Gtk))
        if response=='destroy_parent':parent.destroy()
        else:
            if response=='revoked':active[0]=False
            if response=='expired':now[0]=60_001
            dialog.response({'no':Gtk.ResponseType.NO,'close':Gtk.ResponseType.DELETE_EVENT}.get(response,Gtk.ResponseType.YES))
        return False

    # Refuse an unbound record before showing or consuming the native action.
    with pytest.raises(TransferError,match='native_confirmation_required'):
        _confirm_gif_relocation_selection(parent,(record(),),action,owner)
    GLib.idle_add(respond)
    try:
        if response in ('revoked','expired'):
            with pytest.raises(TransferError,match='native_guard_changed|action_not_current'):
                _confirm_gif_relocation_selection(parent,selection,action,owner)
        else:
            result=_confirm_gif_relocation_selection(parent,selection,action,owner)
            if response in ('yes','revoked_after_yes','expired_after_yes'):
                assert result.selection_sha256==selection[0].selection_sha256
                with pytest.raises(TransferError,match='native_confirmation_ended'):result._claim(object())
                if response=='revoked_after_yes':active[0]=False
                if response=='expired_after_yes':now[0]=60_001
                if response=='yes':
                    originals,require_original=result._claim(owner)
                    assert originals is selection and require_original() is True
                    active[0]=False
                    with pytest.raises(TransferError,match='native_guard_changed'):require_original()
                else:
                    with pytest.raises(TransferError,match='native_guard_changed|action_not_current'):result._claim(owner)
                with pytest.raises(TransferError,match='native_confirmation_ended'):result._claim(owner)
            else:assert result is None
        assert observed==[(True,True)]
        assert listings==[([('clip & more.gif','Camera/clip &amp; more.gif\nAnimationen/Camera/clip &amp; more.gif')],
            1,Gtk.SelectionMode.NONE)]
        if response!='destroy_parent':
            with pytest.raises(TransferError,match='action_not_current'):
                _confirm_gif_relocation_selection(parent,selection,action,owner)
        assert not any(isinstance(window,Gtk.MessageDialog) and window.get_transient_for() is parent
            for window in Gtk.Window.list_toplevels())
    finally:parent.destroy()


@pytest.mark.parametrize('answer',['yes','no','revoked'])
def test_native_gif_folder_plan_discloses_creation_but_changes_nothing(tmp_path,answer):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk
    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    entry,destination,source,target,raw=native_fixture(tmp_path,ANIMATED)
    target.parent.rmdir();target.parent.parent.rmdir()
    planned=inspect_relocation_target_parents(destination,entry.target,lambda:True)
    draft=MissingGifTargetDraft(entry.operation,entry.book_sha256,entry.preferences_sha256,entry.original_mapping_sha256,
        destination,entry.source,entry.source_parents,entry.target,planned,entry.file)
    plan=bind_gif_relocation_folder_plan((draft,),destination)
    native_owner=object();active=[True];observed=[];listings=[]
    action=NativePhotoDestinationAction(native_owner,lambda:1,native_current=lambda:active[0])
    parent=Gtk.Window();parent.show()
    def respond():
        dialog,=(w for w in Gtk.Window.list_toplevels() if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
        observed.append((dialog.get_property('secondary-text'),
            dialog.get_default_widget() is dialog.get_widget_for_response(Gtk.ResponseType.NO)))
        listings.append(_confirmation_listing(dialog,Gtk))
        if answer=='revoked':active[0]=False
        dialog.response(Gtk.ResponseType.NO if answer=='no' else Gtk.ResponseType.YES)
        return False
    try:
        with pytest.raises(TransferError,match='native_confirmation_required'):
            _confirm_gif_folder_plan(parent,replace(plan,selection_sha256='0'*64),action,native_owner)
        GLib.idle_add(respond)
        if answer=='revoked':
            with pytest.raises(TransferError,match='native_guard_changed'):
                _confirm_gif_folder_plan(parent,plan,action,native_owner)
        else:
            result=_confirm_gif_folder_plan(parent,plan,action,native_owner)
            if answer=='no':assert result is None
            else:
                selected,require_original=result._claim(native_owner)
                assert selected is plan and require_original() is True
                with pytest.raises(TransferError,match='native_confirmation_ended'):result._claim(native_owner)
        assert len(observed)==1 and observed[0][1]
        assert 'Create the missing folders' in observed[0][0]
        assert str(tmp_path) not in observed[0][0]
        assert listings==[([(source.name,entry.source+'\n'+entry.target)],1,Gtk.SelectionMode.NONE)]
    finally:parent.destroy()
    assert source.read_bytes()==raw and not target.parent.parent.exists()


@pytest.mark.parametrize('move,blocked',[(False,None),(True,None),(False,'intent'),(True,'attempt'),(True,'outcome')],
    ids=['prepare_journal','move','locked_intent','locked_attempt','locked_outcome'])
def test_native_gif_dialog_prepares_only_its_fresh_original_selection(receiving,monkeypatch,move,blocked):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from test_file_desktop_album_worker import ALBUM, phone_batches
    from test_photo_animation_layout import animation
    from test_photo_desktop_workflow import converge_controls

    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    service,peer,channel,connection,root=receiving
    converge_controls(service,peer,channel)
    full=animation(receiving);original=replace(full.files[0],size=len(ANIMATED),sha256=sha256(ANIMATED).hexdigest())
    full=replace(full,files=(original,),total_bytes=len(ANIMATED))
    with phone_batches(receiving,[full],media_kinds={original.path:'animation'},content=ANIMATED) as (_,saved,_,_,errors):
        worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
        assert worker.join(40) and worker.progress()['state']=='complete',worker.progress()
        assert not errors and len(saved)==1
    mappings,(mapping,),_=connection._mappings.candidate_page('images')
    choices=((mapping.association,mapping.protected_record_sha256),)
    jobs=connection._catalog.jobs();prefs=connection._preferences.read();messages=channel.send.call_count
    source=root/mapping.relative_path;target=root/'Animationen'/mapping.relative_path
    target.parent.parent.mkdir(mode=0o700);target.parent.mkdir(mode=0o700)
    preview=connection._preview_gif_relocation_selection(connection.issue_receive_action(),choices)
    handle=connection._move_confirmed_gif_relocation if move else connection._prepare_confirmed_gif_relocation
    parent=Gtk.Window();parent.show()
    alive=[True]
    def click(response):
        def respond():
            dialog,=(w for w in Gtk.Window.list_toplevels() if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
            dialog.response(response);return False
        GLib.idle_add(respond)
        action=NativePhotoDestinationAction(connection,lambda:monotonic_ns()//1_000_000,native_current=lambda:alive[0])
        return _confirm_gif_relocation_selection(parent,preview,action,connection)
    try:
        assert click(Gtk.ResponseType.NO) is None
        for unavailable in (None,preview[0].selection_sha256):
            with pytest.raises(TransferError,match='native_confirmation_required'):
                handle(unavailable,choices)
        declined=click(Gtk.ResponseType.YES);alive[0]=False
        with pytest.raises(TransferError,match='native_guard_changed'):
            handle(declined,choices)
        alive[0]=True
        stale=click(Gtk.ResponseType.YES)
        # A different valid animation on the same inode still needs its own confirmation.
        source.write_bytes(ANIMATED[:-1]+GIF_FRAME+b';')
        with pytest.raises(TransferError,match='confirmation_changed'):
            handle(stale,choices)
        source.write_bytes(ANIMATED)
        interrupted=click(Gtk.ResponseType.YES)
        original_preview=connection._preview_gif_relocation_selection
        with monkeypatch.context() as patch:
            def preview_then_change_catalog(*args,**kwargs):
                result=original_preview(*args,**kwargs)
                patch.setattr(connection._catalog,'jobs',lambda:())
                return result
            patch.setattr(connection,'_preview_gif_relocation_selection',preview_then_change_catalog)
            with pytest.raises(TransferError,match='confirmation_changed'):
                handle(interrupted,choices)
        with closing(ProtectedRelocationOwner(connection._authority)) as owner:
            assert owner.read_intent() is None
        accepted=click(Gtk.ResponseType.YES)
        before=source.stat()
        if blocked:
            import sqlite3
            from contextlib import contextmanager
            transaction=ProtectedRelocationOwner._transaction
            append=ProtectedMediaRelocationJournal._append_member
            hits=[]
            @contextmanager
            def block(path):
                with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=0)) as writer:
                    writer.execute('BEGIN IMMEDIATE')
                    hits.append(blocked)
                    yield
            @contextmanager
            def locked_intent(owner):
                owner._db.execute('PRAGMA busy_timeout=0')
                with block(owner._path),transaction(owner):yield
            def locked_member(journal,snapshot,kind,*args):
                if kind!=blocked:return append(journal,snapshot,kind,*args)
                if kind=='attempt':assert source.read_bytes()==ANIMATED and not target.exists()
                else:assert target.read_bytes()==ANIMATED and not source.exists()
                with block(Path(journal._native_directory())/journal._name/'prefs.sqlite'):
                    return append(journal,snapshot,kind,*args)
            with monkeypatch.context() as patch:
                if blocked=='intent':patch.setattr(ProtectedRelocationOwner,'_transaction',locked_intent)
                else:patch.setattr(ProtectedMediaRelocationJournal,'_append_member',locked_member)
                with pytest.raises(TransferError,match='^photo_relocation_selection_held$') as failure:
                    handle(accepted,choices)
            assert hits==[blocked] and isinstance(failure.value.__cause__,sqlite3.OperationalError)
            cause=failure.value.__cause__
            if hasattr(cause,'sqlite_errorcode'):assert cause.sqlite_errorcode==sqlite3.SQLITE_BUSY
            else:assert 'database is locked' in str(cause)
        else:
            intent,witness=handle(accepted,choices)
        with pytest.raises(TransferError,match='native_confirmation_ended'):
            handle(accepted,choices)
    finally:parent.destroy()
    actual,absent=(target,source) if move and blocked!='attempt' else (source,target)
    assert actual.read_bytes()==ANIMATED and not absent.exists()
    after=actual.stat()
    assert (after.st_dev,after.st_ino,after.st_mode,after.st_mtime_ns)==(
        before.st_dev,before.st_ino,before.st_mode,before.st_mtime_ns)
    assert connection._mappings.read()==mappings and connection._catalog.jobs()==jobs
    assert connection._preferences.read()==prefs and channel.send.call_count==messages
    if blocked:
        with closing(ProtectedMediaRelocationJournal(connection._authority)) as journal:
            prepared=journal.read()
        if blocked=='intent':
            assert not prepared.associated
        else:
            assert prepared.records==preview and not prepared.outcomes
            assert prepared.attempts==((0,) if blocked=='outcome' else ())
        with reconnect(receiving) as fresh:
            reopened=fresh[3];out=fresh[2].send.call_count
            observations=reopened._inspect_gif_relocation_recovery(reopened.issue_receive_action())
            if blocked=='intent':
                assert observations==()
                with closing(ProtectedRelocationOwner(reopened._authority)) as owner:
                    assert owner.read_intent() is None
            else:
                observation,=observations
                assert observation.state==('held_spent_at_target' if blocked=='outcome' else 'prepared_at_source')
                assert not observation.grants_write_authority
            with closing(ProtectedMediaRelocationJournal(reopened._authority)) as journal:
                assert journal.read()==prepared
            assert actual.read_bytes()==ANIMATED and not absent.exists() and actual.stat().st_ino==before.st_ino
            assert reopened._open_catalog(allow_create=False)
            assert reopened._mappings.read()==mappings and reopened._catalog.jobs()==jobs
            assert reopened._preferences.read()==prefs and fresh[2].send.call_count==out
        return
    with closing(ProtectedRelocationOwner(connection._authority)) as owner, closing(ProtectedMediaRelocationJournal(connection._authority)) as journal:
        assert owner.require_checkpoint(intent)==witness
        prepared=journal.read()
        assert prepared.records==preview
        if move:
            assert prepared.attempts==(0,) and prepared.outcomes==((0,replace(preview[0],phase='moved')),)
        else:assert not prepared.attempts and not prepared.outcomes
    with reconnect(receiving) as fresh:
        reopened=fresh[3];out=fresh[2].send.call_count
        inode=actual.stat().st_ino
        def inspect():return reopened._inspect_gif_relocation_recovery(reopened.issue_receive_action())
        observation,=inspect()
        assert (observation.ordinal,observation.state,observation.grants_write_authority)==(
            0,'moved' if move else 'prepared_at_source',False)
        new=b'a later local edit'
        actual.write_bytes(new)
        observation,=inspect()
        assert (observation.state,observation.grants_write_authority)==('moved' if move else 'held',False)
        assert actual.read_bytes()==new and actual.stat().st_ino==inode and not absent.exists()
        assert reopened._mappings.read()==mappings and fresh[2].send.call_count==out
        with (closing(ProtectedRelocationOwner(reopened._authority)) as owner,
                closing(ProtectedMediaRelocationJournal(reopened._authority)) as journal):
            assert owner.require_checkpoint(intent)==witness and journal.read()==prepared


@pytest.mark.parametrize('mode',['seal_only','prepare_journal','move'])
def test_confirmed_gif_folder_plan_keeps_original_even_when_preparing_journal(receiving,mode):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal, RelocationOwnerCheckpoint
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from test_file_desktop_album_worker import ALBUM, phone_batches
    from test_photo_animation_layout import animation
    from test_photo_desktop_workflow import converge_controls

    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    service,peer,channel,connection,root=receiving
    converge_controls(service,peer,channel)
    full=animation(receiving);file=replace(full.files[0],size=len(ANIMATED),sha256=sha256(ANIMATED).hexdigest())
    full=replace(full,files=(file,),total_bytes=len(ANIMATED))
    with phone_batches(receiving,[full],media_kinds={file.path:'animation'},content=ANIMATED) as (_,saved,_,_,errors):
        worker=connection.start_album_worker(connection.issue_receive_action(),ALBUM,True)
        assert worker.join(40) and worker.progress()['state']=='complete',worker.progress()
        assert not errors and len(saved)==1
    mappings,(mapping,),_=connection._mappings.candidate_page('images')
    choices=((mapping.association,mapping.protected_record_sha256),)
    jobs=connection._catalog.jobs();prefs=connection._preferences.read();messages=channel.send.call_count
    source=root/mapping.relative_path;group=root/'Animationen'
    original=source.stat()
    plan=connection._preview_gif_relocation_selection(connection.issue_receive_action(),choices,_folder_plan=True)
    handle={'seal_only':connection._record_confirmed_gif_folder_plan,
        'prepare_journal':connection._prepare_confirmed_gif_folder_relocation,
        'move':connection._move_confirmed_gif_folder_relocation}[mode]
    parent=Gtk.Window();parent.show()
    def click(response):
        def respond():
            dialog,=(w for w in Gtk.Window.list_toplevels() if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
            dialog.response(response);return False
        GLib.idle_add(respond)
        action=NativePhotoDestinationAction(connection,lambda:monotonic_ns()//1_000_000,native_current=lambda:True)
        return _confirm_gif_folder_plan(parent,plan,action,connection)
    try:
        with pytest.raises(TransferError,match='native_confirmation_required'):
            handle(click(Gtk.ResponseType.NO),choices)
        stale=click(Gtk.ResponseType.YES)
        group.mkdir(mode=0o700) # Synthetic external writer adds just the first parent.
        with pytest.raises(TransferError,match='confirmation_changed'):
            handle(stale,choices)
        with closing(ProtectedRelocationOwner(connection._authority)) as owner:assert owner.read_folder_intent() is None
        group.rmdir()
        confirmed=click(Gtk.ResponseType.YES)
        with pytest.raises(TransferError,match='native_confirmation_required'):
            connection._prepare_confirmed_gif_relocation(confirmed,choices)
        result=handle(confirmed,choices)
        if mode!='seal_only':intent,checkpoint=result
        else:intent=result
        with pytest.raises(TransferError,match='native_confirmation_ended'):
            handle(confirmed,choices)
    finally:parent.destroy()
    assert intent.selection_sha256==plan.selection_sha256
    target=group/mapping.relative_path
    if mode=='move':
        assert not source.exists() and target.read_bytes()==ANIMATED
        moved=target.stat()
        assert (moved.st_dev,moved.st_ino,moved.st_mode,moved.st_mtime_ns)==(
            original.st_dev,original.st_ino,original.st_mode,original.st_mtime_ns)
    elif mode=='prepare_journal':
        assert source.read_bytes()==ANIMATED
        assert target.parent.is_dir() and not list(target.parent.iterdir())
    else:assert source.read_bytes()==ANIMATED and not group.exists()
    assert connection._mappings.read()==mappings and connection._catalog.jobs()==jobs
    assert connection._preferences.read()==prefs and channel.send.call_count==messages
    with reconnect(receiving) as fresh:
        reopened=fresh[3]
        with (closing(ProtectedRelocationOwner(reopened._authority)) as owner,
                closing(ProtectedMediaRelocationJournal(reopened._authority)) as journal):
            assert owner.read_folder_intent()==intent
            snapshot=journal.read()
            if mode!='seal_only':
                record,=snapshot.records
                assert record.target==str(target.relative_to(root))
                if mode=='move':
                    assert snapshot.attempts==(0,) and snapshot.outcomes==((0,replace(record,phase='moved')),)
                else:assert not snapshot.attempts and not snapshot.outcomes
                assert RelocationOwnerCheckpoint.from_snapshot(snapshot,mapping.destination)==checkpoint
            else:assert not snapshot.records
            with pytest.raises(TransferError,match='folder_plan_held'):owner.read_intent()
        # A prepared journal rejects a fresh preview even before the owner
        # check; plan-only has no journal and is rejected by the owner row.
        hold='owner_already_recorded' if mode!='seal_only' else 'folder_plan_held'
        with pytest.raises(TransferError,match=f'^photo_relocation_{hold}$'):
            reopened._preview_gif_relocation_selection(reopened.issue_receive_action(),choices,_folder_plan=True)
        if mode=='move':
            before=fresh[2].send.call_count
            observed,=reopened._inspect_gif_relocation_recovery(reopened.issue_receive_action())
            assert observed.state=='moved' and not observed.grants_write_authority
            assert fresh[2].send.call_count==before
