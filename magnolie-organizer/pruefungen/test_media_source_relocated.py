"""A confirmed GIF relocation changes the read path, not the original or the send grant."""
import base64
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns
from types import SimpleNamespace

import pytest

from test_photo_relocation_dialog_native import ANIMATED, _received_gif, mappings, native, receiving, source
from test_media_source_connection import acceptance, agree, composition, dispatch, readback, request, saved
from test_media_source_worker import warm_metadata
from magnolie_file_desktop_connection import NativePhotoDesktopSession
from magnolie_file_transfer import TransferError
from magnolie_media_mime import verified_gif_animation
from magnolie_media_offer import validate_media_offer
from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
from magnolie_media_relocation_owner import ProtectedRelocationOwner
from magnolie_photo_destination import NativePhotoDestinationAction
from magnolie_photo_relocation_dialog import _confirm_gif_relocation_selection


@contextmanager
def relocated(source, service, monkeypatch, *, automatic=False, pending=False):
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import GLib, Gtk
    assert Gtk.init_check()[0], 'Run with an isolated GTK display'
    # Start the real automatic worker explicitly, without a competing scheduled pass.
    monkeypatch.setattr(NativePhotoDesktopSession, 'AUTO_TICK_SECONDS', 300)
    with composition(source, service) as h:
        if automatic:
            h.controller.change('auto_mode', 'wifi')
        warm_metadata(h, service)
        agree(h, service, receive=True)
        c = h.connection
        mapping = _received_gif(h)
        root = Path(mapping.destination.path)
        old, new = root / mapping.relative_path, root / 'Animationen' / mapping.relative_path
        new.parent.parent.mkdir(mode=0o700)
        new.parent.mkdir(mode=0o700)
        assert old.read_bytes() == ANIMATED and not new.exists()
        snapshot, jobs = c._mappings.read(), c._catalog.jobs()
        policy = h.preferences.read()
        choice = mapping.association, mapping.protected_record_sha256
        before = c.plan_media_source(c.issue_receive_action(), policy, *choice)
        assert not before.changed and not before.grants_read_authority
        assert before.observation.file_key == mapping.file_key
        selection = c._preview_gif_relocation_selection(c.issue_receive_action(), (choice,))
        parent = Gtk.Window()
        parent.show()

        def respond():
            dialog, = (w for w in Gtk.Window.list_toplevels()
                       if isinstance(w, Gtk.MessageDialog) and w.get_transient_for() is parent)
            dialog.response(Gtk.ResponseType.YES)
            return False

        try:
            action = NativePhotoDestinationAction(c, lambda: monotonic_ns() // 1_000_000,
                                                  native_current=parent.get_visible)
            GLib.idle_add(respond)
            yes = _confirm_gif_relocation_selection(parent, selection, action, c)
            handle = c._prepare_confirmed_gif_relocation if pending else c._move_confirmed_gif_relocation
            intent, witness = handle(yes, (choice,))
        finally:
            parent.destroy()
        with closing(ProtectedMediaRelocationJournal(c._authority)) as journal:
            state = journal.read()
            assert state.records == selection
            assert state.attempts == (() if pending else (0,))
        recovery, = c._inspect_gif_relocation_recovery(c.issue_receive_action())
        assert recovery.state == ('prepared_at_source' if pending else 'moved')
        assert not recovery.grants_write_authority
        actual, absent = (old, new) if pending else (new, old)
        assert actual.read_bytes() == ANIMATED and not absent.exists()
        assert (actual.stat().st_dev, actual.stat().st_ino) == mapping.file_key
        yield h, SimpleNamespace(old=old, new=new, mapping=mapping, policy=policy, choice=choice)
        assert c._mappings.read() == snapshot and c._catalog.jobs() == jobs
        with closing(ProtectedRelocationOwner(c._authority)) as owner, \
                closing(ProtectedMediaRelocationJournal(c._authority)) as journal:
            assert owner.require_checkpoint(intent) == witness and journal.read() == state


@pytest.mark.parametrize('pending', [True, False])
def test_gif_hold_blocks_only_the_selected_original(source, native, monkeypatch, pending):
    with relocated(source, native[0], monkeypatch, pending=pending) as (h, photo):
        c = h.connection
        if not pending:
            # Returning the edited original inode cannot undo a journaled move.
            photo.new.write_bytes(edited_gif())
            photo.new.rename(photo.old)
        with pytest.raises(TransferError):
            c.prepare_media_source(c.issue_receive_action(), photo.policy, *photo.choice)
        assert not h.source._prepared and c._media_sender is None
        assert not list(Path(h.authority.binding.native_directory).glob('.magnolie-source-*'))
        assert photo.old.read_bytes() == (ANIMATED if pending else edited_gif())
        assert not photo.new.exists()
        other = h.record
        assert other.file_key != photo.mapping.file_key
        plan = c.plan_media_source(c.issue_receive_action(), photo.policy, other.association,
                                   other.protected_record_sha256)
        assert not plan.changed and not plan.grants_read_authority
        assert plan.observation.original_reference == other.phone_original_reference()


def edited_gif():
    data = ANIMATED[:13] + b'\x7f' + ANIMATED[14:]
    assert data != ANIMATED and verified_gif_animation(data)
    return data


@contextmanager
def started(c, automatic):
    worker = c.start_mapped_media_worker(c.issue_receive_action(), automatic=automatic)
    try:
        yield worker
    finally:
        worker.stop()
        assert worker.join(30)


