"""Synthetic command/receipt failures for #810; no Android runtime is claimed."""
import contextlib
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import types
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('release_native', Path(__file__).resolve().parents[1] / 'tools/release-native.py')
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)
PACKAGE = 'io.gitlab.maik3531.magnolieorganizer.tablet'
COMPONENT = PACKAGE + '/' + native.ACTIVITY
APK = b'final signed fixture APK'
PREVIOUS = b'previous signed fixture APK'
SHA = hashlib.sha256(APK).hexdigest()
OLD_SHA = hashlib.sha256(PREVIOUS).hexdigest()


def hierarchy(package=PACKAGE, content='Calendar', bounds='[0,0][1280,800]'):
    return ('<hierarchy><node package="' + package + '" class="android.webkit.WebView" '
            'enabled="true" bounds="' + bounds + '"><node package="' + package + '" '
            'class="android.view.View" text="' + content + '" enabled="true" '
            'bounds="[0,0][400,60]" /></node></hierarchy>')


class FakeOwner:
    def __init__(self, **kwargs):
        self.deadline = time.monotonic() + 60
        self.state = {}
        self.closed = False
        self.events = []

    def check(self, deadline=None):
        if time.monotonic() >= (deadline or self.deadline):
            raise native.session.Deadline('synthetic timeout')

    def signals(self):
        return contextlib.nullcontext()

    def close(self):
        self.closed = True

    def record(self, phase, **values):
        self.events.append(phase)
        self.state.update(values)


class FakeAdb:
    def __init__(self):
        self.calls = []
        self.installed = None
        self.running = False
        self.pid = 100
        self.corrupt_installed = False
        self.fail_install = False
        self.missing_ui = False
        self.dump_unavailable = 0
        self.dump_label = 'hierarchy'
        self.stale_log_pid = False
        self.wrong_activity = False

    def __call__(self, args, timeout):
        self.calls.append(args)
        if args == ['shell', 'getprop', 'ro.build.fingerprint']:
            return 'synthetic/API35/x86_64\n'
        if args[:4] == ['shell', 'pm', 'list', 'packages']:
            return '' if self.installed is None else 'package:' + PACKAGE
        if args[0] == 'install':
            if self.fail_install:
                return 'Failure [INSTALL_FAILED_TEST_ONLY]\n'
            self.installed = Path(args[-1]).read_bytes()
            return 'Performing Streamed Install\nSuccess\n'
        if args[:3] == ['shell', 'pm', 'path']:
            return 'package:/data/app/~~hashed/path==/base.apk\n'
        if args[0] == 'pull':
            target = Path(args[-1])
            if args[1].endswith('/base.apk'):
                target.write_bytes(b'wrong bytes' if self.corrupt_installed else self.installed)
            else:
                target.write_text(hierarchy(content='' if self.missing_ui else 'Calendar'))
            return '1 file pulled\n'
        if args[:3] == ['shell', 'am', 'force-stop']:
            self.running = False
            return ''
        if args[:3] == ['shell', 'ps', '-A']:
            return 'PID NAME\n1 init\n' + (str(self.pid) + ' ' + PACKAGE + '\n' if self.running else '')
        if args[:3] == ['shell', 'am', 'start']:
            self.running = True
            self.pid += 1
            return 'Starting: Intent {}\nStatus: ok\nActivity: ' + COMPONENT + '\n'
        if args == ['logcat', '-c']:
            return ''
        if args[0] == 'logcat':
            pid = self.pid - 1 if self.stale_log_pid else self.pid
            return ''.join('01-01 01:01:01.100 123 123 D MagnolieStartup: event=' + phase +
                           ' pid=' + str(pid) + ' generation=1 elapsedRealtimeMs=123 sinceCreateMs=23\n'
                           for phase in ('NATIVE_READY', 'READY_REPLY'))
        if args[:3] == ['shell', 'dumpsys', 'activity']:
            return 'mResumedActivity: ActivityRecord{a u0 ' + ('foreign/activity' if self.wrong_activity else COMPONENT) + ' t9}\n'
        if args[:3] == ['shell', 'uiautomator', 'dump']:
            if self.dump_unavailable:
                self.dump_unavailable -= 1
                return 'ERROR: could not get idle state.'
            return f'UI {self.dump_label} dumped to: ' + args[-1]
        raise AssertionError('Unexpected command: ' + repr(args))


