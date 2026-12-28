"""Shared preference backend: the native backup reader must not release a live writer."""
from contextlib import ExitStack, closing
from pathlib import Path
import gc
import os
import subprocess
import sys
import threading

import pytest

from test_file_authenticated_desktop import native
from test_photo_preferences import preferences, configure
from magnolie_file_transfer import TransferError
from magnolie_media_backups import NativeMediaBackupRecoveryUi
from magnolie_photo_preferences import ProtectedPhotoPreferences


@pytest.mark.parametrize('point', ['control', 'legacy', 'parallel', 'busy'])
@pytest.mark.parametrize('cancel', [False, True], ids=['commit', 'rollback'])
def test_saved_policy_keeps_reserved_byte(preferences, point, cancel):
    service, authority, prefs, _, _, _ = preferences
    before = configure(preferences)
    legacy = NativeMediaBackupRecoveryUi(service.store.root, lambda: True)
    assert legacy._legacy_policy(prefs._scope)[1] == before.policy
    root = Path(service.store.root) / prefs._name
    def reserved():
        return subprocess.check_output([sys.executable, '-IBS', '-c', """
import fcntl, sys
with open(sys.argv[1], 'r+b') as db:
    try:
        fcntl.lockf(db, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0x40000001)
    except BlockingIOError:
        print('held')
    else:
        print('free')
""", str(root / 'prefs.sqlite')], text=True, timeout=5).strip()
    fixture_root = str(root.parent.resolve())
    def fd_snapshot():
        # Collect old fixture cycles at both boundaries, including the busy loop.
        gc.collect()
        scoped = {}
        total = 0
        # Keep the enumeration fd live while inspecting it; it contributes
        # exactly one entry to both totals, just as with os.listdir.
        with os.scandir('/proc/self/fd') as entries:
            for entry in entries:
                total += 1
                target = os.readlink(entry.path)
                if target == fixture_root or target.startswith(fixture_root + os.sep):
                    fd = int(entry.name)
                    info = os.fstat(fd)
                    scoped[fd] = (info.st_dev, info.st_ino, target)
        assert str(root.resolve() / 'prefs.sqlite') in {v[2] for v in scoped.values()}
        return scoped, total
    assert reserved() == 'free'
    seen = []
    initial = fd_snapshot()
    with ExitStack() as stack:
        if point=='parallel':
            peers = [stack.enter_context(closing(ProtectedPhotoPreferences(authority))) for _ in range(8)]
            assert all(p.read()==before for p in peers)
        def intervene():
            if not prefs._db.in_transaction or seen:
                return True
            assert (root / 'prefs.sqlite-journal').is_file()
            seen.append(reserved())
            if point=='legacy':
                with pytest.raises(TransferError, match='^media_backup_legacy_policy_busy$'):
                    legacy._legacy_policy(prefs._scope)
            elif point=='parallel':
                done = []
                threads = [threading.Thread(target=lambda other: done.append(other.close()), args=(p,)) for p in peers]
                for worker in threads:
                    worker.start()
                for worker in threads:
                    worker.join(5)
                    assert not worker.is_alive()
                assert done==[True]*8
            elif point=='busy':
                baseline = fd_snapshot()
                for _ in range(48):
                    with closing(ProtectedPhotoPreferences(authority)) as peer:
                        with pytest.raises(TransferError, match='^photo_preferences_busy$'):
                            peer.read()
                assert fd_snapshot()==baseline
            seen.append(reserved())
            return not cancel
        def change():
            action = prefs.issue_action(_native_current=intervene)
            return prefs.configure(action, before, enabled=False, mode='manual')
        if cancel:
            with pytest.raises(TransferError, match='^photo_destination_native_guard_changed$'):
                change()
            after = before
        else:
            after = change()
            assert not after.policy.enabled
    assert not prefs._db.in_transaction and reserved() == 'free'
    assert fd_snapshot()==initial
    assert legacy._legacy_policy(prefs._scope)[1] == after.policy
    with closing(ProtectedPhotoPreferences(authority)) as reopened:
        assert reopened.read()==after
    assert seen==['held','held']
