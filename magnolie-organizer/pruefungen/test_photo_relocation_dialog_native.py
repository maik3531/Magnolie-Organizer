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


@pytest.mark.parametrize('mode',['move','spent','capture','prefix'])
def test_native_gif_merge_only_from_grouped_receive(receiving,monkeypatch,mode):
    import gi
    import sqlite3
    from gettext import gettext
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from magnolie_photo_relocation_dialog import _confirm_gif_merge
    from magnolie_transfer_job_index import ProtectedTransferJobIndex
    from test_file_desktop_album_worker import ALBUM, prepared, phone_batches
    from test_photo_capture_layout import album_kind
    from test_photo_desktop_workflow import converge_controls

    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    service,peer,channel,c,root=receiving
    converge_controls(service,peer,channel)
    batches=prepared(receiving)
    paths=('Camera/one.gif','Animationen/Trips/two.gif')
    for i,batch in enumerate(batches):
        item=replace(batch.files[0],path=paths[i],size=len(ANIMATED),sha256=sha256(ANIMATED).hexdigest())
        batches[i]=replace(batch,files=(item,),total_bytes=len(ANIMATED))
    if mode=='capture':
        album_kind(receiving,'camera')
        c.set_future_capture_layout(c.issue_receive_action(),separate=True,historical_choice='keep_existing')
    if mode!='prefix':
        c.set_future_animation_layout(c.issue_receive_action(),separate=True,historical_choice='keep_existing')
    with phone_batches(receiving,batches,media_kinds=dict.fromkeys(paths,'animation'),content=ANIMATED) as (_,saved,_,_,errors):
        worker=c.start_album_worker(c.issue_receive_action(),ALBUM,True)
        assert worker.join(60) and worker.progress()['state']=='complete',worker.progress()
        assert not errors and len(saved)==2
    snapshot,mappings,cursor=c._mappings.candidate_page('images')
    assert len(mappings)==2 and cursor is None
    choices=tuple((item.association,item.protected_record_sha256) for item in mappings)
    prefs=c._preferences.read();destination=prefs.policy.destination
    jobs=c._catalog.jobs();messages=channel.send.call_count
    prefix={'prefix':'','capture':'Eigene Aufnahmen/Animationen/'}.get(mode,'Animationen/')
    sources=[root/prefix/path for path in paths]
    targets=[root/path for path in paths]
    assert {root/item.relative_path for item in mappings}==set(sources)
    assert all(path.read_bytes()==ANIMATED for path in sources)

    def preview(selected=choices,where=destination):
        return c._preview_gif_merge(c.issue_receive_action(),selected,where)
    def empty():
        with closing(ProtectedMediaRelocationJournal(c._authority)) as journal:
            state=journal.read()
            assert not state.associated and not state.records and not state.attempts and not state.outcomes
        with closing(ProtectedRelocationOwner(c._authority)) as owner:
            assert owner.read_intent() is None and owner.read_folder_intent() is None
        assert c._mappings.read()==snapshot and c._preferences.read()==prefs
        assert c._catalog.jobs()==jobs and channel.send.call_count==messages

    if mode in ('capture','prefix'):
        selected=tuple((m.association,m.protected_record_sha256) for m in mappings
            if m.relative_path==prefix+paths[1])
        assert len(selected)==1
        with pytest.raises(TransferError,match='original_layout_required'):preview(selected)
        assert all(path.read_bytes()==ANIMATED for path in sources)
        empty()
        return

    with pytest.raises(TransferError,match='target_parents_missing'):preview()
    assert all(not path.parent.exists() for path in targets)
    for path in targets:path.parent.mkdir(mode=0o700)
    with pytest.raises(TransferError):preview(where=None)
    with pytest.raises(TransferError):preview(((choices[0][0],'f'*64),choices[1]))
    with pytest.raises(TransferError):preview((choices[0],choices[0]))
    with pytest.raises(TransferError,match='original_layout_required'):
        c._preview_gif_relocation_selection(c.issue_receive_action(),choices)
    with monkeypatch.context() as patch:
        patch.setattr(ProtectedTransferJobIndex,'saved_receipts',lambda self:())
        with pytest.raises(TransferError):preview()
    sources[1].write_bytes(ANIMATED[:-1])
    with pytest.raises(TransferError,match='animation_unproven'):preview()
    edited=ANIMATED[:-1]+GIF_FRAME+b';'
    sources[1].write_bytes(edited)
    before=[(path.stat().st_ino,path.read_bytes()) for path in sources]
    selection=preview()
    assert not selection.grants_write_authority
    assert {(item.source,item.target) for item in selection.members}=={(prefix+path,path) for path in paths}
    assert next(item.file.sha256 for item in selection.members if item.target==paths[1])==sha256(edited).hexdigest()
    empty()
    parent=Gtk.Window();parent.show()
    def action():
        return NativePhotoDestinationAction(c,lambda:monotonic_ns()//1_000_000,native_current=parent.get_mapped)
    def click(response):
        seen=[]
        def respond():
            dialog,=(w for w in Gtk.Window.list_toplevels()
                if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
            try:
                seen.append((dialog.get_property('secondary-text'),dialog.get_modal(),
                    dialog.get_default_widget() is dialog.get_widget_for_response(Gtk.ResponseType.NO),
                    _confirmation_listing(dialog,Gtk)[0]))
            finally:dialog.response(response)
            return False
        GLib.idle_add(respond)
        result=_confirm_gif_merge(parent,selection,action(),c)
        expected=gettext("Move the %(count)d selected GIF animations from the Animations folder back to their "
            "original album paths in the selected photo destination? "
            "Edits are preserved. Choose No to leave the files where they are.") % {'count':2}
        assert seen==[(expected,True,True,[(m.source.rsplit('/',1)[-1],
            GLib.markup_escape_text(m.source+'\n'+m.target)) for m in selection.members])]
        return result
    move=c._move_confirmed_gif_merge
    try:
        with pytest.raises(TransferError):
            _confirm_gif_relocation_selection(parent,selection.members,action(),c)
        # A genuine Yes to the previous wording cannot authorize a merge.
        def answer_forward():
            dialog,=(w for w in Gtk.Window.list_toplevels()
                if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
            dialog.response(Gtk.ResponseType.YES)
            return False
        forward=bind_relocation_selection((record(),),occupied=())
        GLib.idle_add(answer_forward)
        old_yes=_confirm_gif_relocation_selection(parent,forward,action(),c)
        assert old_yes is not None
        with pytest.raises(TransferError,match='native_confirmation_required'):move(old_yes,choices)
        assert click(Gtk.ResponseType.NO) is None
        for invalid in (None,selection,selection.members,selection.members[0].selection_sha256):
            with pytest.raises(TransferError,match='native_confirmation_required'):move(invalid,choices)
        assert [(p.stat().st_ino,p.read_bytes()) for p in sources]==before
        assert all(not path.exists() for path in targets)
        empty()
        stale=click(Gtk.ResponseType.YES)
        sources[1].write_bytes(ANIMATED)
        with pytest.raises(TransferError,match='confirmation_changed'):move(stale,choices)
        sources[1].write_bytes(edited)
        with pytest.raises(TransferError,match='confirmation_ended'):move(stale,choices)
        shortened=click(Gtk.ResponseType.YES)
        with pytest.raises(TransferError,match='confirmation_changed'):move(shortened,choices[:1])
        blocked=click(Gtk.ResponseType.YES)
        targets[0].write_bytes(b'occupied')
        with pytest.raises(TransferError):move(blocked,choices)
        assert targets[0].read_bytes()==b'occupied'
        targets[0].unlink()
        assert [(p.stat().st_ino,p.read_bytes()) for p in sources]==before
        empty()
        yes=click(Gtk.ResponseType.YES)
        for other in (c._prepare_confirmed_gif_relocation,c._move_confirmed_gif_relocation,
                c._move_confirmed_gif_folder_relocation):
            with pytest.raises(TransferError,match='native_confirmation_required'):other(yes,choices)
        empty()
        if mode=='spent':
            append=ProtectedMediaRelocationJournal._append_member
            def interrupted(journal,snapshot,kind,*args):
                if kind=='outcome':raise sqlite3.OperationalError('synthetic outcome interruption')
                return append(journal,snapshot,kind,*args)
            with monkeypatch.context() as patch:
                patch.setattr(ProtectedMediaRelocationJournal,'_append_member',interrupted)
                with pytest.raises(TransferError,match='selection_held'):move(yes,choices)
        else:
            intent,checkpoint=move(yes,choices)
            with closing(ProtectedRelocationOwner(c._authority)) as owner:
                assert owner.require_checkpoint(intent)==checkpoint
        with pytest.raises(TransferError,match='confirmation_ended'):move(yes,choices)
    finally:parent.destroy()
    with closing(ProtectedMediaRelocationJournal(c._authority)) as journal:
        state=journal.read()
    assert state.records==selection.members
    assert state.attempts==((0,) if mode=='spent' else (0,1))
    assert state.outcomes==(() if mode=='spent' else tuple(
        (i,replace(member,phase='moved')) for i,member in enumerate(selection.members)))
    def locations():
        for i,member in enumerate(selection.members):
            actual,absent=(member.target,member.source) if i in state.attempts else (member.source,member.target)
            assert not (root/absent).exists()
            assert ((root/actual).stat().st_ino,(root/actual).read_bytes())==before[paths.index(member.target)]
    locations()
    assert c._mappings.read()==snapshot and c._preferences.read()==prefs
    assert c._catalog.jobs()==jobs and channel.send.call_count==messages
    with reconnect(receiving) as fresh:
        reopened=fresh[3];sent=fresh[2].send.call_count
        expected=['held_spent_at_target','prepared_at_source'] if mode=='spent' else ['moved','moved']
        for _ in range(2):
            observed=reopened._inspect_gif_relocation_recovery(reopened.issue_receive_action())
            assert [item.state for item in observed]==expected
            assert all(not item.grants_write_authority for item in observed)
        with pytest.raises(TransferError,match='owner_already_recorded'):
            reopened._preview_gif_merge(reopened.issue_receive_action(),choices,destination)
        with closing(ProtectedMediaRelocationJournal(reopened._authority)) as journal:
            assert journal.read()==state
        locations()
        assert fresh[2].send.call_count==sent


@pytest.mark.parametrize('mode',['exact','case','parent_inode','missing_folder','sibling'])
def test_native_gif_relocation_respects_absent_saved_target(receiving,mode):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib, Gtk
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from magnolie_transfer_job_index import ProtectedTransferJobIndex
    from test_file_desktop_album_worker import ALBUM, prepared, phone_batches
    from test_photo_desktop_workflow import converge_controls

    assert Gtk.init_check()[0], 'Run under an isolated GTK display (Xvfb)'
    service,peer,channel,c,root=receiving
    converge_controls(service,peer,channel)
    first,second=prepared(receiving)
    def receive(batch,path):
        item=replace(batch.files[0],path=path,size=len(ANIMATED),sha256=sha256(ANIMATED).hexdigest())
        batch=replace(batch,files=(item,),total_bytes=len(ANIMATED))
        with phone_batches(receiving,[batch],content=ANIMATED,media_kinds={path:'animation'},
                photo_ids={path:sha256(path.encode()).hexdigest()}) as (_,saved,_,_,errors):
            worker=c.start_album_worker(c.issue_receive_action(),ALBUM,True)
            assert worker.join(40) and worker.progress()['state']=='complete',worker.progress()
            assert not errors and len(saved)==1
        assert (root/path).read_bytes()==ANIMATED

    receive(first,'Camera/one.gif')
    _,(original,),_=c._mappings.candidate_page('images')
    choices=((original.association,original.protected_record_sha256),)
    source=root/original.relative_path;target=root/'Animationen'/original.relative_path
    before=source.stat();folder=mode=='missing_folder'
    if not folder:target.parent.parent.mkdir(mode=0o700);target.parent.mkdir(mode=0o700)
    def preview():return c._preview_gif_relocation_selection(c.issue_receive_action(),choices,_folder_plan=folder)
    earlier=preview()
    # A second authenticated receive owns the name before confirmation.
    relative={'case':'Animationen/Camera/ONE.gif','parent_inode':'Animationen/Else/one.gif',
        'sibling':'Animationen/Camera/two.gif'}.get(mode,'Animationen/Camera/one.gif')
    receive(second,relative)
    snapshot,records,cursor=c._mappings.candidate_page('images')
    assert cursor is None and len(records)==2 and original in records
    other,=(m for m in records if m.relative_path==relative)
    jobs=c._catalog.jobs();assert len(jobs)==2 and other.job_owner!=original.job_owner
    job,=(j for j in jobs if j.owner==other.job_owner)
    assert dict(job.accepted.targets)[other.source_file_id]==relative
    def evidence():
        protection=c._authority.protection
        with c._catalog.inspect_jobs() as (parent,observed):
            assert observed==jobs
            with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,lambda:None,
                    protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                receipt,=index.saved_receipts();mapping=index.saved_mapping_receipt()
                assert receipt.relative_path==relative and receipt.parent_keys==other.parent_keys and mapping is not None
                return receipt,mapping
    proof=evidence();prefs=c._preferences.read();messages=channel.send.call_count
    reserved=root/relative
    reserved.unlink() # Only the synthetic file disappears. All protected evidence stays intact.
    if mode=='parent_inode':
        target.parent.rmdir();reserved.parent.rename(target.parent)
        assert target.parent.stat().st_ino==other.parent_keys[-1][1]
    if folder:target.parent.rmdir();target.parent.parent.rmdir()
    assert not target.exists() and not reserved.exists()
    if mode=='sibling':earlier=preview()
    else:
        with pytest.raises(TransferError,match='^photo_relocation_selection_held$'):preview()
    confirm=_confirm_gif_folder_plan if folder else _confirm_gif_relocation_selection
    move=c._move_confirmed_gif_folder_relocation if folder else c._move_confirmed_gif_relocation
    parent=Gtk.Window();parent.show()
    try:
        def answer():
            dialog,=(w for w in Gtk.Window.list_toplevels() if isinstance(w,Gtk.MessageDialog) and w.get_transient_for() is parent)
            dialog.response(Gtk.ResponseType.YES);return False
        GLib.idle_add(answer)
        yes=confirm(parent,earlier,NativePhotoDestinationAction(c,lambda:monotonic_ns()//1_000_000,
            native_current=parent.get_mapped),c)
        assert yes is not None
        if mode=='sibling':
            move(yes,choices)
            assert target.read_bytes()==ANIMATED and target.stat().st_ino==before.st_ino and not source.exists()
        else:
            with pytest.raises(TransferError,match='^photo_relocation_selection_held$'):move(yes,choices)
            assert source.read_bytes()==ANIMATED and source.stat().st_ino==before.st_ino and not target.exists()
            if folder:assert not target.parent.parent.exists()
            with closing(ProtectedRelocationOwner(c._authority)) as owner:
                assert owner.read_intent() is None and owner.read_folder_intent() is None
            with closing(ProtectedMediaRelocationJournal(c._authority)) as journal:
                state=journal.read()
                assert not state.associated and not state.records and not state.attempts and not state.outcomes
        with pytest.raises(TransferError,match='confirmation_ended'):move(yes,choices)
    finally:parent.destroy()
    assert not reserved.exists() and evidence()==proof
    assert c._mappings.candidate_page('images')==(snapshot,records,cursor)
    assert c._preferences.read()==prefs and channel.send.call_count==messages


@pytest.mark.parametrize('kind,leaf,merge',[
    ('paused','one.gif',False),
    ('paused','two.gif',False),
    ('receipt','one.gif',False),
    ('receipt','two.gif',False),
    ('receipt','one.gif',True),
])
def test_native_gif_preview_foreign_job_before_mapping(receiving,monkeypatch,kind,leaf,merge):
    from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
    from magnolie_media_relocation_owner import ProtectedRelocationOwner
    from magnolie_transfer_job_index import ProtectedTransferJobIndex
    from test_file_desktop_album_worker import ALBUM, prepared, phone_batches
    from test_photo_desktop_workflow import converge_controls

    service,peer,channel,c,root=receiving
    converge_controls(service,peer,channel)
    first,second=prepared(receiving)
    def phone(batch,path,block=None):
        item=replace(batch.files[0],path=path,size=len(ANIMATED),sha256=sha256(ANIMATED).hexdigest())
        batch=replace(batch,files=(item,),total_bytes=len(ANIMATED))
        return phone_batches(receiving,[batch],block_chunk=block,content=ANIMATED,
            media_kinds={path:'animation'},photo_ids={path:sha256(path.encode()).hexdigest()})

    if merge:
        c.set_future_animation_layout(c.issue_receive_action(),separate=True,historical_choice='keep_existing')
    with phone(first,'Camera/one.gif') as (_,saved,_,_,errors):
        worker=c.start_album_worker(c.issue_receive_action(),ALBUM,True)
        assert worker.join(40) and worker.progress()['state']=='complete',worker.progress()
    assert not errors and len(saved)==1
    page=c._mappings.candidate_page('images')
    snapshot,(original,),cursor=page
    assert snapshot.count==1 and cursor is None
    choices=((original.association,original.protected_record_sha256),)
    source=root/original.relative_path
    group=root/'Animationen'
    assert source==(group if merge else root)/'Camera/one.gif'
    before=source.stat()
    assert source.read_bytes()==ANIMATED
    target=(root if merge else group)/'Camera/one.gif'
    if not merge:group.mkdir(mode=0o700)
    target.parent.mkdir(mode=0o700)
    if merge:
        # Only the first receive was grouped. Keep its authenticated origin.
        c.set_future_animation_layout(c.issue_receive_action(),separate=False,historical_choice='keep_existing')
    destination=c._preferences.read().policy.destination
    assert destination==original.destination

    def preview(connection):
        action=connection.issue_receive_action()
        if merge:
            result=connection._preview_gif_merge(action,choices,destination)
            assert not result.grants_write_authority
            member,=result.members
        else:
            member,=connection._preview_gif_relocation_selection(action,choices)
        assert root/member.source==source and root/member.target==target

    preview(c)
    paused=kind=='paused'
    foreign=(target.parent if paused else target.parent.with_name('Else'))/leaf
    relative=foreign.relative_to(root).as_posix()
    assert not foreign.exists()
    interrupted=[]
    def fail_before_mapping(action,expected,receiver):
        interrupted.append(receiver._index.saved_receipts())
        raise OSError('fixture stopped before mapping insert')

    with monkeypatch.context() as patch:
        if not paused:
            patch.setattr(c._mappings,'commit_saved_history',fail_before_mapping)
        with phone(second,relative,True if paused else None) as (chunks,saved,entered,release,errors):
            worker=c.start_album_worker(c.issue_receive_action(),ALBUM,True)
            if paused:
                assert entered.wait(10),worker.progress()
                assert c._run.acceptance_sent
                worker.stop()
                release.set()
            assert worker.join(40),worker.progress()
            assert worker.progress()['state']==('canceled' if paused else 'held'),worker.progress()
    assert not errors and not saved and len(chunks)==1
    assert c._mappings.candidate_page('images')==page
    prefs=c._preferences.read()
    assert prefs.policy.destination==destination
    jobs=c._catalog.jobs()
    assert len(jobs)==2
    job,=(item for item in jobs if item.owner!=original.job_owner)
    assert job.accepted.destination==original.destination
    assert dict(job.accepted.targets)=={chunks[0]:relative}
    if paused:
        stop=c.receive_stop_state()
        assert stop.owner==job.owner and stop.state=='stopped' and stop.io_ended
        assert stop.resources_closed and stop.checkpoint_committed and job.reserved_bytes>0
        assert not interrupted and not foreign.exists()
    else:
        (receipt,),=interrupted
        assert receipt.file_id==chunks[0] and receipt.relative_path==relative
        assert foreign.read_bytes()==ANIMATED
        assert foreign.parent!=target.parent and relative.casefold()!=target.relative_to(root).as_posix().casefold()
        foreign.unlink()  # Synthetic publication only; retain all protected evidence.

    with reconnect(receiving) as fresh:
        connection=fresh[3]
        messages=fresh[2].send.call_count
        assert connection.native_receive_jobs()==jobs
        def unchanged():
            assert not target.exists() and not foreign.exists()
            assert source.read_bytes()==ANIMATED
            now=source.stat()
            assert (now.st_dev,now.st_ino)==(before.st_dev,before.st_ino)
            assert connection._preferences.read()==prefs and connection._mappings.candidate_page('images')==page
            protection=connection._authority.protection
            with connection._catalog.inspect_jobs() as (parent,observed):
                assert observed==jobs
                with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,lambda:None,
                        protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                    assert index.saved_receipts()==(() if paused else (receipt,))
                    assert index.saved_mapping_receipt() is None
            with closing(ProtectedRelocationOwner(connection._authority)) as owner:
                assert owner.read_intent() is None and owner.read_folder_intent() is None
            with closing(ProtectedMediaRelocationJournal(connection._authority)) as journal:
                state=journal.read()
                assert not state.associated and not state.records and not state.attempts and not state.outcomes
            assert fresh[2].send.call_count==messages

        unchanged()
        if not paused:
            def key(directory):
                stat=directory.stat()
                return stat.st_dev,stat.st_ino
            witness=receipt.parent_keys[-1]
            assert key(foreign.parent)==witness!=key(target.parent)
            preview(connection)  # Same leaf alone must not hold an unrelated directory.
            unchanged()
            # Keep both catalog paths traversable. Only the historical receipt
            # can still link the foreign leaf to the new target parent.
            spare=target.parent.with_name('Swap')
            target.parent.rename(spare)
            foreign.parent.rename(target.parent)
            spare.rename(foreign.parent)
            assert key(target.parent)==witness!=key(foreign.parent)
            unchanged()
        if leaf=='one.gif':
            with pytest.raises(TransferError,match='^photo_relocation_selection_held$'):
                preview(connection)
        else:
            preview(connection)
        unchanged()