class ParserTests(unittest.TestCase):
    def test_only_exact_webview_variations_seed_diagnostic_is_nonfatal(self):
        line = ('12-03 13:07:24.625  3461  3510 E chromium: '
                '[1203/130724.625168:ERROR:variations_seed_loader.cc(37)] Seed missing signature.')
        self.assertFalse(native.startup_error(line))
        self.assertFalse(native.startup_error(line.replace('1203/130724.625168:', '')))
        self.assertTrue(native.startup_error(line.replace('(37)', '(44)')))
        self.assertTrue(native.startup_error(line.replace('Seed missing signature.', 'Seed missing date.')))
        self.assertTrue(native.startup_error(line + '\nFATAL EXCEPTION: main'))
        self.assertTrue(native.startup_error(line + '\n E chromium: renderer process terminated'))

    def test_only_missing_code_cache_explains_the_next_index_error_from_same_thread(self):
        prefix = '12-05 10:27:17.541  3172  3278 E chromium: '
        index = prefix + '[ERROR:simple_index_file.cc(614)] Could not reconstruct index from disk'
        for name in ('js', 'wasm'):
            missing = (prefix + '[ERROR:simple_file_enumerator.cc(21)] opendir '
                       f'/data/user/0/{PACKAGE}/cache/WebView/Default/HTTP Cache/Code Cache/{name}: '
                       'No such file or directory (2)')
            with self.subTest(cache=name):
                self.assertFalse(native.startup_error(missing + '\n' + index))
                self.assertTrue(native.startup_error(missing + '\n' + index.replace('3278', '3279')))
                self.assertTrue(native.startup_error(missing.replace('No such file or directory (2)', 'Permission denied (13)')))
                self.assertTrue(native.startup_error(missing + '\n' + index + '\nFatal signal 11'))
        self.assertTrue(native.startup_error(index))

    def test_only_exact_package_main_process_is_selected(self):
        text = 'PID NAME\n1 init\n2 ' + PACKAGE + '\n3 ' + PACKAGE + '.beta\n4 ' + PACKAGE + ':service\n'
        self.assertEqual(native.app_pids(text, PACKAGE), [2])
        for invalid in ('', 'PID NAME\nbad value\n', 'PID NAME\n2 ' + PACKAGE + '\n3 ' + PACKAGE):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                native.app_pids(invalid, PACKAGE)

    def test_ready_requires_same_pid_and_generation(self):
        first = 'D MagnolieStartup: event=NATIVE_READY pid=7 generation=1 elapsedRealtimeMs=1\n'
        second = 'D MagnolieStartup: event=READY_REPLY pid=7 generation=1 elapsedRealtimeMs=2\n'
        self.assertEqual(native.ready_generation(first + second, 7), 1)
        for invalid in (first, second, first + second.replace('pid=7', 'pid=8'),
                        first + second.replace('generation=1', 'generation=2'),
                        first + second + 'D MagnolieStartup: event=PAGE_STARTED pid=7 generation=2\n',
                        (first + second).replace('MagnolieStartup', 'OtherTag')):
            self.assertIsNone(native.ready_generation(invalid, 7))

    def test_only_resumed_actual_production_activity_is_accepted(self):
        self.assertTrue(native.resumed('mResumedActivity: ActivityRecord{a u0 ' + COMPONENT + ' t2}', PACKAGE))
        self.assertTrue(native.resumed('topResumedActivity=ActivityRecord{a u0 ' + COMPONENT + ' t2}', PACKAGE))
        self.assertFalse(native.resumed('mResumedActivity: ActivityRecord{a u0 ' + COMPONENT + 'Suffix t2}', PACKAGE))
        self.assertFalse(native.resumed('OtherActivityRecord{a u0 ' + COMPONENT + ' t2}', PACKAGE))

    def test_webview_requires_visible_app_owned_content(self):
        self.assertTrue(native.visible_webview(hierarchy(), PACKAGE))
        for invalid in (hierarchy(content=''), hierarchy(package=PACKAGE + '.beta'),
                        hierarchy(bounds='[0,0][0,0]'), hierarchy(bounds='[1400,0][1500,100]'),
                        hierarchy().replace('enabled="true"', 'enabled="false"'),
                        hierarchy().replace('android.webkit.WebView', 'android.widget.TextView')):
            self.assertFalse(native.visible_webview(invalid, PACKAGE))
        for invalid in ('<!DOCTYPE root>' + hierarchy(), '<not-hierarchy/>', '<hierarchy>'):
            with self.assertRaises((RuntimeError, native.ET.ParseError)):
                native.visible_webview(invalid, PACKAGE)


class NativeCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.apk = self.folder / 'signed.apk'
        self.apk.write_bytes(APK)
        self.old = self.folder / 'previous.apk'
        self.old.write_bytes(PREVIOUS)
        self.adb = FakeAdb()
        self.owner = FakeOwner()

    def run_checks(self, mode='initial'):
        return native.exercise(self.adb, self.owner,
            dict(applicationId=PACKAGE, mode=mode, previousApkSha256=OLD_SHA if mode == 'upgrade' else None),
            self.apk, self.old if mode == 'upgrade' else None, self.folder)

    def test_initial_installs_exact_final_bytes_without_test_or_downgrade_flags(self):
        result = self.run_checks()
        self.assertEqual(result['checks'], dict(installedBytes=True, firstStart=True, restart=True,
                                               finalBytes=True, upgradeInstall=False))
        installs = [command for command in self.adb.calls if command[0] == 'install']
        self.assertEqual(installs, [['install', str(self.apk)]])
        self.assertIsNone(result['previousStart'])
        proof = json.loads((self.folder / 'installed-bytes.json').read_text())
        self.assertEqual(proof['observed'], {'first': SHA, 'afterRestart': SHA})
        self.assertNotEqual(result['firstStart']['pid'], result['restart']['pid'])

    def test_upgrade_retains_installation_and_uses_replace_only(self):
        result = self.run_checks('upgrade')
        installs = [command for command in self.adb.calls if command[0] == 'install']
        self.assertEqual(installs, [['install', str(self.old)], ['install', '-r', str(self.apk)]])
        self.assertTrue(result['checks']['upgradeInstall'])
        self.assertTrue(result['previousStart']['passed'])
        self.assertFalse(any('uninstall' in c or 'clear' in c for c in self.adb.calls))
        self.assertFalse(any('-d' in c or '-t' in c for c in installs))

    def test_install_failure_stops_before_starting_any_activity(self):
        self.adb.fail_install = True
        with self.assertRaisesRegex(RuntimeError, 'installation'):
            self.run_checks()
        self.assertFalse(any(c[:3] == ['shell', 'am', 'start'] for c in self.adb.calls))

    def test_changed_installed_bytes_block_the_native_gate(self):
        self.adb.corrupt_installed = True
        with self.assertRaisesRegex(RuntimeError, 'Installed APK bytes'):
            self.run_checks()

    def test_missing_rendered_content_is_not_a_pass(self):
        self.adb.missing_ui = True
        with self.assertRaisesRegex(RuntimeError, 'WebView content'):
            self.run_checks()

    def test_failed_dump_is_not_pulled_and_next_observation_uses_fresh_xml(self):
        self.adb.dump_unavailable = 1
        self.assertTrue(self.run_checks()['checks']['firstStart'])
        paths = [args[3] for args in self.adb.calls if args[:3] == ['shell', 'uiautomator', 'dump']]
        self.assertEqual(len(paths), 3)
        self.assertEqual(len(set(paths)), 3)
        self.assertFalse(any(args[:2] == ['pull', paths[0]] for args in self.adb.calls))

    def test_android_35_dump_spelling_still_requires_visible_content(self):
        self.adb.dump_label = 'hierchary'
        self.assertTrue(self.run_checks()['checks']['restart'])

    def test_foreign_foreground_activity_is_not_a_pass(self):
        self.adb.wrong_activity = True
        with self.assertRaisesRegex(RuntimeError, 'foreground'):
            self.run_checks()

    def test_stale_startup_logs_reach_deadline_without_forging_readiness(self):
        self.adb.stale_log_pid = True
        checks = [None, native.session.Deadline('synthetic timeout')]
        with patch.object(self.owner, 'check', side_effect=checks), patch.object(native.time, 'sleep'):
            with self.assertRaises(native.session.Deadline):
                self.run_checks()

    def test_existing_app_is_rejected_without_clear_or_uninstall(self):
        self.adb.installed = PREVIOUS
        with self.assertRaisesRegex(RuntimeError, 'already contains'):
            self.run_checks()
        self.assertEqual(len(self.adb.calls), 1)

    def test_split_or_foreign_package_paths_are_rejected(self):
        for invalid in ('package:/data/app/p/base.apk\npackage:/data/app/p/split.apk\n',
                        'package:/sdcard/base.apk\n', 'package:/data/app/../base.apk\n',
                        'package:/data/app/p/base.apk;injected\n', ''):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                native.installed_bytes(lambda *args: invalid, PACKAGE, SHA, self.folder / 'readback.apk')

    def test_input_hash_change_is_rejected_before_install(self):
        with self.assertRaisesRegex(RuntimeError, 'before installation'):
            native.install(self.adb, self.apk, OLD_SHA)
        self.assertEqual(self.adb.calls, [])


