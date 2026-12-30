#!/usr/bin/env python3
"""Check handbook content and WebKit evidence for the ad-hoc DMG."""
import contextlib
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
import check_candidate_dmg


WEBKIT_PASSED = (b"Test Case '-[BetaCoreTests.ManualWebKitTests "
                 b"testBundledCanonicalManualLoadsSearchesAndHasNoNativeBridge]' passed (1.000 seconds).\n")


class CandidateDmgSmoke(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.directory = self.root / "candidate"
        self.directory.mkdir()
        self.output = self.root / "evidence"
        self.identity = json.loads((BETA / "Resources/BetaIdentity.json").read_bytes())
        version = self.identity["version"]
        self.image = self.directory / f"Magnolie-Organizer-macOS-{version}-arm64-not-notarized.dmg"
        self.image_bytes = b"synthetic DMG fixture"
        self.assessment = (3, b"synthetic ad-hoc rejection\n")
        self.image.write_bytes(self.image_bytes)
        self.source = self.directory / "sources.json"
        self.manual_source = {
            "index.html": b'<html lang="de"><title>Handbuch</title></html>',
            "version.json": json.dumps({"version": version}).encode(),
            "book-layout-guide.png": b"synthetic layout",
            "book-layout-desktop.png": b"synthetic desktop layout",
            "book-layout-tablet.png": b"synthetic tablet layout",
            "kaffee-qr.mga": b"protected QR fixture",
            "maik-walter.mga": b"protected portrait fixture",
        }
        self.catalogs = {"en.js": b"synthetic English catalog", "ar.js": b"synthetic Arabic catalog"}
        self.bundled_manual = {**self.manual_source, **{f"i18n/{name}": data for name, data in self.catalogs.items()}}
        self.checkout = self.root / "source-checkout"
        language_list = self.checkout / "magnolie-handbuch/po/LINGUAS"
        language_list.parent.mkdir(parents=True)
        language_list.write_text("ar\n")
        self.source.write_text(json.dumps({"sourceFiles": {
            f"magnolie-handbuch/web/{name}": {"sha256": sha256(data).hexdigest()}
            for name, data in self.manual_source.items()
        }}))
        self.candidate = self.directory / "candidate.json"
        self.candidate.write_text(json.dumps({
            "schema": 1, "sourceCommit": "a" * 40, "architecture": "arm64", "configuration": "release",
            "appSigning": "ad-hoc", "notarizedByApple": False, "nativeAcceptance": False,
            "publicationPerformed": False, "version": version,
            "bundleIdentifier": self.identity["bundleIdentifier"],
            "sourceProofSha256": sha256(self.source.read_bytes()).hexdigest(),
            "image": {"name": self.image.name, "bytes": len(self.image_bytes),
                      "sha256": sha256(self.image_bytes).hexdigest()},
        }))

    @contextlib.contextmanager
    def smoke(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(check_candidate_dmg.platform, "system", return_value="Darwin"))
            stack.enter_context(patch.object(check_candidate_dmg.platform, "machine", return_value="arm64"))
            stack.enter_context(patch.object(check_candidate_dmg, "REPO", self.checkout))
            verifier = stack.enter_context(patch.object(check_candidate_dmg, "verify"))
            stack.enter_context(patch.object(check_candidate_dmg.subprocess, "check_output", return_value="arm64\n"))
            tools = stack.enter_context(patch.object(check_candidate_dmg.subprocess, "run", side_effect=self.run_tool))
            stack.enter_context(patch.object(sys, "argv", ["smoke", "--candidate", str(self.directory),
                                                          "--output", str(self.output)]))
            yield tools, verifier

    def run_tool(self, args, **kwargs):
        if args[:2] == ["hdiutil", "attach"]:
            mount = Path(args[args.index("-mountpoint") + 1])
            contents = mount / (self.identity["name"] + ".app") / "Contents"
            executable = contents / "MacOS" / self.identity["name"]
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"synthetic executable")
            (contents / "Info.plist").write_bytes((BETA / "Resources/Info.plist").read_bytes())
            for name, data in self.bundled_manual.items():
                asset = contents / "Resources/UI/manual" / name
                asset.parent.mkdir(parents=True, exist_ok=True)
                asset.write_bytes(data)
        elif args[0] == sys.executable and "kataloge_bauen.py" in str(args[2]):
            catalog_dir = Path(args[args.index("--web-catalog-dir") + 1])
            catalog_dir.mkdir(exist_ok=True)
            for name, data in self.catalogs.items():
                (catalog_dir / name).write_bytes(data)
        elif args[0] == "ditto":
            shutil.copytree(args[1], args[2])
        elif args[0] == "spctl":
            code, stderr = self.assessment
            return subprocess.CompletedProcess(args, code, stdout=b"", stderr=stderr)
        elif args[:2] == ["swift", "test"]:
            ui = Path(kwargs["env"]["MACOS_BETA_UI_PATH"])
            self.assertEqual(args[args.index("--filter") + 1], "ManualWebKitTests")
            self.assertEqual((ui / "manual/index.html").read_bytes(), self.manual_source["index.html"])
            self.assertEqual((ui / "manual/i18n/en.js").read_bytes(), self.catalogs["en.js"])
            self.assertEqual(ui.parts[-3:], ("Contents", "Resources", "UI"))
            return subprocess.CompletedProcess(args, 0, stdout=WEBKIT_PASSED, stderr=b"")
        elif args[0] == "swift":
            result = dict(success=True, bundleLaunch=True, pidBoundVisibleWindow=True, normalQuit=True,
                          freshNormalizedProfileSaved=True, reopen=True, reopenedProfileAtomicallySaved=True,
                          profileDataPreserved=True, nativeAcceptance=False, productionRelease=False,
                          firstProfileSHA256=sha256(b"first fixture profile").hexdigest(),
                          reopenedProfileSHA256=sha256(b"reopened fixture profile").hexdigest())
            (self.output / "bundle-smoke.json").write_text(json.dumps(result))
        return subprocess.CompletedProcess(args, 0)

    def test_ad_hoc_records_copied_handbook_and_webkit_separately_from_gatekeeper(self):
        with self.smoke() as (tools, _):
            check_candidate_dmg.main()
        launch, render = [call for call in tools.call_args_list if call.args[0][0] == "swift"]
        self.assertEqual(render.args[0][:2], ["swift", "test"])
        self.assertEqual(Path(render.kwargs["env"]["MACOS_BETA_UI_PATH"]),
                         Path(launch.args[0][2]) / "Contents/Resources/UI")
        proof = json.loads((self.output / "dmg-smoke.json").read_bytes())
        self.assertEqual(proof["gatekeeperExit"], 3)
        self.assertEqual(proof["gatekeeperLogSha256"], sha256(self.assessment[1]).hexdigest())
        self.assertIs(proof["notarizedByApple"], False)
        self.assertIs(proof["nativeAcceptance"], False)
        self.assertIs(proof["publicationPerformed"], False)
        self.assertIs(proof["handbookWebKitTestPassed"], True)
        hashes = {name: sha256(data).hexdigest() for name, data in self.bundled_manual.items()}
        self.assertEqual(proof["handbookTreeSha256"], sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest())
        self.assertEqual((self.output / "handbook-webkit.log").read_bytes(), WEBKIT_PASSED)
        self.assertEqual(proof["handbookWebKitLogSha256"], sha256(WEBKIT_PASSED).hexdigest())

    def test_ad_hoc_refuses_missing_catalog_or_changed_protected_bytes_before_launch(self):
        original = self.bundled_manual
        for name in ("i18n/en.js", "i18n/ar.js", "maik-walter.mga"):
            with self.subTest(name=name):
                self.output = self.root / ("evidence-" + Path(name).name)
                self.bundled_manual = original.copy()
                if name.endswith(".js"):
                    del self.bundled_manual[name]
                else:
                    self.bundled_manual[name] = b"wrong protected portrait"
                with self.smoke() as (tools, _):
                    with self.assertRaisesRegex(ValueError, "Bundled handbook differs") as error:
                        check_candidate_dmg.main()
                self.assertIn(name, str(error.exception))
                self.assertFalse(any(call.args[0][0] == "swift" for call in tools.call_args_list))
                self.assertFalse((self.output / "dmg-smoke.json").exists())

    def test_ad_hoc_refuses_handbook_changed_during_smoke_or_rendering(self):
        for during_render in (False, True):
            with self.subTest(during_render=during_render):
                self.output = self.root / ("evidence-" + str(during_render))

                def changed(args, **kwargs):
                    result = self.run_tool(args, **kwargs)
                    if args[0] == "swift" and (args[1] == "test") == during_render:
                        ui = (Path(kwargs["env"]["MACOS_BETA_UI_PATH"]) if during_render
                              else Path(args[2]) / "Contents/Resources/UI")
                        (ui / "manual/i18n/ar.js").write_bytes(b"changed")
                    return result

                with self.smoke() as (tools, _):
                    tools.side_effect = changed
                    with self.assertRaisesRegex(ValueError, r"Bundled handbook.*i18n/ar\.js"):
                        check_candidate_dmg.main()
                self.assertEqual(any(c.args[0][:2] == ["swift", "test"] for c in tools.call_args_list), during_render)
                self.assertFalse((self.output / "dmg-smoke.json").exists())

    def test_ad_hoc_requires_successful_webkit_process_and_rendering_case(self):
        for code, log in ((1, WEBKIT_PASSED), (0, b"Executed 0 tests\n"), (0, WEBKIT_PASSED * 2),
                          (0, WEBKIT_PASSED.replace(b" passed ", b" failed "))):
            with self.subTest(code=code, log=log):
                self.output = self.root / ("evidence-" + str(code) + "-" + sha256(log).hexdigest())

                def failed_render(args, **kwargs):
                    if args[:2] == ["swift", "test"]:
                        return subprocess.CompletedProcess(args, code, stdout=log, stderr=b"")
                    return self.run_tool(args, **kwargs)

                with self.smoke() as (tools, _):
                    tools.side_effect = failed_render
                    with self.assertRaisesRegex(ValueError, "Native bundled handbook rendering test did not pass"):
                        check_candidate_dmg.main()
                self.assertEqual((self.output / "handbook-webkit.log").read_bytes(), log)
                self.assertFalse((self.output / "dmg-smoke.json").exists())

    def test_ad_hoc_refuses_webkit_log_changed_during_final_source_check(self):
        def change_log(*args):
            log = self.output / "handbook-webkit.log"
            if log.exists():
                log.write_bytes(b"changed")

        with self.smoke() as (_, verifier):
            verifier.side_effect = change_log
            with self.assertRaisesRegex(ValueError, "handbook result changed"):
                check_candidate_dmg.main()
        self.assertFalse((self.output / "dmg-smoke.json").exists())


if __name__ == "__main__":
    unittest.main()
