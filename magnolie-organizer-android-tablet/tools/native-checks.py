#!/usr/bin/env python3
"""Later-only fresh disposable emulator suites, using the existing bounded owner."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('session', ROOT / 'tools/emulator-session.py')
session = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session)
SUITES = {
    'ui': ['basics', 'restart', 'layout', 'time'],
    'navigation': ['basics', 'navigation'],
    'services': ['services'],
    'files': ['calendar-files', 'calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'],
    'calendar-watermarks': ['calendar-watermarks'],
    'calendar-occurrence-reopen': ['calendar-occurrence-save', 'calendar-occurrence-reopen'],
    'calendar-metadata-reopen': ['calendar-metadata-save', 'calendar-metadata-reopen'],
    'calendar-pair-repair': ['calendar-pair-repair'],
    'calendar-same-uid-repair': ['calendar-same-uid-repair-save', 'calendar-same-uid-repair-reopen'],
    'contact-merge': ['contact-merge-save', 'contact-merge-reopen'],
    'contact-trash': ['contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen'],
    'contact-photo': ['contact-photo-save', 'contact-photo-reopen'],
    'contact-photo-draft': ['contact-photo-draft-save', 'contact-photo-draft-reopen'],
    'contact-photo-choice': ['contact-photo-choice-save', 'contact-photo-choice-reopen'],
    'domains': ['domains'],
    'timezone': ['timezone-interop'],
    'system-records': ['system-records'],
    'system-cancel': ['system-cancel'],
    'permissions': ['permissions', 'permissions-revoked'],
    # The separate interrupted stage has no successful instrumentation result.
    'permissions-active': ['permissions', 'permissions-revoked'],
    'storage': ['basics', 'saf', 'fault', 'print'],
    'restore-restart': ['basics', *session.RESTORE_STAGES],
    'handbook': ['handbook'],
    'print': ['basics', 'print'],
    'print-domains': ['print-contacts', 'print-tasks', 'print-calendar'],
    'print-lifecycle': ['print-lifecycle'],
    'print-saf-readback': ['print-saf-readback'],
    'print-renderer-loss': ['print-renderer-loss'],
    'print-late-finish': ['print-late-finish'],
    'print-planner': ['print-anniversaries', 'print-planner-month'],
    'notifications': ['notifications'],
    'absolute-notifications': ['absolute-notifications'],
    'lockscreen-notifications': ['lockscreen-notifications'],
}


def technical_failure_log(output):
    # The fresh disposable AVD contains synthetic fixtures only. Emit bounded
    # runtime/crash diagnostics, never the captured DOM, records or full logcat.
    lines = [line for line in output.splitlines()
             if re.search(r'\s[EF]\s+(?:AndroidRuntime|chromium|libc|DEBUG)\s*:', line) or
                 re.search(r'\sI\s+TabletNativeTest\s*:\s+(?:START (?:basics|restart|layout|time|navigation|services|calendar-files|calendar-detached-files-repeat|calendar-detached-files-reimport|calendar-detached-files|calendar-watermarks|domains|timezone-interop|system-records)\b|PASS |CALENDAR_RECEIPT |PHASE (?:navigation-fixture-(?:start|ready)|native-touch-probe-connected|trusted-tab-switch-\d+)\b)', line)]
    return '\n'.join(lines[-160:])[-16000:]


def startup_milestones(output):
    phases = ('CREATE_BEGIN', 'WEBVIEW_CREATE_BEGIN', 'WEBVIEW_CREATE_END', 'LOAD_URL',
              'PAGE_STARTED', 'PAGE_VISIBLE', 'PAGE_FINISHED', 'BOOTSTRAP_REQUEST',
              'VAULT_OPEN_BEGIN', 'VAULT_OPEN_END', 'INIT_REPLY', 'PAGE_ACKNOWLEDGED',
              'ACTIVATION_BEGIN', 'ACTIVATION_END', 'NATIVE_READY', 'READY_REPLY')
    pattern = re.compile(r'\sD\s+MagnolieStartup\s*:\s+(event=(?:'+ '|'.join(phases) +
        r') pid=\d+ generation=\d+ elapsedRealtimeMs=\d+ sinceCreateMs=\d+)\s*$')
    lines = [match.group(1) for line in output.splitlines() if (match := pattern.search(line))]
    return '\n'.join(lines[-48:])[-6000:]


def system_dependency_log(output):
    package = re.escape(session.BETA_PACKAGE)
    target = re.compile(r'(?<![A-Za-z0-9_.])'+package+r'(?=[:/\s,})]|$)')
    lines = []
    for line in output.splitlines():
        if re.search(r'\s[IW]\s+ActivityManager\s*:', line) and target.search(line) and re.search(
                r'\b(?:Killing|killed|died|Force stopping|depends on|dependency)\b', line):
            lines.append(line[:700])
        elif re.search(r'\s[IEW]\s+WebViewUpdateService\s*:', line) and re.search(
                r'provider|package|relro|multiprocess|changed|webview', line, re.I):
            lines.append(line[:700])
    return '\n'.join(lines[-40:])[-8000:]


def provider_readiness(output):
    labels = ('Multiprocess enabled:', 'Current WebView package (name, version):',
              'Current WebView package is null', 'Preferred WebView package is null',
              'Preferred WebView package (name, version):', 'Number of relros started:',
              'Number of relros finished:', 'WebView package dirty:', 'Any WebView package installed:')
    return '\n'.join(line.strip()[:300] for line in output.splitlines()
                     if line.strip().startswith(labels))[:2000]


def dependency_exit_descriptions(output):
    summaries = []
    for record in re.split(r'(?=\btimestamp=)', output)[:12]:
        if not re.search(r'\breason=12\b', record):
            continue
        description = re.search(r'\bdescription=([^\n]*)', record)
        if not description:
            continue
        text = description.group(1)
        # Dependency-death descriptions are system metadata. Emit its category
        # and package/component identifiers, not arbitrary description prose.
        packages = sorted(set(re.findall(r'\b[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*){2,}(?:/[A-Za-z0-9_.$]+)?(?::[A-Za-z0-9_.]+)?', text)))[:6]
        summaries.append(json.dumps(dict(dependencyDescription=True,
            provider='provider' in text.lower(), webview='webview' in text.lower(),
            package='package' in text.lower(), packages=packages), sort_keys=True))
    return '\n'.join(summaries)[:2000]


def exit_info_signature(output):
    fields = re.finditer(r'\b(?:timestamp=\d{4}-\d{2}-\d{2}[ T][0-9:.+-]+|'
                         r'(?:pid|reason|status|importance|pss|rss)=\d+(?:[ \t]+\([A-Z_ ]+\))?)', output)
    # dumpsys orders the newest process exits first: retain their correlation.
    return '\n'.join(match.group() for match in list(fields)[:56])[:3000]


def gms_exit_signature(output):
    records = []
    for block in re.split(r'(?=ApplicationExitInfo #\d+:)', output):
        if not re.search(r'\bprocess=com\.google\.android\.gms\.persistent(?=\s|$)', block):
            continue
        timestamp = re.search(r'\btimestamp=(\d{4}-\d{2}-\d{2}[ T][0-9:.+-]+)', block)
        fields = {key: int(value) for key, value in re.findall(r'\b(pid|reason|status)=(-?\d+)', block)}
        if timestamp and set(fields) == {'pid', 'reason', 'status'}:
            records.append(dict(timestamp=timestamp.group(1), **fields))
        if len(records) == 6:
            break
    return json.dumps(dict(process='com.google.android.gms.persistent',
        available='ACTIVITY MANAGER PROCESS EXIT INFO' in output, records=records), sort_keys=True)[:2000]


def gms_process_signature(output):
    lines = [line.split() for line in output.splitlines() if line.strip()]
    valid = bool(lines) and lines[0] in (['PID', 'NAME'], ['PID', 'CMD'])
    pids = sorted({int(row[0]) for row in lines[1:] if len(row) == 2 and row[0].isdigit() and
                   row[1] == 'com.google.android.gms.persistent'}) if valid else []
    return json.dumps(dict(process='com.google.android.gms.persistent', available=valid, pids=pids[:8]), sort_keys=True)


def candidate_files(candidate, projection):
    if candidate.get('stale') is not False or candidate.get('signing') != 'debug only' or \
            candidate.get('sourceHash') != projection['sourceHash'] or \
            candidate.get('applicationId') != 'io.gitlab.maik3531.magnolieorganizer.tablet.beta' or \
            not candidate.get('instrumentationTestOnly') or not candidate.get('apkAssetsVerified'):
        raise RuntimeError('A current verified debug app/test candidate is required')
    files = []
    for key, digest in [('name', 'sha256'), ('testApk', 'testApkSha256')]:
        name = candidate[key]
        if Path(name).name != name or not name.endswith('.apk'):
            raise RuntimeError('Candidate must name a local artifact APK')
        apk = ROOT / 'artifacts' / name
        if apk.is_symlink() or hashlib.sha256(apk.read_bytes()).hexdigest() != candidate[digest]:
            raise RuntimeError('Candidate APK hash mismatch: ' + name)
        files.append(apk)
    return files


def check_test_runner(owner, test_apk, suite):
    # Inspect the single merged declaration, not runner classes present in DEX.
    tool = session.SDK / 'cmdline-tools/latest/bin/apkanalyzer'
    xml = owner.command([tool, 'manifest', 'print', test_apk], timeout=30)
    try:
        manifest = ET.fromstring(xml)
    except ET.ParseError:
        raise RuntimeError('Invalid debug test APK manifest') from None
    android = '{http://schemas.android.com/apk/res/android}'
    runner = 'io.gitlab.maik3531.magnolietabletbeta.' + (
        'ImportCancellationInstrumentation' if suite == 'system-cancel' else 'NativeTabletInstrumentation')
    entries = manifest.findall('instrumentation')
    if (manifest.tag != 'manifest' or manifest.get('package') != session.BETA_PACKAGE + '.test'
            or len(entries) != 1 or entries[0].get(android + 'name') != runner
            or entries[0].get(android + 'targetPackage') != session.BETA_PACKAGE):
        raise RuntimeError('Debug test APK runner or target does not match the requested suite')
    return runner


def configure_print_budget(config, suite):
    # Both print flows share one instrumentation call and the original 600s owner.
    if (suite == 'handbook' and config.test == ['handbook'] and config.api == 35 and
            config.image == 'google_apis' and config.test_timeout == 120 and
            session.checkpoint_receipt_token_name('handbook', config.api) == session.HANDBOOK_PRINT_RUN_TOKEN):
        config.test_timeout = 270


def configure_notification_budget(config, suite):
    # One call covers startup, consent, three editors, the 125s wait and capture.
    if (suite == 'notifications' and config.test == ['notifications'] and config.api == 34 and
            config.image == 'google_apis' and config.runtime == 600 and config.test_timeout == 120):
        config.test_timeout = 360


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--main-slot-granted', action='store_true')
    parser.add_argument('--api', type=int, choices=(26,34,35), default=34)
    parser.add_argument('--image', choices=('google_apis', 'default'), default='google_apis')
    parser.add_argument('--suite', choices=SUITES, default='ui')
    opts = parser.parse_args(argv)
    handbook_receipt = (opts.suite == 'handbook' and
                        session.checkpoint_receipt_token_name('handbook', opts.api) is not None)
    if not opts.main_slot_granted:
        raise SystemExit('Main must finish Windows native work and grant the sole slot first')
    if opts.suite == 'system-cancel' and (opts.api != 34 or opts.image != 'google_apis'):
        raise SystemExit('system-cancel requires its explicit API34 google_apis target')
    if opts.suite == 'system-records' and (opts.api != 34 or opts.image != 'google_apis'):
        raise SystemExit('system-records requires its explicit API34 google_apis target')
    if opts.suite == 'restore-restart' and (opts.api != 34 or opts.image != 'google_apis'):
        raise SystemExit('restore-restart requires its explicit API34 google_apis target')
    if opts.suite in ('permissions', 'permissions-active') and (opts.api != 35 or opts.image != 'google_apis'):
        raise SystemExit('permission checks require their explicit API35 google_apis target')
    if opts.suite == 'lockscreen-notifications' and (opts.api != 35 or opts.image != 'google_apis'):
        raise SystemExit('lockscreen-notifications requires its explicit API35 google_apis target')
    if opts.suite == 'print-saf-readback' and opts.api != 35:
        raise SystemExit('print-saf-readback requires API35')
    os.chdir(ROOT)
    os.umask(0o077)
    cpus = session.pin_two_cpus()
    cgroup = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split('::', 1)[1].lstrip('/')
    memory = (cgroup / 'memory.max').read_text().strip()
    quota, period = (cgroup / 'cpu.max').read_text().split()
    if memory == 'max' or int(memory) > 6 * 1024**3 or quota == 'max' or int(quota) > 2 * int(period):
        raise SystemExit('Use MemoryMax=6G and CPUQuota=200% as documented')
    config = session.parser().parse_args(['run', '--main-slot-granted', '--runtime', '600',
        '--boot-timeout', '180', '--test-timeout', '120', '--progress', '30', '--image', opts.image, '--api', str(opts.api)])
    config.test = SUITES[opts.suite]
    configure_print_budget(config, opts.suite)
    configure_notification_budget(config, opts.suite)
    calendar_receipt = opts.suite == 'calendar-metadata-reopen'
    trash_receipt = opts.suite == 'contact-trash'
    private_receipts_only = handbook_receipt or calendar_receipt or trash_receipt or opts.suite in (
        'system-cancel', 'contact-photo-choice', 'contact-merge', 'contact-photo', 'contact-photo-draft',
        'print-late-finish', 'calendar-pair-repair', 'calendar-same-uid-repair', 'print-saf-readback', 'restore-restart')
    restricted_evidence = private_receipts_only or opts.suite == 'lockscreen-notifications'
    owner = session.Owner(runtime=600, progress=30)
    code = 1
    with owner.signals(), session.locks(session.lock_paths(config)):
        try:
            session.idle(owner)
            runtime = os.environ.get('MAGNOLIE_JS_RUNTIME', str(Path.home() / '.bun/bin/bun'))
            projection_check = owner.command([runtime, 'tools/project-web.cjs', '--check'], timeout=60)
            if not (handbook_receipt or calendar_receipt or trash_receipt):
                print(projection_check, flush=True)
            candidate = json.loads((ROOT / 'artifacts/candidate.json').read_text())
            projection = json.loads((ROOT / 'artifacts/projection.json').read_text())
            generated = json.loads((ROOT / 'app/build/generated/projection/assets/projection.json').read_text())
            if projection != generated:
                raise RuntimeError('Packaged and current projections differ')
            _, test_apk = candidate_files(candidate, projection)
            runner = check_test_runner(owner, test_apk, opts.suite)
            session.prepare(owner, config)
            owner.record('suite-prepared', suite=opts.suite, cpuAffinity=cpus, expectedSourceHash=projection['sourceHash'],
                         instrumentationRunner=runner,
                         **({'expectedCalendarMetadataBinding': dict(sourceHash=projection['sourceHash'],
                             applicationId=candidate['applicationId'], appSha256=candidate['sha256'],
                             testApkSha256=candidate['testApkSha256'])} if calendar_receipt else {}))

            def install(owned, state):
                # Check bytes again immediately before installation on our own new AVD.
                for apk in candidate_files(candidate, projection):
                    output = session.adb(owned, state, ['install', '-t', str(apk)], 120)
                    if 'Success' not in output.splitlines():
                        raise RuntimeError('APK installation did not report success: ' + output)
                owned.record('candidate-installed', apk=candidate['name'], sha256=candidate['sha256'],
                             **({'testApkSha256': candidate['testApkSha256']}
                                if handbook_receipt or calendar_receipt or trash_receipt or opts.suite in ('system-cancel', 'print-saf-readback', 'restore-restart') else {}))
                if private_receipts_only:
                    return
                for name, command in {
                    'device-runtime': ['shell', 'getprop'],
                    'webview-runtime': ['shell', 'dumpsys', 'webviewupdate'],
                }.items():
                    output = session.adb(owned, state, command, 30)
                    (Path(state['run']) / 'evidence' / (name+'.txt')).write_text(output)

            def permissions(owned, state):
                session.run_test(owned, state, 'permissions', config.test_timeout)
                package = session.BETA_PACKAGE
                activity = 'io.gitlab.maik3531.magnolietabletbeta.MainActivity'
                started = session.adb(owned, state, ['shell', 'am', 'start', '-W', '-n', f'{package}/{activity}'], 30)
                if 'Status: ok' not in started:
                    raise RuntimeError('Tablet did not reopen for native contact permission revocation')
                before = session.target_processes(owned, state, 10)
                if not before:
                    raise RuntimeError('Tablet process not running before native contact permission revocation')
                output = session.adb(owned, state, ['shell', 'pm', 'revoke', package, 'android.permission.READ_CONTACTS'], 15)
                if output.strip():
                    raise RuntimeError('Android did not revoke the contact runtime permission: ' + output)
                after = session.target_processes(owned, state, 10)
                owned.record('contact-permission-revoked', targetPidsBefore=before, targetPidsAfter=after)
                session.run_test(owned, state, 'permissions-revoked', config.test_timeout)
                return 0

            def permissions_active(owned, state):
                session.run_test(owned, state, 'permissions', config.test_timeout)
                stage = 'permissions-active-revoke'
                session.prepare_test_process(owned, state, stage)
                package = session.BETA_PACKAGE
                output = session.adb(owned, state, ['shell', 'am', 'instrument', '-w', '-r', '-e', 'stage', stage,
                    f'{package}.test/io.gitlab.maik3531.magnolietabletbeta.NativeTabletInstrumentation'], config.test_timeout)
                print(output, flush=True)
                observed = re.findall(r'(?m)^INSTRUMENTATION_STATUS: stream=NATIVE_CONTACT_CURSOR_OPEN '
                                      r'pid=([1-9][0-9]*) sourceHash=([0-9a-f]{64})\r?$', output)
                if len(observed) != 1 or observed[0][1] != projection['sourceHash'] or \
                        'INSTRUMENTATION_RESULT: stream=' in output:
                    raise RuntimeError('No uniquely bound active cursor and interrupted instrumentation')
                pid = int(observed[0][0])
                if pid in session.target_processes(owned, state, 10):
                    raise RuntimeError('The cursor owner survived the runtime permission change')
                exit_info = session.adb(owned, state, ['shell', 'dumpsys', 'activity', 'exit-info', package], 15)
                exits = re.split(r'(?=ApplicationExitInfo #\d+:)', exit_info)
                if not any(re.search(rf'\bpid={pid}\b', record) and
                           re.search(rf'\bprocess={re.escape(package)}(?=\s)', record) and
                           re.search(r'\breason=8 \(PERMISSION CHANGE\)', record) and
                           'description=permissions revoked' in record for record in exits):
                    raise RuntimeError('Android did not attribute the original cursor owner exit to permission revocation')
                owned.record('contact-permission-revoked-with-open-cursor', targetPid=pid,
                             sourceHash=projection['sourceHash'])
                session.run_test(owned, state, 'permissions-revoked', config.test_timeout)
                return 0

            def print_domains(owned, state):
                failed = False
                for stage in config.test:
                    try:
                        session.run_test(owned, state, stage, config.test_timeout)
                    except (session.Deadline, session.Stopped):
                        raise
                    except RuntimeError as error:
                        # A failed PDF assertion in one domain does not
                        # prevent the independent stage in the next process.
                        owned.record('print-stage-failed', test=stage, reason=str(error))
                        failed = True
                return int(failed)

            native_suite = {'permissions': permissions, 'permissions-active': permissions_active, 'print-domains': print_domains,
                            'print-planner': print_domains}.get(opts.suite)
            code = session.run_session(owner, config, after_boot=install,
                                       run_tests=native_suite)
        except session.Stopped as exc:
            code = 128 + owner.signal
            owner.record('interrupted', reason='Calendar interrupted' if calendar_receipt else
                         'Handbook interrupted' if handbook_receipt else 'Contact Trash interrupted' if trash_receipt else str(exc))
        except session.Deadline as exc:
            code = 124
            owner.record('timeout', reason='Calendar timeout' if calendar_receipt else
                         'Handbook timeout' if handbook_receipt else 'Contact Trash timeout' if trash_receipt else str(exc))
        except Exception as exc:
            if restricted_evidence:
                owner.record('failed', errorType=type(exc).__name__)
            else:
                owner.record('failed', reason=str(exc), output=str(getattr(exc, 'output', ''))[-8000:])
        finally:
            try:
                if code:
                    owner.record('native-failure-resources', **session.memory_usage())
                if not restricted_evidence and owner.state.get('booted') and \
                        not owner.signal and session.time.monotonic() < owner.deadline:
                    for name, command in {
                        'android-test-log': ['logcat', '-b', 'all', '-d', '-v', 'threadtime', '-s',
                            'AndroidRuntime:E', 'chromium:E', 'libc:F', 'DEBUG:F', 'ActivityManager:I', 'WebViewUpdateService:I', 'TabletNativeTest:I', 'MagnolieStartup:D',
                            'PrintActivity:D', 'RemotePrintDocument:D', 'PrintSpoolerService:D', 'PrintDocumentAdapterDelegate:D', 'PdfManipulationService:D'],
                        'app-exit-info': ['shell', 'dumpsys', 'activity', 'exit-info',
                            'io.gitlab.maik3531.magnolieorganizer.tablet.beta'],
                        **({'webview-provider-state': ['shell', 'dumpsys', 'webviewupdate'],
                            'gms-exit-info': ['shell', 'dumpsys', 'activity', 'exit-info', 'com.google.android.gms'],
                            'gms-process-state': ['shell', 'ps', '-A', '-o', 'PID,NAME']} if code else {}),
                    }.items():
                        try:
                            output = session.adb(owner, owner.state, command, 15)
                            if name == 'gms-exit-info':
                                output = gms_exit_signature(output)
                            elif name == 'gms-process-state':
                                output = gms_process_signature(output)
                            (Path(owner.state['run']) / 'evidence' / (name+'.txt')).write_text(output)
                            if code and name == 'android-test-log':
                                print('NATIVE_RUNTIME_FAILURE_LOG\n'+technical_failure_log(output), flush=True)
                                print('NATIVE_SYSTEM_DEPENDENCY_LOG\n'+system_dependency_log(output), flush=True)
                                print('NATIVE_STARTUP_MILESTONES\n'+startup_milestones(output), flush=True)
                            elif code and name == 'app-exit-info':
                                print('NATIVE_EXIT_REASON_SIGNATURE\n'+exit_info_signature(output), flush=True)
                                print('NATIVE_DEPENDENCY_DESCRIPTION\n'+dependency_exit_descriptions(output), flush=True)
                            elif code and name == 'webview-provider-state':
                                print('NATIVE_WEBVIEW_PROVIDER_READINESS\n'+provider_readiness(output), flush=True)
                            elif code and name in ('gms-exit-info', 'gms-process-state'):
                                print('NATIVE_GMS_LIFECYCLE '+name+'\n'+output, flush=True)
                        except Exception as exc:
                            owner.record('diagnostic-collection-failed', name=name, reason=str(exc))
                    try:
                        output = session.adb(owner, owner.state, ['pull',
                            '/sdcard/Android/data/io.gitlab.maik3531.magnolieorganizer.tablet.beta/files/native-evidence',
                            str(Path(owner.state['run']) / 'evidence')], 30)
                        print(output, flush=True)
                    except Exception as exc:
                        code = code or 1
                        owner.record('evidence-collection-failed', reason=str(exc))
                owner.close()
                owner.record('finished', exitCode=code, suite=opts.suite)
                if owner.state.get('run'):
                    (Path(owner.state['run']) / 'evidence' / 'owner-final.json').write_text(json.dumps(owner.state, indent=2)+'\n')
            except Exception as exc:
                code = 1
                owner.record('cleanup-failed', reason='Contact Trash cleanup failed' if trash_receipt else str(exc), exitCode=code)
    return code


if __name__ == '__main__':
    sys.exit(main())
