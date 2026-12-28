"""Both OFF requests belong to this session run, not to the next user action."""
from contextlib import closing
import threading

import pytest

from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_file_desktop_video_album_worker import prepared_video
from magnolie_file_transfer import TransferError
from magnolie_photo_preferences import ProtectedPhotoPreferences


@pytest.mark.parametrize('first',['disable','videos_disable'])
@pytest.mark.parametrize('arrival',['together','nested','thread'])
@pytest.mark.parametrize('failure',['none','before','after'])
def test_layout_disable_drain(receiving, monkeypatch, tmp_path, first, arrival, failure):
    service, peer, channel, connection, target = receiving
    video, _ = prepared_video(receiving,tmp_path,monkeypatch)
    store = connection._preferences
    session = connection.desktop_session()
    session._local_video_enabled(True)
    initial_view = session.snapshot()
    assert initial_view['enabled'] and initial_view['video_enabled']
    assert initial_view['video_destination']==str(video)
    before = store.read()
    assert before.policy.enabled and before.policy.videos.enabled and not before.separate_animations
    second = 'disable' if first=='videos_disable' else 'videos_disable'
    # When both are queued, exercise failure of the first actual local writer.
    primary = 'disable' if arrival=='together' else first
    original = {'disable':session._local_enabled, 'videos_disable':session._disable_video}
    starts, calls, outputs, errors = [], [], [], []
    messages = channel.send.call_count
    monkeypatch.setattr(connection,'send_controls',lambda:outputs.append('controls'))
    monkeypatch.setattr(session,'_command',lambda op,**kw:outputs.append((op,kw)))
    fresh = store._fresh
    initial = store._db.total_changes

    def enqueue(operation):
        try:
            result = session.start(operation)
            starts.append((operation,result['busy'],result['state']))
        except BaseException as error:
            errors.append(error)

    def updated():
        fresh()
        if not starts and store._db.in_transaction:
            assert store._db.total_changes-initial==2
            enqueue(first)
            if arrival=='together':
                enqueue(second)

    def invoke(operation,*args):
        calls.append(operation)
        if len(calls)==1:
            if arrival=='nested':
                enqueue(second)
            elif arrival=='thread':
                worker = threading.Thread(target=enqueue,args=(second,))
                worker.start()
                worker.join(5)
                if worker.is_alive():
                    errors.append('second OFF blocked behind session lock')
            if failure=='before':
                raise TransferError('synthetic_first_off_failed')
        result = original[operation](*args)
        if operation==primary and failure=='after':
            raise TransferError('synthetic_first_off_failed')
        return result

    with monkeypatch.context() as hooks:
        hooks.setattr(store,'_fresh',updated)
        hooks.setattr(session,'_local_enabled',lambda value:invoke('disable',value))
        hooks.setattr(session,'_disable_video',lambda:invoke('videos_disable'))
        session.start('animations_separate',historical_choice='keep_existing')
        assert session.join(15)
    assert not errors and starts==[(first,True,'stopping'),(second,True,'stopping')]
    assert calls and calls[0]==primary
    assert not store._db.in_transaction and not store._uncertain
    with closing(ProtectedPhotoPreferences(connection._authority)) as reader:
        saved = reader.read()
    view = session.snapshot()
    assert not view['busy'] and not saved.policy.separate_animations
    assert saved.policy.destination==before.policy.destination
    assert saved.policy.videos.destination==before.policy.videos.destination
    assert saved.policy.videos.destination_token==before.policy.videos.destination_token
    assert sorted(calls)==['disable','videos_disable'], 'accepted OFF lost before worker END'
    assert not session._disable_pending and not session._video_disable_pending
    assert saved.policy.revision==before.policy.revision+2-int(failure=='before')
    assert saved.policy.enabled is view['enabled'] is (failure=='before' and primary=='disable')
    assert saved.policy.videos.enabled is view['video_enabled'] is (failure=='before' and primary=='videos_disable')
    assert session._automatic_paused and channel.send.call_count==messages
    assert outputs.count('controls')==int(not saved.policy.enabled)
    assert outputs.count(('configure_videos',{'enabled':False}))==int(primary=='videos_disable' and failure!='before'
        or primary=='disable' and failure=='before')
    if failure=='none':
        assert view['state'] in ('off','videos_off') and view['error'] is None
    else:
        assert view['state']=='held' and view['error']=='synthetic_first_off_failed'
