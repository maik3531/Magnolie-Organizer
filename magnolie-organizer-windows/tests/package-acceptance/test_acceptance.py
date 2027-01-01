"""Synthetic contracts and real, local process/pipe tests. No Magnolie launch."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

import acceptance as a
from observe import observe, finished

VERSION = "2.0.35"
PREFIX = "Magnolie-Organizer-Windows-" + VERSION + "-"


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Mo 113 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()  # Match the runner even for a short TEMP alias.
        self.out = self.root / "evidence"
        self.record = self.root / "candidate.json"
        self.zip = self.root / (PREFIX + "x64.zip")
        self.installer = self.root / (PREFIX + "Setup-x64.exe")
        self.installer.write_bytes(b"synthetic setup")
        self.msix = self.root / "test.msix"
        self.meta = {"version": VERSION}

    def fixture(self, desktop=False, extra=None):
        with zipfile.ZipFile(self.zip, "w") as archive:
            for name in (a.EXE, a.DLL, "handbuch/index.html"):
                archive.writestr(name, "synthetic")
            archive.writestr("handbuch/version.json", json.dumps(self.meta))
            if extra:
                archive.writestr(extra, "test")
        files = {f.name: a.sha(f) for f in [self.zip, self.installer]}
        if desktop:
            doc = dict(schema="magnolie-desktop-candidate-v2", version=VERSION,
                       sourceSha256="a"*64, artifacts={k: {"sha256": v} for k, v in files.items()})
        else:
            files[PREFIX + "Source.zip"] = "b"*64
            files[PREFIX + "Setup-x64.exe.build.json"] = "c"*64
            doc = dict(schema="magnolie-windows-candidate-v1", version=VERSION, artifacts=files)
        self.record.write_text(json.dumps(doc))
        return ["--direct", str(self.record), "--sha256", a.sha(self.record), "--out", str(self.out)]

    def store_fixture(self, version=VERSION):
        with zipfile.ZipFile(self.msix, "w") as z:
            z.writestr("AppxManifest.xml", f'''<Package xmlns="urn:synthetic">
                <Identity Name="{a.STORE}" Version="{version}.0" ProcessorArchitecture="x64"/>
                <Applications><Application Executable="app\\{a.EXE}"/></Applications></Package>''')
            for name in ("AppxBlockMap.xml", "AppxSignature.p7x", "app/" + a.EXE):
                z.writestr(name, "not a real signature")
            z.writestr("app/handbuch/version.json", json.dumps(self.meta))
        return ["--store", str(self.msix), "--sha256", a.sha(self.msix), "--out", str(self.out)]

    def attempt(self, args, expected):
        with contextlib.redirect_stdout(io.StringIO()):
            actual = a.main(args)
        report = a.parse((self.out / "summary.json").read_bytes())
        self.assertEqual(actual, expected, report.get('reason'))
        self.assertFalse(report["releaseAuthorized"])
        return report

    def test_exact_v1_zip_without_native_run_is_blocked(self):
        report = self.attempt(self.fixture(), 2)
        self.assertEqual(report["steps"]["identity"], "PASS")
        self.assertEqual(report["steps"]["zip-self-test"], "OPEN")
        self.assertEqual((self.out / "portable" / a.EXE).read_bytes(), b"synthetic")
        self.assertEqual(report["setup"]["sha256"], a.sha(self.installer))

    def test_desktop_v2_binds_both_packages(self):
        args = self.fixture(True)
        report = self.attempt(args, 2)
        self.assertEqual(report["portable"]["sha256"], a.sha(self.zip))
        self.assertEqual(report["sourceSha256"], "a"*64)
        with self.assertRaises(FileExistsError):
            a.main(args)

    def test_digest_changes_fail_before_extraction(self):
        for target in self.record, self.zip, self.installer:
            self.out = self.root / (target.name + "-run")
            args = self.fixture()
            with target.open("ab") as file:
                file.write(b"x")
            self.assertIn("SHA-256 mismatch", self.attempt(args, 1)["reason"])
            self.assertFalse((self.out / "portable").exists())

    def test_other_version_or_duplicate_key(self):
        self.assertIn("version", self.attempt(self.fixture()+["--version", "2.0.34"], 1)["reason"])
        with self.assertRaises(ValueError):
            a.parse('{"sha256":"one","sha256":"two"}')

    def test_missing_setup_cannot_pass(self):
        args = self.fixture()
        self.installer.unlink()
        self.assertEqual(self.attempt(args, 2)["steps"]["identity"], "OPEN")

    def test_unsafe_zip_and_case_alias(self):
        for i, member in enumerate(("../escape", "C:/bad", "NUL.txt", "a:b", a.EXE.upper())):
            self.out = self.root / str(i)
            self.assertIn("archive entry", self.attempt(self.fixture(extra=member), 1)["reason"])
        self.assertFalse((self.out / "escape").exists())

    def test_store_no_direct_credit(self):
        args = self.store_fixture()
        report = self.attempt(args, 2)
        self.assertEqual(report["steps"]["store-signature-and-files"], "OPEN")
        self.assertNotIn("zip-self-test", report["steps"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            a.main(args + ["--install-upgrade"])

    def test_store_wrong_version(self):
        self.assertIn("MSIX identity", self.attempt(self.store_fixture("2.0.34"), 1)["reason"])

    def test_installed_handbook_must_match(self):
        self.fixture()
        root, hashes = a.portable(self.zip, dict(version=VERSION, portable={"sha256": a.sha(self.zip)}),
                                  self.root)
        a.installed_matches(root, hashes)
        (root / "handbuch/index.html").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            a.installed_matches(root, hashes)

    def test_direct_sequence_with_synthetic_installer(self):
        # Exercise orchestration, not Windows APIs. No real setup or user profile.
        import types
        import shutil
        args = self.fixture() + ["--isolated", "--guided", "--install-upgrade"]
        old = self.root / a.OLD_NAME
        old.write_bytes(b"synthetic predecessor")
        dest = self.root / "Programs" / "Magnolie Organizer"
        calls = []
        reg = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_WOW64_32KEY=2,
                                    KEY_WOW64_64KEY=4, OpenKey=unittest.mock.Mock(side_effect=FileNotFoundError))

        def simulate(folder, cmd, cwd, **options):
            calls.append(folder.name)
            if folder.name == "self-test":
                self.assertEqual(cmd, [self.out / "portable" / a.EXE, "--self-test"])
                self.assertEqual(cwd, self.out / "portable")
                return observe(folder, [sys.executable, "-c",
                    "print('READY language=de word=Haus');print('ALLE WINDOWS-SELBSTTESTS BESTANDEN')"], cwd)
            if folder.name == "runtime":
                return observe(folder, [sys.executable, "-c", "pass"], cwd)
            self.assertEqual(cmd[1:], ["/S"])
            if cmd[0] == old:
                (dest / "handbuch").mkdir(parents=True)
                (dest / a.EXE).write_bytes(b"previous")
                (dest / "handbuch/version.json").write_text('{"version":"2.0.34"}')
            elif cmd[0] == self.installer:
                shutil.copytree(self.out / "portable", dest, dirs_exist_ok=True)
                (dest / a.UNINSTALL).write_bytes(b"uninstaller")
            else:
                self.assertEqual(cmd[0], dest / a.UNINSTALL)
                for name in (a.EXE, a.DLL, a.UNINSTALL):
                    (dest / name).unlink()
                shutil.rmtree(dest / "handbuch")
                (dest / ".magnolie-installer").write_bytes(b"managed")

        def gui(out, label, app, summary):
            calls.append(label)
            expected = self.out / "portable" if label == "portable-ui" else dest
            self.assertEqual(app, expected / a.EXE)
            self.assertEqual(app.read_bytes(), b"synthetic")

        with (patch.dict(sys.modules, winreg=reg), patch.dict(a.os.environ, LOCALAPPDATA=str(self.root)),
              patch.object(a, "OLD_HASH", a.sha(old)), patch.object(a, "native"),
              patch.object(a, "powershell", return_value=self.meta),
              patch.object(a, "observe", side_effect=simulate), patch.object(a, "checked", side_effect=simulate),
              patch.object(a, "gui", side_effect=gui), patch.object(sys.stdin, "isatty", return_value=True),
              patch("builtins.input", return_value="ja")):
            report = self.attempt(args, 0)
        self.assertEqual(calls, ["self-test", "portable-ui", "runtime", "install-old", "upgrade",
                                 "upgrade-ui", "upgrade-remove", "reinstall", "reinstall-ui",
                                 "reinstall-remove"])
        self.assertEqual(report["status"], "FUNCTIONAL_PASS")

    def test_wrong_store_signature_kind(self):
        args = self.store_fixture()
        reg = dict(name=a.STORE, version=VERSION + ".0", signature="Developer")
        with (patch.object(a, "native"), patch.object(a.shutil, "which", return_value="fake"),
              patch.object(a, "checked"), patch.object(a, "powershell", return_value=reg)):
            report = self.attempt(args, 1)
        self.assertIn("Store registration", report["reason"])

    def test_wrong_installed_store_signature_bytes(self):
        args = self.store_fixture()
        with zipfile.ZipFile(self.msix) as archive:
            archive.extractall(self.root / "installed")
        (self.root / "installed/AppxSignature.p7x").write_bytes(b"other")
        reg = dict(name=a.STORE, version=VERSION + ".0", signature="Store", arch="X64", status="Ok",
                   development=False, location=str(self.root / "installed"))
        with (patch.object(a, "native"), patch.object(a.shutil, "which", return_value="fake"),
              patch.object(a, "checked"), patch.object(a, "powershell", return_value=reg)):
            report = self.attempt(args, 1)
        self.assertIn("SHA-256 mismatch: AppxSignature.p7x", report["reason"])

    def test_ui_marker_contract_with_product_source(self):
        source = (Path(__file__).resolve().parents[2] / "UiSelfTest.cs").read_text(encoding="utf-8")
        for marker in a.MARKERS:
            self.assertIn(f'Console.WriteLine("{marker}")', source)
        self.assertEqual(len(a.MARKERS), 12)

    def test_guided_open_and_negative(self):
        report = dict(guided=True, version=VERSION, steps={"Store-manual": "OPEN"})
        with patch.object(sys.stdin, "isatty", return_value=True), contextlib.redirect_stdout(io.StringIO()):
            with patch("builtins.input", side_effect=["ja", "ja", "offen", "ja", "ja", "ja"]):
                a.guided(self.root, report, "Store", "test")
            self.assertEqual(report["steps"]["Store-manual"], "OPEN")
            with patch("builtins.input", return_value="nein"), self.assertRaises(ValueError):
                a.guided(self.root, report, "Store", "test")

    def process(self, code, **kwargs):
        return observe(self.out, [sys.executable, "-c", code], self.root, **kwargs)

    def test_both_pipes_above_buffer_capacity(self):
        record = self.process("import sys; print('a'*300000); print('b'*300000,file=sys.stderr)")
        self.assertTrue(finished(record))
        for stream in ("stdout", "stderr"):
            self.assertEqual(len(a.lines(self.out, stream)[0]), 300000)
            self.assertTrue(record[stream]["eof"])

    def test_nonzero_outer(self):
        record = self.process("raise SystemExit(17)")
        self.assertTrue(finished(record))
        self.assertEqual(record["outerExit"], 17)

    def held_pipe(self, name):
        # The descendant inherits only one pipe. Parent really exits with zero.
        other = "stdout" if name == "stderr" else "stderr"
        record = self.process("import subprocess,sys; subprocess.Popen([sys.executable,'-c',"
                              "'import time;time.sleep(0.7)'], " + other + "=subprocess.DEVNULL,"
                              + name + "=sys." + name + ")", drain=.15)
        self.assertEqual(record["outerExit"], 0)
        self.assertFalse(finished(record))
        self.assertTrue(record[name]["pending"])
        self.assertTrue(record[other]["eof"])
        time.sleep(.8)
        self.assertFalse(finished(record))

    def test_delayed_stdout(self):
        self.held_pipe("stdout")

    def test_delayed_stderr(self):
        self.held_pipe("stderr")

    def test_dictionary_alone_is_never_an_application_test(self):
        record = self.process("print('READY language=de-DE word=Haus')")
        with self.assertRaises(ValueError):
            a.validate_self(self.out, record)

    def test_missing_dictionary(self):
        record = self.process("import sys; print('BLOCKED candidates=de-DE',file=sys.stderr);sys.exit(2)")
        with self.assertRaises(a.Blocked):
            a.validate_self(self.out, record)

    def test_application_markers(self):
        record = self.process("print('READY language=de-DE word=Haus');print('ALLE WINDOWS-SELBSTTESTS BESTANDEN')")
        a.validate_self(self.out, record)

    def ui(self, child=0, outer=0, missing=None, stall=False):
        phase = "preflight-complete" if child is None else "test-completed"
        doc = dict(schema="magnolie.windows-gui-preflight.v1", phase=phase, childRequested=True,
                   childStarted=child is not None, childExitCode=child,
                   status="BLOCKED" if child is None else "READY", exitCode=outer)
        trace = [] if child is None else [f"child-exit={child}", "child-disposed"]
        trace += [phase + ":" + s for s in ("report-flush-start", "report-flushed",
                                            "stdout-flush-start", "stdout-flushed")]
        trace.extend(["report-disposed", "command-returned"])
        phases = ["preflight-complete", "test-starting", "test-running"] if child is not None else []
        output = [*sorted(a.MARKERS - {missing})] + [
            "MAGNOLIE_GUI_PREFLIGHT " + json.dumps(dict(doc, phase=p)) for p in phases + [phase]]
        script = ("from pathlib import Path; import time; "
                  f"Path('gui.json').write_text({json.dumps(doc)!r}); "
                  f"Path('trace.txt').write_text({''.join('T ' + s + chr(10) for s in trace)!r}); "
                  f"print({chr(10).join(output)!r}, flush=True); "
                  f"time.sleep({6 if stall else 0}); raise SystemExit({outer})")
        # Put the mock wrapper's files next to the process logs.
        return observe(self.out, [sys.executable, "-c", script], self.out, timeout=1 if stall else 10)

    def test_matching_gui(self):
        summary = {}
        a.validate_gui(self.out, self.ui(), True, summary)
        self.assertEqual(summary["missingMarkers"], [])

    def test_child_zero_outer_timeout(self):
        record = self.ui(stall=True)
        summary = {}
        with self.assertRaisesRegex(ValueError, "Outer process"):
            a.validate_gui(self.out, record, True, summary)
        self.assertTrue(summary["timedOut"])
        self.assertIsNone(summary["outerExit"])
        self.assertEqual(summary["childExit"], 0)
        self.assertEqual(summary["observedChildExit"], 0)

    def test_child_zero_outer_nonzero(self):
        with self.assertRaises(ValueError):
            a.validate_gui(self.out, self.ui(outer=17), True, {})

    def test_child_two_is_failure(self):
        with self.assertRaises(ValueError):
            a.validate_gui(self.out, self.ui(child=2, outer=2), True, {})

    def test_blocked_desktop_no_child(self):
        with self.assertRaises(a.Blocked):
            a.validate_gui(self.out, self.ui(child=None, outer=2), True, {})

    def test_missing_tray_or_handbook(self):
        for i, marker in enumerate(("WINDOWS-TRAY-ORDER-HIDDEN-ABOUT-TO-GENERAL-OK",
                                    "WINDOWS-HANDBOOK-STORE-SETUP-ZIP-UPDATE-LINK-OK")):
            self.out = self.root / str(i)
            with self.assertRaisesRegex(ValueError, marker):
                a.validate_gui(self.out, self.ui(missing=marker), True, {})

    def test_missing_flush_or_disposal(self):
        record = self.ui()
        path = self.out / "trace.txt"
        original = path.read_text()
        for step in ("report-flushed", "stdout-flushed", "report-disposed", "child-disposed"):
            path.write_text(original.replace(step, "absent"))
            with self.assertRaises(ValueError):
                a.validate_gui(self.out, record, True, {})

    def test_conflicting_stdout_report(self):
        record = self.ui()
        with (self.out / "stdout").open("ab") as f:
            f.write(b'MAGNOLIE_GUI_PREFLIGHT {}\n')
        with self.assertRaisesRegex(ValueError, "mismatch"):
            a.validate_gui(self.out, record, True, {})


if __name__ == "__main__":
    unittest.main()
