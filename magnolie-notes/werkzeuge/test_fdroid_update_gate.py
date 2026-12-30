#!/usr/bin/env python3
"""Exercise the Notes gate with the real fdroidserver CLI and private Git tags.

Run with the Python from the fdroidserver environment; missing fdroidserver is
a test setup failure, never an apparent pass. Optional signed-APK checks use
MAGNOLIE_TEST_FDROID_APK and MAGNOLIE_TEST_APKSIGNER. No APK is built or installed,
and no source/metadata fixture is pushed to a remote service.
"""
from __future__ import annotations

from contextlib import redirect_stdout, redirect_stderr
import copy
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import fdroid_update_gate as gate


FDROID = Path(sys.executable).with_name("fdroid")
VERSION = gate.Version("1.0.22", 22)
REFERENCE_TEMPLATE = "https://example.invalid/notes/%v/Magnolie-Notes-%v.apk"


def setUpModule():
    if not FDROID.is_file():
        raise RuntimeError("Run these tests with the Python from the fdroidserver virtual environment")
    result = subprocess.run([str(FDROID), "--version"], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError("Real fdroid CLI is unavailable: " + result.stderr)
    print("Real F-Droid CLI:", result.stdout.strip(), flush=True)


def gradle(version=VERSION, app_id=gate.APP_ID):
    return f'''plugins {{ id("com.android.application") }}
android {{
    namespace = "{app_id}"
    defaultConfig {{
        applicationId = "{app_id}"
        versionCode = {version.code}
        versionName = "{version.name}"
        minSdk = 26
        targetSdk = 35
    }}
}}
'''


def metadata():
    return {
        "Categories": ["Writing"],
        "License": "GPL-3.0-or-later",
        "SourceCode": "https://github.com/maik3531/Magnolie-Organizer",
        "IssueTracker": "https://github.com/maik3531/Magnolie-Organizer/issues",
        "AutoName": "Magnolie Notes",
        "Summary": "Private notes and tasks",
        "Description": "Local notes and task management",
        "RepoType": "git",
        "Repo": gate.SOURCE_URL,
        "Binaries": REFERENCE_TEMPLATE,
        "Builds": [{"versionName": "1.0.21", "versionCode": 21,
                    "commit": "notes-v1.0.21", "subdir": "magnolie-notes/app", "gradle": ["yes"]}],
        "AllowedAPKSigningKeys": [gate.SIGNER],
        "AutoUpdateMode": "Version",
        "UpdateCheckMode": r"Tags ^notes-v[0-9]+\.[0-9]+\.[0-9]+$",
        "CurrentVersion": "1.0.21",
        "CurrentVersionCode": 21,
    }


def snapshot(path):
    return {str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in path.rglob("*") if p.is_file() and ".git" not in p.relative_to(path).parts}


class Fixture:
    """Independent original inputs, and the disposable copies that the gate owns."""
    def __init__(self, case, data=None):
        self.temporary = tempfile.TemporaryDirectory(prefix="notes-fdroid-test-")
        case.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.original_source = self.root / "original-source"
        self.original_source.mkdir()
        self.inputs = self.root / "input-fdroiddata"
        (self.inputs / "metadata").mkdir(parents=True)
        (self.inputs / "config").mkdir()
        self.logs = self.root / "evidence"
        self.logs.mkdir()
        self.runner = gate.Runner(self.logs, timeout=60)
        if os.environ.get("MAGNOLIE_TEST_FDROID_EVIDENCE"):
            evidence = Path(os.environ["MAGNOLIE_TEST_FDROID_EVIDENCE"]) / case.id().split(".")[-1]
            def retain_evidence():
                evidence.mkdir(parents=True, exist_ok=True)
                for path in self.logs.iterdir():
                    if path.is_file():
                        shutil.copyfile(path, evidence / path.name)
                (evidence / "commands.json").write_text(json.dumps(self.runner.commands, indent=2) + "\n")
            case.addCleanup(retain_evidence)
        self.env = dict(gate.clean_git_environment(), GIT_AUTHOR_NAME="Notes test fixture",
                        GIT_AUTHOR_EMAIL="notes-fixture@example.invalid",
                        GIT_COMMITTER_NAME="Notes test fixture",
                        GIT_COMMITTER_EMAIL="notes-fixture@example.invalid",
                        GIT_AUTHOR_DATE="1700000000 +0000", GIT_COMMITTER_DATE="1700000000 +0000")
        self.git(self.original_source, "init", "-q", "-b", "main")
        app = self.original_source / "magnolie-notes/app"
        (app / "src/main").mkdir(parents=True)
        (app / "src/main/AndroidManifest.xml").write_text(
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
            f'package="{gate.APP_ID}"><application android:label="Magnolie Notes" /></manifest>\n',
            encoding="utf-8")
        (self.original_source / gate.GRADLE).write_text(gradle(gate.Version("1.0.21", 21)), encoding="utf-8")
        self.git(self.original_source, "add", ".")
        self.git(self.original_source, "-c", "commit.gpgsign=false", "commit", "-qm", "Private predecessor fixture")
        self.git(self.original_source, "tag", "notes-v1.0.21")
        (self.original_source / gate.GRADLE).write_text(gradle(), encoding="utf-8")
        self.env.update(GIT_AUTHOR_DATE="1700000010 +0000", GIT_COMMITTER_DATE="1700000010 +0000")
        self.git(self.original_source, "add", ".")
        self.git(self.original_source, "-c", "commit.gpgsign=false", "commit", "-qm", "Private current fixture")
        self.git(self.original_source, "tag", VERSION.tag)
        self.commit = self.git(self.original_source, "rev-parse", "HEAD")
        self.source = self.root / "disposable-source"
        self.git(self.root, "clone", "--quiet", "--no-hardlinks", "--depth", "1", "--single-branch",
                 "--branch", VERSION.tag, self.original_source.as_uri(), str(self.source))
        self.git(self.source, "remote", "remove", "origin")
        self.git(self.source, "checkout", "-qb", "notes-fdroid-probe")
        self.original_metadata = self.inputs / "metadata" / (gate.APP_ID + ".yml")
        gate.write_yaml(self.original_metadata, data if data is not None else metadata())
        (self.inputs / "config/categories.yml").write_text("Writing:\n  name: Writing\n", encoding="utf-8")
        # Deliberately private configuration must never enter the isolated copy.
        (self.inputs / "config.py").write_text("raise RuntimeError('Private config must not execute')\n", encoding="utf-8")
        self.directory = self.root / "disposable-fdroiddata"
        self.input_hashes = gate.copy_fdroid_inputs(self.inputs, self.directory)
        self.metadata_file = self.directory / "metadata" / (gate.APP_ID + ".yml")
        self.original_snapshots = (snapshot(self.original_source), snapshot(self.inputs),
                                   self.git(self.original_source, "show-ref"))

    def git(self, cwd, *args):
        result = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-C", str(cwd), *args],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, timeout=30)
        if result.returncode:
            raise RuntimeError(result.stderr)
        return result.stdout.strip()

    def check_once(self, label):
        environment = dict(self.runner.environment, GIT_CONFIG_COUNT="1",
                           GIT_CONFIG_KEY_0="url." + self.source.as_uri() + ".insteadOf",
                           GIT_CONFIG_VALUE_0=gate.SOURCE_URL)
        result = self.runner.run([FDROID, "checkupdates", "--auto", "--allow-dirty", gate.APP_ID],
                                 self.directory, label, env=environment)
        return result, gate.read_yaml(self.metadata_file)

    def assert_originals_unchanged(self, case):
        case.assertEqual(self.original_snapshots,
                         (snapshot(self.original_source), snapshot(self.inputs),
                          self.git(self.original_source, "show-ref")))
        case.assertFalse((self.directory / "config.py").exists())


class RealFDroidTests(unittest.TestCase):
    def test_config_icons_and_translations_survive_copy_and_real_lint(self):
        from PIL import Image
        fixture = Fixture(self)
        config = fixture.inputs / "config"
        image = config / "ic_antifeature_ads.png"
        Image.new("RGBA", (8, 8), (20, 40, 80, 255)).save(image)
        (config / "antiFeatures.yml").write_text(
            "Ads:\n  name: Ads\n  description: This fixture category describes advertising\n"
            "  icon: ic_antifeature_ads.png\n", encoding="utf-8")
        (config / "de").mkdir()
        (config / "de/categories.yml").write_text("Writing:\n  name: Schreiben\n", encoding="utf-8")
        (config / "not-data.py").write_text("raise RuntimeError('Do not copy executable config')\n", encoding="utf-8")
        before = snapshot(fixture.inputs)
        destination = fixture.root / "fdroiddata-with-icons"
        copied = gate.copy_fdroid_inputs(fixture.inputs, destination)
        for relative in ("config/ic_antifeature_ads.png", "config/antiFeatures.yml", "config/de/categories.yml"):
            self.assertIn(relative, copied)
            self.assertEqual((fixture.inputs / relative).read_bytes(), (destination / relative).read_bytes())
            self.assertEqual(copied[relative], gate.sha256(destination / relative))
        self.assertFalse((destination / "config.py").exists())
        self.assertFalse((destination / "config/not-data.py").exists())
        fixture.runner.run([FDROID, "lint", gate.APP_ID], destination, "lint-icon-config")
        self.assertEqual((destination / "repo/icons/ic_antifeature_ads.png").read_bytes(), image.read_bytes())
        self.assertEqual(before, snapshot(fixture.inputs))

    def test_current_next_repeat_desktop_codes_and_missing_tag(self):
        with mock.patch.dict(os.environ, {"LANGUAGE": "de_DE"}):
            fixture = Fixture(self)
        # clone_release_source keeps checked historical tags. The no-Notes-tag
        # probe must remove those private refs too, not only current and next.
        fixture.git(fixture.source, "fetch", "--depth", "1", fixture.original_source.as_uri(),
                    "refs/tags/notes-v1.0.21:refs/tags/notes-v1.0.21")
        gate.validate_metadata(gate.read_yaml(fixture.metadata_file), VERSION)
        report = gate.run_update_probes(fixture.runner, fixture.source, fixture.directory,
                                        FDROID, VERSION, fixture.commit)
        self.assertEqual(report["current"]["commit"], fixture.commit)
        self.assertEqual(report["current"]["versionCode"], 22)
        self.assertEqual(report["next"]["versionCode"], 23)
        self.assertIn("/1.0.22/", report["current"]["reference"])
        self.assertIn("/1.0.23/", report["next"]["reference"])
        self.assertNotEqual(report["current"]["reference"], report["next"]["reference"])
        self.assertEqual(report["checks"], ["current", "lint-current", "desktop-tag", "next",
                                           "lint-next", "repeat", "equal-code", "lower-code",
                                           "missing-notes-tag"])
        final = gate.read_yaml(fixture.metadata_file)
        self.assertEqual([build["versionCode"] for build in final["Builds"]], [21, 22, 23])
        for label in ("current", "desktop-tag", "next", "repeat", "non-increasing-23",
                      "non-increasing-22", "missing-notes-tag"):
            self.assertTrue((fixture.logs / (label + ".log")).is_file(), label)
            self.assertTrue((fixture.logs / (label + ".yml")).is_file(), label)
        missing = next(c for c in fixture.runner.commands if c["step"] == "missing-notes-tag")
        self.assertNotEqual(missing["returncode"], 0)
        steps = [command["step"] for command in fixture.runner.commands]
        self.assertEqual(len(steps), len(set(steps)), "Every executed command needs its own retained log")
        fixture.assert_originals_unchanged(self)

    def test_none_returns_success_but_gate_requires_generated_build(self):
        data = metadata()
        data["AutoUpdateMode"] = "None"
        fixture = Fixture(self, data)
        result, after = fixture.check_once("none-real-cli")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(after["CurrentVersionCode"], 22)
        self.assertEqual([build["versionCode"] for build in after["Builds"]], [21])
        with self.assertRaisesRegex(gate.GateError, "exactly 2 build entries"):
            gate.assert_result(fixture.runner, fixture.source, data, after, VERSION,
                               fixture.commit, 2, "none-result")
        with self.assertRaisesRegex(gate.GateError, "AutoUpdateMode"):
            gate.validate_metadata(data, VERSION)
        fixture.assert_originals_unchanged(self)

    def test_fixed_binary_is_inherited_and_masks_global_template(self):
        data = metadata()
        fixed_url = "https://example.invalid/notes/1.0.22/Magnolie-Notes-1.0.22.apk"
        data["Builds"][-1]["binary"] = fixed_url
        fixture = Fixture(self, data)
        with self.assertRaisesRegex(gate.GateError, "fixed per-build URL masks Binaries"):
            gate.run_update_probes(fixture.runner, fixture.source, fixture.directory,
                                   FDROID, VERSION, fixture.commit)
        following = gate.read_yaml(fixture.logs / "next.yml")
        self.assertEqual(following["Builds"][-1]["versionCode"], 23)
        self.assertEqual(following["Builds"][-1]["binary"], fixed_url)
        self.assertEqual(gate.effective_reference(following, following["Builds"][-1]),
                         (fixed_url, fixed_url))
        fixture.assert_originals_unchanged(self)

    def test_missing_signed_reference_is_rejected_after_real_detection(self):
        data = metadata()
        del data["Binaries"]
        fixture = Fixture(self, data)
        with self.assertRaisesRegex(gate.GateError, "Signed reference URL is missing"):
            gate.run_update_probes(fixture.runner, fixture.source, fixture.directory,
                                   FDROID, VERSION, fixture.commit)
        current = gate.read_yaml(fixture.logs / "current.yml")
        self.assertEqual(current["Builds"][-1]["versionCode"], 22)
        self.assertNotIn("binary", current["Builds"][-1])
        self.assertNotIn("Binaries", current)
        fixture.assert_originals_unchanged(self)

    def test_generated_build_is_bound_to_expected_source_commit(self):
        fixture = Fixture(self)
        _, after = fixture.check_once("actual-source")
        with self.assertRaisesRegex(gate.GateError, "expected source commit"):
            gate.assert_result(fixture.runner, fixture.source, metadata(), after,
                               VERSION, "0" * 40, 2, "wrong-source")
        fixture.assert_originals_unchanged(self)

    def test_lightweight_and_annotated_public_tag_records(self):
        fixture = Fixture(self)
        annotated = "notes-v1.0.24"
        fixture.git(fixture.original_source, "-c", "tag.gpgsign=false", "tag", "-a", annotated,
                    "-m", "Private annotated tag")
        listing = fixture.git(fixture.root, "ls-remote", "--tags", fixture.original_source.as_uri())
        self.assertEqual(gate.public_tag_commit(listing, VERSION.tag), fixture.commit)
        self.assertEqual(gate.public_tag_commit(listing, annotated), fixture.commit)
        raw_tag = fixture.git(fixture.original_source, "rev-parse", "refs/tags/" + annotated)
        self.assertNotEqual(raw_tag, fixture.commit)
        self.assertIn("refs/tags/" + annotated + "^{}", listing)
        with self.assertRaisesRegex(gate.GateError, "missing"):
            gate.public_tag_commit(listing, "notes-v9.9.9")

    def local_public_transport(self, fixture):
        # Exercise the actual ls-remote/clone/fetch operations against a local
        # fixture. This is not a claimed observation of the public GitHub repo.
        fixture.runner.environment.update(
            GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="url." + fixture.original_source.as_uri() + ".insteadOf",
            GIT_CONFIG_VALUE_0=gate.SOURCE_URL)
        work = fixture.root / "public-transport-fixture"
        work.mkdir()
        return work

    def test_public_clone_validates_all_predecessor_codes_in_local_transport(self):
        fixture = Fixture(self)
        work = self.local_public_transport(fixture)
        source, history, refs = gate.clone_release_source(fixture.runner, work, VERSION.tag, fixture.commit)
        self.assertEqual(gate.source_version((source / gate.GRADLE).read_text()), VERSION)
        self.assertEqual([(item["tag"], item["versionCode"]) for item in history], [("notes-v1.0.21", 21)])
        self.assertEqual(fixture.git(source, "branch", "--show-current"), "notes-fdroid-probe")
        self.assertEqual(fixture.git(source, "remote"), "")
        self.assertIn(f"{fixture.commit}\trefs/tags/{VERSION.tag}", refs)
        fixture.assert_originals_unchanged(self)

    def test_published_code22_rejects_candidate_name23_with_code22(self):
        fixture = Fixture(self)
        path = fixture.original_source / gate.GRADLE
        path.write_text(gradle(gate.Version("1.0.23", 22)), encoding="utf-8")
        fixture.git(fixture.original_source, "add", ".")
        fixture.git(fixture.original_source, "-c", "commit.gpgsign=false", "commit", "-qm", "Non-increasing candidate")
        fixture.git(fixture.original_source, "tag", "notes-v1.0.23")
        candidate = fixture.git(fixture.original_source, "rev-parse", "HEAD")
        before = (snapshot(fixture.original_source), fixture.git(fixture.original_source, "show-ref"))
        work = self.local_public_transport(fixture)
        with self.assertRaisesRegex(gate.GateError, "every already published Notes versionCode"):
            gate.clone_release_source(fixture.runner, work, "notes-v1.0.23", candidate)
        self.assertEqual(before, (snapshot(fixture.original_source),
                                  fixture.git(fixture.original_source, "show-ref")))

    def test_wrong_expected_source_commit_rejected_before_clone(self):
        fixture = Fixture(self)
        work = self.local_public_transport(fixture)
        with self.assertRaisesRegex(gate.GateError, "tag/commit binding differs"):
            gate.clone_release_source(fixture.runner, work, VERSION.tag, "0" * 40)
        self.assertFalse((work / "source").exists())
        fixture.assert_originals_unchanged(self)

    def test_pre_tag_checks_committed_scandelete_and_generates_current_and_next(self):
        data = metadata()
        data["Builds"][-1]["scandelete"] = ["[Mm]agnolie-[Oo]rganizer-mac[Oo][Ss]*/verification/archive.gz"]
        fixture = Fixture(self, data)
        work = self.local_public_transport(fixture)
        with self.assertRaisesRegex(gate.GateError, "already public"):
            gate.clone_release_source(fixture.runner, work, VERSION.tag, fixture.commit,
                                      candidate_repo=fixture.original_source)
        version = VERSION.next()
        path = fixture.original_source / gate.GRADLE
        path.write_text(gradle(version), encoding="utf-8")
        archive = fixture.original_source / "magnolie-organizer-macos/verification/archive.gz"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"synthetic archive path")
        fixture.git(fixture.original_source, "add", ".")
        fixture.git(fixture.original_source, "-c", "commit.gpgsign=false", "commit", "-qm", "Untagged release")
        commit = fixture.git(fixture.original_source, "rev-parse", "HEAD")
        path.write_text(gradle(version.next()), encoding="utf-8")  # Dirty bytes must not enter the proof.
        refs = fixture.git(fixture.original_source, "show-ref")
        source, history, _ = gate.clone_release_source(fixture.runner, work, version.tag, commit,
                                                        candidate_repo=fixture.original_source)
        self.assertEqual(gate.source_version((source / gate.GRADLE).read_text()), version)
        self.assertEqual([item["versionCode"] for item in history], [21, 22])
        with self.assertRaisesRegex(gate.GateError, "scandelete no longer matches"):
            gate.check_scandelete(source, {"scandelete": ["Magnolie-Organizer-macOS-Beta/verification/archive.gz"]})
        report = gate.run_update_probes(fixture.runner, source, fixture.directory, FDROID, version, commit)
        self.assertEqual(report["current"]["commit"], commit)
        self.assertEqual(report["current"]["versionCode"], 23)
        self.assertEqual(report["next"]["versionCode"], 24)
        self.assertIn("/1.0.23/", report["current"]["reference"])
        self.assertIn("/1.0.24/", report["next"]["reference"])
        self.assertEqual(refs, fixture.git(fixture.original_source, "show-ref"))
        self.assertEqual(gate.source_version(path.read_text()), version.next())

    def test_pre_tag_skips_private_codes_and_drops_historical_binary_override(self):
        data = metadata()
        fixed = REFERENCE_TEMPLATE.replace("%v", VERSION.name)
        old = dict(data["Builds"][-1], versionName=VERSION.name, versionCode=VERSION.code,
                   commit=VERSION.tag, binary=fixed)
        data["Builds"].append(old)
        data.update(CurrentVersion=VERSION.name, CurrentVersionCode=VERSION.code)
        fixture = Fixture(self, data)
        work = self.local_public_transport(fixture)
        version = gate.Version("1.0.23", 25)
        (fixture.original_source / gate.GRADLE).write_text(gradle(version), encoding="utf-8")
        archive = fixture.original_source / "magnolie-organizer-macos/verification/archive.gz"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"synthetic archive path")
        fixture.git(fixture.original_source, "add", ".")
        fixture.git(fixture.original_source, "-c", "commit.gpgsign=false", "commit", "-qm", "Untagged release")
        commit = fixture.git(fixture.original_source, "rev-parse", "HEAD")
        refs = fixture.git(fixture.original_source, "show-ref")
        self.assertNotIn(version.tag, refs)
        source, history, _ = gate.clone_release_source(fixture.runner, work, version.tag, commit,
                                                        candidate_repo=fixture.original_source)
        self.assertEqual([item["versionCode"] for item in history], [21, 22])
        # Older builds must retain their exact references. The new recipe must
        # not inherit the historical binary override even when codes jump.
        current = dict(data["Builds"][0], versionName=version.name, versionCode=version.code,
                       commit=commit, gradleprops=["magnolieFdroid=true"],
                       scandelete=["[Mm]agnolie-[Oo]rganizer-mac[Oo][Ss]*/verification/archive.gz"])
        data["Builds"].append(current)
        data.update(CurrentVersion=version.name, CurrentVersionCode=version.code)
        gate.write_yaml(fixture.metadata_file, data)
        gate.validate_metadata(gate.read_yaml(fixture.metadata_file), version)
        report = gate.run_update_probes(fixture.runner, source, fixture.directory, FDROID, version, commit)
        self.assertEqual(len(report["checks"]), 9)
        self.assertEqual(report["current"]["commit"], commit)
        for key, expected, codes in (("current", version, [21, 22, 25]), ("next", version.next(), [21, 22, 25, 26])):
            generated = gate.read_yaml(fixture.logs / (key + ".yml"))
            builds = generated["Builds"]
            self.assertEqual([b["versionCode"] for b in builds], codes)
            self.assertEqual(builds[:3], data["Builds"])
            self.assertEqual(builds[1]["binary"], fixed)
            self.assertNotIn("binary", builds[-1])
            self.assertEqual(builds[-1]["gradleprops"], current["gradleprops"])
            self.assertEqual(builds[-1]["scandelete"], current["scandelete"])
            self.assertEqual(report[key]["reference"], REFERENCE_TEMPLATE.replace("%v", expected.name))
            self.assertEqual(report[key]["versionCode"], expected.code)
        self.assertEqual(fixture.git(fixture.original_source, "show-ref"), refs)
        self.assertEqual(gate.read_yaml(fixture.original_metadata)["Builds"], data["Builds"][:2])
        print("RECIPE1326 synthetic 21,22,25 -> 26; 9 checks; no signed APK or public tag")

    def test_release_gate_rechecks_public_notes_refs_after_reference_verification(self):
        blob = b"Synthetic fixture for the reference verification boundary"
        checksum = hashlib.sha256(blob).hexdigest()
        # Recipe generation is exercised separately. Use the actual Git
        # transport and CLI orchestration here, with a controlled late change.
        probes = {"current": {"reference": REFERENCE_TEMPLATE.replace("%v", VERSION.name)}}
        for mode, changed in (("public-tag", False), ("public-tag", True), ("pre-tag", True)):
            with self.subTest(mode=mode, changed=changed):
                fixture = Fixture(self)
                self.local_public_transport(fixture)
                output = fixture.root / "gate-output"
                args = ["--fdroiddata", str(fixture.inputs), "--tag", VERSION.tag, "--commit", fixture.commit,
                        "--approved-apk-sha256", checksum, "--output", str(output), "--apksigner", "unused-fixture"]
                if mode == "pre-tag":
                    fixture.git(fixture.original_source, "tag", "--delete", VERSION.tag)
                    args += ["--candidate-repo", str(fixture.source)]
                previous = fixture.git(fixture.original_source, "show-ref")

                def verify_reference(runner, apk, version, apksigner, *, approved_sha256):
                    self.assertEqual(gate.sha256(apk), approved_sha256)
                    if changed:
                        added = VERSION.tag if mode == "pre-tag" else VERSION.next().tag
                        fixture.git(fixture.original_source, "tag", added)
                    return {"sha256": approved_sha256}

                with mock.patch.object(gate, "clean_git_environment", return_value=fixture.runner.environment), \
                     mock.patch.object(gate, "run_update_probes", return_value=probes), \
                     mock.patch.object(gate, "download_reference", side_effect=lambda url, apk: apk.write_bytes(blob)), \
                     mock.patch.object(gate, "verify_reference", side_effect=verify_reference) as verify:
                    # A mocked signature check must not look like release evidence in CI.
                    stdout, stderr = StringIO(), StringIO()
                    with redirect_stdout(stdout), redirect_stderr(stderr):
                        status = gate.main(args)
                    self.assertEqual(status, int(changed), stderr.getvalue())
                    self.assertEqual("signed reference passed" in stdout.getvalue(), not changed)
                    self.assertEqual("Public Notes tags changed" in stderr.getvalue(), changed)
                verify.assert_called_once()
                report = json.loads((output / "result.json").read_text())
                self.assertEqual(report["mode"], mode)
                self.assertEqual(report["passed"], not changed)
                self.assertTrue(report["inputs_unchanged"])
                self.assertEqual(report["commands"][-1]["step"], "public-tags-final")
                self.assertEqual(report["probes"], probes)
                self.assertEqual((output / "public-tags-before.log").read_bytes() ==
                                 (output / "public-tags-final.log").read_bytes(), not changed)
                self.assertEqual(fixture.git(fixture.original_source, "show-ref") != previous, changed)
                if changed:
                    self.assertIn("Public Notes tags changed", report["error"])


