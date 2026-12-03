"""Host fixtures for native note-focus observations, including failed dumps."""
import importlib.util
import json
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
        self.assertFalse(any(call[0] == 'pull' for call in self.calls))
        self.assertIn('idle', (self.folder / 'note-focus-after-tap-dump.txt').read_text())
        with self.assertRaises(FileExistsError):
            self.capture()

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
