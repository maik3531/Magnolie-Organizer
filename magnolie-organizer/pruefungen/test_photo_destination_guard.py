"""Re-check the one-shot native action at the return from a possibly reentrant guard."""
from contextlib import closing
import threading

import pytest

from test_file_authenticated_desktop import native
from test_photo_destination import chooser
from test_photo_preferences import configure, preferences
from magnolie_file_transfer import TransferError
from magnolie_photo_destination import NativePhotoDestinationAction
from magnolie_photo_preferences import ProtectedPhotoPreferences


@pytest.mark.parametrize('point', ['nested', 'parallel', 'expires', 'backwards', 'bad_time', 'allowed'])
def test_last_guard_cannot_commit_a_stale_policy(preferences, point):
    _, authority, store, _, _, clock = preferences
    before = configure(preferences)
    calls = []

    def guard():
        if not store._db.in_transaction:
            return True
        if calls:
            calls.append('inner')
            return point == 'allowed'
        calls.append('outer')
        if point == 'expires':
            clock[0] += 60_000
        elif point == 'backwards':
            clock[0] -= 1
        elif point == 'bad_time':
            clock[0] = True
        elif point == 'allowed':
            action.validate(store)
            clock[0] += 59_999
        else:
            rejected = []
            def withdraw():
                try:
                    action.validate(store)
                except TransferError as err:
                    rejected.append(str(err))
            if point == 'parallel':
                other = threading.Thread(target=withdraw)
                other.start()
                other.join(5)
                assert not other.is_alive()
            else:
                withdraw()
            assert rejected == ['photo_destination_native_guard_changed']
        return True

    action = store.issue_action(_native_current=guard)
    def write():
        return store.configure(action, before, enabled=False, mode='manual')
    if point == 'allowed':
        after = write()
        assert after.policy.revision == before.policy.revision + 1 and not after.policy.enabled
    else:
        with pytest.raises(TransferError, match='^photo_destination_action_not_current$'):
            write()
        after = before
    assert calls == (['outer','inner'] if point in ('nested','parallel','allowed') else ['outer'])
    assert not store._db.in_transaction
    with pytest.raises(TransferError, match='^photo_destination_action_not_current$'):
        action.consume(store)
    with closing(ProtectedPhotoPreferences(authority)) as reopened:
        assert reopened.read() == after, 'stale policy was committed'


@pytest.mark.parametrize('operation', ['consume','validate'])
@pytest.mark.parametrize('point', ['nested','expires','clock_error','guard_error','allowed'])
def test_action_observes_guard_exit_once(operation, point):
    owner = object()
    ticks = [1]
    enabled = [False]
    seen = []
    def time():
        if ticks[0] is None:
            raise OSError('synthetic clock fault')
        return ticks[0]
    def guard():
        if not enabled[0]:
            return True
        seen.append('guard')
        if len(seen)>1:
            return False
        if point=='nested':
            with pytest.raises(TransferError,match='^photo_destination_native_guard_changed$'):
                action.validate(owner)
        if point=='expires':
            ticks[0] += 60_000
        if point=='clock_error':
            ticks[0] = None
        if point=='guard_error':
            raise ValueError('synthetic guard fault')
        return True
    action = NativePhotoDestinationAction(owner, time, native_current=guard)
    if operation=='validate':
        action.consume(owner)
    enabled[0] = True
    do = getattr(action,operation)
    if point=='allowed':
        do(owner)
    else:
        error = {'clock_error':OSError,'guard_error':ValueError}.get(point,TransferError)
        with pytest.raises(error):
            do(owner)
    enabled[0] = False
    ticks[0] = 1
    if point=='allowed':
        action.validate(owner)
    else:
        with pytest.raises(TransferError,match='^photo_destination_action_not_current$'):
            action.validate(owner)
    with pytest.raises(TransferError,match='^photo_destination_action_not_current$'):
        action.consume(owner)
    assert len(seen)==(2 if point=='nested' else 1)


@pytest.mark.parametrize('point', ['expires','nested','allowed'])
def test_last_guard_before_default_folder_creation(chooser, point):
    _, _, _, controller, pictures, clock = chooser
    calls = []
    def guard():
        calls.append(True)
        if len(calls)==2:
            assert not list(pictures.iterdir())
            if point=='nested':
                with pytest.raises(TransferError,match='^photo_destination_native_guard_changed$'):
                    action.validate(controller)
            else:
                clock[0] += 60_000 if point=='expires' else 59_999
        elif len(calls)==3 and point=='nested':
            return False
        return True
    action = NativePhotoDestinationAction(controller, lambda:clock[0], native_current=guard)
    def choose():
        return controller.choose_default(action,pictures_provider=lambda:pictures)
    if point=='allowed':
        choice = choose()
        assert controller.verify_choice(choice)==choice.destination
        assert len(list(pictures.iterdir()))==1
    else:
        with pytest.raises(TransferError,match='^photo_destination_action_not_current$'):
            choose()
        assert not list(pictures.iterdir()), 'folder created after withdrawal'
    assert len(calls)==(2 if point=='expires' else 3)