class PolicyTests(unittest.TestCase):
    def test_wrong_approved_apk_digest_is_rejected_before_signature_verification(self):
        with tempfile.TemporaryDirectory() as temporary:
            apk = Path(temporary) / "reference.apk"
            apk.write_bytes(b"Not the approved bytes")
            runner = gate.Runner(Path(temporary))
            with self.assertRaisesRegex(gate.GateError, "differs from the approved APK SHA-256"):
                gate.verify_reference(runner, apk, VERSION, "unused-apksigner", approved_sha256="0" * 64)
            self.assertEqual(runner.commands, [])

    def test_current_policy_and_literal_source_are_accepted(self):
        gate.validate_metadata(metadata(), VERSION)
        self.assertEqual(gate.source_version(gradle()), VERSION)
        self.assertEqual(VERSION.next(), gate.Version("1.0.23", 23))

    def test_f_droid_yes_is_yaml_12_string_and_duplicate_keys_fail(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "metadata.yml"
            path.write_text("gradle:\n  - yes\nAutoUpdateMode: None\n", encoding="utf-8")
            self.assertEqual(gate.read_yaml(path), {"gradle": ["yes"], "AutoUpdateMode": "None"})
            path.write_text("AutoUpdateMode: Version\nAutoUpdateMode: None\n", encoding="utf-8")
            with self.assertRaises(Exception) as caught:
                gate.read_yaml(path)
            self.assertIn("duplicate", str(caught.exception).lower())

    def test_wrong_repository_and_signing_pin_are_rejected(self):
        for key, value in (("Repo", "https://example.invalid/fork.git"),
                           ("RepoType", "hg"), ("AllowedAPKSigningKeys", ["0" * 64]),
                           ("AllowedAPKSigningKeys", [gate.SIGNER, "0" * 64])):
            with self.subTest(key=key, value=value):
                data = metadata()
                data[key] = value
                with self.assertRaises(gate.GateError):
                    gate.validate_metadata(data, VERSION)

    def test_wrong_or_too_broad_tag_filters_are_rejected(self):
        for mode in ("Tags", "RepoManifest", "Tags ^v", "Tags notes-v.*", "Tags [",
                     r"Tags ^notes-v1\.0\.22$", r"Tags ^notes-v[0-9]+\.[0-9]+\.[0-9]+"):
            with self.subTest(mode=mode):
                data = metadata()
                data["UpdateCheckMode"] = mode
                with self.assertRaises(gate.GateError):
                    gate.validate_metadata(data, VERSION)

    def test_invalid_source_id_version_and_ambiguous_declarations_fail(self):
        invalid = [gradle(app_id="io.example.wrong"),
                   gradle().replace('versionName = "1.0.22"', 'versionName = "1.0.22-rc1"'),
                   gradle().replace("versionCode = 22", "versionCode = 0"),
                   gradle().replace("versionCode = 22", "versionCode = computedCode"),
                   gradle() + '\nversionName = "1.0.22"\n']
        for text in invalid:
            with self.subTest(text=text):
                with self.assertRaises(gate.GateError):
                    gate.source_version(text)

    def test_duplicate_regressive_disabled_and_newer_builds_fail(self):
        original = metadata()
        cases = []
        data = copy.deepcopy(original)
        data["Builds"].append(copy.deepcopy(data["Builds"][-1]))
        cases.append(data)
        data = copy.deepcopy(original)
        data["Builds"][-1]["versionCode"] = 23
        cases.append(data)
        data = copy.deepcopy(original)
        data["Builds"][-1]["versionCode"] = True
        cases.append(data)
        data = copy.deepcopy(original)
        data["Builds"][-1]["disable"] = "still broken"
        cases.append(data)
        data = copy.deepcopy(original)
        data["CurrentVersionCode"] = 23
        cases.append(data)
        data = copy.deepcopy(original)
        data["Builds"][-1]["subdir"] = "another-app"
        cases.append(data)
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(gate.GateError):
                    gate.validate_metadata(data, VERSION)

    def test_reference_requires_explicit_public_https_version_binding(self):
        build = {"versionName": VERSION.name, "versionCode": VERSION.code}
        for url in ("", "http://example.invalid/1.0.22.apk", "file:///tmp/reference.apk",
                    "https://user:password@example.invalid/1.0.22.apk",
                    "https://example.invalid/main/1.0.22.apk",
                    "https://example.invalid/latest/1.0.22.apk",
                    "https://example.invalid/1.0.22.apk#fragment"):
            with self.subTest(url=url):
                with self.assertRaises(gate.GateError):
                    gate.effective_reference({"Binaries": url}, build)
        self.assertEqual(gate.effective_reference({"Binaries": REFERENCE_TEMPLATE}, build)[1],
                         "https://example.invalid/notes/1.0.22/Magnolie-Notes-1.0.22.apk")
        build["binary"] = "https://example.invalid/by-code/%c.apk"
        self.assertEqual(gate.effective_reference({"Binaries": REFERENCE_TEMPLATE}, build)[1],
                         "https://example.invalid/by-code/22.apk")

    def test_raw_commit_filename_template_cannot_supply_future_apks(self):
        fixed = "a" * 40
        for template in (
            f"https://gitlab.com/example/project/-/raw/{fixed}/Notes-%v.apk",
            f"https://github.com/example/project/raw/{fixed}/Notes-%v.apk",
            f"https://github.com/example/project/blob/{fixed}/Notes-%v.apk",
            f"https://raw.githubusercontent.com/example/project/{fixed}/Notes-%v.apk",
            f"https://gitlab.com/api/v4/projects/123/repository/files/Notes-%v.apk/raw?ref={fixed}",
        ):
            with self.subTest(template=template):
                with self.assertRaisesRegex(gate.GateError, "Raw reference revision is fixed"):
                    gate.require_reusable_reference(template)
        for template in (
            "https://gitlab.com/example/project/-/raw/notes-v%v/Notes-%v.apk",
            "https://github.com/example/project/raw/notes-v%v/Notes-%v.apk",
            "https://github.com/example/project/raw/refs/tags/notes-v%v/Notes-%v.apk",
            "https://raw.githubusercontent.com/example/project/notes-v%v/Notes-%v.apk",
            "https://raw.githubusercontent.com/example/project/refs/tags/notes-v%v/Notes-%v.apk",
            "https://github.com/example/project/releases/download/notes-v%v/Notes-%v.apk",
            "https://gitlab.com/api/v4/projects/123/packages/generic/notes/%v/Notes-%v.apk",
            "https://gitlab.com/api/v4/projects/123/repository/files/Notes-%v.apk/raw?ref=notes-v%v",
        ):
            with self.subTest(template=template):
                gate.require_reusable_reference(template)

    def test_copy_excludes_private_config_and_rejects_symlink_inputs(self):
        fixture = Fixture(self)
        self.assertFalse((fixture.directory / "config.py").exists())
        self.assertEqual((fixture.directory / "config.yml").read_text(), "{}\n")
        self.assertEqual(set(fixture.input_hashes), {"metadata/" + gate.APP_ID + ".yml",
                                                   "config/categories.yml"})
        fixture.original_metadata.unlink()
        fixture.original_metadata.symlink_to(fixture.metadata_file)
        with self.assertRaisesRegex(gate.GateError, "ordinary YAML"):
            gate.copy_fdroid_inputs(fixture.inputs, fixture.root / "another-copy")

    def test_public_tag_parser_never_falls_back_to_main_or_desktop(self):
        listing = "1" * 40 + "\trefs/heads/main\n" + "2" * 40 + "\trefs/tags/v1.0.22\n"
        with self.assertRaisesRegex(gate.GateError, "missing"):
            gate.public_tag_commit(listing, VERSION.tag)


class ReleaseGateDispatchTests(unittest.TestCase):
    @staticmethod
    def copy_release_inputs(root):
        project = Path(gate.__file__).resolve().parents[1]
        for entry in ("werkzeuge/release-gate.sh", "gradlew", "gradle/wrapper/gradle-wrapper.jar", "gradle/wrapper/gradle-wrapper.properties",
                      "gradle/verification-metadata.xml", "gradle/libs.versions.toml",
                      "settings-gradle.lockfile", "app/gradle.lockfile", "build.gradle.kts",
                      "settings.gradle.kts", "app/build.gradle.kts"):
            target = root / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(project / entry, target)
        return root / "werkzeuge/release-gate.sh"

    def test_input_gate_requires_the_approved_executable_launcher(self):
        with tempfile.TemporaryDirectory(prefix="notes-launcher-test-") as name:
            root = Path(name)
            script = self.copy_release_inputs(root)
            launcher = root / "gradlew"
            command = ["bash", str(script), "--inputs-only"]
            original = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(original.returncode, 0, original.stdout + original.stderr)
            launcher.chmod(0o644)
            not_executable = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(not_executable.returncode, 1, not_executable.stdout + not_executable.stderr)
            self.assertIn("gradlew ist nicht ausfuehrbar", not_executable.stderr)
            launcher.chmod(0o755)
            launcher.write_bytes(launcher.read_bytes() + b"\n# synthetic test bytes\n")
            changed = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(changed.returncode, 1, changed.stdout + changed.stderr)
            self.assertIn("gradlew wurde", changed.stderr)
            launcher.unlink()
            missing = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
            self.assertIn("gradlew fehlt", missing.stderr)

    def test_input_gate_requires_the_approved_wrapper_jar(self):
        with tempfile.TemporaryDirectory(prefix="notes-wrapper-test-") as name:
            root = Path(name)
            script = self.copy_release_inputs(root)
            wrapper = root / "gradle/wrapper/gradle-wrapper.jar"
            command = ["bash", str(script), "--inputs-only"]
            original = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(original.returncode, 0, original.stdout + original.stderr)
            wrapper.write_bytes(wrapper.read_bytes() + b"synthetic extra bytes")
            changed = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(changed.returncode, 1, changed.stdout + changed.stderr)
            self.assertIn("gradle/wrapper/gradle-wrapper.jar wurde", changed.stderr)
            wrapper.unlink()
            missing = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
            self.assertIn("gradle/wrapper/gradle-wrapper.jar fehlt", missing.stderr)

    def test_input_gate_checks_basic_and_literal_toml_versions(self):
        with tempfile.TemporaryDirectory(prefix="notes-versions-test-") as name:
            root = Path(name)
            script = self.copy_release_inputs(root)
            catalog = root / "gradle/libs.versions.toml"
            original = catalog.read_text(encoding="utf-8")
            self.assertIn("[versions]\n", original)
            for quote in ("'", '"'):
                for version, expected in (("4.14.1", 0), ("4.+", 1)):
                    with self.subTest(quote=quote, version=version):
                        text = original.replace("[versions]\n", f"[versions]\nreleaseGateFixture = {quote}{version}{quote}\n", 1)
                        catalog.write_text(text, encoding="utf-8")
                        done = subprocess.run(["bash", str(script), "--inputs-only"],
                                              capture_output=True, text=True, timeout=15)
                        self.assertEqual(done.returncode, expected, done.stdout + done.stderr)
                        if expected:
                            self.assertIn("dynamische Version", done.stderr)

    def test_production_gate_requires_verified_signer_in_both_output_formats(self):
        with tempfile.TemporaryDirectory(prefix="notes-apksigner-test-") as name:
            root = Path(name)
            script = self.copy_release_inputs(root)
            sdk = root / "sdk"
            signer = sdk / "build-tools/37.0.0/apksigner"
            signer.parent.mkdir(parents=True)
            java = root / "jdk/bin/java"
            java.parent.mkdir(parents=True)
            for path, body in ((java, "exit 0\n"),
                               (root / "werkzeuge/installed-smoke.sh", "echo smoke-reached\n"),
                               (signer, 'if [[ "${@: -1}" == "$FIXTURE_PREDECESSOR" ]]; then\n'
                                        '    printf "%s\\n" "$PREDECESSOR_OUTPUT"\n'
                                        '    exit "$PREDECESSOR_EXIT"\n'
                                        'fi\n'
                                        'printf "%s\\n" "$APK_OUTPUT"\n'
                                        'exit "$APK_EXIT"\n')):
                path.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
                path.chmod(0o755)
            predecessor = root / "previous.apk"
            predecessor.write_bytes(b"fixture")
            legacy = f"Signer #1 certificate SHA-256 digest: {gate.SIGNER}"
            current = f"V2 Signer: certificate SHA-256 digest: {gate.SIGNER}"
            different = "0" * 64
            cases = (
                ("legacy", legacy, 0, legacy, 0, True),
                ("modern", current, 0, legacy, 0, True),
                ("same certificate under both schemes",
                 current + f"\nV3.1 Signer: certificate SHA-256 digest: {gate.SIGNER.upper()}", 0, current, 0, True),
                ("wrong certificate", current.replace(gate.SIGNER, different), 0, legacy, 0, False),
                ("multiple legacy certificates", legacy + f"\nSigner #2 certificate SHA-256 digest: {different}",
                 0, legacy, 0, False),
                ("multiple current certificates", current + f"\nV2 Signer #2: certificate SHA-256 digest: {different}",
                 0, legacy, 0, False),
                ("missing certificate", "Verifies", 0, legacy, 0, False),
                ("failed verification with certificate output", legacy, 1, legacy, 0, False),
                ("failed predecessor verification", legacy, 0, legacy, 1, False),
            )
            for label, output, status, previous_output, previous_status, expected in cases:
                with self.subTest(label=label):
                    env = dict(os.environ, JAVA_HOME=str(java.parent.parent), ANDROID_SDK_ROOT=str(sdk),
                               MAGNOLIE_RELEASE_CERT_SHA256=gate.SIGNER,
                               MAGNOLIE_PREDECESSOR_APK=str(predecessor), MAGNOLIE_PREDECESSOR_CERT_SHA256=gate.SIGNER,
                               FIXTURE_PREDECESSOR=str(predecessor), APK_OUTPUT=output, APK_EXIT=str(status),
                               PREDECESSOR_OUTPUT=previous_output, PREDECESSOR_EXIT=str(previous_status))
                    done = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True, timeout=15)
                    self.assertEqual(done.returncode == 0, expected, done.stdout + done.stderr)
                    self.assertEqual("smoke-reached" in done.stdout, expected, done.stdout + done.stderr)
                    if not expected:
                        self.assertIn("fingerabdruck", done.stderr.lower())

    def test_real_fdroid_mode_reports_required_arguments_before_signing(self):
        script = Path(gate.__file__).with_name("release-gate.sh")
        with tempfile.TemporaryDirectory(prefix="notes-shell-test-") as name:
            env = dict(os.environ, MAGNOLIE_FDROID_PYTHON=sys.executable)
            for key in ("MAGNOLIE_RELEASE_CERT_SHA256", "MAGNOLIE_PREDECESSOR_APK",
                        "MAGNOLIE_PREDECESSOR_CERT_SHA256"):
                env.pop(key, None)
            done = subprocess.run(["bash", str(script), "--fdroid-updates"], cwd=name,
                                  env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn("the following arguments are required", done.stderr)
            for argument in ("--fdroiddata", "--tag", "--commit", "--approved-apk-sha256", "--output"):
                self.assertIn(argument, done.stderr)
            self.assertNotIn("Signing", done.stdout + done.stderr)
            self.assertEqual(list(Path(name).iterdir()), [])

    def test_both_release_modes_reject_missing_or_invalid_approved_hash_before_access(self):
        script = Path(gate.__file__).with_name("release-gate.sh")
        with tempfile.TemporaryDirectory(prefix="notes-approval-test-") as name:
            root = Path(name)
            arguments = ["--fdroiddata", str(root / "absent-metadata"), "--tag", VERSION.tag,
                         "--commit", "a" * 40, "--output", str(root / "evidence")]
            env = dict(os.environ, MAGNOLIE_FDROID_PYTHON=sys.executable)
            for mode in ([], ["--candidate-repo", str(root / "absent-repository")]):
                for approval in ([], ["--approved-apk-sha256", "not-a-sha256"]):
                    with self.subTest(candidate=bool(mode), approval=bool(approval)):
                        done = subprocess.run(["bash", str(script), "--fdroid-updates", *arguments, *mode, *approval],
                                              cwd=root, env=env, capture_output=True, text=True, timeout=30)
                        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                        self.assertIn("--approved-apk-sha256", done.stderr)
                        self.assertEqual(list(root.iterdir()), [])

    def test_launcher_preserves_relative_paths_cwd_and_exit_status(self):
        # A launcher-only stub checks the shell's argument boundary. It is not a
        # substitute for fdroid; actual checkupdates is tested above.
        script = Path(gate.__file__).with_name("release-gate.sh")
        with tempfile.TemporaryDirectory(prefix="notes-shell-test-") as name:
            root = Path(name)
            launcher = root / "selected python launcher"
            launcher.write_text(
                "#!" + sys.executable + "\n"
                "import json, os, sys\n"
                "print(json.dumps({'cwd': os.getcwd(), 'argv': sys.argv[1:]}))\n"
                "sys.exit(17)\n", encoding="utf-8")
            launcher.chmod(0o755)
            arguments = ["--fdroiddata", "inputs with spaces", "--output", "./relative-output",
                         "--tag", VERSION.tag, "--commit", "a" * 40]
            done = subprocess.run(["bash", str(script), "--fdroid-updates", *arguments], cwd=root,
                                  env=dict(os.environ, MAGNOLIE_FDROID_PYTHON=str(launcher)),
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 17, done.stderr)
            record = json.loads(done.stdout)
            self.assertEqual(Path(record["cwd"]), root)
            self.assertEqual(record["argv"], [str(Path(gate.__file__).resolve()), *arguments])


class ReferenceAPKTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        apk = os.environ.get("MAGNOLIE_TEST_FDROID_APK")
        apksigner = os.environ.get("MAGNOLIE_TEST_APKSIGNER")
        if not apk and not apksigner:
            raise unittest.SkipTest("Optional real reference APK: set MAGNOLIE_TEST_FDROID_APK and MAGNOLIE_TEST_APKSIGNER")
        if not apk or not apksigner or not Path(apk).is_file() or not Path(apksigner).is_file():
            raise RuntimeError("Both optional reference APK and actual apksigner must exist")
        cls.apk = Path(apk).resolve()
        cls.approved_sha = gate.sha256(cls.apk)
        cls.apksigner = str(Path(apksigner).resolve())

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="notes-reference-test-")
        self.addCleanup(temporary.cleanup)
        self.runner = gate.Runner(Path(temporary.name))

    def test_actual_reference_signature_identity_and_bytes(self):
        result = gate.verify_reference(self.runner, self.apk, VERSION, self.apksigner, approved_sha256=self.approved_sha)
        self.assertEqual(result["applicationId"], gate.APP_ID)
        self.assertEqual(result["versionName"], VERSION.name)
        self.assertEqual(result["versionCode"], VERSION.code)
        self.assertEqual(result["certificate_sha256"], gate.SIGNER)
        self.assertEqual(result["sha256"], self.approved_sha)
        self.assertEqual(gate.sha256(self.apk), self.approved_sha)

    def test_old_reference_cannot_satisfy_next_version(self):
        with self.assertRaisesRegex(gate.GateError, "differs from the Notes tag"):
            gate.verify_reference(self.runner, self.apk, VERSION.next(), self.apksigner, approved_sha256=self.approved_sha)

    def test_wrong_certificate_expectation_rejects_actual_signed_reference(self):
        with mock.patch.object(gate, "SIGNER", "0" * 64):
            with self.assertRaisesRegex(gate.GateError, "preserved Notes certificate"):
                gate.verify_reference(self.runner, self.apk, VERSION, self.apksigner, approved_sha256=self.approved_sha)

    def test_recorded_old_and_build_tools_37_certificate_text_formats(self):
        # This is solely a parser contract for captured CLI output. The independent
        # test above actually invokes apksigner and proves the real signature.
        for prefix in ("Signer #1 certificate", "V2 Signer: certificate"):
            with self.subTest(prefix=prefix):
                output = f"Verifies\n{prefix} SHA-256 digest: {gate.SIGNER}\n"
                result = subprocess.CompletedProcess(["recorded-apksigner-output"], 0, stdout=output)
                with mock.patch.object(self.runner, "run", return_value=result):
                    evidence = gate.verify_reference(self.runner, self.apk, VERSION, self.apksigner,
                                                     approved_sha256=self.approved_sha)
                self.assertEqual(evidence["certificate_sha256"], gate.SIGNER)


if __name__ == "__main__":
    unittest.main(verbosity=2)
