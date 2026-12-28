"""Revoke local receiving through the daemon after the actual album worker ended."""
from contextlib import closing
import threading

import pytest

from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_photo_desktop_workflow import (converge_controls,native_ui,prepared,phone_batches,
                                         response,sources,ALBUM,CATALOG)
from magnolie_photo_preferences import ProtectedPhotoPreferences


@pytest.mark.parametrize('requests',[0,1,2])
def test_ipc_disable_during_album_completion(receiving,request,monkeypatch,requests):
    service, peer, channel, connection, target = receiving
    converge_controls(service,peer,channel)
    batches = prepared(receiving)[:1]
    session = connection.desktop_session()
    session._local_enabled(True)
    action = native_ui(service,peer,request)
    before = connection._preferences.read()
    reached, release = threading.Event(), threading.Event()
    notify = session._sync_activity
    calls = []
    def activity(active):
        notify(active)
        calls.append(active)
        if not active:
            reached.set()
            assert release.wait(25)
    monkeypatch.setattr(session,'_sync_activity',activity)
    def metadata(message):
        assert message['body']['operation']=='discover'
        service._payload(peer,channel,response(message,sources.CATALOG,version='b'*64,
            page=dict(format=1,catalog_id=CATALOG,after=0,next_cursor=None,
                coverage='full_images',proves_deletion=False,
                albums=[dict(album_id=ALBUM,kind='camera',display_name='Camera',
                             visible_images=1,needs_choice=False)])))
    with phone_batches(receiving,batches,metadata_handler=metadata) as (chunks,saved,_,_,errors):
        action(dict(action='discover'))
        assert session.join(10) and session.snapshot()['state']=='albums'
        try:
            action(dict(action='sync',album_id=ALBUM))
            assert reached.wait(25),session.snapshot()
            assert session.snapshot()['busy'] and session.snapshot()['state']=='complete'
            assert connection._run is None and connection._album_worker is None
            assert not service._native_media_activity()['synchronizing']
            file = target / batches[0].files[0].path
            assert file.read_bytes()==b'hello'
            file.write_bytes(b'preserve independent edit')
            identity = file.stat().st_ino
            for _ in range(requests):
                action(dict(action='disable'))
                assert session.snapshot()['busy'] and session.snapshot()['state']=='stopping'
        finally:
            release.set()
            assert session.join(15)
    assert calls==[True,False] and not errors and len(chunks)==len(saved)==1
    assert file.read_bytes()==b'preserve independent edit' and file.stat().st_ino==identity
    assert not service._native_media_activity()['synchronizing']
    view = session.snapshot()
    assert not view['busy'] and not view['error']
    with closing(ProtectedPhotoPreferences(connection._authority)) as reader:
        final = reader.read()
    assert final.policy.destination==before.policy.destination
    assert final.policy.enabled is (not requests), 'acknowledged disable lost after album END'
    assert final.policy.revision==before.policy.revision+bool(requests)
    assert view['enabled'] is final.policy.enabled and not session._disable_pending
    assert view['state']==('off' if requests else 'complete')
