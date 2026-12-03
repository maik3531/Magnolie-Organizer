"""Run the #810 comparison on a fresh GitHub-hosted AVD with the verified beta."""
from contextlib import redirect_stdout
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

TABLET = Path(__file__).resolve().parents[2] / 'Magnolie-Organizer-Android-Tablet-Beta'
TOOLS = TABLET / 'tools'
ARTIFACTS = TABLET / 'artifacts'
sys.path.insert(0, str(TOOLS))
import note_focus

spec = importlib.util.spec_from_file_location('tablet_release_native', TOOLS / 'release-native.py')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
session = native.session
PACKAGE = session.BETA_PACKAGE
CURRENT_WEBVIEW = r'Current WebView package \(name, version\):\s*\(([\w.]+),\s*([\d.]+)\)'
STAGES = ('start', 'notes', 'create-dialog', 'named-dialog', 'named-dialog-after-ime', 'created', 'before-body',
          'after-tap', 'after-input', 'restart', 'reopen-list', 'reopened')


def read(path):
    return path.read_text(encoding='utf-8') if path.is_file() else ''


def sample(directory, stage):
    prefix = directory / ('note-focus-' + stage)
    meta_path = prefix.with_suffix('.json')
    if not meta_path.exists():
        return None
    meta = json.loads(read(meta_path))
    ime = read(directory / f'note-focus-{stage}-input-method.txt')
    shown = re.search(r'\bmInputShown=(true|false)', ime)
    result = dict(stage=stage, captured=meta.get('captured', False),
                  appWindow=PACKAGE + '/' in meta.get('windowFocus', ''),
                  imeShown=shown.group(1) == 'true' if shown else None,
                  screenSizes=re.findall(r'\b\d+x\d+\b', meta.get('displaySize', '')),
                  durationMs=meta.get('endMs'))
    insets = []
    for line in meta.get('imeInsets', []):
        rect = re.search(r'\bframe=(\[-?\d+,-?\d+\]\[-?\d+,-?\d+\])', line)
        visible = re.search(r'\bvisible=(true|false)', line)
        if rect and visible:
            insets.append({'bounds': rect.group(1), 'visible': visible.group(1) == 'true'})
    result['imeInsets'] = insets
    source = read(directory / f'note-focus-{stage}-ui.xml')
    if source:
        try:
            tree = ET.fromstring(source)
        except ET.ParseError:
            return result
        # Only this fresh comparison AVD is sampled. Whitelist the expected
        # button/field vocabulary; retain role, resource id and geometry.
        controls = []
        vocabulary = re.compile(r'notes?|notiz(?:en|text)?|new page|neue seite|create|anlegen|'
                                r'open organizer|organizer öffnen|heading|überschrift|write here|'
                                r'focus(?:title|body)[0-9a-f]{12}', re.I)
        for node in tree.iter('node'):
            if node.get('package') != PACKAGE:
                continue
            label = ' | '.join(filter(None, (node.get('text'), node.get('content-desc'))))
            if vocabulary.search(label):
                controls.append(dict(role=node.get('class'), id=node.get('resource-id'),
                                     labels=[m.group() for m in vocabulary.finditer(label)][:8],
                                     focused=node.get('focused'), bounds=node.get('bounds')))
        result['noteControls'] = controls[:30]
        result['appNodeCount'] = sum(n.get('package') == PACKAGE for n in tree.iter('node'))
        fields = []
        for n in tree.iter('node'):
            if n.get('package') != PACKAGE or not n.get('class', '').endswith('EditText'):
                continue
            field_id = n.get('resource-id', '').rsplit('/', 1)[-1]
            if field_id not in ('notiz-titel', 'notiz-text', 'notiz-suche'):
                field_id = 'dialog' if re.fullmatch(r'feld-\d+', field_id) else 'other'
            bounds = n.get('bounds', '')
            if note_focus.BOUNDS.fullmatch(bounds):
                safe_labels = {}
                for key in ('text', 'content-desc', 'hint'):
                    label = n.get(key, '')
                    if re.fullmatch(r'[\s\u200b]*(?:Write here|Hier schreiben|Note text|Notiztext|Focus(?:Body|Title)[0-9a-f]{12})[. …\s\u200b]*',label):
                        safe_labels[key] = label
                fields.append(dict(field=field_id, bounds=bounds, focused=n.get('focused') == 'true',
                                   diagnosticLabels=safe_labels))
        result['editors'] = fields
    return result


