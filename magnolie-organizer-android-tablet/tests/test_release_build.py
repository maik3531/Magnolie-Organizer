#!/usr/bin/env python3
"""Failure-boundary tests for the unsigned production build owner (#810).

Tool subprocesses in the orchestration fixtures are synthetic. These tests do
not claim an Android/Gradle build or a production signing/native acceptance.
"""
from contextlib import nullcontext, redirect_stdout
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tablet_release_build", ROOT / "tools/release-build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
TemporaryDirectory = tempfile.TemporaryDirectory


def xml(count=1, **values):
    counters = dict(tests=str(count), failures="0", errors="0", skipped="0")
    counters.update(values)
    return '<testsuite ' + ' '.join(f'{key}="{value}"' for key, value in counters.items()) + \
        '>' + '<testcase classname="Production" name="kept"/>' * count + '</testsuite>'


class ReleaseReports(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="tablet-release-build-test-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def report(self, text, name="TEST-production.xml"):
        target = self.folder / name
        target.write_text(text)
        return target

    def test_exact_cases_and_original_report_hashes(self):
        first = self.report(xml(2))
        self.report(xml(1), "TEST-storage.xml")
        result = build.unit_results(self.folder)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["reports"], 2)
        self.assertEqual(result["reportSha256"]["unit-results/" + first.name], hashlib.sha256(first.read_bytes()).hexdigest())
        self.assertEqual((result["errors"], result["failures"], result["skipped"]), (0, 0, 0))

    def test_no_reports_rejected(self):
        with self.assertRaisesRegex(ValueError, "No release"):
            build.unit_results(self.folder)

    def test_empty_suite_rejected(self):
        self.report(xml(0))
        with self.assertRaisesRegex(ValueError, "empty"):
            build.unit_results(self.folder)

    def test_counters_cannot_hide_actual_missing_cases(self):
        self.report(xml(1, tests="2"))
        with self.assertRaises(ValueError):
            build.unit_results(self.folder)

    def test_failures_errors_and_skips_rejected(self):
        for field in ("failures", "errors", "skipped"):
            with self.subTest(field=field):
                self.report(xml(1, **{field: "1"}))
                with self.assertRaises(ValueError):
                    build.unit_results(self.folder)

    def test_zero_counter_cannot_hide_failure_body(self):
        for field in ("failure", "error", "skipped"):
            with self.subTest(field=field):
                self.report(xml().replace("</testsuite>", f"<{field}/></testsuite>"))
                with self.assertRaises(ValueError):
                    build.unit_results(self.folder)

    def test_missing_or_invalid_counters_fail_closed(self):
        for value in ("-1", "NaN", "1.5", "", "01"):
            with self.subTest(value=value):
                self.report(xml(1, failures=value))
                with self.assertRaises(ValueError):
                    build.unit_results(self.folder)
        self.report(xml().replace(' failures="0"', ''))
        with self.assertRaises(ValueError):
            build.unit_results(self.folder)

    def test_symlink_report_rejected(self):
        original = self.report(xml(), "original.txt")
        (self.folder / "TEST-symbolic.xml").symlink_to(original)
        with self.assertRaisesRegex(ValueError, "symlink"):
            build.unit_results(self.folder)

    def test_entity_document_rejected(self):
        self.report('<!DOCTYPE testsuite [<!ENTITY x "a">]>' + xml())
        with self.assertRaises(ValueError):
            build.unit_results(self.folder)

    def test_unrelated_xml_root_rejected(self):
        self.report('<testsuites>' + xml() + '</testsuites>')
        with self.assertRaises(ValueError):
            build.unit_results(self.folder)


