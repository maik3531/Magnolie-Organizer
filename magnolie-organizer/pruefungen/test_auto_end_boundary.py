"""Use the actual scheduler, joined album worker, persisted policy and phone frames."""
import threading

import pytest

from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_photo_desktop_workflow import (converge_controls, prepared, phone_batches,
    NativePhotoDesktopSession, response, sources, ALBUM, CATALOG, phone)


@pytest.mark.parametrize('point',['skip','last','credited','late','before_release','after_release'])
def test_automatic_end_boundary(receiving,monkeypatch,point):
    service,peer,channel,connection,target=receiving
    converge_controls(service,peer,channel)
    batches=prepared(receiving)[:1]
    session=connection.desktop_session()
    session._local_enabled(True)
    monkeypatch.setattr(NativePhotoDesktopSession,'AUTO_TICK_SECONDS',.02)
    schedule=session._schedule
    fingerprint=phone.fingerprint(phone.unb64(peer['static_public'],32))
    def request(action):
        service.photo_sync_action(peer['device_id'],fingerprint,dict(action=action))
    def metadata(message):
        assert message['body']['operation']=='discover'
        albums=[dict(album_id=ALBUM,kind='camera',display_name='Camera',
            visible_images=1,needs_choice=False)]
        if point=='skip':
            albums.append(dict(album_id='44444444-4444-4444-8444-444444444444',
                kind='downloads',display_name='Downloads',visible_images=1,needs_choice=False))
        service._payload(peer,channel,response(message,sources.CATALOG,version='b'*64,
            page=dict(format=1,catalog_id=CATALOG,after=0,next_cursor=None,
                coverage='full_images',proves_deletion=False,albums=albums)))
    credits=[]
    original=session._credit_worker_end
    def end(worker,progress):
        original(worker,progress)
        assert progress['state']=='complete' and session._worker is None
        assert connection._run is connection._album_worker is None
        credits.append((schedule.active,len(session._albums)))
        if point in ('skip','last'):
            assert session.start('stop')['busy']
    monkeypatch.setattr(session,'_credit_worker_end',end)
    if point=='credited':
        lock=session._lock
        class AfterCredit:
            fired=False
            def __enter__(self):return lock.__enter__()
            def __exit__(self,*exc):
                fire=(not self.fired and threading.current_thread() is session._thread
                      and credits and session._state=='complete' and not session._draining)
                if fire:self.fired=True
                result=lock.__exit__(*exc)
                if fire:request('stop')
                return result
        monkeypatch.setattr(session,'_lock',AfterCredit())
    finished=type(schedule).finished
    entered,release=threading.Event(),threading.Event()
    runs=[]
    def finish(current,token):
        if current is not schedule:return finished(current,token)
        runs.append(token)
        if point!='before_release':finished(current,token)
        entered.set()
        assert release.wait(15)
        if point=='before_release':finished(current,token)
    monkeypatch.setattr(type(schedule),'finished',finish)
    disabled=point in ('before_release','after_release')
    try:
        with phone_batches(receiving,batches,metadata_handler=metadata) as (chunks,saved,_,_,errors):
            try:
                request('mode_automatic')
                assert entered.wait(25),session.snapshot()
                assert len(runs)==1 and credits==[(runs[0],2 if point=='skip' else 1)]
                assert runs[0] is not None
                assert schedule.active is (runs[0] if point=='before_release' else None)
                assert not service._native_media_activity()['synchronizing']
                assert session.snapshot()['busy'] and not session.join(.01)
                before=connection._preferences.read()
                assert before.mode=='automatic' and before.policy.enabled
                path=target/batches[0].files[0].path
                assert path.read_bytes()==b'hello'
                path.write_bytes(b'local edit after completion')
                identity=path.stat().st_ino
                if point=='late':request('stop')
                if disabled:
                    request('disable')
                    request('disable')
                    assert session.snapshot()['state']=='stopping'
                assert connection._preferences.read()==before
            finally:
                release.set()
                assert session.join(15)
        assert len(runs)==len(credits)==len(chunks)==len(saved)==1 and not errors
        if point=='credited':assert session._lock.fired
        assert path.stat().st_ino==identity and path.read_bytes()==b'local edit after completion'
        assert schedule.active is None and session._automatic_paused
        after=connection._preferences.read()
        view=session.snapshot()
        assert not view['busy'] and view['error'] is None
        assert after.policy.revision==before.policy.revision+int(disabled)
        assert after.policy.enabled is view['enabled'] is (not disabled)
        assert after.policy.destination==before.policy.destination
        assert schedule.mode==('manual' if disabled else 'automatic')
        expected='off' if disabled else 'canceled' if point=='skip' else 'complete'
        assert view['state']==expected,'incorrect completion after actual worker END'
    finally:
        service._end_native_file_connection(channel)
        assert session.join(10)