def public_failure(error):
    # No command output, private evidence, or free-form UI text on the job log.
    if isinstance(error, RuntimeError):
        reason = re.sub(r'FocusTitle[0-9a-f]{12}', 'synthetic-title', str(error))
        if re.fullmatch(r'[A-Za-z0-9 /.,:()_-]{1,180}', reason):
            return reason
    return type(error).__name__


def compare_hidden_keyboard(adb, evidence, restart, original_error, result):
    # Use this control only for a measured pre-tap obstruction. A lost focus
    # after a real tap is a different failure and must keep its own evidence.
    if not (str(original_error) == 'The target has no visible area' or
            re.fullmatch(r'Visible IME covers tap-body at \(\d+, \d+\)', str(original_error))):
        return
    before = evidence / 'note-focus-before-body-ui.xml'
    if not before.is_file() or (evidence / 'note-focus-after-tap.json').exists():
        return

    def screen(stage):
        root = note_focus.capture(adb, PACKAGE, evidence, 'control-' + stage)
        meta = json.loads(read(evidence / f'note-focus-control-{stage}.json'))
        return note_focus.Screen(root, PACKAGE, meta['imeInsets'])

    def target(view, node, at_start=False):
        left, top, right, bottom = view.bounds(node)
        if at_start:
            return left + min(8, (right - left) // 2), top + min(8, (bottom - top) // 2)
        return (left + right) // 2, (top + bottom) // 2

    def covered(view, point):
        x, y = point
        return any(l <= x < r and t <= y < b for l, t, r, b in view.ime_bounds)

    def tap(view, node, action, at_start=False):
        point = target(view, node, at_start)
        if covered(view, point):
            raise RuntimeError('Visible IME covers control ' + action)
        result['taps'].append(dict(action=action, x=point[0], y=point[1]))
        adb(['shell', 'input', 'tap', *map(str, point)], 10)

    result.update(status='failed', taps=[])
    try:
        title = note_focus.unique([n.get('text') for n in ET.parse(before).iter('node')
            if n.get('package') == PACKAGE and n.get('class') == note_focus.EDIT
            and n.get('focused') == 'true' and re.fullmatch(r'FocusTitle[0-9a-f]{12}', n.get('text', ''))],
            'focused synthetic title')
        body = 'FocusBody' + title.removeprefix('FocusTitle')
        view = screen('before')
        view.require_focus(view.title(title), 'Control title')
        editor = view.body()
        if note_focus.body_value(editor):
            raise RuntimeError('Control note was not empty')
        if not any(r > l and b > t for l, t, r, b in view.ime_bounds):
            raise RuntimeError('No visible IME rectangle before control')
        try:
            point = target(view, editor, True)
        except RuntimeError as error:
            if str(error) != 'The target has no visible area':
                raise
        else:
            if not covered(view, point):
                raise RuntimeError('Original obstruction changed before control')
        adb(['shell', 'input', 'keyevent', 'KEYCODE_BACK'], 10)
        view = screen('hidden')
        if any(r > l and b > t for l, t, r, b in view.ime_bounds):
            raise RuntimeError('Control BACK did not hide the IME')
        view.title(title)
        editor = view.body()
        if note_focus.body_value(editor):
            raise RuntimeError('Control note changed while hiding keyboard')
        tap(view, editor, 'body', at_start=True)
        view = screen('after-tap')
        if view.title(title).get('focused') == 'true':
            raise RuntimeError('Control title retained focus')
        editor = view.body()
        view.require_focus(editor, 'Control body')

        prefix = None
        if not note_focus.resource(editor):
            prefix, paired = view.body_after_title(view.title(title))
            if paired is not editor:
                raise RuntimeError('Control body does not follow its title')
        adb(['shell', 'input', 'text', body], 10)
        view = screen('after-input')
        view.title(title)
        if note_focus.body_value(view.verified_body(view.title(title), prefix)) != body:
            raise RuntimeError('Control body differs after typing')
        restart()
        view = screen('restart')
        tap(view, view.button(('Notes', 'Notizen')), 'notes')
        view = screen('list')
        tap(view, view.button((title,), row=True), 'saved-page')
        view = screen('reopened')
        view.title(title)
        if note_focus.body_value(view.verified_body(view.title(title), prefix)) != body:
            raise RuntimeError('Control body differs after cold reopen')
        result.update(status='passed', keyboardHiddenBeforeTap=True, titleUnchanged=True, coldReopen=True)
    except Exception as error:
        result['failure'] = public_failure(error)


def compare_rules(adb, owner, state, candidate, summary, evidence):
    if state['runtimeApi'] != 35 or state['runtimeAbi'] != 'x86_64':
        raise RuntimeError('Instrumentation needs the API 35 x86_64 owned emulator')
    test = ARTIFACTS / candidate['testApk']
    test_hash = native.sha256(test)
    if not candidate['instrumentationTestOnly'] or test_hash != candidate['testApkSha256']:
        raise RuntimeError('Unexpected test APK')
    installed = adb(['install', '-t', str(test)], 90)
    if installed.strip().splitlines()[-1] != 'Success':
        raise RuntimeError('Instrumentation installation failed')
    native.installed_bytes(adb, PACKAGE + '.test', test_hash, evidence / 'installed-test.apk')
    summary['testApkSha256'] = test_hash
    adb(['shell', 'settings', 'put', 'secure', 'show_ime_with_hard_keyboard', '1'], 10)
    adb(['shell', 'wm', 'size', '800x660'], 10)
    adb(['shell', 'wm', 'density', '160'], 10)
    variants = summary['instrumentationComparisons'] = []
    for stage in ('note-layout-probe', 'note-layout-reopen'):
        session.prepare_test_process(owner, state, stage)
        output = adb(['shell', 'am', 'instrument', '-w', '-r', '-e', 'stage', stage,
                      '-e', 'variant', 'packaged', '-e', 'case', stage,
                      '-e', 'injector', 'shell', PACKAGE + '.test/' +
                      'io.gitlab.maik3531.magnolietabletbeta.NativeTabletInstrumentation'], 120)
        marker = 'INSTRUMENTATION_RESULT: stream='
        if marker not in output:
            raise RuntimeError('No instrumentation result for ' + stage)
        proof, _ = json.JSONDecoder().raw_decode(output.split(marker, 1)[1].lstrip())
        if proof.get('sourceHash') != candidate['sourceHash'] or proof.get('stage') != stage:
            raise RuntimeError('Unbound instrumentation result')
        checks = [c for c in proof['checks'] if c['name'].startswith(('note surface: ', 'cold reopen: ')) or c['name'] in (
            'note layout geometry', 'actual body tap', 'original body unreachable',
            'trusted focus then native keys and independent fields after SaveACK')]
        error = str(proof.get('error') or '')
        diagnostic = next((line.strip() for line in error.splitlines() if line.strip()), '')[:240]
        variants.append(dict(variant='packaged', stage=stage, checks=checks, passed=proof.get('passed') is True,
                             diagnostic=diagnostic))
        if proof.get('passed') is not True or not re.search(r'INSTRUMENTATION_CODE:\s*-1\b', output):
            raise RuntimeError('Incomplete measurement on ' + stage)
        names = {c['name'] for c in checks}
        required = ({'trusted focus then native keys and independent fields after SaveACK'}
                    if stage == 'note-layout-probe' else {'cold reopen: process changed',
                    'cold reopen: same note ID and exact editor values', 'cold reopen: exact vault values'})
        if not required <= names:
            raise RuntimeError('Incomplete instrumentation checks on ' + stage)
    return dict(status='passed', scope='instrumented debug WebView on the same signed beta bytes')


def main(compact_only=False):
    os.umask(0o077)
    summary = dict(scope='debug-beta native WebView comparison', package=PACKAGE, status='failed')
    if compact_only:
        summary.update(scope='compact instrumented debug WebView cold reopen only',
                       independentStandardFlow='not run in this isolated comparison')
    with tempfile.TemporaryDirectory(prefix='tablet-note-probe-') as temp:
        evidence = Path(temp)
        try:
            native.resource_limits()
            session.pin_two_cpus()
            source = json.loads(read(ARTIFACTS / 'sources.json'))
            candidate = json.loads(read(ARTIFACTS / 'candidate.json'))
            apk = ARTIFACTS / candidate['name']
            apk_sha = source['apkSha256']
            if apk_sha != native.sha256(apk):
                raise RuntimeError('Current beta APK differs from the bound source receipt')
            summary.update(commit=source['portCommit'], apkSha256=apk_sha)
            cfg = session.parser().parse_args(['run', '--main-slot-granted', '--api', '35',
                '--image', 'google_apis', '--boot-timeout', '180', '--runtime', '850',
                '--progress', '30', '--state', str(evidence / 'owner.json')])
            owner = session.Owner(runtime=850, progress=30)

            def exercise(owned, state):
                summary.update(runtimeApi=state['runtimeApi'], runtimeAbi=state['runtimeAbi'])
                provider = re.search(CURRENT_WEBVIEW, state['webviewRuntime'])
                if not provider:
                    raise RuntimeError('Missing observed WebView provider and version')
                summary['webview'] = dict(package=provider[1], version=provider[2])
                def adb(args, timeout):
                    try:
                        return session.adb(owned, state, args, timeout)
                    except subprocess.CalledProcessError as error:
                        # Paths, typed note values and device output remain private.
                        command = args[0] if args[0] in ('install', 'shell', 'pull', 'logcat') else 'device'
                        if command == 'shell' and len(args) > 1 and args[1] in (
                                'am', 'pm', 'input', 'wm', 'settings', 'dumpsys', 'uiautomator', 'ps'):
                            command += ' ' + args[1]
                        summary['adbFailure'] = dict(command=command, exitCode=error.returncode)
                        raise
                if adb(['shell', 'pm', 'list', 'packages', PACKAGE], 15).strip():
                    raise RuntimeError('The fresh comparison AVD already contains the beta')
                native.install(adb, apk, apk_sha)
                native.installed_bytes(adb, PACKAGE, apk_sha, evidence / 'installed.apk')
                if compact_only:
                    summary['compactLayout'] = compare_rules(adb, owned, state, candidate, summary, evidence)
                    if summary['compactLayout'].get('status') != 'passed':
                        raise RuntimeError('Compact note write or cold reopen did not complete')
                    return 0
                def restart(stage):
                    native.cold_start(adb, owned, PACKAGE, evidence, stage)
                try:
                    native.cold_start(adb, owned, PACKAGE, evidence, 'first')
                    try:
                        result = note_focus.run(adb, PACKAGE, evidence, lambda: restart('reopened-process'))
                    except RuntimeError as error:
                        control = {}
                        compare_hidden_keyboard(adb, evidence, lambda: restart('control-process'), error, control)
                        if control:
                            summary['hiddenKeyboardControl'] = control
                        raise
                    if result.get('status') != 'passed':
                        raise RuntimeError('Missing completed focus and reopen checks')
                    summary['noteChecks'] = result
                finally:
                    try:
                        summary['compactLayout'] = compare_rules(adb, owned, state, candidate, summary, evidence)
                    except Exception as error:
                        summary['compactLayout'] = dict(status='failed', failure=public_failure(error))
                if summary['compactLayout']['status'] != 'passed':
                    raise RuntimeError('Compact keyboard comparison failed')
                return 0

            # The owner prints raw Android service output during startup.
            # Only the restricted summary below belongs in the public job log.
            with (evidence / 'owner.log').open('x') as private_log, redirect_stdout(private_log), \
                    owner.signals(), session.locks(session.lock_paths(cfg)):
                try:
                    session.prepare(owner, cfg)
                    required = 'compactLayout' if compact_only else 'noteChecks'
                    if session.run_session(owner, cfg, run_tests=exercise) != 0 or required not in summary:
                        raise RuntimeError('Emulator session exited before note checks completed')
                finally:
                    summary['ownerPhase'] = owner.state.get('phase')
                    owner.close()
                if owner.state.get('stateWriteError'):
                    raise RuntimeError('Emulator owner state could not be recorded')
            summary['status'] = 'passed'
        except Exception as error:
            summary['failure'] = public_failure(error)
        finally:
            summary['stages'] = [item for stage in STAGES if (item := sample(evidence, stage))]
            if 'hiddenKeyboardControl' in summary:
                control_stages = ('before', 'hidden', 'after-tap', 'after-input', 'restart', 'list', 'reopened')
                summary['hiddenKeyboardControl']['stages'] = [item for stage in control_stages
                    if (item := sample(evidence, 'control-' + stage))]
            trace = read(evidence / 'note-actions.jsonl')
            summary['taps'] = [obj for line in trace.splitlines()
                               if 'action' in (obj := json.loads(line))]
            (ARTIFACTS / 'focus-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    return int(summary['status'] != 'passed')


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--compact-only']):
        sys.exit('Expected no arguments or --compact-only')
    sys.exit(main(compact_only=bool(sys.argv[1:])))