class ReceiptTests(unittest.TestCase):
    def test_success_publication_is_atomic_and_refuses_existing_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'native.json'
            native.publish_report(path, {'status': 'passed'})
            self.assertEqual(json.loads(path.read_text()), {'status': 'passed'})
            with self.assertRaises(FileExistsError):
                native.publish_report(path, {'status': 'different'})
            self.assertEqual(json.loads(path.read_text()), {'status': 'passed'})
            self.assertEqual([p.name for p in path.parent.iterdir()], ['native.json'])

    def test_report_and_policy_must_match_reverified_apk(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            policy_path = root / 'policy.json'
            report_path = root / 'package.json'
            apk = root / 'signed.apk'
            apk.write_bytes(APK)
            policy = dict(mode='initial', sourceCommit='a' * 40, previousApkSha256=None)
            policy_path.write_text(json.dumps(policy))
            actual = dict(apkSha256=SHA, applicationId=PACKAGE, versionCode=20031,
                          versionName='2.0.31', signerSha256='b' * 64)
            report = dict(actual, schema=1, status='passed', policySha256=native.sha256(policy_path), sourceCommit=policy['sourceCommit'])
            report_path.write_text(json.dumps(report))
            gate = types.SimpleNamespace(load_policy=lambda _: policy, verify_package=lambda *a, **k: actual)
            self.assertEqual(native.validate_inputs(gate, policy_path, report_path, apk, None)[2], actual)
            for key, value in [('schema', True), ('status', 'failed'), ('apkSha256', OLD_SHA), ('sourceCommit', 'c' * 40),
                               ('policySha256', 'd' * 64), ('signerSha256', 'e' * 64)]:
                report_path.write_text(json.dumps(dict(report, **{key: value})))
                with self.subTest(key=key), self.assertRaises(ValueError):
                    native.validate_inputs(gate, policy_path, report_path, apk, None)

    def test_upgrade_requires_exact_production_predecessor_and_higher_version(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            policy_path, report_path, apk, previous = [root / name for name in ('policy.json', 'package.json', 'signed.apk', 'previous.apk')]
            apk.write_bytes(APK)
            previous.write_bytes(PREVIOUS)
            policy = dict(mode='upgrade', sourceCommit='a' * 40, previousApkSha256=OLD_SHA, previousVersionCode=20030)
            policy_path.write_text(json.dumps(policy))
            actual = dict(apkSha256=SHA, applicationId=PACKAGE, versionCode=20031,
                          versionName='2.0.31', signerSha256='b' * 64)
            older = dict(actual, apkSha256=OLD_SHA, versionCode=20030, versionName='2.0.30')
            report_path.write_text(json.dumps(dict(actual, schema=1, status='passed',
                policySha256=native.sha256(policy_path), sourceCommit=policy['sourceCommit'])))
            gate = types.SimpleNamespace(load_policy=lambda _: policy,
                verify_package=lambda path, *a, **k: older if path == previous else actual)
            self.assertEqual(native.validate_inputs(gate, policy_path, report_path, apk, previous)[3], older)
            with self.assertRaises(ValueError):
                native.validate_inputs(gate, policy_path, report_path, apk, None)
            for key, value in [('applicationId', PACKAGE + '.beta'), ('signerSha256', 'd' * 64), ('versionCode', 20031)]:
                saved = older[key]
                older[key] = value
                with self.subTest(key=key), self.assertRaises(ValueError):
                    native.validate_inputs(gate, policy_path, report_path, apk, previous)
                older[key] = saved
            previous.write_bytes(b'changed predecessor')
            with self.assertRaises(ValueError):
                native.validate_inputs(gate, policy_path, report_path, apk, previous)

    def test_initial_mode_rejects_claimed_upgrade_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            policy_path, report_path, apk = [root / name for name in ('policy.json', 'package.json', 'signed.apk')]
            policy = dict(mode='initial', sourceCommit='a' * 40)
            policy_path.write_text(json.dumps(policy))
            apk.write_bytes(APK)
            actual = dict(apkSha256=SHA)
            report_path.write_text(json.dumps(dict(actual, schema=1, status='passed',
                sourceCommit=policy['sourceCommit'], policySha256=native.sha256(policy_path))))
            gate = types.SimpleNamespace(load_policy=lambda _: policy, verify_package=lambda *a, **k: actual)
            with self.assertRaises(ValueError):
                native.validate_inputs(gate, policy_path, report_path, apk, apk)

    def test_invalid_or_duplicate_native_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'package.json'
            for text in ('[]', '{"status":"passed","status":"failed"}'):
                path.write_text(text)
                with self.assertRaises(ValueError):
                    native.read_json(path)

    def test_main_never_emits_success_if_cleanup_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            policy_path, package_path, apk = [root / name for name in ('policy.json', 'package.json', 'signed.apk')]
            for path in (policy_path, package_path, apk):
                path.write_bytes(b'synthetic')
            output = root / 'native.json'
            policy = dict(sourceCommit='a' * 40, applicationId=PACKAGE, mode='initial', previousApkSha256=None)
            package = dict(apkSha256=native.sha256(apk))
            owner = FakeOwner()
            def failing_cleanup():
                raise RuntimeError('synthetic cleanup failure')
            owner.close = failing_cleanup
            def run(owned, config, run_tests):
                run_tests(owned, dict(runtimeApi=35, runtimeAbi='x86_64'))
                return 0
            with patch.object(native, 'load_module', return_value=object()), \
                 patch.object(native, 'validate_inputs', return_value=(policy, {}, package, None)), \
                 patch.object(native, 'resource_limits'), patch.object(native.session, 'pin_two_cpus'), \
                 patch.object(native.session, 'Owner', return_value=owner), \
                 patch.object(native.session, 'locks', return_value=contextlib.nullcontext()), \
                 patch.object(native.session, 'prepare'), patch.object(native.session, 'run_session', side_effect=run), \
                 patch.object(native.session, 'adb', return_value='synthetic/fingerprint'), \
                 patch.object(native, 'exercise', return_value=dict(checks={} )):
                code = native.main(['--policy', str(policy_path), '--package-report', str(package_path),
                    '--apk', str(apk), '--output', str(output), '--main-slot-granted'])
            self.assertEqual(code, 1)
            self.assertFalse(output.exists())

    def test_complete_fake_adb_run_publishes_final_gate_contract_after_cleanup(self):
        gate = native.load_module('tablet_release_native_contract', native.ROOT / 'tools/release-gate.py')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            policy_path, package_path, apk = [root / name for name in ('policy.json', 'package.json', 'signed.apk')]
            policy_path.write_bytes(b'synthetic-policy')
            package_path.write_bytes(b'synthetic-static-proof')
            apk.write_bytes(APK)
            output = root / 'native.json'
            policy = dict(sourceCommit='a' * 40, applicationId=PACKAGE, mode='initial', previousApkSha256=None)
            package = dict(apkSha256=SHA)
            owner, adb = FakeOwner(), FakeAdb()
            def run(owned, config, run_tests):
                self.assertFalse(output.exists())
                return run_tests(owned, dict(runtimeApi=35, runtimeAbi='x86_64'))
            with patch.object(native, 'load_module', return_value=object()), \
                 patch.object(native, 'validate_inputs', return_value=(policy, {}, package, None)), \
                 patch.object(native, 'resource_limits'), patch.object(native.session, 'pin_two_cpus'), \
                 patch.object(native.session, 'Owner', return_value=owner), \
                 patch.object(native.session, 'locks', return_value=contextlib.nullcontext()), \
                 patch.object(native.session, 'prepare'), patch.object(native.session, 'run_session', side_effect=run), \
                 patch.object(native.session, 'adb', side_effect=lambda o, s, a, t: adb(a, t)):
                code = native.main(['--policy', str(policy_path), '--package-report', str(package_path),
                    '--apk', str(apk), '--output', str(output), '--main-slot-granted'])
            self.assertEqual(code, 0)
            self.assertTrue(owner.closed)
            receipt = json.loads(output.read_text())
            gate.verify_native(receipt, package, policy, native.sha256(policy_path), native.sha256(package_path), root)
            self.assertFalse(receipt['fullProductAcceptance'])
            self.assertFalse(receipt['upgradeDataRetention'])
            self.assertFalse(receipt['visualAcceptance'])
            self.assertGreaterEqual(len(receipt['evidence']), 8)
            for entry in receipt['evidence']:
                self.assertEqual(native.sha256(root / entry['path']), entry['sha256'])

    def test_native_retry_rechecks_original_package_after_cleanup_failure(self):
        fixtures = native.load_module('tablet_retry_fixtures', Path(__file__).with_name('test_release_gate.py'))
        gate, policy = fixtures.gate, fixtures.policy()
        for changed in (False, True):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                policy_path = fixtures.put_json(root / 'policy.json', policy)
                report = root / 'package.json'
                apk = root / 'signed.apk'
                first, retry = root / 'first.json', root / 'retry.json'
                args = ['--policy', str(policy_path), '--package-report', str(report),
                        '--apk', str(apk), '--main-slot-granted', '--output']

                def write_apk(payload):
                    fixtures.put_zip(apk, [('AndroidManifest.xml', b'fixture'), ('classes.dex', payload),
                                           ('assets/projection.json', b'{}')])

                def snapshot(directory):
                    return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in directory.iterdir()}

                def run(owned, config, run_tests):
                    return run_tests(owned, dict(runtimeApi=35, runtimeAbi='x86_64'))

                write_apk(APK)
                sdk = {('apksigner', 'verify'): fixtures.signature(),
                       ('apkanalyzer', 'manifest'): fixtures.xml(fixtures.manifest()),
                       ('zipalign', '-c'): ''}
                with patch.object(native, 'load_module', return_value=gate), \
                     patch.object(gate, 'sdk_tool', side_effect=lambda _, name: name), \
                     patch.object(gate, 'tool_output', side_effect=lambda cmd: sdk[tuple(cmd[:2])]) as tools, \
                     patch.object(gate, 'sign_release', side_effect=AssertionError('unexpected signing')) as sign, \
                     patch.object(native.subprocess, 'Popen', side_effect=AssertionError('unexpected process')) as spawn, \
                     patch.object(native, 'resource_limits'), patch.object(native.session, 'pin_two_cpus'), \
                     patch.object(native.session, 'locks', return_value=contextlib.nullcontext()), \
                     patch.object(native.session, 'prepare'), patch.object(native.session, 'run_session', side_effect=run):
                    package = gate.verify_package(apk, policy, native.session.SDK)
                    fixtures.put_json(report, dict(package, schema=1, status='passed',
                        sourceCommit=policy['sourceCommit'], policySha256=native.sha256(policy_path)))
                    original = {p: p.read_bytes() for p in (policy_path, report, apk)}
                    for output in (first, retry):
                        reject = changed and output == retry
                        if reject:
                            write_apk(b'X' + APK[1:])
                        owner, adb = FakeOwner(), FakeAdb()
                        tools.reset_mock()
                        with patch.object(native.session, 'Owner', return_value=owner) as start, \
                             patch.object(native.session, 'adb', side_effect=lambda o, s, a, t: adb(a, t)), \
                             patch.object(native, 'read_json', wraps=native.read_json) as read, \
                             patch.object(gate, 'load_policy', wraps=gate.load_policy) as load:
                            if reject:
                                with self.assertRaisesRegex(ValueError, 'Package report does not match'):
                                    native.main(args + [str(output)])
                                start.assert_not_called()
                                self.assertFalse(output.exists())
                                self.assertFalse(output.with_suffix('.evidence').exists())
                            elif output == first:
                                with patch.object(owner, 'close', side_effect=RuntimeError('synthetic cleanup failure')):
                                    self.assertEqual(native.main(args + [str(output)]), 1)
                                self.assertIn('release-native-cleanup-failed', owner.events)
                                self.assertNotIn('release-native-failed', owner.events)
                                old = snapshot(first.with_suffix('.evidence'))
                                self.assertIn('runtime.json', old)
                            else:
                                self.assertEqual(native.main(args + [str(output)]), 0)
                                self.assertTrue(owner.closed)
                                receipt = json.loads(output.read_text())
                                gate.verify_native(receipt, package, policy, native.sha256(policy_path),
                                                   native.sha256(report), root)
                                for entry in receipt['evidence']:
                                    self.assertEqual((root / entry['path']).parent, retry.with_suffix('.evidence'))
                            load.assert_called_once_with(policy_path)
                            read.assert_called_once_with(report)
                        sign.assert_not_called()
                        spawn.assert_not_called()
                        self.assertEqual([tuple(c.args[0][:2]) for c in tools.call_args_list], list(sdk))
                        if not reject:
                            self.assertEqual(adb.installed, original[apk])
                        for path, data in original.items():
                            if path != apk or not reject:
                                self.assertEqual(path.read_bytes(), data)
                        self.assertFalse(first.exists())
                        self.assertEqual(snapshot(first.with_suffix('.evidence')), old)


if __name__ == '__main__':
    unittest.main()
