"""Synthetic #994 package fixtures; no SDK, signing keys or device are used."""

import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from types import ModuleType
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile

import notes_webcam_package_artifacts as audit


ROOT = Path(__file__).resolve().parents[1]
CERTIFICATE = "a" * 64


class NotesWebcamPackageArtifactsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="notes-994-artifact-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "canonical"
        self.directory = Path(self.temporary.name) / "candidate"
        self.directory.mkdir()
        tooling = self.root / "magnolie-organizer/werkzeuge"
        tooling.mkdir(parents=True)
        for name in audit._TOOL_MODULES:
            shutil.copyfile(ROOT / "magnolie-organizer/werkzeuge" / (name + ".py"), tooling / (name + ".py"))
        self._write(self.root / "magnolie-organizer/debian/changelog", "magnolie-organizer (9.8.7) unstable\n")
        self._write(self.root / "magnolie-organizer-windows/Directory.Build.props",
                    "<Project><PropertyGroup><Version>9.8.7</Version></PropertyGroup></Project>")
        self._write(self.root / "magnolie-handbuch/debian/changelog", "magnolie-handbuch (9.8.7) unstable\n")
        self._write(self.root / "magnolie-notes/app/build.gradle.kts", 'versionName = "1.2.3"\nversionCode = 123\n')
        self._write(self.root / "contracts/synthetic.json", '{"synthetic":true}')
        for name in (audit._WERK, audit._TEST):
            self._write(self.root / "magnolie-notes" / name, (ROOT / "magnolie-notes" / name).read_text(encoding="utf-8"))
        self.apk = self.directory / "Magnolie-Notes-1.2.3.apk"
        # A synthetic zero-class DEX is sufficient for the unchanged packaging
        # audit. It is not an executable Notes build and is never installed.
        with zipfile.ZipFile(self.apk, "w") as archive:
            archive.writestr("classes.dex", b"dex\n035\0" + bytes(104))
        self.record_path = self.directory / "Magnolie-Notes-1.2.3-provenance.json"
        self.suite = ET.Element("testsuite", tests="2", failures="0", errors="0", skipped="0")
        for name in audit.REQUIRED_CASES:
            ET.SubElement(self.suite, "testcase", name=name, classname=audit.TEST_CLASS)
        self.record = {}
        self._seal()

    @staticmethod
    def _write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _save_record(self):
        self.record_path.write_text(json.dumps(self.record), encoding="utf-8")

    def _save_suite(self):
        self.record["reports"] = {"TEST-" + audit.TEST_CLASS + ".xml": ET.tostring(self.suite, encoding="unicode")}
        self._save_record()

    def _seal(self):
        # Exercise the existing archive/build binding on real fixture bytes.
        # Only the external aapt/apksigner responses below are replaced.
        with audit._canonical_tools(self.root) as (candidate, _):
            _, files, projection = candidate.projection(self.root)
            with tarfile.open(self.directory / "magnolie-notes_1.2.3.tar.xz", "w:xz") as archive:
                for name, path in sorted(files.items()):
                    data = path.read_bytes()
                    entry = tarfile.TarInfo("magnolie-notes-1.2.3/" + name)
                    entry.mode, entry.size = projection[name]["mode"], len(data)
                    archive.addfile(entry, io.BytesIO(data))
            self.record = {
                "schema": "magnolie-notes-build-v1", "version": "1.2.3", "versionCode": 123,
                "sources": projection, "sourceSha256": candidate.inventory_digest(projection),
                "apkSha256": candidate.digest(self.apk), "certificateSha256": CERTIFICATE,
                "command": candidate.BUILD_ARGS, "cleanExitCode": 0, "buildExitCode": 0,
                "tools": {name: "b" * 64 for name in ("gradle", "aapt", "apksigner")},
                "toolchain": "SYNTHETIC TEST; NOT A BUILD OR NATIVE ACCEPTANCE", "reports": {},
            }
        self._save_suite()

    def _sdk_output(self, command, **kwargs):
        self.assertEqual(kwargs, {"text": True})
        if command == ["synthetic-aapt", "dump", "badging", str(self.apk)]:
            return "package: name='io.gitlab.maik3531.magnolienotes' versionCode='123' versionName='1.2.3'\n"
        if command == ["synthetic-aapt", "dump", "xmltree", str(self.apk), "AndroidManifest.xml"]:
            return "E: manifest\n"
        if command == ["synthetic-apksigner", "verify", "--print-certs", str(self.apk)]:
            return "Signer #1 certificate SHA-256 digest: " + CERTIFICATE + "\n"
        raise AssertionError(f"Unexpected external process: {command!r}")

    def _verify(self, output=None, certificate=CERTIFICATE):
        with mock.patch("subprocess.check_output", side_effect=output or self._sdk_output):
            return audit.verify_notes(self.root, self.directory, certificate,
                                      aapt="synthetic-aapt", signer="synthetic-apksigner")

    def test_exact_package_binding_and_required_cases_without_writes(self):
        before = {path.relative_to(self.root): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        result = self._verify()
        self.assertEqual(result["apk_sha256"], hashlib.sha256(self.apk.read_bytes()).hexdigest())
        self.assertEqual(result["source_sha256"], self.record["sourceSha256"])
        self.assertEqual(result["version"], "1.2.3")
        self.assertEqual(result["certificate_sha256"], CERTIFICATE)
        self.assertEqual(result["regression_cases"], list(audit.REQUIRED_CASES))
        self.assertIs(result["native_acceptance"], False)
        after = {path.relative_to(self.root): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        self.assertEqual(after, before)

    def test_missing_release_case_is_rejected(self):
        self.suite.remove(self.suite.findall("testcase")[0])
        self.suite.set("tests", "1")
        self._save_suite()
        with self.assertRaisesRegex(ValueError, "required release case"):
            self._verify()

    def test_unrelated_report_cannot_replace_webcam_report(self):
        self.record["reports"] = {"TEST-Other.xml": '<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="other"/></testsuite>'}
        self._save_record()
        with self.assertRaisesRegex(ValueError, "Webcam release test report missing"):
            self._verify()

    def test_wrong_test_class_cannot_supply_a_required_name(self):
        self.suite.findall("testcase")[0].set("classname", "synthetic.UnrelatedTest")
        self._save_suite()
        with self.assertRaisesRegex(ValueError, "required release case"):
            self._verify()

    def test_failed_or_skipped_case_rejected_even_with_zero_summary_counts(self):
        original = copy.deepcopy(self.suite)
        for tag in ("skipped", "failure", "error"):
            with self.subTest(tag=tag):
                self.suite = copy.deepcopy(original)
                ET.SubElement(self.suite.findall("testcase")[0], tag)
                self._save_suite()
                with self.assertRaisesRegex(ValueError, "required release case"):
                    self._verify()

    def test_duplicate_required_case_is_rejected(self):
        self.suite.append(copy.deepcopy(self.suite.findall("testcase")[0]))
        self.suite.set("tests", "3")
        self._save_suite()
        with self.assertRaisesRegex(ValueError, "required release case"):
            self._verify()

    def test_old_source_cannot_pass_with_existing_test_names_or_commented_fix(self):
        path = self.root / "magnolie-notes" / audit._WERK
        text = path.read_text(encoding="utf-8")
        comparison = "mediaControlBody(previousBody) == mediaControlBody(body)"
        self.assertIn(comparison, text)
        path.write_text(text.replace(comparison, '(previousBody - "revision") == (body - "revision")')
                        + "\n// " + comparison + "\n", encoding="utf-8")
        self._seal()
        with self.assertRaisesRegex(ValueError, "scoped #993"):
            self._verify()

    def test_pre_fix_test_body_is_rejected_even_when_cases_are_named_correctly(self):
        path = self.root / "magnolie-notes" / audit._TEST
        text = path.read_text(encoding="utf-8")
        self.assertIn("retainMedia(webcamStart)", text)
        path.write_text(text.replace("retainMedia(webcamStart)", "/* retainMedia(webcamStart) */"), encoding="utf-8")
        self._seal()
        with self.assertRaisesRegex(ValueError, "post-#993"):
            self._verify()

    def test_existing_binding_rejects_source_changed_since_build(self):
        path = self.root / "magnolie-notes" / audit._WERK
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "source binding differs"):
            self._verify()

    def test_existing_binding_rejects_changed_apk(self):
        self.apk.write_bytes(self.apk.read_bytes() + b"changed fixture bytes")
        with self.assertRaisesRegex(ValueError, "APK differs"):
            self._verify()

    def test_corrupt_source_archive_is_reported_as_invalid_evidence(self):
        (self.directory / "magnolie-notes_1.2.3.tar.xz").write_bytes(b"corrupt synthetic XZ archive")
        with self.assertRaisesRegex(ValueError, "invalid Notes package/source evidence"):
            self._verify()

    def test_corrupt_apk_zip_is_reported_as_invalid_evidence(self):
        self.apk.write_bytes(b"corrupt synthetic APK archive")
        self.record["apkSha256"] = hashlib.sha256(self.apk.read_bytes()).hexdigest()
        self._save_record()
        with self.assertRaisesRegex(ValueError, "invalid Notes package/source evidence"):
            self._verify()

    def test_external_production_pin_is_mandatory(self):
        for pin in ("", "a" * 63, "not-a-certificate"):
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, "certificate SHA-256"):
                self._verify(certificate=pin)
        with self.assertRaisesRegex(ValueError, "external production pin"):
            self._verify(certificate="c" * 64)

    def test_actual_signer_output_must_match_external_pin(self):
        def wrong_signer(command, **kwargs):
            result = self._sdk_output(command, **kwargs)
            return result.replace(CERTIFICATE, "c" * 64)
        with self.assertRaisesRegex(ValueError, "signing certificate"):
            self._verify(output=wrong_signer)

    def test_changed_provenance_during_sdk_audit_is_rejected(self):
        def changing_record(command, **kwargs):
            result = self._sdk_output(command, **kwargs)
            if command[0] == "synthetic-apksigner":
                self.record["toolchain"] += " CHANGED"
                self._save_record()
            return result
        with self.assertRaisesRegex(ValueError, "Evidence bytes changed"):
            self._verify(output=changing_record)

    def test_missing_sdk_or_failed_signature_check_is_not_success(self):
        def failed_sdk(command, **_kwargs):
            raise subprocess.CalledProcessError(1, command)
        with self.assertRaisesRegex(RuntimeError, "audit could not complete"):
            self._verify(output=failed_sdk)

    def test_canonical_imports_ignore_and_restore_cached_foreign_tools(self):
        foreign = ModuleType("notes_candidate")
        foreign.__file__ = "/foreign/notes_candidate.py"
        foreign.binding = lambda *_args, **_kwargs: self.fail("Foreign build tool was executed")
        foreign_version = ModuleType("organizer_release_version")
        foreign_version.__file__ = "/foreign/organizer_release_version.py"
        path, no_bytecode = sys.path[:], sys.dont_write_bytecode
        with mock.patch.dict(sys.modules, {
            "notes_candidate": foreign,
            "organizer_release_version": foreign_version,
        }):
            self._verify()
            self.assertIs(sys.modules["notes_candidate"], foreign)
            self.assertIs(sys.modules["organizer_release_version"], foreign_version)
        self.assertEqual(sys.path, path)
        self.assertEqual(sys.dont_write_bytecode, no_bytecode)

    def test_missing_canonical_tool_is_a_blocker(self):
        directory = self.root / "magnolie-organizer/werkzeuge"
        for name in ("notes_candidate", "organizer_release_version"):
            with self.subTest(name=name):
                tool = directory / (name + ".py")
                original = tool.read_bytes()
                tool.unlink()
                try:
                    with self.assertRaisesRegex(RuntimeError, f"Canonical Notes release tool missing or linked: {name}"):
                        self._verify()
                finally:
                    tool.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
