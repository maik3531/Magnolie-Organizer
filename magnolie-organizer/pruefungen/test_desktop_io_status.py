"""Local progress and snapshot only; no assertion about transport."""
from unittest.mock import Mock

import pytest

from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_photo_desktop_workflow import ALBUM, converge_controls, prepared
from magnolie_file_desktop_connection import NativePhotoAlbumWorker
from magnolie_file_transfer import TransferError


IO = 'file_desktop_io_error'
CODE = 'file_desktop_album_completion_unknown'


def failure(kind):
    cause = PermissionError(13, 'private detail', '/private/hidden.gif')
    if kind == 'io':
        return cause
    error = TransferError(CODE)
    error.__cause__ = cause
    return error


def check_status(view, expected):
    assert view['state'] == 'held'
    assert view['error'] == expected


@pytest.mark.parametrize('primary,cleanup,expected', [
    ('io', None, IO), ('code', None, CODE),
    ('code', 'io', IO), ('io', 'code', CODE),
])
def test_album_status(receiving, monkeypatch, primary, cleanup, expected):
    connection = receiving[3]
    prepared(receiving)
    command = Mock(side_effect=failure(primary))
    drain = Mock(side_effect=failure(cleanup) if cleanup else None)
    monkeypatch.setattr(NativePhotoAlbumWorker, '_command', command)
    monkeypatch.setattr(NativePhotoAlbumWorker, '_cleanup', drain)
    worker = connection.start_album_worker(connection.issue_receive_action(), ALBUM, True)
    assert worker.join(15)
    command.assert_called_once()
    drain.assert_called_once()
    assert connection._album_worker is None
    check_status(worker.progress(), expected)


@pytest.fixture
def session(receiving):
    service, peer, channel, connection, target = receiving
    converge_controls(service, peer, channel)
    current = connection.desktop_session()
    current._local_enabled(True)
    return current


@pytest.mark.parametrize('operation,method,args', [
    ('discover', '_discover', ()),
    ('disable', '_local_enabled', (False,)),
    ('videos_disable', '_disable_video', ()),
])
@pytest.mark.parametrize('kind,expected', [('io', IO), ('code', CODE)])
def test_session_status(session, monkeypatch, operation, method, args, kind, expected):
    error = failure(kind)
    cause = error.__cause__
    call = Mock(side_effect=error)
    monkeypatch.setattr(session, method, call)
    session._run(operation, None)
    call.assert_called_once_with(*args)
    view = session.snapshot()
    check_status(view, expected)
    assert not view['busy'] and session._automatic_paused
    assert not session._disable_pending and not session._video_disable_pending
    assert error.__cause__ is cause


@pytest.mark.parametrize('point', ['take_due', 'start'])
def test_automatic_status(session, monkeypatch, point):
    # One synchronous tick; never close the fixture's connection or scheduler.
    connection = Mock(_source_change_watches=())
    connection._closed.wait.side_effect = [False, True]
    schedule = Mock()
    start = Mock()
    token = object()
    schedule.take_due.return_value = token
    failing = start if point == 'start' else schedule.take_due
    failing.side_effect = failure('io')
    with monkeypatch.context() as patch:
        patch.setattr(session, 'connection', connection)
        patch.setattr(session, '_schedule', schedule)
        patch.setattr(session, 'start', start)
        patch.setattr(session, '_notify', Mock())
        session._automatic_loop()
    check_status(session.snapshot(), IO)
    assert session._automatic_paused
    schedule.close.assert_called_once_with()
    schedule.take_due.assert_called_once_with()
    if point == 'start':
        start.assert_called_once_with('automatic', schedule_run=token)
        schedule.finished.assert_called_once_with(token)
    else:
        start.assert_not_called()
        schedule.finished.assert_not_called()
