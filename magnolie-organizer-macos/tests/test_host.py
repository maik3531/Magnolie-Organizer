import base64
import contextlib
import io
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
import project_ui as projection
from project_import_helper import canonical_temporary_root
import crypto_vectors
import bridge_coverage
import check_editor
import check_calendar


class SwiftChildLifecycleTests(unittest.TestCase):
    def test_editor_build_and_full_suite_use_same_scratch_and_live_fixture(self):
        env = {"TZ": "Europe/Berlin", "MACOS_BETA_EDITOR_FIXTURES": "fresh/editor-records.json"}
        with patch.object(check_editor, "run_swift") as run:
            check_editor.run_swift_suite("swift", Path("build"), env)
        options = ["--scratch-path", "build", "--jobs", "2"]
        self.assertEqual(run.call_count, 2)
        build, tests = run.call_args_list
        self.assertEqual(build.args, (["swift", "build", "--build-tests", *options], env))
        self.assertEqual(build.kwargs, {"timeout": check_editor.BUILD_TIMEOUT})
        self.assertEqual(tests.args, (["swift", "test", "--skip-build", *options], env))
        self.assertEqual(tests.kwargs, {"timeout": check_editor.TEST_TIMEOUT, "check": True})
        self.assertGreater(check_editor.HOST_TIMEOUT,
                           check_editor.JS_TIMEOUT + check_editor.BUILD_TIMEOUT + check_editor.TEST_TIMEOUT)

    def test_failed_build_never_executes_stale_tests(self):
        for failure in (subprocess.CalledProcessError(1, ["swift", "build"]),
                        subprocess.TimeoutExpired(["swift", "build"], check_editor.BUILD_TIMEOUT)):
            with self.subTest(failure=type(failure).__name__):
                with patch.object(check_editor, "run_swift", side_effect=failure) as run:
                    with self.assertRaises(type(failure)):
                        check_editor.run_swift_suite("swift", Path("build"), {}, check_test=False)
                    run.assert_called_once()

    def test_timeout_kills_only_owned_group_and_preserves_failure(self):
        child = Mock(pid=7654321)
        child.wait.side_effect = [subprocess.TimeoutExpired(['swift'],270),
                                 subprocess.TimeoutExpired(['swift'],2),  -9]
        with patch.object(check_editor.subprocess,'Popen',return_value=child) as spawn, patch.object(check_editor.os,'killpg') as terminate:
            with self.assertRaises(subprocess.TimeoutExpired) as failure:
                check_editor.run_swift(['swift','test'],{})
        self.assertEqual(failure.exception.timeout,270)
        self.assertTrue(spawn.call_args.kwargs['start_new_session'])
        self.assertEqual([call.args for call in terminate.call_args_list],
                         [(7654321,check_editor.signal.SIGTERM),(7654321,check_editor.signal.SIGKILL)])
        self.assertEqual(child.wait.call_args.kwargs['timeout'],2)

    def test_terminated_leader_does_not_leave_owned_group_grandchildren(self):
        child = Mock(pid=7654321)
        child.wait.side_effect = [subprocess.TimeoutExpired(['swift'],270), -15, -15]
        with patch.object(check_editor.subprocess,'Popen',return_value=child), patch.object(check_editor.os,'killpg') as terminate:
            with self.assertRaises(subprocess.TimeoutExpired): check_editor.run_swift(['swift','test'],{})
        self.assertEqual([call.args for call in terminate.call_args_list],
                         [(7654321,check_editor.signal.SIGTERM),(7654321,check_editor.signal.SIGKILL)])

    def test_timeout_tail_keeps_only_fixed_technical_test_state(self):
        text = "Test Case '-[BetaCoreTests.NativePrintTests testPdf]' started.\nprivate profile value\nNative print phase: appkit-print\nNative print phase: private record"
        result = check_editor.technical_swift_tail(text)
        self.assertIn('testPdf',result)
        self.assertIn('Native print phase: appkit-print',result)
        self.assertNotIn('private',result)
        self.assertLessEqual(len(check_editor.technical_swift_tail(text*1000)),4096)


class CalendarOracleGateTests(unittest.TestCase):
    def test_calendar_only_defers_the_test_exit_to_its_oracle(self):
        with patch.object(sys, "argv", ["check_calendar.py", "--swift", "swift"]), \
             patch.dict(os.environ), \
             patch.object(check_editor, "run_swift") as run, \
             patch.object(check_calendar, "validate_fresh_outputs") as validate:
            check_calendar.main()
        self.assertEqual(run.call_count, 2)
        build, tests = run.call_args_list
        options = ["--scratch-path", str(validate.call_args.args[3].parent / "swift-build"), "--jobs", "2"]
        self.assertEqual(build.args[0], ["swift", "build", "--build-tests", *options])
        self.assertEqual(tests.args[0], ["swift", "test", "--skip-build", *options])
        self.assertEqual(build.kwargs, {"timeout": check_calendar.BUILD_TIMEOUT})
        self.assertEqual(tests.kwargs, {"timeout": check_calendar.TEST_TIMEOUT, "check": False})
        self.assertEqual(tests.args[1]["TZ"], "UTC")
        self.assertEqual(tests.args[1]["MACOS_BETA_CALENDAR_OUTPUT"], str(validate.call_args.args[3]))
        self.assertIs(validate.call_args.args[0], run.return_value)
        self.assertGreater(check_calendar.HOST_TIMEOUT, check_calendar.BUILD_TIMEOUT + check_calendar.TEST_TIMEOUT)

    def artifacts(self, output):
        # Real published-parser inputs; this fixture does not emulate Swift or
        # claim native execution. It proves independent validation still runs
        # before an already failed native process is propagated as failure.
        def event(uid, title):
            return 'BEGIN:VEVENT\r\nUID:' + uid + '\r\nDTSTART;VALUE=DATE:20260115\r\nSUMMARY:' + title + '\r\nEND:VEVENT\r\n'
        task = 'BEGIN:VTODO\r\nUID:task\r\nSUMMARY:Task\r\nEND:VTODO\r\n'
        for name, title in [('before', 'Original'), ('after', 'Changed'), ('expected', 'Changed')]:
            (output / ('patch-' + name + '.ics')).write_text('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n' + event('first', title) + event('second', 'Original') + task + 'END:VCALENDAR\r\n')

    def test_failed_native_suite_still_runs_real_oracle_and_remains_failed(self):
        module = check_calendar.canonical()
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp); self.artifacts(output)
            result = subprocess.CompletedProcess(['synthetic-failed-native-fixture'], 7)
            receipt = io.StringIO()
            with contextlib.redirect_stdout(receipt), self.assertRaises(subprocess.CalledProcessError) as failure:
                check_calendar.validate_fresh_outputs(result, module, [], output)
            self.assertEqual(failure.exception.returncode, 7)
            self.assertIn('Published parser resource-patch sibling/recurrence/task oracle passed', receipt.getvalue())
            self.assertIn('native full-suite return code: 7', receipt.getvalue())

    def test_missing_and_symlinked_prior_artifacts_never_satisfy_oracle(self):
        module = check_calendar.canonical()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); current = root / 'current'; prior = root / 'prior'
            current.mkdir(); prior.mkdir(); self.artifacts(prior)
            result = subprocess.CompletedProcess(['synthetic-artifact-fixture'], 0)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(AssertionError, 'Current-run native calendar artifact'):
                check_calendar.validate_fresh_outputs(result, module, [], current)
            self.artifacts(current)
            (current / 'patch-after.ics').unlink()
            (current / 'patch-after.ics').symlink_to(prior / 'patch-after.ics')
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(AssertionError, 'Current-run native calendar artifact'):
                check_calendar.validate_fresh_outputs(result, module, [], current)


class ProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = projection.inputs()

    def test_canonical_manual_is_bundled_unchanged_and_hashed(self):
        prefix = "magnolie-handbuch/web/"
        with tempfile.TemporaryDirectory() as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            manual = [name for name in self.snapshot if name.startswith(prefix)]
            self.assertGreater(len(manual), 30)
            for name in manual:
                self.assertEqual((target / "manual" / name[len(prefix):]).read_bytes(), self.snapshot[name])
            hashes = projection.tree_hashes(target)
            self.assertIn("manual/index.html", hashes)
            self.assertIn("manual/handbuch.js", hashes)
            self.assertIn("manual/version.json", hashes)
            for language in ["en", *self.snapshot[projection.MANUAL_LANGUAGES].decode().split()]:
                self.assertIn(f"manual/i18n/{language}.js", hashes)

    def test_manual_window_title_uses_the_loaded_manual_version(self):
        source = (BETA / "Sources/MacBeta/ManualHost.swift").read_text(encoding="utf-8")
        title = next(line for line in source.splitlines() if line.strip().startswith("window.title ="))
        self.assertIn(r"\(browser.content.version)", title)

    def test_reminder_messages_use_the_regular_macos_name(self):
        source = (BETA / "Sources/MacBeta/main.swift").read_text(encoding="utf-8")
        status = next(line for line in source.splitlines() if 'send("erinnerungStand", ["fehler":' in line)
        consent = next(line for line in source.splitlines() if "Native notifications require explicit permission" in line)
        adapter = (BETA / "Projection/macos-beta.js").read_text(encoding="utf-8")
        error = next(line for line in adapter.splitlines() if "reminderError()" in line)
        self.assertIn("macOS: reminders only while open and unlocked", status)
        self.assertIn("explicit permission in the application menu", consent)
        self.assertIn("macOS: a task notification has unsupported or contradictory date/time data", error)

    def test_incomplete_manual_catalogs_are_refused(self):
        incomplete = dict(self.snapshot)
        incomplete.pop("magnolie-handbuch/web/i18n/en.js")
        incomplete["magnolie-handbuch/web/i18n/de.js"] = b" \n"
        with tempfile.TemporaryDirectory() as temp:
            target = canonical_temporary_root(temp) / "UI"
            with self.assertRaisesRegex(ValueError, "Missing or empty handbook catalogs: en, de"):
                projection.project(incomplete, target)
            self.assertFalse(target.exists())

    def test_shortened_manual_inventory_is_refused_even_when_sources_agree(self):
        incomplete = dict(self.snapshot)
        incomplete.pop("magnolie-handbuch/web/i18n/hsb.js")
        incomplete[projection.MANUAL_LANGUAGES] = (b"\n".join(
            item for item in incomplete[projection.MANUAL_LANGUAGES].split() if item != b"hsb") + b"\n")
        entry = "magnolie-handbuch/web/index.html"
        script = b'<script src="i18n/hsb.js"></script>'
        for remove_reference in (False, True):
            with self.subTest(remove_reference=remove_reference), tempfile.TemporaryDirectory() as temp:
                invalid = dict(incomplete)
                if remove_reference:
                    invalid[entry] = invalid[entry].replace(script, b"")
                target = canonical_temporary_root(temp) / "UI"
                with self.assertRaisesRegex(ValueError, "exactly 20 distinct catalogs"):
                    projection.project(invalid, target)
                self.assertFalse(target.exists())

    def test_wrong_manual_references_and_extra_catalogs_are_refused(self):
        entry = "magnolie-handbuch/web/index.html"
        script = b'<script src="i18n/hsb.js"></script>'
        defects = (
            (entry, self.snapshot[entry].replace(script, b""), "relative catalog scripts"),
            (entry, self.snapshot[entry] + script, "relative catalog scripts"),
            ("magnolie-handbuch/web/i18n/extra.js", b"synthetic extra catalog", "Unexpected handbook catalog"),
        )
        for name, value, message in defects:
            with self.subTest(message=message), tempfile.TemporaryDirectory() as temp:
                invalid = dict(self.snapshot)
                invalid[name] = value
                target = canonical_temporary_root(temp) / "UI"
                with self.assertRaisesRegex(ValueError, message):
                    projection.project(invalid, target)
                self.assertFalse(target.exists())

    def test_invalid_manual_catalog_content_is_refused_before_projection(self):
        prefix = "magnolie-handbuch/web/i18n/"
        registration = b'window.MagnolieI18n.registerCatalog("hsb", '
        defects = (
            (self.snapshot[prefix + "de.js"], "does not register its own language"),
            (registration + b'{"messages":{}});', "has no translated messages"),
            (registration + b'{"messages":["not a table"]});', "has no translated messages"),
            (registration + b'{"messages":);', "contains invalid JSON"),
        )
        for contents, message in defects:
            with self.subTest(message=message), tempfile.TemporaryDirectory() as temp:
                invalid = dict(self.snapshot)
                invalid[prefix + "hsb.js"] = contents
                target = canonical_temporary_root(temp) / "UI"
                with self.assertRaisesRegex(ValueError, message + r": hsb\.js"):
                    projection.project(invalid, target)
                self.assertFalse(target.exists())

    def test_manual_from_a_different_desktop_version_is_refused(self):
        mismatched = dict(self.snapshot)
        mismatched["magnolie-handbuch/web/version.json"] = b'{"version":"9999.0.0"}'
        with tempfile.TemporaryDirectory() as temp:
            target = canonical_temporary_root(temp) / "UI"
            with self.assertRaisesRegex(ValueError, "must match the selected desktop version"):
                projection.project(mismatched, target)
            self.assertFalse(target.exists())

    def test_macos_cannot_advertise_a_different_organizer_version(self):
        mismatched = dict(self.snapshot)
        key = (BETA / "Resources/BetaIdentity.json").relative_to(projection.REPO).as_posix()
        identity = json.loads(mismatched[key])
        identity["version"] = "9999.0.0"
        mismatched[key] = json.dumps(identity).encode()
        with tempfile.TemporaryDirectory() as temp:
            target = canonical_temporary_root(temp) / "UI"
            with self.assertRaisesRegex(ValueError, "macOS must use the common Organizer version"):
                projection.project(mismatched, target)
            self.assertFalse(target.exists())

    def test_identity_and_no_stable_workflow(self):
        with (BETA / "Resources/Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
        self.assertEqual(info["CFBundleName"], "Magnolie Organizer macOS")
        self.assertEqual(info["CFBundleDisplayName"], info["CFBundleName"])
        self.assertEqual(info["CFBundleIdentifier"], "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta")
        identity = json.loads((BETA / "Resources/BetaIdentity.json").read_text())
        self.assertEqual(identity["name"], info["CFBundleName"])
        self.assertRegex(identity["version"], r"^\d+\.\d+\.\d+$")
        version = json.loads(self.snapshot["magnolie-handbuch/web/version.json"])["version"]
        self.assertEqual(identity["version"], version)
        self.assertEqual(info["CFBundleExecutable"], identity["name"])
        self.assertEqual(identity["version"], identity["bundleShortVersion"])
        self.assertEqual(info["MagnolieBetaVersion"], identity["version"])
        self.assertEqual(info["CFBundleShortVersionString"], identity["bundleShortVersion"])
        self.assertEqual(info["CFBundleVersion"], identity["bundleVersion"])
        source = (BETA / "Sources/MacBeta/main.swift").read_text()
        self.assertRegex(source, r'withTitle: tr\("About"\) \+ " " \+ name,\s*'
                                 r'action: #selector\(NSApplication\.orderFrontStandardAboutPanel\(_:\)\), '
                                 r'keyEquivalent: ""\)\.target = NSApp')
        self.assertNotIn("Development Beta. Native validation", source)
        self.assertEqual(identity["minimumSystemVersion"], "12.7")
        self.assertEqual(info["LSMinimumSystemVersion"], identity["minimumSystemVersion"])
        self.assertIn('.macOS("12.7")', (BETA / "Package.swift").read_text())
        self.assertFalse((BETA / ".github/workflows").exists())
        workflow = (BETA / "ci/macos-beta-manual.yml.example").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("upload-artifact", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("pull_request:", workflow)

    def test_bridge_inventory_distinguishes_partial_and_unavailable(self):
        report = bridge_coverage.report(self.snapshot)
        for command in projection.commands(self.snapshot):
            self.assertIn("| `" + command + "` |", report)
        self.assertIn("LIMITATION RESPONSE ONLY", report)
        self.assertIn("| `sync` | yes | yes | UNSUPPORTED", report)
        self.assertIn("| `kennwort_entfernen` | yes | yes | UNSUPPORTED", report)
        self.assertIn("| `drucken` | yes | yes | source: isolated JS-free print renderer", report)

    def test_native_product_copy_uses_the_regular_mac_edition(self):
        host = (BETA / "Sources/MacBeta/main.swift").read_text()
        self.assertIn("#selector(NSApplication.orderFrontStandardAboutPanel(_:))", host)
        contract = (BETA / "Sources/BetaCore/Contract.swift").read_text()
        storage = (BETA / "Sources/BetaCore/AtomicStore.swift").read_text()
        calendar = (BETA / "Sources/BetaCore/CalendarExport.swift").read_text()
        legacy_backup_name = '"Magnolie Organizer macOS Beta-"'
        beta_strings = re.findall(r'"(?:[^"\n]* )?Beta\b[^"\n]*"', "\n".join((host, contract, storage, calendar)))
        self.assertEqual(beta_strings, [legacy_backup_name])
        self.assertIn("io.gitlab.maik3531.MagnolieOrganizer.macOSBeta", host)
        self.assertIn(legacy_backup_name, storage)

    def test_calendar_exporters_use_the_regular_mac_product_id(self):
        for exporter in ("CalendarExport.swift", "ICalendarExport.swift"):
            with self.subTest(exporter=exporter):
                source = (BETA / "Sources/BetaCore" / exporter).read_text()
                self.assertEqual(re.findall(r'"PRODID:([^"]+)"', source), ["-//Magnolie Organizer macOS//EN"])

    def test_projection_is_reproducible_and_full_ui(self):
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-host-") as temp:
            temp = canonical_temporary_root(temp)
            a, b = Path(temp) / "a", Path(temp) / "b"
            projection.project(self.snapshot, a)
            projection.project(self.snapshot, b)
            self.assertEqual(projection.tree_hashes(a), projection.tree_hashes(b))
            original = projection.LINUX.relative_to(projection.REPO).as_posix() + "/web/"
            for name, data in self.snapshot.items():
                if name.startswith(original) and not name.endswith(("/index.html", "/anwendung.js")):
                    actual = (a / "web" / name.removeprefix(original)).read_bytes()
                    if name == original + "zeichenblatt.js":
                        drawing_patch = json.loads(self.snapshot["port-adapters/drawing-finish-patch.json"])
                        before, after = drawing_patch["before"].encode(), drawing_patch["after"].encode()
                        release_before, release_after = drawing_patch["releaseBefore"].encode(), drawing_patch["releaseAfter"].encode()
                        self.assertEqual(data.count(before), 1)
                        self.assertEqual(data.count(release_before) + data.count(release_after), 1)
                        bitmap_before = b'''    canvas.width = Math.max(1, Math.round(width * scale)); canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext("2d");'''
                        bitmap_after = b'''    const bitmapWidth = Math.max(1, Math.round(width * scale)), bitmapHeight = Math.max(1, Math.round(height * scale));
    // Force a real size change so WebKit resets the bitmap before replay at the same dimensions.
    if (canvas.width === bitmapWidth && canvas.height === bitmapHeight) {
      canvas.width = bitmapWidth === 1 && bitmapHeight === 1 ? 2 : 1;
      canvas.height = 1;
    }
    canvas.width = bitmapWidth; canvas.height = bitmapHeight;
    const context = canvas.getContext("2d");'''
                        expected = data.replace(before, after, 1).replace(release_before, release_after, 1)
                        self.assertEqual(expected.count(bitmap_before), 1)
                        self.assertEqual(actual.count(bitmap_after), 1)
                        self.assertNotIn(bitmap_before, actual)
                        self.assertEqual(actual, expected.replace(bitmap_before, bitmap_after, 1))
                        restored = actual.replace(bitmap_after, bitmap_before, 1)
                        self.assertEqual(restored, expected)
                        restored = restored.replace(after, before, 1)
                        if release_before in data:
                            restored = restored.replace(release_after, release_before, 1)
                        self.assertEqual(restored, data)
                    else:
                        self.assertEqual(actual, data)
            html = (a / "web/index.html").read_text()
            self.assertIn("<title>Magnolie Organizer macOS</title>", html)
            self.assertIn("connect-src 'none'", html)
            app = (a / "web/anwendung.js").read_text()
            self.assertIn('const SPEICHER_SCHLUESSEL = "magnolie-organizer-macOSBeta-daten";', app)
            identity_key = (BETA / "Resources/BetaIdentity.json").relative_to(projection.REPO).as_posix()
            version = json.loads(self.snapshot[identity_key])["version"]
            stamp = re.search(r'^const FASSUNG = "([^"]+)";$', app, re.MULTILINE)
            self.assertIsNotNone(stamp, "The generated UI must carry a version stamp")
            self.assertEqual(stamp[1], version)
            self.assertFalse(any(file.suffix.lower() in {".pem", ".key", ".pub", ".p12", ".mobileprovision"} for file in a.rglob("*")))
            for src in re.findall(r'<script src="([^"]+)"', html):
                self.assertTrue((a / "web" / src).is_file(), src)
            self.assertTrue((a / "Licenses/GPL-3.0.txt").is_file())
            notice = "LICENSE.md" if "LICENSE.md" in self.snapshot else "LICENSING.md"
            self.assertEqual((a / "Licenses/LICENSE.md").read_bytes(), self.snapshot[notice])
            self.assertEqual((a / "Licenses/PROTECTED-ASSETS-LICENSE.txt").read_bytes(),
                             self.snapshot["PROTECTED-ASSETS-LICENSE.txt"])
            self.assertEqual((a / "Licenses/GPL-3.0.txt").read_bytes(),
                             self.snapshot["magnolie-organizer-windows/LICENSE"])
            self.assertEqual((a / "Licenses/calendar-data-NOTICE.txt").read_bytes(),
                             self.snapshot["magnolie-organizer-windows/app/web/calendar-data-NOTICE.txt"])
            for folder in ("Licenses", "web"):
                self.assertEqual((a / folder / "places-NOTICE.txt").read_bytes(),
                                 self.snapshot[original + "places-NOTICE.txt"])
            self.assertEqual((a / "web/kaffee-qr.mga").read_bytes(), self.snapshot[original + "kaffee-qr.mga"])
            self.assertTrue(list((a / "web/schriften").rglob("*.otf")))
            symbols = projection.LINUX.relative_to(projection.REPO).as_posix() + "/symbole/"
            for name, data in self.snapshot.items():
                if name.startswith(symbols):
                    self.assertEqual((a / "symbole" / name.removeprefix(symbols)).read_bytes(), data)
            mobile = json.loads((a / "web/mobile-downloads.json").read_text())
            self.assertEqual(mobile["notes"]["filename"], "Magnolie-Notes.apk")
            self.assertTrue(mobile["notes"]["url"].endswith("/Magnolie-Notes.apk"))
            native = json.loads((a / "native-i18n.json").read_text())
            self.assertEqual(len(native), 19)  # plus English msgid fallback = 20 UI languages
            for locale, messages in native.items():
                for key in ["Create backup", "Restore backup", "Restore", "Cancel", "Edit", "Quit", "Undo", "Redo", "Select all"]:
                    self.assertTrue(messages.get(key), (locale, key))
            # Inspect the AppKit dialog separately from the transaction's status messages.
            host = (BETA / "Sources/MacBeta/SystemAccountSyncHost.swift").read_text(encoding="utf-8")
            dialog = host.split("private func confirmSynchronization(", 1)[1].split("\n    }", 1)[0]
            keys = set(re.findall(r'\btr\(\s*"([^"]+)"\s*\)', dialog))
            self.assertEqual(len(keys), 11, keys)
            self.assertIn("Cancel", keys)
            for locale, messages in native.items():
                for key in sorted(keys):
                    with self.subTest(locale=locale, synchronization=key):
                        self.assertIsInstance(messages.get(key), str)
                        self.assertTrue(messages[key].strip())
                        self.assertNotEqual(messages[key], key)

            # Only an affirmative modal result may forward the initially unchecked option.
            label = "Later synchronization runs automatically while this book is open and unlocked."
            setup, modal, result = " ".join(dialog.split()).partition("guard alert.runModal()")
            self.assertTrue(modal)
            self.assertIn(f'NSButton(checkboxWithTitle: tr("{label}")', setup)
            self.assertIn("alert.accessoryView = option", setup)
            self.assertEqual(re.findall(r'option\.state\s*=\s*\.(\w+)', setup), ["off"])
            self.assertLess(setup.index('tr("Enable field synchronization")'), setup.index('tr("Cancel")'))
            self.assertIn("== .alertFirstButtonReturn else { throw", result)
            self.assertTrue(result.endswith("return option.state == .on"))

            # Absent consent must leave the ledger untouched, including on automatic runs.
            self.assertEqual(host.count("ledger.authorize("), 1)
            flow = " ".join(host.split())
            self.assertIn("if automaticBinding == nil, try ledger.grant(for: binding) == nil { "
                          "automaticConsent = try confirmSynchronization(", flow)
            self.assertEqual(flow.count("automaticConsent = "), 1)
            self.assertIn("if let automaticConsent { try ledger.authorize(binding, automatic: automaticConsent) }", flow)
            self.assertEqual(native["de"]["Restore backup"], "Sicherung wiederherstellen")
            with self.assertRaises(ValueError):
                projection.project(self.snapshot, a)

    def test_anchor_drift_refuses_instead_of_shipping_old_payload(self):
        changed = dict(self.snapshot)
        key = projection.LINUX.relative_to(projection.REPO).as_posix() + "/web/anwendung.js"
        changed[key] = changed[key].replace(b"function normalisiere(roh)", b"function differentNormalizer(roh)")
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-drift-") as temp:
            temp = canonical_temporary_root(temp)
            with self.assertRaisesRegex(ValueError, "anchor changed"):
                projection.project(changed, Path(temp) / "UI")

    def test_shared_display_alarm_adapter_binding_and_anchor_drift(self):
        helper = self.snapshot["port-adapters/display-alarm-roundtrip.js"].decode()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-alarm-projection-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            app = (target / "web/anwendung.js").read_text()
            if b'  function erhalteDisplayAlarme(termin, vorher, alt) {' in self.snapshot["magnolie-organizer/web/anwendung.js"]:
                self.assertNotIn("PORT_DISPLAY_ALARM_HELPER_BEGIN", app)
                self.assertEqual(app.count("    neu.push(...erhalteDisplayAlarme(termin, vorher, alt));"), 1)
            else:
                self.assertEqual(app.count("/*PORT_DISPLAY_ALARM_HELPER_BEGIN*/\n" + helper +
                                           "/*PORT_DISPLAY_ALARM_HELPER_END*/"), 1)
                self.assertEqual(app.count("    neu.push(...portDisplayAlarmLines(termin, vorher, alt));"), 1)
        changed = dict(self.snapshot)
        key = "magnolie-organizer/web/anwendung.js"
        before = b'const trigger = alarm.offsetMinuten ? "-PT" + alarm.offsetMinuten + "M" : "-PT0M";'
        if before not in changed[key]:
            before = b'  function erhalteDisplayAlarme(termin, vorher, alt) {'
        self.assertEqual(changed[key].count(before), 1)
        changed[key] = changed[key].replace(before, b'const trigger = "different canonical alarm builder";')
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-alarm-drift-") as temp:
            temp = canonical_temporary_root(temp)
            with self.assertRaisesRegex(ValueError, "anchor changed"):
                projection.project(changed, Path(temp) / "UI")

    def test_drawing_finish_projection_and_exact_renderer_commands(self):
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-drawing-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            runtime = self.javascript()
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            subprocess.run(args + [str(projection.REPO / "port-adapters/tests/drawing-finish.cjs"),
                                   str(target / "web"), "--macos"], cwd=BETA, check=True, timeout=30)
            subprocess.run(args + [str(projection.REPO / "port-adapters/tests/drawing-history.cjs"),
                                   str(target / "web"), "--macos"], cwd=BETA, check=True, timeout=30)
            # Observe every dimension write in the projected renderer, including temporary sizes.
            drawing = (target / "web/zeichenblatt.js").read_text()
            start = drawing.index("    const bitmapWidth = ")
            end = drawing.index('    const context = canvas.getContext("2d");', start)
            probe = '''
for (const [w, h, width, height, expected] of [
  [8, 6, 8, 6, ["width:1", "height:1", "width:8", "height:6"]],
  [1, 1, 1, 1, ["width:2", "height:1", "width:1", "height:1"]],
  [1, 6, 1, 6, ["width:1", "height:1", "width:1", "height:6"]],
  [8, 1, 8, 1, ["width:1", "height:1", "width:8", "height:1"]],
  [8, 5, 8, 6, ["width:8", "height:6"]],
  [7, 6, 8, 6, ["width:8", "height:6"]],
]) {
  const scale = 1, writes = [];
  const canvas = new Proxy({width: w, height: h}, {
    set(target, key, value) { writes.push(`${key}:${value}`); target[key] = value; return true; }
  });
''' + drawing[start:end] + '''
  if (JSON.stringify(writes) !== JSON.stringify(expected))
    throw new Error(`${w}x${h} -> ${width}x${height}: ${writes}`);
}
'''
            mode = "eval" if Path(runtime).name == "deno" else "-e"
            subprocess.run([runtime, mode, probe], cwd=BETA, check=True, timeout=30)
        changed = dict(self.snapshot)
        key = "magnolie-organizer/web/zeichenblatt.js"
        changed[key] += b"\n// canonical drift"
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-drawing-drift-") as temp:
            temp = canonical_temporary_root(temp)
            with self.assertRaisesRegex(ValueError, "Canonical drawing source changed"):
                projection.project(changed, Path(temp) / "UI")
        patch_key = "port-adapters/drawing-finish-patch.json"
        self.assertEqual(projection.inventory(self.snapshot)[patch_key], projection.digest(self.snapshot[patch_key]))
        original_patch = json.loads(self.snapshot[patch_key])
        for field, value, message in [("schema", 2, "Canonical drawing source changed"),
                                      ("canonicalSHA256", "0" * 64, "Canonical drawing source changed"),
                                      ("before", original_patch["before"] + " changed", "anchor changed")]:
            changed = dict(self.snapshot)
            changed[patch_key] = json.dumps(dict(original_patch, **{field: value})).encode()
            with self.subTest(field=field), tempfile.TemporaryDirectory(prefix="macOS-Beta-drawing-manifest-") as temp:
                temp = canonical_temporary_root(temp)
                with self.assertRaisesRegex(ValueError, message):
                    projection.project(changed, Path(temp) / "UI")

    def test_occurrence_identity_current_ui_and_published_adapter_preserve_distinct_instances(self):
        runtime = self.javascript()
        args = [runtime]
        if Path(runtime).name == "deno":
            args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys", "--allow-run=python3,git"]
        fixture = json.loads(self.snapshot["port-adapters/tests/fixtures/distinct-rid-same-slot.json"])
        reference = subprocess.check_output(["git", "show", fixture["canonicalCommit"] + ":magnolie-organizer/bin/magnolie-organizer"], cwd=projection.REPO)
        self.assertEqual(projection.digest(reference), fixture["canonicalCodecSHA256"])
        codec = check_calendar.canonical()
        display_zone = fixture["cases"][0]["document"]["termine"][0]["icsAnzeigeZeitzone"]
        with patch.object(codec, "_zeitzonenname", return_value=display_zone), patch.object(codec, "_organizer_zeitzone", return_value=codec.timezone.utc):
            for case in fixture["cases"]:
                # Keep the published v2.0.30 oracle unchanged. The current
                # codec additionally carries calendar colour metadata; these
                # two colourless fixtures must explicitly retain its empty
                # value, while every identity/RID/unknown field stays exact.
                expected = dict(case["document"])
                expected["termine"] = [dict(row, icsCalendarColor="") for row in case["document"]["termine"]]
                self.assertEqual(codec.ics_lesen(case["source"]), expected, case["name"])
        app_key = "magnolie-organizer/web/anwendung.js"
        published_commit = "067c38934b539943d8e1720abafd8a80b401d797"
        published = subprocess.check_output(["git", "show", published_commit + ":" + app_key], cwd=projection.REPO)
        for name in ["occurrence-identity.js", "occurrence-identity-patch.json", "occurrence-identity-projection.cjs"]:
            key = "port-adapters/" + name
            self.assertEqual(projection.inventory(self.snapshot)[key], projection.digest(self.snapshot[key]))
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-occurrence-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            # The runner's inverseChecks still exercise both current and 067c
            # timezone/identity adapters and compare Python/JS patch bytes.
            result = subprocess.run(args + [str(projection.REPO / "port-adapters/tests/occurrence-identity.cjs"), "macos", str(target / "web")],
                                    cwd=BETA, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print("current: " + result.stdout.strip())
        # #776 lives in the common product sources. An old full UI lacking
        # that contract must not be silently turned into a current Mac build.
        with self.assertRaisesRegex(ValueError, "Canonical contact-only birthday anchor changed"):
            projection.project_contact_copy_birthdays(published.decode())
        historical = dict(self.snapshot)
        historical[app_key] = published
        manual_key = "magnolie-handbuch/web/version.json"
        historical[manual_key] = subprocess.check_output(
            ["git", "show", published_commit + ":" + manual_key], cwd=projection.REPO)
        identity_key = (BETA / "Resources/BetaIdentity.json").relative_to(projection.REPO).as_posix()
        identity = json.loads(historical[identity_key])
        identity["version"] = identity["bundleShortVersion"] = json.loads(historical[manual_key])["version"]
        historical[identity_key] = json.dumps(identity).encode()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-old-contact-contract-") as temp:
            temp = canonical_temporary_root(temp)
            # #867 also guards the current bridge before reaching the contact
            # adapter. Either reviewed incompatibility must reject this old UI.
            with self.assertRaisesRegex(ValueError, "Canonical (?:UI|contact-only birthday) anchor changed"):
                projection.project(historical, Path(temp) / "UI")
        changed = dict(self.snapshot)
        changed[app_key] = changed[app_key].replace(b"function termineStarkIdentisch(links, rechts)", b"function changedTerminIdentity(links, rechts)")
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-occurrence-drift-") as temp:
            temp = canonical_temporary_root(temp)
            with self.assertRaisesRegex(ValueError, "anchor changed"):
                projection.project(changed, Path(temp) / "UI")
        changed = dict(self.snapshot)
        patch_key = "port-adapters/occurrence-identity-patch.json"
        manifest = json.loads(changed[patch_key]); manifest["sha256"] = "0" * 64
        changed[patch_key] = json.dumps(manifest).encode()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-occurrence-manifest-") as temp:
            temp = canonical_temporary_root(temp)
            with self.assertRaisesRegex(ValueError, "patch manifest changed"):
                projection.project(changed, Path(temp) / "UI")

    def test_regional_form_drift_refuses_instead_of_guessing_native_contract(self):
        changed = dict(self.snapshot)
        key = projection.LINUX.relative_to(projection.REPO).as_posix() + "/web/anwendung.js"
        # Both equivalent catch forms are supported, while native transaction
        # changes below still fail closed rather than shipping a stale adapter.
        bare = b'} catch { zettel(_("The regional settings could not be saved.")); }'
        bound = b'} catch (_) { zettel(_("The regional settings could not be saved.")); }'
        for source, replacement in [(bare, bound), (bound, bare)]:
            if source in self.snapshot[key]:
                variant = dict(self.snapshot)
                variant[key] = variant[key].replace(source, replacement)
                with tempfile.TemporaryDirectory(prefix="macOS-Beta-catch-binding-") as temp:
                    temp = canonical_temporary_root(temp)
                    projection.project(variant, Path(temp) / "UI")
        old = b"const before = await tools[0].call({}, signal);"
        self.assertEqual(changed[key].count(old), 1)
        changed[key] = changed[key].replace(old, b"const before = await differentRegionalSource();")
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-regional-drift-") as temp:
            temp = canonical_temporary_root(temp)
            with self.assertRaisesRegex(ValueError, "anchor changed"):
                projection.project(changed, Path(temp) / "UI")

    def test_freeze_and_generated_tamper_detection(self):
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-freeze-test-") as temp:
            temp = canonical_temporary_root(temp)
            freeze, generated = Path(temp) / "freeze.json", Path(temp) / "UI"
            freeze.write_text(json.dumps({"inputs": projection.inventory(self.snapshot)}))
            projection.project(self.snapshot, generated)
            manifest = {"inputs": projection.inventory(self.snapshot), "outputs": projection.tree_hashes(generated)}
            (generated / "ProjectionManifest.json").write_text(json.dumps(manifest))
            with patch.object(projection, "FREEZE", freeze), patch.object(projection, "GENERATED", generated), \
                    patch.object(projection, "inputs", return_value=self.snapshot):
                projection.verify()
                changed = dict(self.snapshot); changed[next(iter(changed))] += b"tampered"
                with self.assertRaisesRegex(ValueError, "changed since"):
                    projection.frozen(changed)
                payload = generated / "web/anwendung.js"
                payload.write_text(payload.read_text() + "\n// hand-edited output\n")
                with self.assertRaisesRegex(ValueError, "differs"):
                    projection.verify()
                manifest["outputs"] = projection.tree_hashes(generated)
                (generated / "ProjectionManifest.json").write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, "not the reproducible"):
                    projection.verify()

    def test_explicit_freeze_required(self):
        result = subprocess.run([sys.executable, "tools/project_ui.py", "freeze"], cwd=BETA,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--confirm-desktop-frozen required", result.stderr)

    @unittest.skipIf(platform.system() == "Darwin", "Negative Linux-only build gate")
    def test_no_linux_native_build_claim(self):
        # Exercise the actual platform gate after valid CLI parsing. A missing
        # required runtime argument would only test argparse, not Mac admission.
        result = subprocess.run([sys.executable, "tools/build_dev.py", "--import-runtime", "/not-a-native-import-sdk"],
                                cwd=BETA, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Apple macOS host required", result.stderr)

    def javascript(self):
        runtime = os.environ.get("MACOS_BETA_JS_RUNTIME") or shutil.which("node") or shutil.which("deno")
        if not runtime:
            candidate = Path.home() / ".local/bin/deno"
            runtime = str(candidate) if candidate.is_file() else None
        if not runtime:
            self.skipTest("Node/Deno unavailable; UI host test NOT run")
        jsdom = Path(os.environ.get("MACOS_BETA_JSDOM", str(BETA.parent / "magnolie-organizer-windows/node_modules/jsdom/lib/api.js")))
        if not jsdom.is_file():
            self.skipTest("Existing desktop jsdom dependency unavailable; no stable dependency installation performed")
        return runtime

    def test_actual_generated_ui_host_contract(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-ui-host-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            for script in ["tests/ui_host.mjs", "tests/system_calendar_selection.mjs"]:
                with self.subTest(script=script):
                    result = subprocess.run(args + [script, str(target)], cwd=BETA,
                                            capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(result.stdout.strip())

    def test_additive_selected_note_files_contract(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-note-import-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/note_file_import.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_dav_file_folders_in_existing_account_settings(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-dav-folders-") as temp:
            target = Path(canonical_temporary_root(temp)) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/dav_file_folders.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_device_page_existing_import_capabilities(self):
        runtime = self.javascript()
        for anchor in ['  function baueSeiteBaum(wurzel) {',
                       '        (einstSeite === s.id ? " aktiv" : ""), _(s.name));']:
            changed = dict(self.snapshot)
            key = "magnolie-organizer/web/anwendung.js"
            changed[key] = changed[key].replace(anchor.encode(), b"/* device-page source drift */", 1)
            with self.subTest(anchor=anchor), tempfile.TemporaryDirectory(prefix="macOS-device-drift-") as temp:
                temp = canonical_temporary_root(temp)
                with self.assertRaisesRegex(ValueError, "Canonical UI anchor changed"):
                    projection.project(changed, Path(temp) / "UI")
        with tempfile.TemporaryDirectory(prefix="macOS-device-page-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            for script in ["tests/device_import_page.mjs", "tests/contact_setup_wizard.mjs"]:
                with self.subTest(script=script):
                    result = subprocess.run(args + [script, str(target)], cwd=BETA,
                                            capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(result.stdout.strip())

    def test_system_account_sync_transaction_drift(self):
        key = "magnolie-organizer/web/anwendung.js"
        for anchor in ['  function baueSeiteSync(wurzel) {', '  function starteSync(stumm, start = null) {']:
            with self.subTest(anchor=anchor), tempfile.TemporaryDirectory(prefix="macOS-system-sync-drift-") as temp:
                changed = dict(self.snapshot)
                self.assertEqual(changed[key].count(anchor.encode()), 1)
                changed[key] = changed[key].replace(anchor.encode(), b"/* system-sync source drift */", 1)
                temp = canonical_temporary_root(temp)
                with self.assertRaisesRegex(ValueError, "^Canonical UI anchor changed; review the projection: " + re.escape(anchor) + "$"):
                    projection.project(changed, Path(temp) / "UI")

    def test_system_account_sync_transaction(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-system-sync-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/system_account_sync.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_additive_system_calendar_import_contract(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-system-calendar-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/system_calendar_import.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_native_legacy_calendar_alias_evidence_contract(self):
        result = subprocess.run([sys.executable, "tools/check_legacy_calendar_aliases.py", "--js-runtime", self.javascript()],
                                cwd=BETA, capture_output=True, text=True, timeout=150)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())

    def test_additive_apple_notes_copy_contract(self):
        runtime = self.javascript()
        info = plistlib.loads(self.snapshot[str((BETA / "Resources/Info.plist").relative_to(projection.REPO))])
        self.assertTrue(info.get("NSAppleEventsUsageDescription"))
        self.assertIn("macos_apple_notizen_importieren", projection.commands(self.snapshot))
        self.assertIn("| `macos_apple_notizen_importieren` |", bridge_coverage.report(self.snapshot))
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-apple-notes-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/apple_notes_import.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_additive_system_contact_copy_contract(self):
        runtime = self.javascript()
        info = plistlib.loads(self.snapshot[str((BETA / "Resources/Info.plist").relative_to(projection.REPO))])
        self.assertTrue(info.get("NSContactsUsageDescription"))
        self.assertIn("macos_kontakte_importieren", projection.commands(self.snapshot))
        self.assertIn("| `macos_kontakte_importieren` |", bridge_coverage.report(self.snapshot))
        canonical = self.snapshot[str((projection.LINUX / "web/anwendung.js").relative_to(projection.REPO))].decode()
        # Each independently important birthday path is an exact audited anchor.
        for anchor in ["function kontaktGeburtstagNurAmKontakt(kontakt) {",
                       "const importGeburtstag = kontaktGeburtstagNurAmKontakt(k)",
                       "const geburtstag = kontaktGeburtstagNurAmKontakt(k)", "const kontakteNachName = new Map();",
                       "if (!ersterGeburtstagProKontakt.has(j.kontaktId)) ersterGeburtstagProKontakt.set(j.kontaktId, j);",
                       "const verknuepft = ersterGeburtstagProKontakt.get(k.id);",
                       'const fNotiz = eingabe("textarea", k ? k.notiz : "");',
                       'form.append(formZeile(_("Note"), fNotiz));',
                       "notiz: fNotiz.value, foto: fotoWert, fotoManuell: fotoManuell,",
                       "if ([...kontaktpersonFotos].some(p => kontaktpersonen.includes(p)))",
                       'email: emails[0] || "", emails: emails, emailEintraege: saubereEmails,',
                       "const birthday = DATEN.jahrestage.find(item => item.kontaktId === ziel.id && istGeburtstagTyp(item.typ));",
                       "function verknuepfeKontaktGeburtstag(kontakt) {",
                       "telefonListe(k).forEach((telefon) => fuege(telefonBezeichnung(telefon), telefon.wert));",
                       "const jahrestag = k.geburtstag ? { datum: k.geburtstag,",
                       "if (kontaktGeburtstagNurAmKontakt(base) && args.birth_date !== undefined) {",
                       "if (args.birth_date !== undefined && !kontaktGeburtstagNurAmKontakt(base)) {\n        if (args.birth_date && !gueltigesJahresdatum(args.birth_date))"]:
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, canonical)
                with self.assertRaisesRegex(ValueError, "Canonical contact-only birthday anchor changed"):
                    projection.project_contact_copy_birthdays(canonical.replace(anchor, "/* synthetic drift */", 1))
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-system-contact-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/system_contact_import.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_additive_system_reminder_copy_contract(self):
        runtime = self.javascript()
        info = plistlib.loads(self.snapshot[str((BETA / "Resources/Info.plist").relative_to(projection.REPO))])
        self.assertTrue(info.get("NSRemindersUsageDescription"))
        self.assertTrue(info.get("NSRemindersFullAccessUsageDescription"))
        self.assertIn("macos_erinnerungen_importieren", projection.commands(self.snapshot))
        self.assertIn("| `macos_erinnerungen_importieren` |", bridge_coverage.report(self.snapshot))
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-system-reminder-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + ["tests/system_reminder_import.mjs", str(target)], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_opaque_json_keys_reach_the_native_boundary_unchanged(self):
        runtime = self.javascript()
        result = subprocess.run([sys.executable, "tools/check_opaque_json.py", "--js-runtime", runtime],
                                cwd=BETA, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())

    def test_communication_published_ui_payloads(self):
        runtime = self.javascript()
        args = [runtime]
        if Path(runtime).name == "deno":
            args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
        result = subprocess.run(args + [str(projection.REPO / "port-adapters/tests/communication-payloads.cjs")],
                                cwd=BETA, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-communication-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            app = (target / "web/anwendung.js").read_text()
            self.assertIn('["auto", _("Default") + " — Apple Maps"]', app)
            self.assertIn('["gnome-maps", _("Apple Maps")]', app)
            self.assertNotIn('["auto", _("GNOME Maps, otherwise OpenStreetMap")]', app)
            self.assertNotIn('["gnome-maps", _("GNOME Maps only")]', app)
            phone = subprocess.run(args + [str(projection.REPO / "port-adapters/tests/communication-payloads.cjs"),
                                           str(target / "web"), "--phone-projection"], cwd=BETA,
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(phone.returncode, 0, phone.stdout + phone.stderr)
            print(phone.stdout.strip())
            adapter = (target / "web/macos-beta.js").read_text()
            self.assertIn('"adressWeg"', adapter)
            for command in ["mail", "karte", "sozial"]:
                self.assertIn(command + ': "adressWeg"', adapter)
            # #796: a supplied projection must use its own generated provider. A
            # missing asset must never borrow the raw checkout's bootstrap.
            (target / "web/normative-timezones.js").unlink()
            missing = subprocess.run(phone.args, cwd=BETA, capture_output=True, text=True, timeout=120)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("normative-timezones.js", missing.stdout + missing.stderr)

    def test_shared_legacy_css_fallbacks(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-legacy-css-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + [str(projection.REPO / "port-adapters/tests/legacy-display.cjs"),
                                            "macos", str(target / "web")], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_shared_display_alarm_actual_form(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-alarm-form-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            result = subprocess.run(args + [str(projection.REPO / "port-adapters/tests/display-alarm-roundtrip.cjs"),
                                            "macos", str(target / "web")], cwd=BETA,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_current_editor_reminders_and_export(self):
        runtime = self.javascript()
        swift = os.environ.get("MACOS_BETA_SWIFT") or shutil.which("swift")
        with tempfile.TemporaryDirectory(prefix="macOS-editor-build-") as scratch:
            for zone in ["UTC", "Pacific/Honolulu", "Europe/Berlin"]:
                with self.subTest(host_zone=zone):
                    args = [sys.executable, "tools/check_editor.py", "--js-runtime", runtime]
                    if swift and zone != "Pacific/Honolulu":
                        args += ["--swift", swift, "--swift-scratch-path", scratch]
                    result = subprocess.run(args, cwd=BETA, env=dict(os.environ, TZ=zone),
                                            capture_output=True, text=True, timeout=check_editor.HOST_TIMEOUT if "--swift" in args else 300)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(result.stdout.strip())
        if not swift:
            print("Swift core execution NOT run in this host collection; use MACOS_BETA_SWIFT or tools/check_editor.py --swift.")

    def test_canonical_calendar_export_contract(self):
        swift = os.environ.get("MACOS_BETA_SWIFT") or shutil.which("swift")
        args = [sys.executable, "tools/check_calendar.py"]
        if swift:
            args += ["--swift", swift]
        result = subprocess.run(args, cwd=BETA, capture_output=True, text=True,
                                timeout=check_calendar.HOST_TIMEOUT if swift else 360)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())

    def test_recovery_regional_keyboard_contract(self):
        runtime = self.javascript()
        with tempfile.TemporaryDirectory(prefix="macOS-Beta-recovery-host-") as temp:
            temp = canonical_temporary_root(temp)
            target = Path(temp) / "UI"
            projection.project(self.snapshot, target)
            args = [runtime]
            if Path(runtime).name == "deno":
                args += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
            for script in ["tests/recovery_regressions.mjs", "tests/regional_response.mjs"]:
                with self.subTest(script=script):
                    result = subprocess.run(args + [script, str(target)], cwd=BETA,
                                            capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(result.stdout.strip())


class CryptoContractTests(unittest.TestCase):
    def test_vectors_match_canonical_linux_codec(self):
        self.assertEqual(json.loads(crypto_vectors.OUTPUT.read_text()), crypto_vectors.vectors())

    def test_canonical_decrypts_whole_json_and_rejects_tampering(self):
        values = crypto_vectors.vectors()
        native = crypto_vectors.canonical()
        self.assertEqual(native["daten_entschluesseln"](values["v2"], values["password"]), values["plain"])
        with self.assertRaises(Exception):
            native["daten_entschluesseln"](values["v2"], "wrong password")
        damaged = json.loads(values["v2"])
        data = bytearray(base64.b64decode(damaged["daten"]))
        data[-1] ^= 1
        damaged["daten"] = base64.b64encode(data).decode()
        with self.assertRaises(Exception):
            native["daten_entschluesseln"](json.dumps(damaged), values["password"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
