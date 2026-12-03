"""Run the #810 comparison on a fresh GitHub-hosted AVD with the verified beta."""
from contextlib import redirect_stdout
import importlib.util
import json
import os
from pathlib import Path
import re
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
                fields.append(dict(field=field_id, bounds=bounds, focused=n.get('focused') == 'true'))
        result['editors'] = fields
    return result


def public_failure(error):
    # No command output, private evidence, or free-form UI text on the job log.
    if isinstance(error, RuntimeError):
        reason = re.sub(r'FocusTitle[0-9a-f]{12}', 'synthetic-title', str(error))
        if re.fullmatch(r'[A-Za-z0-9 /.,:()_-]{1,180}', reason):
            return reason
    return type(error).__name__


def main():
    os.umask(0o077)
    summary = dict(scope='debug-beta native WebView comparison', package=PACKAGE, status='failed')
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
                    return session.adb(owned, state, args, timeout)
                if adb(['shell', 'pm', 'list', 'packages', PACKAGE], 15).strip():
                    raise RuntimeError('The fresh comparison AVD already contains the beta')
                native.install(adb, apk, apk_sha)
                native.installed_bytes(adb, PACKAGE, apk_sha, evidence / 'installed.apk')
                native.cold_start(adb, owned, PACKAGE, evidence, 'first')
                result = note_focus.run(adb, PACKAGE, evidence,
                    lambda: native.cold_start(adb, owned, PACKAGE, evidence, 'reopened-process'))
                if result.get('status') != 'passed':
                    raise RuntimeError('Missing completed focus and reopen checks')
                summary['noteChecks'] = result
                return 0

            # The owner prints raw Android service output during startup.
            # Only the restricted summary below belongs in the public job log.
            with (evidence / 'owner.log').open('x') as private_log, redirect_stdout(private_log), \
                    owner.signals(), session.locks(session.lock_paths(cfg)):
                try:
                    session.prepare(owner, cfg)
                    if session.run_session(owner, cfg, run_tests=exercise) != 0 or 'noteChecks' not in summary:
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
            trace = read(evidence / 'note-actions.jsonl')
            summary['taps'] = [obj for line in trace.splitlines()
                               if 'action' in (obj := json.loads(line))]
            (ARTIFACTS / 'focus-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    return int(summary['status'] != 'passed')


if __name__ == '__main__':
    sys.exit(main())
