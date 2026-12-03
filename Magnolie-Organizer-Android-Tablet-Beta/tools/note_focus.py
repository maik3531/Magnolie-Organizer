"""Observe note input through the production WebView's Android accessibility tree."""
import json
import re
import time
import uuid

from note_focus_state import capture


EDIT = 'android.widget.EditText'
BODY_LABELS = (('Note text', 'Write here'), ('Notiztext', 'Hier schreiben'))
BOUNDS = re.compile(r'\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]')


def unique(nodes, role):
    if len(nodes) != 1:
        raise RuntimeError(f'Expected one {role}, observed {len(nodes)}')
    return nodes[0]


def labels(node):
    return [value.strip() for item in node.iter('node')
            for key in ('text', 'content-desc') if (value := item.get(key, '')).strip()]


def empty_editor_label(value):
    # The WebView can expose the :empty::before text instead of the ARIA label.
    # Keep the full EN/DE strings, including combined name/description variants.
    if not value:
        return False
    label = ' '.join(value.split())
    label = re.sub(r'(Write here|Hier schreiben)\s*(?:…|\.\.\.)', r'\1', label)
    for name, hint in BODY_LABELS:
        if label in (name, hint, name + ' ' + hint, hint + ' ' + name,
                     name + ', ' + hint, hint + ', ' + name):
            return True
    return False


def resource(node):
    return node.get('resource-id', '').rsplit('/', 1)[-1]


class Screen:
    def __init__(self, root, package, ime_sources=()):
        self.ime_bounds = []
        for source in ime_sources:
            if not re.search(r'\bvisible=true\b', source):
                continue
            frame = re.search(r'\bframe=(\[-?\d+,-?\d+\]\[-?\d+,-?\d+\])', source)
            if not frame:
                raise RuntimeError('Visible IME has no readable frame')
            self.ime_bounds.append(tuple(map(int, BOUNDS.fullmatch(frame[1]).groups())))
        self.parents = {child: parent for parent in root.iter() for child in parent}
        self.controls = set()
        for web in root.iter('node'):
            if web.get('class') == 'android.webkit.WebView' and web.get('package') == package:
                self.controls.update(n for n in web.iter('node') if n.get('package') == package
                                     and n.get('enabled') == 'true'
                                     and n.get('visible-to-user') != 'false')

    def button(self, names, row=False):
        # Chromium may expose the uppercased tab text, its title, or both.
        # Only fixed localized actions permit a case/spacing variant or one repeat.
        actions = set()
        if not row:
            for name in names:
                label = ' '.join(name.split()).casefold()
                actions.update((label, label + ' ' + label))

        def matches(label):
            if row:
                # A saved page label can include the page number and modification date.
                return any(label == name or label.startswith((name + ' ', name + '\n'))
                           for name in names)
            return ' '.join(label.split()).casefold() in actions
        return unique([n for n in self.controls if n.get('class') == 'android.widget.Button'
                       and any(matches(label) for label in labels(n))], 'button ' + names[0])

    def title(self, marker):
        fields = [n for n in self.controls if n.get('class') == EDIT and resource(n) == 'notiz-titel']
        if not fields:
            fields = [n for n in self.controls if n.get('class') == EDIT
                      and not resource(n) and n.get('text') == marker]
        field = unique(fields, 'note title')
        if field.get('text') != marker:
            raise RuntimeError('The note title changed')
        return field

    def webview(self, node):
        while node.get('class') != 'android.webkit.WebView':
            node = self.parents[node]
        return node

    def body_after_title(self, title):
        # Non-editable wrappers can change when Chromium exposes the typed
        # value. Bind the editable sequence within this title's own WebView.
        web = self.webview(title)
        fields = [n for n in web.iter('node') if n in self.controls and n.get('class') == EDIT
                  and self.webview(n) is web]
        index = fields.index(title)
        body = unique(fields[index + 1:], 'editable after the note title')
        if resource(body):
            raise RuntimeError('Expected an ID-less note body after the title')
        return tuple(resource(n) for n in fields[:index + 1]), body

    def verified_body(self, title, prefix):
        if prefix is None:
            return unique([n for n in self.controls if resource(n) == 'notiz-text'
                           and self.webview(n) is self.webview(title)], 'identified note body')
        observed, editor = self.body_after_title(title)
        if observed != prefix:
            raise RuntimeError('Editable sequence through the note title changed')
        return editor

    def body(self):
        fields = [n for n in self.controls if resource(n) == 'notiz-text']
        if not fields:
            fields = [n for n in self.controls if n.get('class') == EDIT and not resource(n)
                      and any(empty_editor_label(n.get(key)) for key in ('content-desc', 'text', 'hint'))]
        return unique(fields, 'note body')

    def require_focus(self, field, role):
        subtree = set(field.iter('node'))
        focused = {n for n in self.controls if n.get('focused') == 'true'}
        if not focused.intersection(subtree) or any(n.get('class') == EDIT for n in focused - subtree):
            raise RuntimeError(f'{role} has no unambiguous Android input focus')

    def bounds(self, node):
        boxes = []
        while node is not None:
            if node.tag == 'node':
                match = BOUNDS.fullmatch(node.get('bounds', ''))
                if not match:
                    raise RuntimeError('Missing accessibility bounds')
                boxes.append(tuple(map(int, match.groups())))
            node = self.parents.get(node)
        left, top = max(0, max(b[0] for b in boxes)), max(0, max(b[1] for b in boxes))
        right, bottom = min(b[2] for b in boxes), min(b[3] for b in boxes)
        if left >= right or top >= bottom:
            raise RuntimeError('The target has no visible area')
        return left, top, right, bottom


