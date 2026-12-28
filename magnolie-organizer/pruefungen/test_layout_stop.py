"""#336: actual session worker, SQLite and protected preferences; synthetic peer."""
from contextlib import closing

import pytest

from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_photo_desktop_workflow import converge_controls
from magnolie_file_transfer import TransferError
from magnolie_photo_destination import NativeVideoDestinationController
from magnolie_photo_preferences import ProtectedPhotoPreferences


def choose(session, kind, separate):
    session.start(kind + ('_separate' if separate else '_together'), historical_choice='keep_existing')
    assert session.join(15), session.snapshot()
    view = session.snapshot()
    assert not view['busy']
    return view


@pytest.mark.parametrize('kind,field', [('animations', 'separate_animations'),
                                        ('captures', 'separate_own_recordings')])
@pytest.mark.parametrize('separate', [True, False])
@pytest.mark.parametrize('interrupt', ['stop', 'disable', 'videos_disable'])
@pytest.mark.parametrize('committed', [False, True])
def test_layout_session_boundary(receiving, monkeypatch, tmp_path, kind, field, separate, interrupt, committed):
    service, peer, channel, connection, target = receiving
    converge_controls(service, peer, channel)
    store = connection._preferences
    video = tmp_path / 'independent-video'
    video.mkdir(mode=0o700)
    with closing(NativeVideoDestinationController(connection._authority)) as chooser:
        choice = chooser.choose_custom(chooser.issue_action(), video)
        store.set_video_scope(store.issue_action(), store.read(), enabled=True, destination_choice=choice)
    session = connection.desktop_session()
    outputs = []
    monkeypatch.setattr(connection, 'send_controls', lambda: outputs.append('controls'))
    monkeypatch.setattr(session, '_command', lambda op, **kw: outputs.append((op, kw)))
    messages = channel.send.call_count
    if not separate:
        assert choose(session, kind, True)['state'] == 'layout'
    before = store.read()
    grants = store.local_grant(True).grants
    assert getattr(before, field) is not separate
    assert before.include_videos and before.policy.destination != before.policy.videos.destination
    db = store._db
    initial = db.total_changes
    fresh, sync = store._fresh, store._sync
    seen = []

    def interrupt_now():
        pending = session.start(interrupt)
        seen.append((pending['busy'], pending['state'], db.in_transaction))

    def after_updates():
        fresh()
        if db.in_transaction and not seen:
            seen.append(db.total_changes - initial)
            if not committed:
                interrupt_now()

    def after_sync():
        sync()
        if committed and seen == [2]:
            interrupt_now()

    with monkeypatch.context() as hooks:
        hooks.setattr(store, '_fresh', after_updates)
        hooks.setattr(store, '_sync', after_sync)
        view = choose(session, kind, separate)
    assert seen == [2, (True, 'stopping', not committed)]
    assert not db.in_transaction and not store._uncertain
    saved = store.read()
    expected = separate if committed else not separate
    assert bool(getattr(saved.policy, field)) is expected
    assert saved.policy.revision == before.policy.revision + committed + (interrupt != 'stop')
    assert saved.policy.destination == before.policy.destination
    assert saved.policy.videos.destination == before.policy.videos.destination
    assert saved.policy.videos.destination_token == before.policy.videos.destination_token
    assert saved.policy.enabled == (interrupt != 'disable')
    assert saved.policy.videos.enabled == (interrupt != 'videos_disable')
    assert view['error'] is None
    for key in ('separate_animations', 'separate_own_recordings'):
        assert view[key] == getattr(saved, key)
    if interrupt == 'disable':
        assert view['state'] == 'off' and not view['enabled']
        assert outputs == ['controls']
    else:
        assert store.local_grant(True).grants == grants
        if interrupt == 'videos_disable':
            assert view['state'] == 'videos_off'
            assert outputs == [('status', {}), ('configure_videos', {'enabled': False})]
        else:
            assert view['state'] == ('layout' if committed else 'canceled')
            assert not outputs
            if not committed:
                assert saved == before
        outputs.clear()
        follow = choose(session, kind, not expected)
        assert follow['state'] == 'layout' and follow[field] is not expected
        later = store.read()
        assert later.policy.revision == saved.policy.revision + 1
        assert getattr(later, field) is not expected and later.policy.videos == saved.policy.videos
        assert not outputs
    assert channel.send.call_count == messages


@pytest.mark.parametrize('fault', ['first_update', 'rollback', 'sync', 'unlock', 'uncertain', 'commit'])
def test_layout_stop_never_reopens_unclear_store(receiving, monkeypatch, fault):
    service, peer, channel, connection, target = receiving
    converge_controls(service, peer, channel)
    session = connection.desktop_session()
    store = connection._preferences
    before = store.read()
    db, sync = store._db, store._sync
    messages = channel.send.call_count
    seen = []

    class Boundary:
        def __getattr__(self, name):
            return getattr(db, name)

        def execute(self, sql, *args):
            result = db.execute(sql, *args)
            if fault == 'first_update' and sql.startswith('UPDATE policy'):
                session.start('stop')
                seen.append('first_update')
                raise OSError('synthetic write failure')
            if sql.startswith('UPDATE owner') and fault != 'commit':
                session.start('stop')
                if fault == 'uncertain':
                    store._uncertain = True
                    seen.append('uncertain')
            return result

        def rollback(self):
            db.rollback()
            if fault == 'rollback':
                seen.append('rollback')
                raise OSError('synthetic rollback failure')

        def commit(self):
            db.commit()
            session.start('stop')
            seen.append('commit')
            raise OSError('synthetic commit failure')

    initial = db.total_changes
    fresh = store._fresh
    synced = []

    def final_check():
        fresh()
        if fault == 'unlock' and synced:
            seen.append('unlock')
            raise OSError('synthetic final freshness failure')

    def syncing():
        sync()
        if db.total_changes > initial:
            synced.append(True)
        if fault == 'sync' and db.total_changes > initial:
            seen.append('sync')
            raise OSError('synthetic writeback failure')

    with monkeypatch.context() as hooks:
        hooks.setattr(store, '_db', Boundary())
        hooks.setattr(store, '_sync', syncing)
        hooks.setattr(store, '_fresh', final_check)
        view = choose(session, 'animations', True)
    assert seen == [fault] and view['state'] == 'held'
    assert store._uncertain and not db.in_transaction
    with pytest.raises(TransferError, match='photo_preferences_closed_or_pending'):
        store.read()
    with closing(ProtectedPhotoPreferences(connection._authority)) as independent:
        saved = independent.read()
        if fault == 'commit':
            assert saved.separate_animations and saved.policy.revision == before.policy.revision + 1
        else:
            assert saved == before
    assert channel.send.call_count == messages
