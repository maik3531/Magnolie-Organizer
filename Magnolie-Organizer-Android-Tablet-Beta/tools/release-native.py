#!/usr/bin/env python3
"""Start the exact production APK in the existing disposable emulator owner (#810).

This is package installation/start evidence, not full UI or data-retention
acceptance. No instrumentation APK, debug signer, physical device, uninstall,
clear-data command or production-package modification is used.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ACTIVITY = 'io.gitlab.maik3531.magnolietabletbeta.MainActivity'
API = 35
ABI = 'x86_64'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


session = load_module('tablet_release_session', ROOT / 'tools/emulator-session.py')


def sha256(path):
    path = path.absolute()
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise ValueError('A regular input file is required')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_json(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('Duplicate JSON field')
            value[key] = item
        return value
    sha256(path)
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('Native input report is oversized')
    value = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError('Native input report must be an object')
    return value


def validate_inputs(gate, policy_path, report_path, apk, previous_apk):
    policy = gate.load_policy(policy_path)
    report = read_json(report_path)
    actual = gate.verify_package(apk, policy, session.SDK)
    expected = dict(schema=1, status='passed', policySha256=sha256(policy_path),
                    sourceCommit=policy['sourceCommit'], **actual)
    # The static report can carry further source/build evidence, but every
    # independently re-read package fact must match it exactly.
    if any(type(report.get(key)) is not type(value) or report[key] != value for key, value in expected.items()):
        raise ValueError('Package report does not match the final APK and policy')
    previous = None
    if policy['mode'] == 'upgrade':
        if previous_apk is None or sha256(previous_apk) != policy['previousApkSha256']:
            raise ValueError('The approved previous production APK is required')
        previous = gate.verify_package(previous_apk, policy, session.SDK, expected_version=False)
        if (previous['versionCode'] != policy['previousVersionCode'] or
                previous['versionCode'] >= actual['versionCode'] or
                previous['applicationId'] != actual['applicationId'] or
                previous['signerSha256'] != actual['signerSha256']):
            raise ValueError('Previous production APK is not an allowed upgrade source')
    elif previous_apk is not None:
        raise ValueError('Initial production mode must not pretend to have an upgrade source')
    return policy, report, actual, previous


def app_pids(output, package):
    rows = [line.split() for line in output.splitlines() if line.strip()]
    if not rows or rows[0] not in (['PID', 'NAME'], ['PID', 'CMD']):
        raise RuntimeError('Cannot read the app process table')
    result = []
    for row in rows[1:]:
        if len(row) != 2 or not row[0].isdigit() or int(row[0]) <= 0:
            raise RuntimeError('Invalid app process table')
        if row[1] == package:
            result.append(int(row[0]))
    if len(result) > 1:
        raise RuntimeError('Ambiguous app process identity')
    return result


def ready_generation(log, pid):
    phases = {}
    for event, observed_pid, generation in re.findall(
            r'\bMagnolieStartup\s*:\s+event=([A-Z_]+) '
            r'pid=([1-9][0-9]*) generation=([0-9]+)\b', log):
        if int(observed_pid) == pid:
            phases.setdefault(int(generation), set()).add(event)
    latest = max(phases) if phases else None
    return latest if latest is not None and {'NATIVE_READY', 'READY_REPLY'} <= phases[latest] else None


def resumed(output, package):
    component = re.escape(package + '/' + ACTIVITY)
    return bool(re.search(r'(?:mResumedActivity:|topResumedActivity=)[^\n]*\s' +
                          component + r'(?=\s|\})', output))


def visible_webview(xml, package):
    if len(xml) > 4 * 1024 * 1024 or '<!DOCTYPE' in xml or '<!ENTITY' in xml:
        raise RuntimeError('Unsupported UI hierarchy')
    tree = ET.fromstring(xml)
    if tree.tag != 'hierarchy':
        raise RuntimeError('No Android UI hierarchy')
    def visible(node):
        bounds = re.fullmatch(r'\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]', node.get('bounds', ''))
        if not bounds or node.get('enabled') != 'true':
            return False
        left, top, right, bottom = map(int, bounds.groups())
        return min(right, 1280) > max(left, 0) and min(bottom, 800) > max(top, 0)
    for node in tree.iter('node'):
        if (node.get('class') != 'android.webkit.WebView' or
                node.get('package') != package or not visible(node)):
            continue
        # A WebView container alone could still be blank. Require rendered,
        # accessible content belonging to the same installed production app.
        if any(child is not node and child.get('package') == package and visible(child) and
               (child.get('text', '').strip() or child.get('content-desc', '').strip())
               for child in node.iter('node')):
            return True
    return False


def installed_bytes(adb, package, expected_sha, destination):
    output = adb(['shell', 'pm', 'path', package], 20)
    rows = [line.strip() for line in output.splitlines() if line.strip()]
    if (len(rows) != 1 or not re.fullmatch(r'package:/data/app/[A-Za-z0-9_./~+=-]+/base\.apk', rows[0]) or
            any(part in ('.', '..') for part in rows[0].split('/'))):
        raise RuntimeError('Expected exactly one installed base APK, without splits')
    if destination.exists() or destination.is_symlink():
        raise RuntimeError('Installed APK readback path is not fresh')
    adb(['pull', rows[0][len('package:'):], str(destination)], 60)
    observed = sha256(destination)
    if observed != expected_sha:
        raise RuntimeError('Installed APK bytes differ from the approved final APK')
    destination.unlink()
    return observed


def install(adb, apk, expected_sha, upgrade=False):
    if sha256(apk) != expected_sha:
        raise RuntimeError('APK changed before installation')
    result = adb(['install', *(['-r'] if upgrade else []), str(apk)], 120)
    lines = [line.strip() for line in result.splitlines() if line.strip()]
    if not lines or lines[-1] != 'Success' or 'Failure [' in result:
        raise RuntimeError('Production APK installation did not succeed')
    if sha256(apk) != expected_sha:
        raise RuntimeError('APK changed during installation')


def startup_error(log):
    # WebView 124 can deliberately leave an empty variations seed file when
    # its service has no new seed. Keep the line in evidence, but require
    # actual app readiness and rendered content before treating startup as OK.
    empty_seed = re.compile(
        r"\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+\d+\s+E\s+chromium\s*:"
        r" \[\d+/\d+\.\d+:ERROR:variations_seed_loader\.cc\(37\)\] Seed missing signature\.")
    failure = re.compile(r"FATAL EXCEPTION|Fatal signal|\bANR in\b|\bE\s+chromium\s*:")
    return any(failure.search(line) and not empty_seed.fullmatch(line) for line in log.splitlines())


def cold_start(adb, owner, package, evidence, stage):
    if adb(['shell', 'am', 'force-stop', package], 15).strip():
        raise RuntimeError('Cannot stop the app for a cold start')
    if app_pids(adb(['shell', 'ps', '-A', '-o', 'PID,NAME'], 15), package):
        raise RuntimeError('App process survived force-stop')
    adb(['logcat', '-c'], 15)  # Only this newly created synthetic emulator.
    started = adb(['shell', 'am', 'start', '-W', '-n', package + '/' + ACTIVITY], 30)
    if 'Status: ok' not in started.splitlines() or re.search(r'(?m)^Error', started):
        raise RuntimeError('Production activity did not report a successful start')
    (evidence / (stage + '-start.txt')).write_text(started, encoding='utf-8')
    deadline = min(owner.deadline, time.monotonic() + 60)
    pid = None
    while True:
        owner.check(deadline)
        pids = app_pids(adb(['shell', 'ps', '-A', '-o', 'PID,NAME'], 10), package)
        if not pids or pid is not None and pids != [pid]:
            raise RuntimeError('App process exited or restarted during startup')
        pid = pids[0]
        log = adb(['logcat', '-d', '-v', 'threadtime', '--pid=' + str(pid),
                   'MagnolieStartup:D', 'AndroidRuntime:E', 'chromium:E', '*:S'], 15)
        if startup_error(log):
            (evidence / (stage + '-startup.txt')).write_text(log, encoding='utf-8')
            raise RuntimeError('App reported a fatal or WebView error during startup')
        generation = ready_generation(log, pid)
        if generation is not None:
            break
        time.sleep(0.25)
    activities = adb(['shell', 'dumpsys', 'activity', 'activities'], 15)
    if not resumed(activities, package):
        raise RuntimeError('Production activity is not the resumed foreground activity')
    (evidence / (stage + '-startup.txt')).write_text(log, encoding='utf-8')
    (evidence / (stage + '-activity.txt')).write_text(activities, encoding='utf-8')
    # Native readiness can precede a usable accessibility tree. Each dump
    # uses a fresh remote name so a failed observation cannot reuse old XML.
    for attempt in range(1, 4):
        remote = f'/sdcard/tablet-release-{stage}-{attempt}.xml'
        report = evidence / f'{stage}-ui-dump-{attempt}.txt'
        dump = adb(['shell', 'uiautomator', 'dump', remote], 20)
        report.write_text(dump, encoding='utf-8')
        if not any(f'UI {label} dumped to: {remote}' in dump.splitlines()
                   for label in ('hierarchy', 'hierchary')):
            continue
        hierarchy = evidence / f'{stage}-ui-{attempt}.xml'
        try:
            adb(['pull', remote, str(hierarchy)], 10)
        except subprocess.CalledProcessError as error:
            report.write_text(dump + '\n' + str(error.output or error), encoding='utf-8')
            if not re.search(r'does not exist|No such file or directory', str(error.output or '')):
                raise
            continue
        if visible_webview(hierarchy.read_text(encoding='utf-8'), package):
            final_hierarchy = evidence / (stage + '-ui.xml')
            hierarchy.rename(final_hierarchy)
            break
    else:
        raise RuntimeError('No visible production WebView content after startup')
    log = adb(['logcat', '-d', '-v', 'threadtime', '--pid=' + str(pid),
               'MagnolieStartup:D', 'AndroidRuntime:E', 'chromium:E', '*:S'], 15)
    with (evidence / (stage + '-startup.txt')).open('a', encoding='utf-8') as stream:
        stream.write('\n--- After UI observation ---\n' + log)
    if startup_error(log):
        raise RuntimeError('App reported a fatal or WebView error during UI observation')
    activities = adb(['shell', 'dumpsys', 'activity', 'activities'], 15)
    if not resumed(activities, package):
        raise RuntimeError('Production activity is no longer the resumed foreground activity')
    if app_pids(adb(['shell', 'ps', '-A', '-o', 'PID,NAME'], 15), package) != [pid]:
        raise RuntimeError('App process changed after the UI observation')
    return dict(passed=True, pid=pid, generation=generation, uiSha256=sha256(final_hierarchy))


def exercise(adb, owner, policy, apk, previous_apk, evidence):
    package = policy['applicationId']
    apk_sha = sha256(apk)
    # A new owner-created AVD must contain neither the app nor a prior test run.
    if adb(['shell', 'pm', 'list', 'packages', package], 15).strip():
        raise RuntimeError('Fresh production test emulator already contains the app')
    previous = None
    installed = {}
    if policy['mode'] == 'upgrade':
        install(adb, previous_apk, policy['previousApkSha256'])
        installed['previous'] = installed_bytes(adb, package, policy['previousApkSha256'], evidence / 'previous-base.apk')
        previous = cold_start(adb, owner, package, evidence, 'previous')
    install(adb, apk, apk_sha, upgrade=policy['mode'] == 'upgrade')
    installed['first'] = installed_bytes(adb, package, apk_sha, evidence / 'first-base.apk')
    first = cold_start(adb, owner, package, evidence, 'first')
    restart = cold_start(adb, owner, package, evidence, 'restart')
    installed['afterRestart'] = installed_bytes(adb, package, apk_sha, evidence / 'last-base.apk')
    if sha256(apk) != apk_sha:
        raise RuntimeError('Final APK changed during native testing')
    (evidence / 'installed-bytes.json').write_text(json.dumps(dict(schema=1,
        applicationId=package, expectedApkSha256=apk_sha, observed=installed), indent=2) + '\n', encoding='utf-8')
    return dict(firstStart=first, restart=restart, previousStart=previous,
                checks=dict(installedBytes=True, firstStart=True, restart=True,
                            finalBytes=True, upgradeInstall=policy['mode'] == 'upgrade'))


def diagnose_note_focus(adb, owner, policy, apk_sha, evidence):
    # Load the optional UI probe only for a requested run on the owned AVD.
    from note_focus import run

    package = policy['applicationId']
    record = dict(schema=1, scope='tablet-note-focus', applicationId=package,
                  sourceCommit=policy['sourceCommit'], apkSha256=apk_sha)
    def restart():
        cold_start(adb, owner, package, evidence, 'note-reopen')
    try:
        run(adb, package, evidence, restart)
    except Exception as error:
        publish_report(evidence / 'note-focus.json',
                       dict(record, status='failed', reason=str(error)))
        raise
    publish_report(evidence / 'note-focus.json', dict(record, status='passed'))


def resource_limits():
    relative = Path('/proc/self/cgroup').read_text().strip().split('::', 1)[1].lstrip('/')
    group = Path('/sys/fs/cgroup') / relative
    memory = (group / 'memory.max').read_text().strip()
    quota, period = (group / 'cpu.max').read_text().split()
    swap = (group / 'memory.swap.max').read_text().strip()
    if (memory == 'max' or int(memory) > 6 * 1024**3 or quota == 'max' or
            int(quota) > 2 * int(period) or swap != '0'):
        raise RuntimeError('Use the existing MemoryMax=6G, MemorySwapMax=0, CPUQuota=200% service')


def publish_report(path, value):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic create-only publication: a partial or older success is never
        # overwritten or observed as the current completed run.
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--package-report', type=Path, required=True)
    parser.add_argument('--apk', type=Path, required=True)
    parser.add_argument('--previous-apk', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--diagnose-note-focus', action='store_true',
                        help='Trace title/body input and reopen a synthetic note after the package checks')
    parser.add_argument('--main-slot-granted', action='store_true')
    opts = parser.parse_args(argv)
    if not opts.main_slot_granted:
        parser.error('The main owner must grant the sole native slot first')
    os.umask(0o077)
    output = opts.output.absolute()
    evidence = output.with_suffix('.evidence')
    if output.exists() or output.is_symlink() or evidence.exists() or evidence.is_symlink():
        parser.error('Native report and evidence paths must be fresh')
    gate = load_module('tablet_release_gate', ROOT / 'tools/release-gate.py')
    inputs = [opts.policy, opts.package_report, opts.apk, *([opts.previous_apk] if opts.previous_apk else [])]
    hashes = {path: sha256(path) for path in inputs}
    policy, report, package, _ = validate_inputs(gate, opts.policy, opts.package_report, opts.apk, opts.previous_apk)
    if any(sha256(path) != expected for path, expected in hashes.items()):
        raise RuntimeError('Native gate inputs changed during validation')
    resource_limits()
    session.pin_two_cpus()
    evidence.mkdir(mode=0o700)
    config = session.parser().parse_args(['run', '--main-slot-granted', '--runtime', '850',
        '--boot-timeout', '180', '--test-timeout', '120', '--progress', '30', '--api', str(API),
        '--image', 'google_apis', '--state', str(evidence / 'owner.json')])
    owner = session.Owner(runtime=850, progress=30)
    result = None
    code = 1
    with owner.signals(), session.locks(session.lock_paths(config)):
        try:
            session.prepare(owner, config)
            def tests(owned, state):
                nonlocal result
                if state.get('runtimeApi') != API or state.get('runtimeAbi') != ABI:
                    raise RuntimeError('Native runtime does not match the production gate')
                call = lambda args, timeout: session.adb(owned, state, args, timeout)
                fingerprint = call(['shell', 'getprop', 'ro.build.fingerprint'], 15).strip()
                if not fingerprint:
                    raise RuntimeError('Missing actual emulator build fingerprint')
                (evidence / 'runtime.json').write_text(json.dumps(dict(runtimeApi=API,
                    runtimeAbi=ABI, runtimeBuildFingerprint=fingerprint,
                    sdkVersions=state.get('sdkVersions', {})), indent=2) + '\n', encoding='utf-8')
                result = exercise(call, owned, policy, opts.apk, opts.previous_apk, evidence)
                if opts.diagnose_note_focus:
                    diagnose_note_focus(call, owned, policy, package['apkSha256'], evidence)
                result.update(runtimeBuildFingerprint=fingerprint)
                return 0
            code = session.run_session(owner, config, run_tests=tests)
            if code != 0 or result is None:
                raise RuntimeError('Native run did not complete all package checks')
            if any(sha256(path) != expected for path, expected in hashes.items()):
                raise RuntimeError('Native gate inputs changed during the run')
            code = 0
        except Exception as exc:
            code = 124 if isinstance(exc, session.Deadline) else 1
            owner.record('release-native-failed', reason=str(exc))
        finally:
            try:
                owner.close()
                owner.record('finished', exitCode=code)
                if owner.state.get('stateWriteError'):
                    raise RuntimeError('Native lifecycle evidence could not be saved')
            except Exception as exc:
                code = 1
                owner.record('release-native-cleanup-failed', reason=str(exc), exitCode=code)
        if code == 0:
            if any(sha256(path) != expected for path, expected in hashes.items()):
                raise RuntimeError('Native gate inputs changed during cleanup')
            receipt = dict(schema=1, status='passed', scope='production-apk-install-start-restart',
                apkSha256=package['apkSha256'], policySha256=hashes[opts.policy],
                packageReportSha256=hashes[opts.package_report], sourceCommit=policy['sourceCommit'],
                applicationId=policy['applicationId'], mode=policy['mode'], runtimeApi=API, runtimeAbi=ABI,
                previousApkSha256=policy['previousApkSha256'], nativeCleanup=True,
                fullProductAcceptance=False, upgradeDataRetention=False, visualAcceptance=False, **result)
            receipt['evidence'] = [dict(path=file.relative_to(output.parent).as_posix(), sha256=sha256(file))
                                   for file in sorted(evidence.iterdir()) if file.is_file()]
            publish_report(output, receipt)
    return code


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        print('Production native gate failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