class ProductionOptions(unittest.TestCase):
    def test_gradle_never_builds_debug_or_instrumentation(self):
        policy = dict(versionCode=20031, versionName="2.0.31")
        for tasks in ([], [":app:assembleDebug"], [":app:assembleReleaseAndroidTest"], [":app:assembleRelease", "test"]):
            with self.subTest(tasks=tasks), self.assertRaises(ValueError):
                build.gradle_command(policy, tasks)

    def test_release_tasks_rerun_with_offline_default_and_existing_wrapper(self):
        command = build.gradle_command(dict(versionCode=20031, versionName="2.0.31"), [":app:testReleaseUnitTest"])
        self.assertIn(str(ROOT.parent / "magnolie-notes/gradlew"), command)
        for flag in ("--offline", "--rerun-tasks", "--no-daemon", "--max-workers=1", "-PtabletProductionRelease=true",
                     "-PtabletReleaseVersionCode=20031", "-PtabletReleaseVersionName=2.0.31"):
            self.assertIn(flag, command)
        self.assertNotIn("--offline", build.gradle_command(dict(versionCode=1, versionName="1.0.0"), [":app:assembleRelease"], online=True))

    def test_preflight_cannot_reuse_old_output(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            policy = root / "policy.json"
            policy.write_text("{}")
            with self.assertRaisesRegex(ValueError, "fresh output"):
                build.preflight(policy, "a" * 40, root)

    def test_relative_paths_rejected_before_policy_read(self):
        with self.assertRaisesRegex(ValueError, "absolute"):
            build.preflight(Path("relative.json"), "a" * 40, Path("relative-output"))

    def test_policy_cannot_approve_different_source_commit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            policy = root / "policy.json"
            policy.write_text("{}")
            gate = SimpleNamespace(load_policy=lambda _: dict(sourceCommit="b" * 40))
            with patch.object(build, "module", return_value=gate), self.assertRaisesRegex(ValueError, "expected checkout"):
                build.preflight(policy, "a" * 40, root / "new")

    def test_fresh_valid_policy_uses_actual_source_snapshot(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "policy.json"
            path.write_text("{}")
            version = build.organizer_version.verify_organizer_release_version(build.REPO)
            policy = dict(sourceCommit="a" * 40, applicationId=build.APPLICATION_ID, versionCode=20031, versionName=version)
            gate = SimpleNamespace(load_policy=lambda _: policy)
            with patch.object(build, "module", return_value=gate), \
                    patch.object(build.organizer_version, "PUBLISHED_ORGANIZER_VERSION", "0.0.0"), \
                    patch.object(build.source, "snapshot", return_value={"exact": True}) as snapshot:
                value, digest, proof = build.preflight(path, "a" * 40, root / "new")
            self.assertEqual(value, policy)
            self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(proof, {"exact": True})
            snapshot.assert_called_once_with(build.REPO, "a" * 40)
            with patch.object(build, "module", return_value=gate), \
                    patch.object(build.organizer_version, "PUBLISHED_ORGANIZER_VERSION", version), \
                    patch.object(build.source, "snapshot") as snapshot:
                with self.assertRaisesRegex(ValueError, "newer than the published version"):
                    build.preflight(path, "a" * 40, root / "new")
                snapshot.assert_not_called()
            policy["versionName"] = "1.0.1"
            with patch.object(build, "module", return_value=gate), patch.object(build.source, "snapshot") as snapshot:
                with self.assertRaisesRegex(ValueError, "Requested Organizer release"):
                    build.preflight(path, "a" * 40, root / "new")
                snapshot.assert_not_called()


class BuildOrchestration(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="tablet-production-orchestration-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "repo/tablet"
        self.root.mkdir(parents=True)
        self.desktop = self.root.parent / "magnolie-organizer"
        (self.desktop / "po").mkdir(parents=True)
        (self.desktop / "web").mkdir()
        (self.desktop / "werkzeuge").mkdir()
        (self.desktop / "po/LINGUAS").write_text("de\n")
        (self.desktop / "po/de.po").write_text("synthetic German catalog")
        (self.desktop / "werkzeuge/po_zu_js.py").write_text("# synthetic generator path\n")
        self.output = self.base / "private-build"
        self.policy_path = self.base / "policy.json"
        self.policy_path.write_text('{"fixture":true}')
        self.policy = dict(applicationId=build.APPLICATION_ID, versionCode=20031, versionName="2.0.31")
        self.initial = {"portCommit": "a" * 40}
        self.hash = "d" * 64
        self.commands = []
        self.fail_task = None
        self.unit_xml = xml()
        self.unit_path = self.root / "app/build/test-results/testReleaseUnitTest/TEST-current.xml"
        self.change_report = None
        self.no_apk = False
        self.mutate_policy = False
        self.cleanup_error = False
        self.args = argparse.Namespace(policy=self.policy_path, expected_commit="a" * 40,
                                       output=self.output, online=False, preflight=False)
        self.orig_cwd = Path.cwd()
        self.addCleanup(lambda: __import__('os').chdir(self.orig_cwd))

    def create(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def owner(self):
        parent = self

        class FakeOwner:
            def __init__(self, **kwargs):
                pass

            def signals(self):
                return nullcontext()

            def record(self, *args, **kwargs):
                pass

            def close(self):
                if parent.cleanup_error:
                    raise RuntimeError("could not reap Gradle")

            def command(self, command, **kwargs):
                parent.commands.append(command)
                if parent.fail_task and parent.fail_task in command:
                    raise RuntimeError("synthetic command failure")
                if len(command) >= 3 and Path(command[2]).name == "po_zu_js.py":
                    Path(command[-1]).write_text(Path(command[-2]).read_text())
                if command[-1] == "tools/project-web.cjs":
                    if not (parent.desktop / "web/i18n/de.js").is_file():
                        raise RuntimeError("desktop catalog missing at projection")
                    parent.create("app/build/generated/projection/assets/projection.json", json.dumps({"sourceHash": parent.hash}))
                if command[-1] == "tests/web.test.cjs":
                    parent.create("artifacts/web-test-proof.json", json.dumps(dict(sourceHash=parent.hash, passed=2)))
                if command[-1] == "tests/reminders.test.cjs":
                    parent.create("artifacts/a3-editor-vectors.json", json.dumps(dict(sourceHash=parent.hash, cases=[{}])))
                if ":app:testReleaseUnitTest" in command:
                    parent.create(parent.unit_path, parent.unit_xml)
                if ":app:assembleRelease" in command:
                    if parent.change_report is not None:
                        parent.assertEqual(parent.change_report.read_bytes(), parent.unit_xml.encode())
                        parent.change_report.write_text(parent.unit_xml.replace('name="kept"', 'name="edit"'))
                        parent.change_report = None
                    if not parent.no_apk:
                        parent.create("app/build/outputs/apk/release/app-release-unsigned.apk", "synthetic unsigned bytes")
                    if parent.mutate_policy:
                        parent.policy_path.write_text('{"changed":true}')
                return "synthetic controlled test subprocess\n"

        return FakeOwner

    def run_fixture(self):
        patches = [patch.object(build, "ROOT", self.root), patch.object(build, "REPO", self.root.parent),
                   patch.object(build, "preflight", return_value=(self.policy, build.digest(self.policy_path), self.initial)),
                   patch.object(build, "resource_limits", return_value={}),
                   patch.object(build.session, "pin_two_cpus", return_value=[0, 1]),
                   patch.object(build.session, "Owner", self.owner()),
                   patch.object(build.session, "idle"), patch.object(build.session, "locks", return_value=nullcontext()),
                   patch.object(build.source, "snapshot", return_value=self.initial),
                   patch.object(build.source, "bind", return_value=dict(self.initial, projectionSourceHash=self.hash)),
                   patch.object(build.tempfile, "TemporaryDirectory", side_effect=lambda **kwargs: TemporaryDirectory(dir=self.base))]
        for entry in patches:
            entry.start()
        try:
            with redirect_stdout(io.StringIO()):
                return build.run_build(self.args)
        finally:
            for entry in reversed(patches):
                entry.stop()

    def test_success_is_unsigned_only_and_hashes_fresh_reports(self):
        self.create("app/build/test-results/testReleaseUnitTest/TEST-old.xml", xml(8))
        self.assertEqual(self.run_fixture(), 0)
        self.assertEqual((self.desktop / "web/i18n/de.js").read_text(), "synthetic German catalog")
        report = json.loads((self.output / "build.json").read_text())
        self.assertEqual(report["status"], "passed")
        self.assertFalse(report["productionRelease"])
        self.assertFalse(report["nativeAcceptance"])
        self.assertEqual(report["signing"], "unsigned")
        self.assertEqual(report["tests"]["releaseUnit"]["count"], 1)
        self.assertFalse((self.output / "unit-results/TEST-old.xml").exists())
        self.assertEqual(report["unsignedApkSha256"], build.digest(self.output / "unsigned.apk"))
        self.assertNotIn(":app:assembleDebug", [word for command in self.commands for word in command])
        for path, digest in report["tests"]["releaseUnit"]["reportSha256"].items():
            self.assertEqual(build.digest(self.output / path), digest)

    def test_gradle_failure_never_leaves_positive_report(self):
        self.fail_task = ":app:testReleaseUnitTest"
        self.assertEqual(self.run_fixture(), 1)
        self.assertEqual(json.loads((self.output / "build.json").read_text())["status"], "failed")
        self.assertFalse((self.output / "unsigned.apk").exists())

    def test_catalog_failure_never_runs_projection_or_gradle(self):
        self.fail_task = str(self.desktop / "werkzeuge/po_zu_js.py")
        self.assertEqual(self.run_fixture(), 1)
        self.assertEqual(len(self.commands), 1)
        self.assertFalse((self.output / "unsigned.apk").exists())

    def assert_build_failed(self):
        self.assertEqual(self.run_fixture(), 1)
        report = json.loads((self.output / "build.json").read_text())
        self.assertEqual(report["status"], "failed")
        self.assertNotIn("unsignedApkSha256", report)

    def test_assemble_failure_preserves_unit_xml(self):
        self.fail_task = ":app:assembleRelease"
        self.assert_build_failed()
        self.assertIn(self.fail_task, self.commands[-1])
        self.assertTrue((self.output / "unit-results/TEST-current.xml").is_file())
        self.assertEqual((self.output / "unit-results/TEST-current.xml").read_bytes(), self.unit_xml.encode())
        self.assertFalse((self.output / "unsigned.apk").exists())

    def assert_unit_rejected_before_assemble(self, text):
        self.unit_xml = text
        self.assert_build_failed()
        self.assertTrue(any(":app:testReleaseUnitTest" in cmd for cmd in self.commands))
        self.assertFalse(any(":app:assembleRelease" in cmd for cmd in self.commands))
        self.assertFalse((self.output / "unsigned.apk").exists())

    def test_skipped_unit_blocks_unsigned_handoff(self):
        self.assert_unit_rejected_before_assemble(xml(skipped="1"))

    def test_malformed_unit_xml_blocks_assemble(self):
        self.assert_unit_rejected_before_assemble("<testsuite>")

    def test_failed_unit_blocks_assemble(self):
        self.assert_unit_rejected_before_assemble(xml(failures="1").replace("/>", "><failure/></testcase>"))

    def test_unit_original_changed_during_assemble_rejected(self):
        self.change_report = self.unit_path
        self.assert_build_failed()
        self.assertIsNone(self.change_report)
        self.assertFalse((self.output / "unsigned.apk").exists())

    def test_unit_copy_changed_during_assemble_rejected(self):
        self.change_report = self.output / "unit-results/TEST-current.xml"
        self.assert_build_failed()
        self.assertIsNone(self.change_report)
        self.assertFalse((self.output / "unsigned.apk").exists())

    def test_stale_unsigned_apk_removed_before_gradle(self):
        self.no_apk = True
        self.create("app/build/outputs/apk/release/app-release-unsigned.apk", "stale byte stream")
        self.assertEqual(self.run_fixture(), 1)
        self.assertFalse((self.output / "unsigned.apk").exists())

    def test_policy_changed_during_build_rejected(self):
        self.mutate_policy = True
        self.assertEqual(self.run_fixture(), 1)
        self.assertEqual(json.loads((self.output / "build.json").read_text())["status"], "failed")

    def test_owner_cleanup_failure_cannot_leave_success(self):
        self.cleanup_error = True
        with self.assertRaisesRegex(RuntimeError, "reap"):
            self.run_fixture()
        self.assertFalse((self.output / "build.json").exists())


if __name__ == "__main__":
    unittest.main()
