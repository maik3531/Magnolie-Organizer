"""Device-local Places decisions. All paths and decisions are synthetic."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

BIN = Path(__file__).resolve().parents[1] / "bin"
sys.path.insert(0, str(BIN))
try:
    from magnolie_place_preferences import PlacePreferences, PlaceSettings, PlaceSettingsChanged
    from magnolie_places import PlaceProcess
finally:
    sys.path.pop(0)


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.config = self.root / "config"
        self.directory = self.config / "magnolie-organizer"
        self.file = self.directory / "places.json"
        env = patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.config),
                         XDG_DATA_HOME=str(self.root / "data"))
        env.start()
        self.addCleanup(env.stop)
        self.store = PlacePreferences(confirm_enable=lambda state: True)

    def enable(self):
        return self.store.enable(self.store.prepare().revision)

    def test_expired_session_cannot_publish_grant_or_radius(self):
        state = self.store.prepare(missing_only=True)
        with self.assertRaises(PlaceSettingsChanged):
            self.store.prepare(missing_only=True)
        with self.assertRaises(InterruptedError):
            self.store.enable(state.revision, valid=lambda: False)
        self.assertEqual(self.store.read_checked(), state)
        enabled = self.store.enable(state.revision)
        with self.assertRaises(InterruptedError):
            self.store.set_radius(enabled.revision, 50, valid=lambda: False)
        self.assertEqual(PlacePreferences().read_checked(), enabled)
        self.assertEqual(list(self.directory.iterdir()), [self.file])

    def test_cold_resume_and_radius_change_do_not_prompt_again(self):
        enabled = self.enable()
        resumed = PlacePreferences(confirm_enable=lambda state: self.fail("unexpected prompt"))
        self.assertTrue(resumed.active(enabled.revision))
        revised = resumed.set_radius(enabled.revision, 25)
        self.assertTrue(resumed.active(revised.revision))
        self.assertFalse(resumed.active(enabled.revision))
        self.store.revoke()
        self.assertFalse(resumed.active(revised.revision))
        self.assertEqual(resumed.read_checked().radius_km, 25)

    def test_read_only_default_and_cold_start(self):
        self.assertEqual(self.store.read(), PlaceSettings(False, 10, ""))
        self.assertFalse(self.config.exists())
        with self.assertRaises(PlaceSettingsChanged):
            self.store.enable("")
        initial = self.store.prepare()
        self.assertFalse(initial.enabled)
        state = self.store.set_radius(initial.revision, 25)
        self.assertFalse(state.enabled)
        enabled = self.store.enable(state.revision)
        self.assertEqual(PlacePreferences().read(), enabled)
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.file.read_bytes()), {
            "version": 1, "revision": enabled.revision, "enabled": True, "radiusKm": 25})
        self.assertEqual(list(self.directory.iterdir()), [self.file])
        self.assertFalse((self.root / "data").exists())
        self.assertTrue(self.store.active(enabled.revision))
        off = self.store.revoke()
        self.assertFalse(PlacePreferences().read().enabled)
        self.assertEqual(off.radius_km, 25)
        self.assertNotEqual(off.revision, initial.revision)

    def test_only_exact_native_confirmation(self):
        before = self.store.prepare()
        for callback in (None, True, lambda _: 1, lambda _: {"enabled": True}, lambda _: False):
            with self.assertRaises(PermissionError):
                PlacePreferences(confirm_enable=callback).enable(before.revision)
        self.assertEqual(self.store.read(), before)

    def test_radius_never_grants_or_restores_permission(self):
        state = self.store.prepare()
        for radius in (1, 5, 10, 25, 50, 100):
            state = self.store.set_radius(state.revision, radius)
            self.assertEqual((state.enabled, state.radius_km), (False, radius))
        for radius in (0, True, 1.0, "10", None, 2, 101):
            with self.assertRaises(ValueError):
                self.store.set_radius(state.revision, radius)
        old = self.store.enable(state.revision)
        changed = self.store.set_radius(old.revision, 5)
        self.assertTrue(changed.enabled)
        self.assertFalse(self.store.active(old.revision))
        off = PlacePreferences().revoke()
        with self.assertRaises(PlaceSettingsChanged):
            self.store.set_radius(changed.revision, 100)
        self.assertFalse(self.store.set_radius(off.revision, 1).enabled)
        self.assertFalse(self.store.active(changed.revision))

    def test_revocation_in_another_process_during_confirmation(self):
        initial = self.store.prepare()

        def delayed(state):
            self.assertEqual(state, initial)
            subprocess.run([sys.executable, "-IB", "-c",
                            "import sys; sys.path.insert(0, sys.argv[1]); "
                            "from magnolie_place_preferences import PlacePreferences; "
                            "s = PlacePreferences(); assert s.read().revision == sys.argv[2]; s.revoke()",
                            str(BIN), initial.revision], check=True, timeout=5,
                           env={"HOME": str(self.root), "XDG_CONFIG_HOME": str(self.config)})
            return True

        with self.assertRaises(PlaceSettingsChanged):
            PlacePreferences(confirm_enable=delayed).enable(initial.revision)
        current = self.store.read()
        self.assertFalse(current.enabled)
        self.assertNotEqual(current.revision, initial.revision)

    def test_concurrent_compare_and_replace(self):
        revision = self.store.prepare().revision
        ready = threading.Barrier(2)

        def change(radius):
            other = PlacePreferences()
            ready.wait(timeout=3)
            try:
                return other.set_radius(revision, radius)
            except PlaceSettingsChanged:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(change, (1, 100)))
        self.assertEqual(results.count(None), 1)
        self.assertIn(self.store.read(), results)

    def test_immediate_block_stops_running_local_process(self):
        state = self.enable()
        worker = PlaceProcess(lambda: self.store.active(state.revision))
        try:
            worker.catalog().result(3)
            self.store.block()
            self.assertFalse(self.store.active(state.revision))
            worker.closed.result(2)
            self.assertTrue(PlacePreferences().read().enabled)  # No disk I/O in block().
            self.store.revoke()
            self.assertFalse(PlacePreferences().read().enabled)
        finally:
            worker.stop().result(2)

    def test_corruption_unknown_fields_and_versions(self):
        self.enable()
        raw = self.file.read_bytes()
        for broken in (b"", b"\xff", b"[]", b"{" * 513, raw[:-2],
                       raw.replace(b'"version":1', b'"version":2'),
                       raw.replace(b'"enabled":true', b'"enabled":1'),
                       raw.replace(b'"radiusKm":10', b'"radiusKm":100'),
                       raw.replace(b'"radiusKm":10', b'"radiusKm":true'),
                       raw.replace(b'"version":1', b'"version":1,"version":1'),
                       raw.replace(b'"version":1', b'"version":1,"ort":"Testort"')):
            self.file.write_bytes(broken)
            self.assertEqual(self.store.read(), PlaceSettings())
            with self.assertRaises(PermissionError):
                self.store.prepare()
            self.assertEqual(self.file.read_bytes(), broken)

    def test_symlink_hardlink_fifo_and_wrong_permissions(self):
        state = self.enable()
        other = self.root / "other"
        self.file.rename(other)
        saved = other.read_bytes()
        for create in (lambda: self.file.symlink_to(other), lambda: os.link(other, self.file),
                       lambda: os.mkfifo(self.file, 0o600)):
            create()
            self.assertFalse(self.store.active(state.revision))
            with self.assertRaises(OSError):
                self.store.set_radius(state.revision, 25)
            self.file.unlink()
            self.assertEqual(other.read_bytes(), saved)
        other.rename(self.file)
        for path, mode in ((self.file, 0o644), (self.directory, 0o755), (self.config, 0o777)):
            old = stat.S_IMODE(path.stat().st_mode)
            path.chmod(mode)
            self.assertEqual(self.store.read(), PlaceSettings())
            with self.assertRaises(OSError):
                self.store.prepare()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
            path.chmod(old)

    def test_ancestor_symlink_and_relative_base(self):
        state = self.enable()
        original = self.root / "original"
        self.config.rename(original)
        self.config.symlink_to(original)
        self.assertFalse(self.store.active(state.revision))
        with self.assertRaises(OSError):
            self.store.set_radius(state.revision, 1)
        with patch.dict(os.environ, XDG_CONFIG_HOME="relative"):
            self.assertEqual(PlacePreferences().read(), PlaceSettings())
            with self.assertRaises(PermissionError):
                PlacePreferences().prepare()

    def test_failed_replace_and_revoke(self):
        initial = self.store.prepare()
        with patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.store.enable(initial.revision)
        self.assertEqual(self.store.read(), initial)
        self.assertEqual(list(self.directory.iterdir()), [self.file])
        state = self.enable()
        with patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.store.revoke()
        self.assertFalse(self.store.active(state.revision))
        self.assertEqual(PlacePreferences().read(), PlaceSettings())
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_uncertain_directory_sync_cannot_publish_grant(self):
        initial = self.store.prepare()
        sync = os.fsync

        def fail(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError
            sync(fd)

        with patch("os.fsync", fail):
            with self.assertRaises(OSError):
                self.store.enable(initial.revision)
        self.assertFalse(PlacePreferences().read().enabled)

    def test_replaced_target_during_write_is_not_overwritten(self):
        state = self.store.prepare()
        other = self.root / "other"
        other.write_bytes(b"untouched")
        sync = os.fsync

        def swap(fd):
            sync(fd)
            if stat.S_ISREG(os.fstat(fd).st_mode):
                self.file.unlink()
                self.file.symlink_to(other)

        with patch("os.fsync", swap):
            with self.assertRaises(PermissionError):
                self.store.enable(state.revision)
        self.assertTrue(self.file.is_symlink())
        self.assertEqual(other.read_bytes(), b"untouched")
        self.assertEqual(list(self.directory.iterdir()), [self.file])
        self.assertEqual(self.store.read(), PlaceSettings())

    def test_unwritable_revoke_stays_blocked_until_retry(self):
        state = self.enable()
        with patch("os.open", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.store.revoke()
        self.assertFalse(self.store.active(state.revision))
        self.assertTrue(PlacePreferences().read().enabled)
        with self.assertRaises(PermissionError):
            self.store.set_radius(state.revision, 50)
        self.assertFalse(self.store.revoke().enabled)
        self.assertFalse(PlacePreferences().read().enabled)

    def test_deleted_record_cannot_reuse_old_confirmation(self):
        before = self.store.prepare()
        self.file.unlink()
        after = self.store.prepare()
        self.assertNotEqual(before.revision, after.revision)
        with self.assertRaises(PlaceSettingsChanged):
            self.store.enable(before.revision)
        self.assertEqual(self.store.read(), after)


if __name__ == "__main__":
    unittest.main()
