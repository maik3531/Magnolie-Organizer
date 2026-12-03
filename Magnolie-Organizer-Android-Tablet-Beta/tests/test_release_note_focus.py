"""Exercise the physical-note test driver against synthetic UIAutomator snapshots."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import note_focus as flow

PACKAGE = 'io.gitlab.maik3531.magnolieorganizer.tablet'


class NoteDevice:
    """Route input to the focused field and taps by coordinates on the current screen."""
    def __init__(self, defect=None, child_value=False):
        self.defect = defect
        self.child_value = child_value
        self.empty_editor_hint = ''
        self.screen = 'home'
        self.focus = ''
        self.title = ''
        self.body = ''
        self.restored = False
        self.text_commands = []
        self.actions = {}
        self.restarts = 0
        self.back_count = 0

    def xml(self):
        top = ET.Element('hierarchy', rotation='0')
        web = ET.SubElement(top, 'node', {'class': 'android.webkit.WebView', 'package': PACKAGE,
                                         'enabled': 'true', 'bounds': '[0,0][1280,800]'})
        self.actions = {}

        def node(action, label, kind='Button', resource='', desc=''):
            y = 70 * (len(self.actions) + 1)
            if action == 'create' and self.back_count:
                y += 100
            bounds = (20, y, 620, y + 60)
            self.actions[bounds] = action
            return ET.SubElement(web, 'node', {
                'class': 'android.widget.' + kind, 'text': label, 'content-desc': desc,
                'package': PACKAGE, 'resource-id': resource, 'enabled': 'true', 'clickable': 'true',
                'focusable': 'true', 'focused': str(self.focus == action).lower(), 'displayed': 'true',
                'bounds': f'[20,{y}][620,{y + 60}]',
            })

        if self.screen == 'home':
            node('notes', 'NOTES')
        elif self.screen == 'list':
            node('new', 'New page')
            if self.restored:
                node('saved', self.title + ' Page 2 · modified 03.12.2026')
        elif self.screen == 'dialog':
            node('dialog-title', self.title, 'EditText', 'feld-123')
            node('create', 'Create')
        elif self.screen == 'editor':
            title, body = self.title, self.body
            if self.restored:
                if self.defect == 'wrong-reopened-title':
                    title += 'unexpected'
                if self.defect == 'wrong-reopened-body':
                    body += ' '
            if self.child_value:
                search = node('search', '', 'EditText', 'notiz-suche')
                if body and self.defect == 'search-stole-focus':
                    search.set('focused', 'true')
                if body and self.defect == 'title-in-search-only':
                    search.set('resource-id', '')
                    search.set('text', title)
                    title = 'Unrelated note'
            node('title', title, 'EditText', '' if self.child_value else 'notiz-titel')
            if self.child_value:
                # Some WebViews stop exposing the label after typing and report
                # the value on a text child of the original ID-less textbox.
                editor = node('body', self.empty_editor_hint if not body else '', 'EditText',
                              desc='' if body or self.empty_editor_hint else 'Note text')
                if body:
                    # Chromium rebuilt its non-editable parents after the first input.
                    web.remove(editor)
                    wrapper = ET.SubElement(web, 'node', {'class': 'android.view.View',
                        'package': PACKAGE, 'enabled': 'true', 'bounds': web.get('bounds')})
                    wrapper.append(editor)
                    if self.defect == 'another-editor-after-input':
                        node('unrelated', '', 'EditText')
                    ET.SubElement(editor, 'node', {'class': 'android.widget.TextView',
                        'text': body, 'package': PACKAGE, 'enabled': 'true', 'bounds': editor.get('bounds')})
            else:
                node('body', body, 'EditText', 'notiz-text', 'Note text')
            if self.defect == 'ambiguous':
                node('duplicate', '', 'EditText', '' if self.child_value else 'notiz-text', 'Note text')
        return ET.tostring(top, encoding='unicode')

    def tap(self, x, y):
        hits = [a for (l, t, r, b), a in self.actions.items() if l <= x < r and t <= y < b]
        if len(hits) != 1:
            raise AssertionError(f'Unexpected physical tap {(x, y)} in {self.screen}')
        action, = hits
        if action == 'notes':
            self.screen = 'list'
        elif action == 'new':
            self.screen, self.focus = 'dialog', 'dialog-title'
        elif action in ('create', 'saved'):
            self.screen, self.focus = 'editor', 'title'
        elif action == 'body' and self.defect == 'stuck-title':
            pass
        else:
            self.focus = action

    def restart(self):
        self.restarts += 1
        self.screen, self.focus, self.restored = 'home', '', True

    def adb(self, args, timeout):
        if args == ['shell', 'wm', 'size']:
            return 'Physical size: 1280x800'
        if args == ['shell', 'dumpsys', 'window', 'displays']:
            cover_dialog = self.screen == 'dialog' and self.defect in (
                'dialog-ime', 'dialog-ime-stays', 'dialog-ime-changes-title')
            cover_body = self.screen == 'editor' and self.defect == 'body-ime'
            visible = (cover_dialog and (not self.back_count or self.defect == 'dialog-ime-stays')) or cover_body
            return (f'mCurrentFocus=Window{{123 u0 {PACKAGE}/.MainActivity}}\n'
                    f'  InsetsSource id=3 type=ime frame=[0,145][1280,800] visible={str(visible).lower()}')
        if args == ['shell', 'input', 'keyevent', 'KEYCODE_BACK']:
            self.back_count += 1
            if self.defect == 'dialog-ime-changes-title':
                self.title = 'Unexpected replacement'
            return ''
        if args == ['shell', 'dumpsys', 'input_method']:
            return 'mInputShown=true'
        if args[:3] == ['shell', 'uiautomator', 'dump']:
            return 'UI hierarchy dumped to: ' + args[-1]
        if args[0] == 'pull':
            Path(args[-1]).write_text(self.xml(), encoding='utf-8')
            return '1 file pulled'
        if args[:3] == ['shell', 'input', 'tap']:
            self.tap(*map(int, args[3:]))
            return ''
        if args[:3] == ['shell', 'input', 'text']:
            text = args[3]
            self.text_commands.append((self.focus, text))
            if self.focus in ('dialog-title', 'title'):
                self.title += text
            elif self.focus == 'body':
                self.body += text
            else:
                raise AssertionError(f'Text input without editable focus: {self.focus}')
            return ''
        raise AssertionError(f'Unexpected ADB command {args}')


class NoteFocusTests(unittest.TestCase):
    def exercise(self, device):
        with tempfile.TemporaryDirectory() as folder:
            return flow.run(device.adb, PACKAGE, Path(folder), device.restart)

    def test_input_and_cold_reopen(self):
        device = NoteDevice()
        self.assertEqual(self.exercise(device)['status'], 'passed')
        self.assertEqual(device.restarts, 1)
        self.assertEqual([target for target, _ in device.text_commands], ['dialog-title', 'body'])
        self.assertNotEqual(device.title, device.body)

    def test_localized_button_labels_and_ambiguous_variants(self):
        device = NoteDevice()
        names = ('Notes', 'Notizen')
        root = ET.fromstring(device.xml())
        web = root.find('node')
        button = web.find('node')
        for label in ('NOTES', 'NOTIZEN', 'NOTES  Notes', 'Notizen\nNOTIZEN'):
            with self.subTest(label=label):
                button.set('text', label)
                self.assertIs(flow.Screen(root, PACKAGE).button(names), button)
        for label in ('Notes Notes Notes', 'Notes Notizen', 'Notes settings'):
            with self.subTest(unexpected=label):
                button.set('text', label)
                with self.assertRaisesRegex(RuntimeError, 'observed 0'):
                    flow.Screen(root, PACKAGE).button(names)
        button.set('text', 'Notes')
        ET.SubElement(web, 'node', dict(button.attrib, text='NOTES'))
        with self.assertRaisesRegex(RuntimeError, 'observed 2'):
            flow.Screen(root, PACKAGE).button(names)

    def test_saved_page_marker_is_case_sensitive(self):
        device = NoteDevice()
        root = ET.fromstring(device.xml())
        button = root.find('./node/node')
        marker = 'FocusTitleABC'
        button.set('text', marker.upper() + ' Page 2')
        with self.assertRaisesRegex(RuntimeError, 'observed 0'):
            flow.Screen(root, PACKAGE).button((marker,), row=True)
        button.set('text', marker + ' Page 2')
        self.assertIs(flow.Screen(root, PACKAGE).button((marker,), row=True), button)

    def test_covered_create_is_tapped_at_fresh_position_after_one_back(self):
        device = NoteDevice('dialog-ime')
        self.assertTrue(self.exercise(device)['coldReopen'])
        self.assertEqual(device.back_count, 1)

    def test_keyboard_dismissal_requires_same_title_and_uncovered_create(self):
        for defect, reason in [('dialog-ime-stays', 'still covers Create'),
                               ('dialog-ime-changes-title', 'named new-page title')]:
            with self.subTest(defect=defect):
                device = NoteDevice(defect)
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.exercise(device)
                self.assertEqual(device.back_count, 1)
                self.assertEqual(device.screen, 'dialog')

    def test_covered_body_is_reported_before_tap_without_dismissing_keyboard(self):
        device = NoteDevice('body-ime')
        with self.assertRaisesRegex(RuntimeError, 'Visible IME covers tap-body'):
            self.exercise(device)
        self.assertEqual(device.focus, 'title')
        self.assertEqual(device.back_count, 0)
        self.assertEqual([target for target, _ in device.text_commands], ['dialog-title'])

    def test_idless_editor_with_text_child(self):
        device = NoteDevice(child_value=True)
        self.assertTrue(self.exercise(device)['coldReopen'])
        self.assertEqual(device.restarts, 1)
        self.assertEqual([target for target, _ in device.text_commands], ['dialog-title', 'body'])

    def test_idless_placeholder_before_and_after_tap_then_actual_text(self):
        for hint in ('  Write here …\n', 'Write here', 'Write here...', 'Hier schreiben …',
                     'Note text, Write here …', 'Hier schreiben …\nNotiztext'):
            with self.subTest(hint=hint):
                device = NoteDevice(child_value=True)
                device.empty_editor_hint = hint
                self.assertTrue(self.exercise(device)['coldReopen'])
                self.assertEqual([target for target, _ in device.text_commands], ['dialog-title', 'body'])

    def test_placeholder_must_be_a_complete_known_label_on_one_field(self):
        for hint in ('Write here another note', 'Hier schreiben …xyz', 'Note text Hier schreiben'):
            with self.subTest(hint=hint):
                device = NoteDevice(child_value=True)
                device.empty_editor_hint = hint
                with self.assertRaisesRegex(RuntimeError, 'one note body, observed 0'):
                    self.exercise(device)
        device = NoteDevice('ambiguous', child_value=True)
        device.empty_editor_hint = 'Write here …'
        with self.assertRaisesRegex(RuntimeError, 'one note body, observed 2'):
            self.exercise(device)

    def test_idless_body_binding_rejects_other_editors_and_changed_focus(self):
        for defect, reason in [('another-editor-after-input', 'editable after the note title, observed 2'),
                               ('search-stole-focus', 'no unambiguous Android input focus'),
                               ('title-in-search-only', 'editable after the note title, observed 2')]:
            with self.subTest(defect=defect):
                device = NoteDevice(defect, child_value=True)
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.exercise(device)
                self.assertEqual(device.restarts, 0)
                self.assertEqual([target for target, _ in device.text_commands], ['dialog-title', 'body'])

    def test_duplicate_idless_label_stops_before_input(self):
        device = NoteDevice('ambiguous', child_value=True)
        with self.assertRaisesRegex(RuntimeError, 'one note body, observed 2'):
            self.exercise(device)
        self.assertEqual([target for target, _ in device.text_commands], ['dialog-title'])
        self.assertEqual(device.restarts, 0)

    def test_reject_wrong_or_ambiguous_focus_before_body_input(self):
        for defect, reason in [('stuck-title', 'retained input focus'), ('ambiguous', 'one note body')]:
            with self.subTest(defect=defect):
                device = NoteDevice(defect)
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.exercise(device)
                self.assertEqual([target for target, _ in device.text_commands], ['dialog-title'])
                self.assertEqual(device.restarts, 0)

    def test_reopen_must_preserve_both_exact_markers(self):
        for defect, reason in [('wrong-reopened-title', 'title changed'),
                               ('wrong-reopened-body', 'reopened note body')]:
            with self.subTest(defect=defect):
                device = NoteDevice(defect)
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.exercise(device)
                self.assertEqual(device.restarts, 1)
                self.assertEqual([target for target, _ in device.text_commands], ['dialog-title', 'body'])


if __name__ == '__main__':
    unittest.main()
