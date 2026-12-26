"""Host tests for the APK probe itself. No emulator, adb or product code."""
import io
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

PKG = "io.gitlab.maik3531.magnolienotes"
PAGES = ("Notes", "Tasks", "Import", "Connections", "Recovery")


class Guest:
    """Expose UI dumps and process state through a small, strict adb double."""

    def __init__(self, fault):
        self.fault = fault
        self.pid = 100
        self.running = False
        self.profiles = []
        self.starts = []
        self.denials = 0

    def dump(self):
        tree = ET.Element("hierarchy")

        def node(text, x=0, package=PKG):
            ET.SubElement(tree, "node", package=package, text=text, enabled="true",
                          clickable="true", bounds=f"[{x},0][{x+40},40]")

        if self.prompt:
            package = ("com.android.permissioncontroller" if self.font == "1.0"
                       else "com.google.android.permissioncontroller")
            app = "Other" if self.fault == "other" else "Magnolie Notes"
            node(f"Allow {app} to send you notifications?", package=package)
            node("Don’t allow" if self.font == "1.0" else "Don't allow", 200, package)
        elif self.page == 6:
            node("New note")
        else:
            node(f"{PAGES[self.page-1]} · {self.page}/5")
            node("OK", 50)
            if self.page > 1:
                node("Back", 100)
        return ET.tostring(tree, encoding="unicode")

    def tap(self, x):
        if self.prompt:
            assert x == 220
            self.denials += 1
            self.prompt = False
            return
        assert x in (70, 120)
        self.page += 1 if x == 70 else -1
        if self.page == 6:
            self.prompt = self.fault != "missing"
        elif self.fault == "early" and self.page == 4:
            self.prompt = True
        if not (x == 120 and self.fault == "back"):
            self.saved = self.page

    def command(self, cmd):
        if cmd[:1] == ["getprop"]:
            return {"ro.kernel.qemu": "1", "ro.build.version.sdk": "33",
                    "ro.product.cpu.abi": "x86_64", "ro.build.fingerprint": "host"}[cmd[1]]
        if cmd == ["dumpsys", "package", PKG]:
            return "versionName=1.0.21\n test"
        if cmd == ["pm", "path", PKG]:
            return "package:/data/app/test/base.apk"
        if cmd == ["sha256sum", "/data/app/test/base.apk"]:
            return ("b" if self.fault == "digest" else "a") * 64 + "  /data/app/test/base.apk"
        if cmd == ["am", "force-stop", PKG]:
            self.running = self.running and self.fault == "alive"
        elif cmd == ["pm", "clear", PKG]:
            self.saved, self.prompt = 1, False
            self.starts.append([])
            return "Success"
        elif cmd[:1] == ["wm"]:
            if len(cmd) == 3:
                setattr(self, cmd[1], cmd[2])
            return "Override: " + getattr(self, cmd[1])
        elif cmd[:2] == ["settings", "put"]:
            self.font = cmd[-1]
            self.profiles.append((self.size, self.density, self.font))
        elif cmd[:2] == ["settings", "get"]:
            return self.font
        elif cmd[:2] == ["am", "start"]:
            self.running = True
            self.pid += int(self.fault != "same-pid")
            self.page = self.saved
            if (self.fault, self.page) in (("loss", 4), ("reopened", 6)):
                self.page = 1
            if self.fault == "consumed" and self.page == 4:
                self.saved = 1
            if self.fault == "early-resume" and self.page == 5:
                self.prompt = True
            self.starts[-1].append(self.page)
        elif cmd == ["pidof", "-s", PKG]:
            assert self.running
            return str(self.pid)
        elif cmd[:2] == ["input", "tap"]:
            self.tap(int(cmd[2]))
        elif cmd[0] == "cat":
            return self.dump()
        elif cmd[0] not in ("rm", "uiautomator"):
            raise AssertionError(cmd)
        return ""

    def run(self, cmd, **kwargs):
        assert cmd[:3] == ["adb", "-s", "emulator-5554"]
        if cmd[3:] == ["shell", "pidof", PKG]:
            return subprocess.CompletedProcess(cmd, 0 if self.running else 1,
                                               b"100" if self.running else b"", b"")
        if cmd[3:] == ["emu", "avd", "name"]:
            output = "notes_api33\nOK"
        else:
            assert cmd[3] == "shell"
            output = self.command(cmd[4:])
        return subprocess.CompletedProcess(cmd, 0, output, "")


class ResumeTest(unittest.TestCase):
    def probe(self, fault=None):
        guest = Guest(fault)
        out = io.StringIO()
        script = Path(__file__).with_name("probe.py")
        with tempfile.TemporaryDirectory() as output, redirect_stdout(out), \
                patch.object(sys, "argv", [str(script), "--version", "1.0.21",
                                          "--output", output, "--resume-sha256", "a"*64]), \
                patch("subprocess.check_output", return_value="List of devices attached\nemulator-5554\tdevice\n\n"), \
                patch("subprocess.run", guest.run), patch("time.sleep"), \
                patch("time.monotonic", side_effect=iter(range(0, 100000, 10))):
            self.guest = guest
            try:
                runpy.run_path(str(script), run_name="__main__")
            finally:
                self.log = out.getvalue()

    def test_round_trip(self):
        self.probe()
        self.assertEqual(self.guest.profiles, [("720x1280", "320", "1.0"), ("640x960", "320", "1.3")])
        self.assertEqual(self.guest.starts, [[1, 2, 3, 4, 4, 5, 4, 3, 2, 3, 4, 4, 5, 6]] * 2)
        self.assertEqual(self.guest.denials, 2)
        self.assertEqual(self.log.count("RESUMED "), 24)
        self.assertEqual(self.log.count("COLD_START "), 26)
        for profile in ("normal", "compact"):
            self.assertIn(f"RESULT {profile}/wizard-resume PASS", self.log)

    def test_identity_before_clear(self):
        with self.assertRaisesRegex(RuntimeError, "digest mismatch"):
            self.probe("digest")
        self.assertEqual(self.guest.starts, [])

    def test_reject_regressions(self):
        for fault, reason in [
            ("loss", "not observed: Connections · 4/5"),
            ("consumed", "not observed: Connections · 4/5"),
            ("back", "not observed: Connections · 4/5"),
            ("alive", "process stop not confirmed"),
            ("same-pid", "unchanged PID"),
            ("early", "premature permission"),
            ("early-resume", "premature permission"),
            ("missing", "not observed: Magnolie Notes notification"),
            ("other", "unexpected permission dialog"),
            ("reopened", "wizard after completion"),
        ]:
            with self.subTest(fault=fault):
                with self.assertRaises(SystemExit) as error:
                    self.probe(fault)
                self.assertEqual(error.exception.code, 1)
                self.assertIn(reason, self.log)
                self.assertEqual(self.log.count("/wizard-resume NOT_PASSED"), 2)
                if fault != "reopened":
                    self.assertEqual(self.guest.denials, 0)


if __name__ == "__main__":
    unittest.main()
