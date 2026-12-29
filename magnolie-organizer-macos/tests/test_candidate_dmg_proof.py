#!/usr/bin/env python3
"""Refs #899: validate synthetic bundle smoke JSON and its exact byte digest."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
try:
    from check_candidate_dmg import verified_smoke_digest
finally:
    sys.path.pop(0)


FLAGS = {
    "bundleLaunch": True,
    "pidBoundVisibleWindow": True,
    "normalQuit": True,
    "freshNormalizedProfileSaved": True,
    "reopen": True,
    "reopenedProfileAtomicallySaved": True,
    "profileDataPreserved": True,
    "nativeAcceptance": False,
    "productionRelease": False,
}
HASHES = {"firstProfileSHA256": "a1" * 32, "reopenedProfileSHA256": "b2" * 32}
PROOF = {**FLAGS, **HASHES}


class CandidateDmgProofTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="macOS-candidate-proof-")
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "bundle-smoke.json"

    def assertRejected(self, text):
        self.path.write_bytes(text.encode("utf-8"))
        with self.assertRaises((ValueError, OSError)):
            verified_smoke_digest(self.path)

    def test_digest_covers_original_bytes_with_or_without_writer_metadata(self):
        metadata = {"screenshotCaptured": False, "screenshot": "unavailable", "scope": "Synthetic smoke"}
        for extra in ({}, metadata):
            with self.subTest(extra=extra):
                text = json.dumps({**PROOF, **extra}, indent=2, sort_keys=True)
                raw = (text + "\n").replace("\n", "\r\n").encode("utf-8")
                self.path.write_bytes(raw)
                self.assertEqual(verified_smoke_digest(self.path), hashlib.sha256(raw).hexdigest())

    def test_each_field_is_required(self):
        for field in PROOF:
            with self.subTest(field=field):
                partial = PROOF.copy()
                del partial[field]
                self.assertRejected(json.dumps(partial))

    def test_flags_require_exact_booleans(self):
        for field, expected in FLAGS.items():
            for value in (not expected, int(expected), json.dumps(expected), None, [], {}):
                with self.subTest(field=field, value=value):
                    self.assertRejected(json.dumps({**PROOF, field: value}))

    def test_profile_hashes_require_64_lowercase_hex_digits(self):
        for field in HASHES:
            for value in (None, 42, True, "a" * 63, "a" * 65, "A" * 64, "g" * 64, "a" * 64 + "\n"):
                with self.subTest(field=field, value=value):
                    self.assertRejected(json.dumps({**PROOF, field: value}))

    def test_invalid_or_ambiguous_json(self):
        valid = json.dumps(PROOF)
        for text in ("", " ", "null", "[]", "{}", valid[:-1], valid + valid,
                     json.dumps({**PROOF, "success": False}), json.dumps({**PROOF, "error": "failed"}),
                     '{"reopen": true, ' + valid[1:], '{"scope": NaN, ' + valid[1:]):
            with self.subTest(text=text):
                self.assertRejected(text)

    def test_size_bound_is_in_bytes(self):
        raw = json.dumps(PROOF).encode("utf-8").ljust(64 * 1024, b" ")
        self.path.write_bytes(raw)
        self.assertEqual(verified_smoke_digest(self.path), hashlib.sha256(raw).hexdigest())
        self.assertRejected(raw.decode("utf-8") + " ")

    def test_missing_file_directory_and_symlink_are_rejected(self):
        self.path.write_text(json.dumps(PROOF), encoding="utf-8")
        link = self.path.with_name("link.json")
        link.symlink_to(self.path)
        for path in (self.path.with_name("missing.json"), self.path.parent, link):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                verified_smoke_digest(path)


if __name__ == "__main__":
    unittest.main()
