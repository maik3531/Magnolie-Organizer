#!/usr/bin/env python3
"""Synthetic preparation/binding tests, not a macOS delivery result (#680)."""
import copy
import json
import os
from pathlib import Path
import plistlib
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import prepare_reminder_delivery as probe


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.app = self.root / "Synthetic.app"
        (self.app / "Contents/MacOS").mkdir(parents=True)
        (self.app / "Contents/Resources").mkdir()
        self.executable = self.app / "Contents/MacOS/Synthetic"
        self.executable.write_bytes(b"not a native executable; identity test only")
        self.executable.chmod(0o700)
        (self.app / "Contents/Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": probe.BUNDLE_ID, "CFBundleExecutable": "Synthetic",
            "CFBundleShortVersionString": "test"}))
        self.commit = "a" * 40
        self.inputs = {name: probe.sha256(name.encode()) for name in probe.PROBE_SOURCES}
        self.source = {"format": 2, "sourcePolicy": "current-checkout", "portCommit": self.commit,
                       "desktopCommit": self.commit, "sourceFiles": {
                           name: {"sha256": value} for name, value in self.inputs.items()}}
        self.build = {"sourceInputs": self.inputs, "configuration": "synthetic", "architecture": "synthetic"}
        self.proof = self.root / "sources.json"
        self.build_path = self.app / "Contents/Resources/Magnolie Organizer macOS Beta-build.json"
        self.write_records()

    def write_records(self):
        self.proof.write_text(json.dumps(self.source))
        self.build_path.write_text(json.dumps(self.build))

    def identity(self):
        return probe.app_identity(self.app, self.proof, self.commit)

    def test_exact_executable_and_existing_source_records_are_bound(self):
        identity, executable, source, build = self.identity()
        self.assertEqual(executable, self.executable)
        self.assertEqual(identity["executableSHA256"], probe.sha256(executable.read_bytes()))
        self.assertEqual(identity["sourceProofSHA256"], probe.sha256(source))
        self.assertEqual(identity["appBuildRecordSHA256"], probe.sha256(build))
        self.assertFalse(identity["releaseAcceptance"])

    def test_an_old_app_without_the_probe_is_rejected(self):
        del self.inputs[probe.PROBE_SOURCES[0]]
        self.write_records()
        with self.assertRaisesRegex(ValueError, "lacks.*probe"):
            self.identity()

    def test_source_commit_and_any_overlapping_build_input_must_match(self):
        self.source["portCommit"] = "b" * 40
        self.write_records()
        with self.assertRaisesRegex(ValueError, "selected commit"):
            self.identity()
        self.source["portCommit"] = self.commit
        self.source["sourceFiles"]["additional-source"] = {"sha256": "0" * 64}
        self.inputs["additional-source"] = "1" * 64
        self.write_records()
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.identity()

    def test_symlinked_executable_or_app_is_not_a_valid_identity(self):
        alias = self.root / "Alias.app"
        alias.symlink_to(self.app, target_is_directory=True)
        with self.assertRaises(ValueError):
            probe.app_identity(alias, self.proof, self.commit)
        original = self.root / "outside-executable"
        self.executable.rename(original)
        self.executable.symlink_to(original)
        with self.assertRaisesRegex(ValueError, "actual executable"):
            self.identity()

    def test_duplicate_json_and_nonfinite_numbers_are_rejected(self):
        for raw in ('{"format":2,"format":2}', '{"x":NaN}'):
            self.proof.write_text(raw)
            with self.assertRaises(ValueError):
                self.identity()

    def test_fresh_private_run_never_overwrites_or_creates_a_result(self):
        identity, _, source, build = self.identity()
        output, manifest = probe.prepare_directory(self.root / "run", identity, source, build, now=1900000000.25)
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
        self.assertEqual({path.name for path in output.iterdir()},
                         {"manifest.json", "reminders.ics", "source-proof.json", "app-build.json"})
        for path in output.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(manifest["fixtureSHA256"], probe.sha256((output / "reminders.ics").read_bytes()))
        self.assertGreaterEqual(manifest["firstDueAt"], 1900000240.25)
        self.assertEqual(manifest["firstDueAt"] % 60, 0)
        self.assertEqual(manifest["secondDueAt"] - manifest["firstDueAt"], 60)
        before = (output / "manifest.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "already exists"):
            probe.prepare_directory(output, identity, source, build)
        self.assertEqual((output / "manifest.json").read_bytes(), before)

    def test_fixture_has_folded_utc_alarms_and_a_real_confidential_control(self):
        raw, cases = probe.make_fixture("a" * 32, 1925721000)
        self.assertTrue(all(len(line) <= 75 for line in raw.split(b"\r\n")))
        text = raw.decode().replace("\r\n ", "")
        self.assertEqual(text.count("BEGIN:VTODO\r\n"), 2)
        self.assertEqual(text.count("BEGIN:VEVENT\r\n"), 1)
        self.assertEqual(text.count("TRIGGER;VALUE=DATE-TIME:"), 5)
        self.assertIn("RRULE:FREQ=DAILY;COUNT=2", text)
        control = text[text.index("UID:" + cases[2]["uid"]):]
        self.assertIn("CLASS:CONFIDENTIAL", control)
        self.assertIn("X-MAGNOLIE-ERINNERUNG-AM-TAG:0", control)
        self.assertFalse(cases[2]["expected"])
        self.assertEqual(cases[0]["dueAt"], cases[2]["dueAt"])


if __name__ == "__main__":
    unittest.main()
