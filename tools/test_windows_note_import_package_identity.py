"""Synthetic #917 package-identity tests; no installer or Windows GUI is run."""

import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import warnings
import zipfile

import windows_note_import_package_identity as identity


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PackageIdentityTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="note-import-917-identity-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.candidate = self.root / "candidate"
        self.installed = self.root / "installed"
        self.candidate.mkdir()
        self.installed.mkdir()
        self.version = "9.8.7"
        self.prefix = f"Magnolie-Organizer-Windows-{self.version}-"
        self.source = self.candidate / (self.prefix + "Source.zip")
        self.payload = self.candidate / (self.prefix + "x64.zip")
        self.installer = self.candidate / (self.prefix + "Setup-x64.exe")
        self.build = self.candidate / (self.installer.name + ".build.json")
        self.record = self.candidate / (self.prefix + "provenance.json")
        self.exe = self.installed / "Magnolie Organizer.exe"
        self.files = {"Magnolie Organizer.exe": b"SYNTHETIC EXE; NEVER EXECUTED",
                      "Magnolie Organizer.dll": b"SYNTHETIC ASSEMBLY; NEVER EXECUTED\0" +
                      "magnolie.note-import-package-check.capability.v1".encode("utf-16le") + b"\0" +
                      "--note-import-package-check".encode("utf-16le") + b"\0NoteImportPackageCheck\0",
                      "web/anwendung.js": b"/* SYNTHETIC PACKAGED WEB */",
                      "web/index.html": b"<html>SYNTHETIC</html>",
                      "Magnolie Organizer.pdb": b"EXCLUDED BY NSIS",
                      "handbuch/index.html": b"OPTIONAL HANDBOOK"}
        with zipfile.ZipFile(self.source, "w") as source:
            source.writestr("SYNTHETIC.txt", "Not a source build or native proof")
        self.installer.write_bytes(b"SYNTHETIC INSTALLER; NEVER EXECUTED")
        self._write_zip()
        for name, contents in self.files.items():
            if name.startswith("handbuch/") or name.lower().endswith(".pdb"):
                continue
            path = self.installed / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
        (self.installed / ".magnolie-installer").write_bytes(b"MagnolieOrganizer.Windows.v1")
        (self.installed / "Magnolie Organizer deinstallieren.exe").write_bytes(b"SYNTHETIC UNINSTALLER")
        self._write_manifests()
        self._seal()
        self.registration = {"hive": "SYNTHETIC TEST; NOT NATIVE",
                             "installLocation": str(self.installed), "displayVersion": self.version, "view": "32"}

    def _write_zip(self, extras=()):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.payload, "w") as archive:
                for name, data in [*self.files.items(), *extras]:
                    archive.writestr(name, data)

    def _write_manifest(self, name, files):
        directories = {str(parent) for file in files for parent in PurePosixPath(file).parents
                       if str(parent) != "."}
        lines = ["F|" + file.replace("/", "\\") for file in sorted(files)]
        lines += ["D|" + directory.replace("/", "\\") for directory in sorted(directories)]
        (self.installed / name).write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-16"))

    def _write_manifests(self, handbook=False):
        core = {name for name in self.files if not name.startswith("handbuch/") and not name.lower().endswith(".pdb")}
        self._write_manifest(".magnolie-core.manifest", core | {
            ".magnolie-core.manifest", ".magnolie-installer", "Magnolie Organizer deinstallieren.exe"})
        if handbook:
            self._write_manifest(".magnolie-handbook.manifest",
                                 {name for name in self.files if name.startswith("handbuch/")} |
                                 {".magnolie-handbook.manifest"})

    def _seal(self, build=None):
        if build is None:
            build = {"schema": "magnolie-installer-build-v1", "artifact": self.installer.name,
                     "bytes": self.installer.stat().st_size, "sha256": sha(self.installer)}
        self.build.write_text(json.dumps(build), encoding="utf-8")
        self.record.write_text(json.dumps({"schema": "magnolie-windows-candidate-v1", "version": self.version,
                                          "artifacts": {path.name: sha(path) for path in
                                                        (self.source, self.payload, self.installer, self.build)}}), encoding="utf-8")
        self.pin = sha(self.record)

    def _verify(self):
        with mock.patch.object(identity, "read_registration", return_value=self.registration):
            return identity.verify_package(self.record, self.pin, self.exe)

    def test_exact_pinned_candidate_matches_installed_bytes_without_writing(self):
        before = {path.relative_to(self.root): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        result = self._verify()
        self.assertEqual(result["candidateSha256"], self.pin)
        self.assertEqual(result["executableSha256"], sha(self.exe))
        self.assertEqual(result["installerSha256"], sha(self.installer))
        self.assertEqual(result["sourceArchiveSha256"], sha(self.source))
        self.assertEqual(result["payloadZipSha256"], sha(self.payload))
        self.assertEqual(result["assemblySha256"], sha(self.installed / "Magnolie Organizer.dll"))
        self.assertEqual(result["webSha256"], sha(self.installed / "web/anwendung.js"))
        self.assertFalse(result["nativeAcceptance"])
        self.assertFalse(result["authenticodeAssessed"])
        self.assertEqual(result["nativeCheckCapability"], "magnolie.note-import-package-check.capability.v1")
        self.assertEqual(len(result["payloadFiles"]), 4)
        self.assertFalse(result["installation"]["handbookInstalled"])
        self.assertEqual(before, {path.relative_to(self.root): path.read_bytes()
                                  for path in self.root.rglob("*") if path.is_file()})

    def test_optional_handbook_is_checked_completely_when_installed(self):
        (self.installed / "handbuch").mkdir()
        (self.installed / "handbuch/index.html").write_bytes(self.files["handbuch/index.html"])
        self._write_manifests(handbook=True)
        result = self._verify()
        self.assertTrue(result["installation"]["handbookInstalled"])
        self.assertIn("handbuch/index.html", result["payloadFiles"])
        (self.installed / "handbuch/index.html").write_bytes(b"STALE HANDBOOK")
        with self.assertRaisesRegex(identity.PackageIdentityError, "Installed payload differs"):
            self._verify()

    def test_pdb_excluded_and_unknown_user_file_preserved(self):
        personal = self.installed / "notes-from-user.txt"
        personal.write_text("retain", encoding="utf-8")
        result = self._verify()
        self.assertNotIn("Magnolie Organizer.pdb", result["payloadFiles"])
        self.assertNotIn("notes-from-user.txt", result["payloadFiles"])
        self.assertEqual(personal.read_text(encoding="utf-8"), "retain")

    def test_candidate_pin_must_be_explicit_and_exact(self):
        for pin in (None, "", "g" * 64, "A" * 64, "0" * 64, self.pin + "\n"):
            with self.subTest(pin=pin), self.assertRaises(identity.PackageIdentityError):
                identity.verify_package(self.record, pin, self.exe)

    def test_each_of_four_artifacts_is_hash_bound(self):
        for path in (self.source, self.payload, self.installer, self.build):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"CHANGED")
                with self.assertRaisesRegex(identity.PackageIdentityError, "Candidate artifact SHA-256 mismatch"):
                    self._verify()
                path.write_bytes(original)

    def test_installed_same_version_with_different_bytes_is_rejected(self):
        for name in ("Magnolie Organizer.exe", "Magnolie Organizer.dll", "web/anwendung.js"):
            with self.subTest(name=name):
                path = self.installed / name
                original = path.read_bytes()
                path.write_bytes(b"OTHER BUILD WITH SAME VERSION")
                with self.assertRaisesRegex(identity.PackageIdentityError, "Installed payload differs"):
                    self._verify()
                path.write_bytes(original)

    def test_missing_installed_file_is_rejected(self):
        (self.installed / "web/index.html").unlink()
        with self.assertRaises(identity.PackageIdentityError):
            self._verify()

    def test_old_bound_package_cannot_be_returned_for_launch(self):
        # All candidate/install hashes match. The unsupported CLI must still be
        # rejected before the runner could launch an older normal user startup.
        self.files["Magnolie Organizer.dll"] = b"SYNTHETIC OLD ASSEMBLY; NO ISOLATED CHECK ENTRY"
        (self.installed / "Magnolie Organizer.dll").write_bytes(self.files["Magnolie Organizer.dll"])
        self._write_zip()
        self._seal()
        with self.assertRaisesRegex(identity.PackageIdentityError, "lacks the native note-import check capability"):
            self._verify()

    def test_each_capability_marker_is_required_inside_bound_assembly(self):
        original = self.files["Magnolie Organizer.dll"]
        markers = ("magnolie.note-import-package-check.capability.v1".encode("utf-16le"),
                   "--note-import-package-check".encode("utf-16le"), b"NoteImportPackageCheck")
        for marker in markers:
            with self.subTest(marker=marker):
                self.files["Magnolie Organizer.dll"] = original.replace(marker, b"OMITTED")
                (self.installed / "Magnolie Organizer.dll").write_bytes(self.files["Magnolie Organizer.dll"])
                # A text sidecar cannot supply missing code/metadata capability.
                (self.installed / "check-capability.txt").write_bytes(b"\0".join(markers))
                self._write_zip()
                self._seal()
                with self.assertRaisesRegex(identity.PackageIdentityError, "lacks the native note-import check capability"):
                    self._verify()

    def test_marker_is_not_optional_and_legacy_marker_does_not_claim_current_install(self):
        marker = self.installed / ".magnolie-installer"
        for value in (b"", b"2.0.0", b"MagnolieOrganizer.Windows.v1\r\n", b"OTHER"):
            with self.subTest(value=value):
                marker.write_bytes(value)
                with self.assertRaisesRegex(identity.PackageIdentityError, "installer marker"):
                    self._verify()
        marker.unlink()
        with self.assertRaises(identity.PackageIdentityError):
            self._verify()

    def test_build_record_must_identify_exact_installer(self):
        original = json.loads(self.build.read_text(encoding="utf-8"))
        for key, value in (("schema", "old"), ("artifact", "other.exe"), ("bytes", True),
                           ("bytes", original["bytes"] + 1), ("sha256", "0" * 64)):
            with self.subTest(key=key, value=value):
                changed = dict(original, **{key: value})
                self._seal(build=changed)
                with self.assertRaisesRegex(identity.PackageIdentityError, "Installer build record"):
                    self._verify()

    def test_candidate_missing_extra_or_aliased_artifact_is_rejected(self):
        original = json.loads(self.record.read_text(encoding="utf-8"))
        variants = []
        missing = copy.deepcopy(original)
        del missing["artifacts"][self.source.name]
        variants.append(missing)
        extra = copy.deepcopy(original)
        extra["artifacts"]["other.exe"] = "0" * 64
        variants.append(extra)
        alias = copy.deepcopy(original)
        alias["artifacts"]["../" + self.source.name] = alias["artifacts"].pop(self.source.name)
        variants.append(alias)
        for item in variants:
            with self.subTest(artifacts=item["artifacts"]):
                self.record.write_text(json.dumps(item), encoding="utf-8")
                self.pin = sha(self.record)
                with self.assertRaisesRegex(identity.PackageIdentityError, "four canonical artifacts"):
                    self._verify()

    def test_duplicate_json_keys_are_rejected(self):
        self.record.write_text('{"schema":"magnolie-windows-candidate-v1","schema":"other"}', encoding="utf-8")
        self.pin = sha(self.record)
        with self.assertRaisesRegex(identity.PackageIdentityError, "Duplicate JSON key"):
            self._verify()

    def test_corrupt_zip_is_rejected_even_when_candidate_hash_is_updated(self):
        self.payload.write_bytes(b"not a zip")
        self._seal()
        with self.assertRaisesRegex(identity.PackageIdentityError, "payload ZIP"):
            self._verify()

    def test_zip_duplicate_and_case_alias_are_rejected(self):
        for name in ("Magnolie Organizer.exe", "MAGNOLIE ORGANIZER.EXE"):
            with self.subTest(name=name):
                self._write_zip([(name, b"DUPLICATE")])
                self._seal()
                with self.assertRaisesRegex(identity.PackageIdentityError, "Duplicate/case-colliding"):
                    self._verify()

    def test_zip_paths_cannot_alias_outside_or_within_windows_payload(self):
        for name in ("../outside", "/absolute", "C:/absolute", "web\\alias.js", "web/./alias.js",
                     "web//alias.js", "web/../alias.js", "web/file.js:stream", "web/file.js.",
                     "web/file.js ", "web/CON.txt", "web/LPT1", "web/bad\nname"):
            with self.subTest(name=name):
                self._write_zip([(name, b"INVALID")])
                self._seal()
                with self.assertRaisesRegex(identity.PackageIdentityError, "ZIP path"):
                    self._verify()

    def test_zip_symlink_and_file_directory_conflict_are_rejected(self):
        link = zipfile.ZipInfo("web/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self._write_zip([(link, b"outside")])
        self._seal()
        with self.assertRaisesRegex(identity.PackageIdentityError, "special ZIP member"):
            self._verify()
        self._write_zip([("web", b"NOT A DIRECTORY")])
        self._seal()
        with self.assertRaisesRegex(identity.PackageIdentityError, "file/directory collision"):
            self._verify()

    def test_zip_must_contain_all_three_identity_files(self):
        del self.files["web/anwendung.js"]
        self._write_zip()
        self._seal()
        with self.assertRaisesRegex(identity.PackageIdentityError, "Required installed program files"):
            self._verify()

    @unittest.skipIf(os.name == "nt", "symlink creation may require Windows privilege")
    def test_symlinked_installed_file_or_parent_is_rejected(self):
        original = self.exe.read_bytes()
        external = self.root / "external.exe"
        external.write_bytes(original)
        self.exe.unlink()
        self.exe.symlink_to(external)
        with self.assertRaisesRegex(identity.PackageIdentityError, "Linked/reparse path"):
            self._verify()
        self.exe.unlink()
        self.exe.write_bytes(original)
        alias = self.root / "alias"
        alias.symlink_to(self.installed, target_is_directory=True)
        with self.assertRaisesRegex(identity.PackageIdentityError, "Linked/reparse path"):
            identity.verify_package(self.record, self.pin, alias / self.exe.name)

    @unittest.skipIf(os.name == "nt", "symlink creation may require Windows privilege")
    def test_dangling_optional_handbook_link_is_not_treated_as_absent(self):
        (self.installed / "handbuch").symlink_to(self.root / "missing", target_is_directory=True)
        with self.assertRaisesRegex(identity.PackageIdentityError, "Linked/reparse path"):
            self._verify()

    def test_installed_ownership_manifest_must_match_candidate_files(self):
        manifest = self.installed / ".magnolie-core.manifest"
        text = manifest.read_text(encoding="utf-16")
        manifest.write_text(text.replace("F|web\\anwendung.js", "F|web\\old.js"), encoding="utf-16")
        with self.assertRaisesRegex(identity.PackageIdentityError, "ownership manifest differs"):
            self._verify()

    def test_registration_change_during_inspection_is_rejected(self):
        changed = dict(self.registration, displayVersion="9.8.6")
        with mock.patch.object(identity, "read_registration", side_effect=[self.registration, changed]):
            with self.assertRaisesRegex(identity.PackageIdentityError, "identity changed"):
                identity.verify_package(self.record, self.pin, self.exe)

    def test_candidate_changed_during_payload_inspection_is_rejected(self):
        original = identity._payload_hashes

        def mutate(path):
            result = original(path)
            self.installer.write_bytes(b"REPLACED DURING INSPECTION")
            return result

        with mock.patch.object(identity, "_payload_hashes", side_effect=mutate):
            with self.assertRaisesRegex(identity.PackageIdentityError, "Candidate changed"):
                self._verify()

    @unittest.skipIf(os.name == "nt", "native Windows registration is deliberately not accessed by host tests")
    def test_non_windows_cannot_report_installed_acceptance(self):
        with self.assertRaises(identity.PackageIdentityBlocked):
            identity.verify_package(self.record, self.pin, self.exe)

    def test_native_registry_contract_requires_both_paths_and_exact_version(self):
        values = {"app": {"InstallLocation": str(self.installed)},
                  "uninstall": {"InstallLocation": str(self.installed), "DisplayVersion": self.version}}

        class FakeKey:
            def __init__(self, path):
                self.values = values["uninstall" if "Uninstall" in path else "app"]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        fake = SimpleNamespace(KEY_READ=1, KEY_WOW64_32KEY=2, HKEY_CURRENT_USER=3, REG_SZ=4,
                               OpenKey=lambda hive, key, reserved, access: FakeKey(key),
                               QueryValueEx=lambda key, name: (key.values[name], 4))
        with mock.patch.object(identity, "os", SimpleNamespace(name="nt", path=os.path)), \
                mock.patch.dict("sys.modules", winreg=fake):
            result = identity.read_registration(self.installed, self.version)
            self.assertEqual(result["view"], "32")
            for section, key, value in (("app", "InstallLocation", str(self.root / "other")),
                                        ("uninstall", "InstallLocation", str(self.root / "other")),
                                        ("uninstall", "DisplayVersion", "9.8.6")):
                with self.subTest(section=section, key=key):
                    original = values[section][key]
                    values[section][key] = value
                    with self.assertRaises(identity.PackageIdentityError):
                        identity.read_registration(self.installed, self.version)
                    values[section][key] = original


if __name__ == "__main__":
    unittest.main()
