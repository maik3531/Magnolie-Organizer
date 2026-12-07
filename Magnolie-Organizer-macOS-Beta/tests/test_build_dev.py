#!/usr/bin/env python3
"""Check candidate routing without an Apple SDK or any signing tools."""
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
import build_dev


class BundleBuild(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "source"
        self.beta = self.repo / "mac"
        shutil.copytree(BETA / "Resources", self.beta / "Resources")
        self.generated = self.beta / "Generated"
        helper = self.generated / "ImportHelper"
        helper.mkdir(parents=True)
        (helper / "manifest.json").write_text("{}")
        (helper / "helper.py").write_text("# fixture")
        self.binary = self.root / "binary"
        self.binary.mkdir()
        (self.binary / "Magnolie Organizer macOS Beta").write_text("synthetic executable")
        self.destination = self.root / "isolated-candidate"
        self.commit = "a" * 40
        self.source = {"portCommit": self.commit}
        self.architectures = "arm64\n"
        self.fail_image_verify = False
        self.fail_swift_phase = None
        self.sdk = self.root / "sdk"
        self.airplay = None

    def build_airplay(self, beta, app, sdk, architecture, minimum):
        self.assertEqual((beta, sdk, minimum), (self.beta, self.sdk, "12.7"))
        self.airplay = {"architecture": architecture, "minimumSystemVersion": minimum,
                        "dependencyClosureVerified": True, "runtimeProbeVerified": True,
                        "nativeDeviceValidated": False}
        contents = app / "Contents"
        (contents / "Helpers").mkdir()
        (contents / "Helpers/magnolie-airplay-receiver").write_bytes(b"synthetic receiver")
        resources = contents / "Resources/AirPlay"
        resources.mkdir()
        (resources / "manifest.json").write_text(json.dumps(self.airplay))
        (resources / "provenance.json").write_text('{"synthetic": true}')
        return self.airplay

    def check_airplay(self, app, architecture, minimum, *, run_probe):
        # Native closure/signature/codec checks are tested separately. Here the
        # orchestration must pass the final bundle and retain both architectures.
        self.assertEqual(self.airplay["architecture"], architecture)
        self.assertEqual(minimum, "12.7")
        self.assertFalse(run_probe)
        self.assertEqual(json.loads((app / "Contents/Resources/AirPlay/manifest.json").read_text()), self.airplay)
        return self.airplay

    def tool_output(self, args, **kwargs):
        if args[:2] == ["swift", "build"]:
            return str(self.binary)
        if args[:2] == ["xcrun", "lipo"]:
            return self.architectures
        self.fail(f"Unexpected tool command: {args!r}")

    def run_tool(self, args, **kwargs):
        if self.fail_swift_phase is not None and self.fail_swift_phase in args:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        if args[:2] == ["hdiutil", "create"]:
            source = Path(args[args.index("-srcfolder") + 1])
            self.assertEqual([path.name for path in source.iterdir()], ["Magnolie Organizer macOS.app"])
            self.assertFalse(Path(args[-1]).is_relative_to(source))
            Path(args[-1]).write_bytes(b"synthetic disk image bytes")
        if args[:2] == ["hdiutil", "verify"]:
            self.assertEqual(Path(args[-1]).read_bytes(), b"synthetic disk image bytes")
            if self.fail_image_verify:
                raise subprocess.CalledProcessError(1, args)

    @contextlib.contextmanager
    def build(self, *arguments, with_airplay=True):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.multiple(build_dev, BETA=self.beta, GENERATED=self.generated, REPO=self.repo))
            stack.enter_context(patch.object(build_dev.platform, "system", return_value="Darwin"))
            stack.enter_context(patch.object(build_dev.platform, "machine", return_value="arm64"))
            stack.enter_context(patch.object(build_dev.shutil, "which", return_value="/system-tool"))
            stack.enter_context(patch.object(build_dev, "verify", return_value={"inputs": {}}))
            stack.enter_context(patch.object(build_dev, "verify_macos_deployment"))
            stack.enter_context(patch.object(build_dev, "bundle_runtime",
                                             return_value={"pin": {"version": "fixture", "sourceSHA256": "fixture"}}))
            stack.enter_context(patch.object(build_dev, "SDK", return_value=SimpleNamespace(manifest={})))
            stack.enter_context(patch.object(build_dev, "build_airplay_bundle", side_effect=self.build_airplay))
            stack.enter_context(patch.object(build_dev, "check_packaged_airplay", side_effect=self.check_airplay))
            calls = stack.enter_context(patch.object(build_dev.subprocess, "run", side_effect=self.run_tool))
            stack.enter_context(patch.object(build_dev.subprocess, "check_output", side_effect=self.tool_output))
            capture = stack.enter_context(patch.object(build_dev, "capture", return_value=self.source))
            sdk_options = (["--airplay-sdk", str(self.sdk)]
                           if with_airplay and "--non-notarized-output" in arguments else [])
            stack.enter_context(patch.object(sys, "argv",
                                             ["builder", "--import-runtime", "/runtime", *sdk_options, *arguments]))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            yield calls, capture

    def test_explicit_optimized_build_keeps_apple_acceptance_separate(self):
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit) as (calls, capture):
            build_dev.main()
        commands = [call.args[0] for call in calls.call_args_list]
        swift_calls = [call for call in calls.call_args_list if call.args[0][0] == "swift"]
        test_options = ["-c", "release", "--jobs", "2",
                        "--scratch-path", str(self.beta / ".build" / "release-tests"),
                        "-Xswiftc", "-enable-testing"]
        self.assertEqual([call.args[0] for call in swift_calls], [
            ["swift", "build", "--build-tests", *test_options],
            ["swift", "test", *test_options, "--skip-build"],
            ["swift", "build", "-c", "release", "--jobs", "2"],
        ])
        for call in swift_calls[:2]:
            self.assertEqual(call.kwargs["timeout"], 300)
            self.assertTrue(call.kwargs["check"])
            self.assertEqual(call.kwargs["env"]["MACOSX_DEPLOYMENT_TARGET"], "12.7")
            self.assertEqual(call.kwargs["env"]["MACOS_BETA_UI_PATH"], str(self.generated))
        self.assertTrue(any(command[:4] == ["codesign", "--force", "--sign", "-"] for command in commands))
        capture.assert_called_with(self.repo, self.commit)
        self.assertEqual(capture.call_count, 2)
        self.assertEqual(json.loads((self.destination / "sources.json").read_text()), self.source)
        record, = self.destination.glob("*.app/Contents/Resources/*-build.json")
        manifest = json.loads(record.read_text())
        self.assertEqual(manifest["configuration"], "release")
        self.assertEqual(manifest["signing"], "ad-hoc, not notarized by Apple")
        self.assertFalse(manifest["nativeUIValidated"])
        self.assertFalse(manifest["productionRelease"])
        self.assertTrue(manifest["airplayBundled"])
        self.assertTrue(manifest["airplayRuntimeProbeVerified"])
        self.assertFalse(manifest["airplayNativeDeviceValidated"])
        image, = self.destination.glob("*.dmg")
        candidate = json.loads((self.destination / "candidate.json").read_text())
        self.assertIn("arm64-not-notarized.dmg", image.name)
        self.assertEqual(candidate["image"], {
            "name": image.name, "bytes": image.stat().st_size, "sha256": sha256(image.read_bytes()).hexdigest(),
        })
        self.assertEqual(candidate["sourceProofSha256"], sha256((self.destination / "sources.json").read_bytes()).hexdigest())
        self.assertEqual(candidate["appSigning"], "ad-hoc")
        self.assertFalse(candidate["notarizedByApple"])
        self.assertFalse(candidate["nativeAcceptance"])
        self.assertTrue(candidate["airplay"]["runtimeProbeVerified"])
        self.assertFalse(candidate["airplay"]["nativeDeviceValidated"])
        self.assertEqual(candidate["airplay"]["helperSHA256"], sha256(b"synthetic receiver").hexdigest())
        create, verify = [command for command in commands if command[0] == "hdiutil"]
        self.assertEqual(create[1:6], ["create", "-format", "UDZO", "-fs", "HFS+"])
        self.assertEqual(verify, ["hdiutil", "verify", create[-1]])

    def test_only_intel_release_test_compilation_gets_the_longer_limit(self):
        self.architectures = "x86_64\n"
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit) as (calls, _):
            with patch.object(build_dev.platform, "machine", return_value="x86_64"):
                build_dev.main()
        swift_calls = [call for call in calls.call_args_list if call.args[0][0] == "swift"]
        self.assertEqual([call.kwargs["timeout"] for call in swift_calls], [600, 300, 300])

    def test_live_holiday_retry_requires_a_pass_from_the_selected_test(self):
        self.architectures = "x86_64\n"
        proof = self.root / "prior-release.json"
        proof.write_text(json.dumps({
            "scope": "macos-intel-release-suite-live-timeout", "portCommit": self.commit,
            "failedTest": build_dev.LIVE_HOLIDAYS_TEST,
        }))
        for outcome in ("pass", "no test", "timeout"):
            with self.subTest(outcome=outcome):
                destination = self.destination.with_name(outcome.replace(" ", "-"))

                def run(args, **kwargs):
                    if "--filter" not in args:
                        return self.run_tool(args, **kwargs)
                    self.assertIn("--skip-build", args)
                    self.assertEqual(args[-1], r"^BetaCoreTests\.HolidayServiceTests/testLivePublicHolidayServiceWhenRequested$")
                    log = ("Test Case '-[BetaCoreTests.HolidayServiceTests testLivePublicHolidayServiceWhenRequested]' passed (0.25 seconds).\n"
                           "Executed 1 test, with 0 failures (0 unexpected)\n") if outcome == "pass" else ""
                    return subprocess.CompletedProcess(args, int(outcome == "timeout"), stdout=log)

                with self.build("--non-notarized-output", str(destination), "--expected-commit", self.commit,
                                "--retry-live-holidays", str(proof)) as (calls, _):
                    calls.side_effect = run
                    with patch.object(build_dev.platform, "machine", return_value="x86_64"), \
                            patch.dict(build_dev.os.environ, MACOS_BETA_LIVE_HOLIDAYS="1"):
                        if outcome == "pass":
                            build_dev.main()
                        else:
                            with self.assertRaises((RuntimeError, subprocess.CalledProcessError)):
                                build_dev.main()
                self.assertEqual((destination / "candidate.json").is_file(), outcome == "pass")

    def test_candidate_stops_before_packaging_if_either_swift_phase_times_out(self):
        for phase in ("--build-tests", "--skip-build"):
            with self.subTest(phase=phase):
                self.fail_swift_phase = phase
                with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit) as (calls, _):
                    with self.assertRaises(subprocess.TimeoutExpired):
                        build_dev.main()
                self.assertIn(phase, calls.call_args.args[0])
                self.assertFalse(self.destination.exists())

    def test_failed_image_verification_never_writes_candidate_record(self):
        self.fail_image_verify = True
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit):
            with self.assertRaises(subprocess.CalledProcessError):
                build_dev.main()
        self.assertFalse((self.destination / "candidate.json").exists())
        self.assertEqual(list(self.destination.glob("*.dmg")), [])

    def test_wrong_architecture_and_changed_source_never_write_proof(self):
        for fail_architecture in (True, False):
            with self.subTest(fail_architecture=fail_architecture):
                destination = self.destination.with_name(str(fail_architecture))
                self.architectures = "x86_64\n" if fail_architecture else "arm64\n"
                with self.build("--non-notarized-output", str(destination), "--expected-commit", self.commit) as (_, capture):
                    capture.side_effect = [self.source, {"portCommit": "changed"}]
                    with self.assertRaises(RuntimeError):
                        build_dev.main()
                self.assertFalse((destination / "sources.json").exists())

    def test_existing_entry_point_stays_debug(self):
        with self.build() as (calls, capture):
            build_dev.main()
        commands = [call.args[0] for call in calls.call_args_list]
        self.assertIn(["swift", "test", "-c", "debug", "--jobs", "2"], commands)
        self.assertIn(["swift", "build", "-c", "debug", "--jobs", "2"], commands)
        self.assertFalse(any(command[0] == "hdiutil" for command in commands))
        capture.assert_not_called()
        self.assertFalse(self.destination.exists())

    def test_candidate_without_sdk_stops_before_tools_or_output(self):
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit,
                        with_airplay=False) as (calls, capture):
            with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as failure:
                build_dev.main()
            self.assertEqual(failure.exception.code, 2)
            self.assertIn("DMG candidates require --airplay-sdk", errors.getvalue())
            calls.assert_not_called()
            capture.assert_not_called()
        self.assertFalse(self.destination.exists())

    def test_invalid_or_wrong_target_sdk_stops_before_swift(self):
        for invalid in (True, False):
            with self.subTest(invalid=invalid):
                with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit) as (calls, _):
                    with patch.object(build_dev, "SDK") as sdk:
                        if invalid:
                            sdk.side_effect = ValueError("Missing SDK source/license")
                        else:
                            sdk.return_value = SimpleNamespace(manifest={
                                "target": {"architecture": "x86_64", "minimumSystemVersion": "12.7"}})
                        with self.assertRaises(ValueError):
                            build_dev.main()
                self.assertFalse(any(call.args[0][0] == "swift" for call in calls.call_args_list))
                self.assertFalse(self.destination.exists())

    def test_airplay_build_or_final_audit_failure_never_creates_dmg(self):
        for stage in ("build_airplay_bundle", "check_packaged_airplay"):
            with self.subTest(stage=stage):
                destination = self.destination.with_name(stage)
                with self.build("--non-notarized-output", str(destination), "--expected-commit", self.commit) as (calls, _):
                    with patch.object(build_dev, stage, side_effect=ValueError("AirPlay incomplete")):
                        with self.assertRaisesRegex(ValueError, "AirPlay incomplete"):
                            build_dev.main()
                self.assertFalse(any(call.args[0][0] == "hdiutil" for call in calls.call_args_list))
                self.assertFalse((destination / "candidate.json").exists())

    def test_unverified_airplay_result_never_creates_dmg(self):
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit) as (calls, _):
            with patch.object(build_dev, "check_packaged_airplay", return_value={"runtimeProbeVerified": False}):
                with self.assertRaisesRegex(ValueError, "differs from its verified build"):
                    build_dev.main()
        self.assertFalse(any(call.args[0][0] == "hdiutil" for call in calls.call_args_list))
        self.assertFalse((self.destination / "candidate.json").exists())


if __name__ == "__main__":
    unittest.main()
