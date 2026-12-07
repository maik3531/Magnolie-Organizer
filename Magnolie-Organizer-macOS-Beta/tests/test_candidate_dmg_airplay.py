#!/usr/bin/env python3
"""Refs #721: exact copied-DMG AirPlay binding; native tools are not emulated."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
import check_candidate_dmg as dmg


class CopiedAirPlay(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.app = self.root / "Applications/Magnolie.app"
        contents = self.app / "Contents"
        self.paths = {
            "manifestSHA256": contents / "Resources/AirPlay/manifest.json",
            "provenanceSHA256": contents / "Resources/AirPlay/provenance.json",
            "helperSHA256": contents / "Helpers/magnolie-airplay-receiver",
        }
        record = {"dependencyClosureVerified": True, "runtimeProbeVerified": True, "nativeDeviceValidated": False}
        for key, path in self.paths.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("synthetic " + key).encode())
            record[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.candidate = {"architecture": "arm64", "airplay": record}
        self.manifest = {"runtimeProbeVerified": True, "nativeDeviceValidated": False}

    def test_exact_copied_bundle_is_probed_for_both_architectures(self):
        for architecture in ("arm64", "x86_64"):
            with self.subTest(architecture=architecture):
                self.candidate["architecture"] = architecture
                with patch.object(dmg, "check_packaged_airplay", return_value=self.manifest) as native:
                    result = dmg.verify_copied_airplay(self.app, self.candidate)
                native.assert_called_once_with(self.app, architecture, "12.7", run_probe=True)
                self.assertTrue(result["probeFromCopiedDMG"])
                self.assertFalse(result["nativeDeviceValidated"])
                self.assertEqual(result["helperSHA256"], self.candidate["airplay"]["helperSHA256"])

    def test_receiver_free_and_unverified_candidate_records_are_rejected(self):
        candidates = [{}, {"airplay": None}, {"airplay": {}}]
        for field in ("runtimeProbeVerified", "dependencyClosureVerified", "nativeDeviceValidated",
                      "manifestSHA256", "provenanceSHA256", "helperSHA256"):
            candidate = copy.deepcopy(self.candidate)
            candidate["airplay"].pop(field)
            candidates.append(candidate)
        for field in ("runtimeProbeVerified", "dependencyClosureVerified", "nativeDeviceValidated"):
            candidate = copy.deepcopy(self.candidate)
            candidate["airplay"][field] = "true" if field != "nativeDeviceValidated" else "false"
            candidates.append(candidate)
        for candidate in candidates:
            with self.subTest(candidate=candidate), self.assertRaisesRegex(ValueError, "lacks a bound"):
                dmg.airplay_record(candidate)

    def test_each_changed_bound_file_blocks_execution_of_copied_helper(self):
        for key, path in self.paths.items():
            with self.subTest(file=key):
                original = path.read_bytes()
                path.write_bytes(original + b"changed")
                with patch.object(dmg, "check_packaged_airplay") as native:
                    with self.assertRaisesRegex(ValueError, "differs from the candidate"):
                        dmg.verify_copied_airplay(self.app, self.candidate)
                    native.assert_not_called()
                path.write_bytes(original)

    def test_missing_helper_and_bundle_escape_are_rejected_before_probe(self):
        helper = self.paths["helperSHA256"]
        original = helper.read_bytes()
        helper.unlink()
        with patch.object(dmg, "check_packaged_airplay") as native:
            with self.assertRaises(ValueError):
                dmg.verify_copied_airplay(self.app, self.candidate)
            outside = self.root / "outside-helper"
            outside.write_bytes(original)
            helper.symlink_to(outside)
            with self.assertRaisesRegex(ValueError, "escaping SDK path"):
                dmg.verify_copied_airplay(self.app, self.candidate)
            native.assert_not_called()

    def test_probe_timeout_or_missing_codec_propagates_without_success_record(self):
        for error in (ValueError("missing ALAC"), subprocess.TimeoutExpired("receiver", 30)):
            with self.subTest(error=type(error).__name__):
                with patch.object(dmg, "check_packaged_airplay", side_effect=error):
                    with self.assertRaises(type(error)):
                        dmg.verify_copied_airplay(self.app, self.candidate)

    def test_failed_runtime_or_fabricated_device_claim_cannot_be_accepted(self):
        for manifest in ({"runtimeProbeVerified": False, "nativeDeviceValidated": False},
                         {"runtimeProbeVerified": True, "nativeDeviceValidated": True}):
            with self.subTest(manifest=manifest):
                with patch.object(dmg, "check_packaged_airplay", return_value=manifest):
                    with self.assertRaisesRegex(ValueError, "no valid probe"):
                        dmg.verify_copied_airplay(self.app, self.candidate)

    def test_legacy_candidate_is_rejected_before_mounting_any_image(self):
        candidate = self.root / "candidate"
        candidate.mkdir()
        (candidate / "candidate.json").write_text(json.dumps({"schema": 1}))
        with patch.object(dmg.platform, "system", return_value="Darwin"), \
                patch.object(dmg.platform, "machine", return_value="arm64"), \
                patch.object(sys, "argv", ["check", "--candidate", str(candidate), "--output", str(self.root / "proof")]), \
                patch.object(dmg.subprocess, "run") as native:
            with self.assertRaisesRegex(ValueError, "lacks a bound"):
                dmg.main()
            native.assert_not_called()
        self.assertFalse((self.root / "proof").exists())


if __name__ == "__main__":
    unittest.main()
