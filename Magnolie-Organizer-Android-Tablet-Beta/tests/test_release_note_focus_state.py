"""Host fixtures for native note-focus observations, including failed dumps."""
import importlib.util
import json
import subprocess
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location('note_focus_state',
    Path(__file__).resolve().parents[1] / 'tools/note_focus_state.py')
state = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(state)

PACKAGE = 'io.gitlab.maik3531.magnolieorganizer.tablet'


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.calls = []
        self.focus = PACKAGE + '/io.gitlab.maik3531.magnolietabletbeta.MainActivity'
        self.xml = (f'<hierarchy rotation="1"><node package="{PACKAGE}" enabled="true" '
                    'class="android.webkit.WebView" /></hierarchy>')
        self.dump_error = False
        self.first_reply = None
        self.ime = '  mInputShown=true\n  mServedView=android.webkit.WebView{abc}\n'

    def adb(self, args, timeout):
        self.calls.append(args)
        if args == ['shell', 'wm', 'size']:
            return 'Physical size: 1280x800\n'
        if args == ['shell', 'dumpsys', 'window', 'displays']:
            return ('  mCurrentFocus=Window{abc u0 ' + self.focus + '}\n' +
                    '  mInputMethodWindow=Window{def u0 InputMethod}\n')
        if args == ['shell', 'dumpsys', 'input_method']:
            return self.ime
        if args[:3] == ['shell', 'uiautomator', 'dump']:
            self.remote = args[-1]
            if self.first_reply is not None:
                reply, self.first_reply = self.first_reply, None
                self.ime = 'mInputShown=false'
                if isinstance(reply, Exception):
                    raise reply
                return reply
            if self.dump_error:
                return 'ERROR: could not get idle state.\n'
            return 'UI hierchary dumped to: ' + self.remote + '\n'
        if args[:2] == ['pull', self.remote]:
            Path(args[2]).write_text(self.xml)
            return '1 file pulled\n'
        self.fail(f'Unexpected ADB command {args}')

    def capture(self):
        return state.capture(self.adb, PACKAGE, self.folder, 'after-tap')

    def test_ongoing_ime_does_not_own_app_focus(self):
        self.assertEqual(self.capture().tag, 'hierarchy')
        manifest = json.loads((self.folder / 'note-focus-after-tap.json').read_text())
        self.assertTrue(manifest['captured'])
        for record in manifest['commands']:
            self.assertLessEqual(record['startMs'], record['endMs'])
            self.assertTrue((self.folder / ('note-focus-after-tap-' + record['observation'] + '.txt')).is_file())

    def test_foreign_window_rejects_matching_ui_but_keeps_both_sources(self):
        self.focus = PACKAGE + '.other/.MainActivity'
        with self.assertRaisesRegex(RuntimeError, 'window focus'):
            self.capture()
        for name in ('window.txt', 'input-method.txt', 'ui.xml'):
            self.assertTrue((self.folder / ('note-focus-after-tap-' + name)).is_file())

    def test_dump_failure_preserved_without_pulling_stale_tree(self):
        self.dump_error = True
        with self.assertRaisesRegex(RuntimeError, 'Missing fresh'):
            self.capture()
        self.assertEqual(sum(call[1:3] == ['uiautomator', 'dump'] for call in self.calls), 2)
        self.assertFalse(any(call[0] == 'pull' for call in self.calls))
        self.assertIn('idle', (self.folder / 'note-focus-after-tap-dump.txt').read_text())
        with self.assertRaises(FileExistsError):
            self.capture()

    def test_transient_failure_reobserves_complete_state_and_pulls_only_second_dump(self):
        self.first_reply = '\n'
        self.assertEqual(self.capture().tag, 'hierarchy')
        expected = ['wm', 'dumpsys', 'dumpsys', 'uiautomator'] * 2
        self.assertEqual([call[1] for call in self.calls[:-1]], expected)
        first, second = [call[-1] for call in self.calls if call[1:3] == ['uiautomator', 'dump']]
        self.assertNotEqual(first, second)
        self.assertEqual(self.calls[-1][:2], ['pull', second])
        manifest = json.loads((self.folder / 'note-focus-after-tap.json').read_text())
        self.assertEqual(manifest['dumpAttempts'], 2)
        self.assertIn('true', (self.folder / 'note-focus-after-tap-first-input-method.txt').read_text())
        self.assertEqual((self.folder / 'note-focus-after-tap-input-method.txt').read_text(), 'mInputShown=false')
        self.assertEqual((self.folder / 'note-focus-after-tap-first-dump.txt').read_text(), '\n')
        self.assertIn(second, (self.folder / 'note-focus-after-tap-dump.txt').read_text())
        for record in manifest['commands']:
            self.assertLessEqual(record['startMs'], record['endMs'])

    def test_retry_rejects_foreign_focus_observed_on_second_attempt(self):
        self.first_reply = 'ERROR: null root node returned by UiTestAutomationBridge.'
        def adb(args, timeout):
            if args == ['shell', 'dumpsys', 'window', 'displays'] and hasattr(self, 'remote'):
                self.focus = PACKAGE + '.other/.MainActivity'
            return self.adb(args, timeout)
        with self.assertRaisesRegex(RuntimeError, 'window focus'):
            state.capture(adb, PACKAGE, self.folder, 'after-tap')
        self.assertTrue((self.folder / 'note-focus-after-tap-ui.xml').is_file())
        self.assertIn('.other/', (self.folder / 'note-focus-after-tap-window.txt').read_text())

    def test_retry_accepts_only_named_idle_errors_from_nonzero_exit(self):
        self.first_reply = subprocess.CalledProcessError(1, ['adb'], output='ERROR: could not get idle state.\n')
        self.assertEqual(self.capture().tag, 'hierarchy')
        manifest = json.loads((self.folder / 'note-focus-after-tap.json').read_text())
        self.assertEqual(manifest['commands'][3]['exitCode'], 1)

    def test_wrong_remote_rejected_immediately_without_pull_or_retry(self):
        self.first_reply = 'UI hierarchy dumped to: /sdcard/previous.xml'
        with self.assertRaisesRegex(RuntimeError, 'Missing fresh'):
            self.capture()
        self.assertEqual(len(self.calls), 4)

    def test_missing_input_method_state_retains_window_and_ui_evidence(self):
        self.ime = "Can't find service: input_method"
        with self.assertRaisesRegex(RuntimeError, 'Missing input-method state'):
            self.capture()
        self.assertTrue((self.folder / 'note-focus-after-tap-ui.xml').is_file())

    def test_foreign_webview_rejected(self):
        self.xml = self.xml.replace(PACKAGE, PACKAGE + '.foreign')
        with self.assertRaisesRegex(RuntimeError, 'WebView'):
            self.capture()

    def test_malformed_xml_preserved(self):
        self.xml = '<hierarchy'
        with self.assertRaises(state.ET.ParseError):
            self.capture()
        self.assertEqual((self.folder / 'note-focus-after-tap-ui.xml').read_text(), self.xml)