def require_known(c, automatic):
    with started(c, automatic) as worker:
        assert worker.join(30), worker.progress()
        p = worker.progress()
        assert (p['state'], p['known_files'], p['saved_files']) == ('complete', 2, 0), p
        assert c._mapped_worker is None and c._media_sender is None


@contextmanager
def accepted_edit(h, photo, automatic):
    c = h.connection
    photo.new.write_bytes(edited_gif())
    h.wire.sock.settimeout(30)
    with started(c, automatic) as worker:
        try:
            offer = h.wire.receive()
        except TimeoutError:
            pytest.fail(str(worker.progress()))
        sender = c._media_sender
        assert sender is not None and sender._controls is c._controls
        cache = sender._cache
        item, = cache.manifest.files
        assert item.sha256 == sha256(edited_gif()).hexdigest() and item.chunks == 1
        media = validate_media_offer(offer, cache.manifest.sender_id, cache.manifest.receiver_id)
        assert media.media_type == 'images' and media.mime_types == {item.id: 'image/gif'}
        assert media.originals == {item.id: photo.mapping.phone_original_reference()}
        accepted = acceptance(sender, cache, offer)
        dispatch(h, h.service, accepted)
        yield worker, sender, cache, offer, accepted


@pytest.mark.parametrize('automatic', [False, True])
def test_mapped_worker_sends_moved_gif_once_then_skips_it(source, native, monkeypatch, automatic):
    with relocated(source, native[0], monkeypatch, automatic=automatic) as (h, photo):
        c = h.connection
        require_known(c, automatic)
        with accepted_edit(h, photo, automatic) as (worker, sender, cache, offer, accepted):
            query = request(accepted, cache)
            dispatch(h, h.service, query)
            chunk = h.wire.receive()
            assert chunk['kind'] == 'file_transfer.chunk'
            assert chunk['body']['request_id'] == query['message_id']
            assert base64.b64decode(chunk['body']['data_base64'], validate=True) == edited_gif()
            dispatch(h, h.service, saved(accepted, cache))
            assert worker.progress()['saved_files'] == 0
            with c._operation(incoming=True):
                reply = readback(sender, cache, offer, mime='image/gif')
            dispatch(h, h.service, reply)
            assert worker.join(60), worker.progress()
            p = worker.progress()
            assert (p['state'], p['known_files'], p['saved_files']) == ('complete', 1, 1), p
            assert not cache.directory.exists()
            assert list(Path(h.authority.binding.native_directory).glob('.magnolie-source-*.retired'))
        require_known(c, automatic)
        assert not photo.old.exists() and photo.new.read_bytes() == edited_gif()


@pytest.mark.parametrize('cut', ['occupied', 'returned', 'withdrawn', 'stop'])
def test_mapped_worker_rechecks_gif_after_chunk_intent(source, native, monkeypatch, cut):
    with relocated(source, native[0], monkeypatch) as (h, photo):
        with accepted_edit(h, photo, False) as (worker, sender, cache, _, accepted):
            reached, sent = [], []
            original_send = h.channel.send

            def capture(packet):
                sent.append(packet['kind'])
                return original_send(packet)

            def interrupt(phase):
                if phase != 'source_chunk_planned':
                    return
                reached.append(phase)
                if cut == 'occupied':
                    with photo.old.open('xb') as f:
                        f.write(b'foreign')
                elif cut == 'returned':
                    photo.new.rename(photo.old)
                elif cut == 'withdrawn':
                    prefs = h.preferences
                    prefs.configure_sending(prefs.issue_action(), photo.policy, photos=False, videos=False)
                else:
                    worker.stop()

            with monkeypatch.context() as patch:
                patch.setattr(h.channel, 'send', capture)
                patch.setattr(sender, '_boundary', interrupt)
                with pytest.raises(TransferError):
                    sender.observe(h.channel, request(accepted, cache))
            assert reached == ['source_chunk_planned'] and not sent
            assert worker.join(30), worker.progress()
            p = worker.progress()
            assert p['state'] == ('stopped' if cut == 'stop' else 'held') and p['saved_files'] == 0, p
            assert sender._closed.is_set() and cache.directory.exists()
            assert h.connection._media_sender is None and h.connection._mapped_worker is None
            if cut == 'returned':
                assert photo.old.read_bytes() == edited_gif() and not photo.new.exists()
            else:
                assert photo.new.read_bytes() == edited_gif()
                if cut == 'occupied':
                    assert photo.old.read_bytes() == b'foreign'
                else:
                    assert not photo.old.exists()


def test_mapped_worker_missing_moved_gif_album_is_private(source, native, monkeypatch):
    with relocated(source, native[0], monkeypatch) as (h, photo):
        c = h.connection
        album = photo.new.parent
        held = album.with_name('private-gif-held')
        assert not held.exists()
        album.rename(held)
        try:
            with pytest.raises(FileNotFoundError) as caught:
                c.plan_media_source(c.issue_receive_action(), photo.policy, *photo.choice)
            assert caught.value.filename == album.name
            with started(c, False) as worker:
                assert worker.join(30)
                p = worker.progress()
                assert (p['state'], p['error'], p['saved_files']) == ('held', 'media_source_io_error', 0)
            assert c._mapped_worker is None and c._media_sender is None and not h.source._prepared
            assert not album.exists() and not photo.old.exists()
            assert (held / photo.new.name).read_bytes() == ANIMATED
        finally:
            held.rename(album)
