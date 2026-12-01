#!/usr/bin/env python3
"""Check candidate routing without an Apple SDK or any signing tools."""
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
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
        self.identity = json.loads((self.beta / "Resources/BetaIdentity.json").read_text())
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
        self.installer_location = "/Applications"

    def tool_output(self, args, **kwargs):
        if args[:2] == ["swift", "build"]:
            return str(self.binary)
        if args[:2] == ["xcrun", "lipo"]:
            return self.architectures
        self.fail(f"Unexpected tool command: {args!r}")

    def run_tool(self, args, **kwargs):
        if args[0] == "pkgbuild":
            Path(args[-1]).write_bytes(b"synthetic installer bytes")
        if args[:2] == ["pkgutil", "--expand"]:
            expanded = Path(args[-1])
            expanded.mkdir()
            identifier = self.identity["bundleIdentifier"] + ".installer"
            version = self.identity["bundleVersion"]
            (expanded / "PackageInfo").write_text(
                f'<pkg-info identifier="{identifier}" version="{version}"'
                f' install-location="{self.installer_location}"/>')
            (expanded / "Payload").write_bytes(b"synthetic app payload")

    @contextlib.contextmanager
    def build(self, *arguments):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.multiple(build_dev, BETA=self.beta, GENERATED=self.generated, REPO=self.repo))
            stack.enter_context(patch.object(build_dev.platform, "system", return_value="Darwin"))
            stack.enter_context(patch.object(build_dev.platform, "machine", return_value="arm64"))
            stack.enter_context(patch.object(build_dev.shutil, "which", return_value="/system-tool"))
            stack.enter_context(patch.object(build_dev, "verify", return_value={"inputs": {}}))
            stack.enter_context(patch.object(build_dev, "verify_macos_deployment"))
            stack.enter_context(patch.object(build_dev, "bundle_runtime",
                                             return_value={"pin": {"version": "fixture", "sourceSHA256": "fixture"}}))
            calls = stack.enter_context(patch.object(build_dev.subprocess, "run", side_effect=self.run_tool))
            stack.enter_context(patch.object(build_dev.subprocess, "check_output", side_effect=self.tool_output))
            capture = stack.enter_context(patch.object(build_dev, "capture", return_value=self.source))
            stack.enter_context(patch.object(sys, "argv",
                                             ["builder", "--import-runtime", "/runtime", *arguments]))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            yield calls, capture

    def test_explicit_optimized_build_keeps_apple_acceptance_separate(self):
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit) as (calls, capture):
            build_dev.main()
        commands = [call.args[0] for call in calls.call_args_list]
        self.assertIn(["swift", "test", "-c", "release", "--jobs", "2"], commands)
        self.assertIn(["swift", "build", "-c", "release", "--jobs", "2"], commands)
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
        package, = self.destination.glob("*.pkg")
        candidate = json.loads((self.destination / "candidate.json").read_text())
        self.assertIn("arm64-not-notarized.pkg", package.name)
        self.assertEqual(candidate["package"]["sha256"], sha256(package.read_bytes()).hexdigest())
        self.assertEqual(candidate["sourceProofSha256"], sha256((self.destination / "sources.json").read_bytes()).hexdigest())
        self.assertEqual(candidate["installerSigning"], "unsigned")
        self.assertFalse(candidate["notarizedByApple"])
        self.assertFalse(candidate["nativeAcceptance"])
        create, = [command for command in commands if command[0] == "pkgbuild"]
        self.assertEqual(create[1:5], ["--component", str(record.parents[2]), "--install-location", "/Applications"])
        self.assertNotIn("--scripts", create)
        self.assertNotIn("--sign", create)
        self.assertTrue(any(command[:2] == ["pkgutil", "--expand"] for command in commands))

    def test_wrong_installer_location_never_writes_candidate_record(self):
        self.installer_location = "/unexpected"
        with self.build("--non-notarized-output", str(self.destination), "--expected-commit", self.commit):
            with self.assertRaisesRegex(RuntimeError, "expected app component"):
                build_dev.main()
        self.assertFalse((self.destination / "candidate.json").exists())
        self.assertEqual(list(self.destination.glob("*.pkg")), [])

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
        self.assertIn(["swift", "build", "-c", "debug", "--jobs", "2"], commands)
        self.assertFalse(any(command[0] in {"pkgbuild", "pkgutil"} for command in commands))
        capture.assert_not_called()
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