def body_value(field):
    # Some WebViews expose the contenteditable value on a child text node.
    own = field.get('text', '')
    if own and not empty_editor_label(own):
        return own
    return ''.join(n.get('text', '') for n in field.iter('node')
                   if n is not field and not empty_editor_label(n.get('text')))


def run(adb, package, evidence, restart):
    suffix = uuid.uuid4().hex[:12]
    title, body = 'FocusTitle' + suffix, 'FocusBody' + suffix

    def trace(event):
        with (evidence / 'note-actions.jsonl').open('a', encoding='utf-8') as log:
            log.write(json.dumps(dict(unixNs=time.time_ns(), **event)) + '\n')

    def observe(stage):
        root = capture(adb, package, evidence, stage)
        state = json.loads((evidence / f'note-focus-{stage}.json').read_text(encoding='utf-8'))
        screen = Screen(root, package, state['imeInsets'])
        focused = [dict(id=resource(n), nodeClass=n.get('class'), bounds=n.get('bounds'))
                   for n in screen.controls if n.get('focused') == 'true']
        trace(dict(stage=stage, focused=sorted(focused, key=lambda n: (n['id'], n['bounds'] or ''))))
        return screen

    def tap(screen, node, action):
        left, top, right, bottom = screen.bounds(node)
        x, y = (left + right) // 2, (top + bottom) // 2
        if action == 'tap-body':
            x, y = left + min(8, (right - left) // 2), top + min(8, (bottom - top) // 2)
        covered = any(l <= x < r and t <= y < b for l, t, r, b in screen.ime_bounds)
        trace(dict(action=action, bounds=[left, top, right, bottom], x=x, y=y, coveredByIme=covered))
        if covered:
            if action == 'create':
                return False
            raise RuntimeError(f'Visible IME covers {action} at ({x}, {y})')
        adb(['shell', 'input', 'tap', str(x), str(y)], 10)
        return True

    def tap_button(screen, names, action, row=False):
        tap(screen, screen.button(names, row), action)

    notes = ('Notes', 'Notizen')
    tap_button(observe('start'), notes, 'notes')
    tap_button(observe('notes'), ('New page', 'Neue Seite'), 'new-page')
    dialog = observe('create-dialog')
    create = ('Create', 'Anlegen')
    dialog.button(create)
    # The new-page dialog deliberately focuses its title on opening.
    field = unique([n for n in dialog.controls if n.get('class') == EDIT
                    and n.get('focused') == 'true' and re.fullmatch(r'(?:feld-[0-9]+)?', resource(n))],
                   'focused new-page title')
    dialog.require_focus(field, 'New-page title')
    adb(['shell', 'input', 'text', title], 10)
    dialog_field = resource(field)

    def create_page(stage):
        screen = observe(stage)
        field = unique([n for n in screen.controls if n.get('class') == EDIT
                        and resource(n) == dialog_field and n.get('text') == title], 'named new-page title')
        screen.require_focus(field, 'New-page title')
        return tap(screen, screen.button(create), 'create')

    if not create_page('named-dialog'):
        # A keyboard covering the dialog button is a setup obstacle. Re-read
        # the same dialog and its fresh coordinates after exactly one BACK.
        trace(dict(action='dismiss-dialog-ime'))
        adb(['shell', 'input', 'keyevent', 'KEYCODE_BACK'], 10)
        if not create_page('named-dialog-after-ime'):
            raise RuntimeError('Visible IME still covers Create after BACK')

    screen = observe('created')
    field = screen.title(title)
    if field.get('focused') != 'true':
        tap(screen, field, 'focus-title')
    screen = observe('before-body')
    screen.require_focus(screen.title(title), 'Note title')
    editor = screen.body()
    if body_value(editor):
        raise RuntimeError('The new note body is not empty')
    tap(screen, editor, 'tap-body')
    screen = observe('after-tap')
    field = screen.title(title)
    editor = screen.body()
    if field.get('focused') == 'true':
        raise RuntimeError('The note title retained input focus after the body tap')
    screen.require_focus(editor, 'Note body')
    prefix = None
    if not resource(editor):
        prefix, paired = screen.body_after_title(field)
        if paired is not editor:
            raise RuntimeError('Focused note body does not follow its title')
    adb(['shell', 'input', 'text', body], 10)
    screen = observe('after-input')
    editor = screen.verified_body(screen.title(title), prefix)
    screen.require_focus(editor, 'Note body after typing')
    if body_value(editor) != body:
        raise RuntimeError('The note body did not receive exactly the input marker')

    restart()
    tap_button(observe('restart'), notes, 'reopen-notes')
    tap_button(observe('reopen-list'), (title,), 'reopen-note', row=True)
    screen = observe('reopened')
    editor = screen.verified_body(screen.title(title), prefix)
    if body_value(editor) != body:
        raise RuntimeError('The reopened note body differs from the input marker')
    return dict(status='passed', bodyFocus=True, titleUnchanged=True, coldReopen=True)
