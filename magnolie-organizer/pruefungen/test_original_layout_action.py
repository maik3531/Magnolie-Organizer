"""Use the connection's original action at the actual future-layout commit."""
from contextlib import closing

import pytest
from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_photo_desktop_workflow import converge_controls
from magnolie_file_transfer import TransferError
from magnolie_photo_destination import NativePhotoDestinationAction
from magnolie_photo_preferences import ProtectedPhotoPreferences


@pytest.mark.parametrize('kind',['animations','captures'])
@pytest.mark.parametrize('point',['expired','revoked','allowed','after_commit'])
def test_original_choice_lifetime_at_layout_commit(receiving,monkeypatch,kind,point):
    service, peer, channel, connection, target = receiving
    converge_controls(service, peer, channel)
    store = connection._preferences
    before = store.read()
    assert not before.separate_animations and not before.separate_own_recordings
    previous = store.local_grant(True).grants
    messages = channel.send.call_count
    old = target/'unchanged.gif'
    old.write_bytes(b'local edits')
    inode = old.stat().st_ino
    setter = connection.set_future_animation_layout if kind=='animations' else connection.set_future_capture_layout
    observed = []
    now = [100]
    valid = [True]
    original = NativePhotoDestinationAction(connection, lambda:now[0], native_current=lambda:valid[0])
    real = store._fresh
    sync = store._sync
    db = store._db
    initial_changes = db.total_changes
    def boundary():
        real()
        if store._db.in_transaction and not observed:
            # Both policy and owner have been updated, before final validation.
            assert store._db is db and db.total_changes == initial_changes + 2
            observed.append('transaction')
            if point=='expired':
                now[0] += 60_000
            elif point=='revoked':
                valid[0] = False
            elif point=='allowed':
                now[0] += 59_999
    def synced():
        sync()
        assert not store._db.in_transaction
        # read() also syncs. Only the write transaction arms this hook.
        if observed != ['transaction']:
            return
        assert store._db is db
        observed.append('committed')
        if point=='after_commit':
            valid[0] = False
    monkeypatch.setattr(store,'_fresh',boundary)
    monkeypatch.setattr(store,'_sync',synced)
    def apply():
        return setter(original,separate=True,historical_choice='keep_existing')
    if point=='allowed':
        changed = apply()
    else:
        expected = 'photo_destination_action_not_current' if point=='expired' else 'photo_destination_native_guard_changed'
        with pytest.raises(TransferError,match='^'+expected+'$'):
            apply()
    assert not store._db.in_transaction
    with pytest.raises(TransferError,match='^photo_destination_action_not_current$'):
        apply()
    with closing(ProtectedPhotoPreferences(connection._authority)) as fresh:
        saved = fresh.read()
        assert fresh.local_grant(True).grants == previous
        if point in ('expired','revoked'):
            assert saved == before, 'stale outer action committed the layout'
            assert observed == ['transaction']
        else:
            assert observed == ['transaction','committed']
            assert saved.policy.revision == before.policy.revision + 1
            assert saved.separate_animations == (kind=='animations')
            assert saved.separate_own_recordings == (kind=='captures')
            if point=='allowed':
                assert saved == changed
        assert saved.policy.destination == before.policy.destination
        assert saved.policy.videos == before.policy.videos
    assert old.read_bytes() == b'local edits' and old.stat().st_ino == inode
    assert channel.send.call_count == messages
