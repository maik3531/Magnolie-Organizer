"""Exercise isolated smoke helpers with synthetic files."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


INSTRUMENTATION = 'pruefe_instrumentierung'
STARTUP = 'pruefe_startprotokoll'
PACKAGE = 'io.gitlab.maik3531.magnolienotes.'
KEYSTORE = PACKAGE + 'daten.AndroidKeyStoreDatenTest'
RUNNER_TESTS = (
    (PACKAGE + 'StartupRecoveryInstrumentationTest',
     'systemstartVorActivityUndComposeRecreationInAllenZustaenden'),
    (PACKAGE + 'UpgradeMigrationInstrumentationTest',
     'vorgaengerSentinelMigriertEinmaligUndUeberlebtZweitenStartMitFrischenIvs'),
    (KEYSTORE, 'directorySyncUsesReadableDescriptorAndPropagatesErrors'),
    (KEYSTORE, 'androidKeyStoreErzeugtFrischeIvUndErkenntManipulation'),
    (KEYSTORE, 'callerProvidedIvReproduziertAltenProduktionsfehler'),
    (KEYSTORE, 'klartextmigrationUndZweiterStartMitAndroidKeyStore'),
    (KEYSTORE, 'fehlenderAliasLaesstCiphertextUnveraendert'),
    (KEYSTORE, 'produktiverAliasverlustVorMoveBlockiertNeuenAliasUndJedeRecoveryAenderung'),
    (KEYSTORE, 'beschaedigterPendingmarkerBleibtUnveraendert'),
)


def status_bundle(current, identity, code, reverse=False):
    cls, method = identity
    fields = (f'class={cls}', f'test={method}', 'numtests=9', f'current={current}')
    if reverse:
        fields = fields[::-1]
    return (''.join(f'INSTRUMENTATION_STATUS: {field}\n' for field in fields)
            + f'INSTRUMENTATION_STATUS_CODE: {code}\n')


def runner_bundles(tests, vary_order=False):
    return tuple(status_bundle(current, identity, code, reverse=vary_order and code == 0)
                 for current, identity in enumerate(tests, 1) for code in (1, 0))


BUNDLES = runner_bundles(RUNNER_TESTS)
STATUS = ''.join(BUNDLES)
STREAM = 'INSTRUMENTATION_RESULT: stream=\n'
SUMMARY = (
    'INSTRUMENTATION_RESULT: failures=0\n',
    'INSTRUMENTATION_RESULT: numtests=9\n',
    'INSTRUMENTATION_RESULT: declaredtests=9\n',
    'INSTRUMENTATION_CODE: -1\n',
)
REPORT = STATUS + ''.join(SUMMARY)


class InstalledSmokeReportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lines = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8').splitlines()
        cls.functions = {}
        for name in (INSTRUMENTATION, STARTUP):
            start = lines.index(name + '() {')
            end = lines.index('}', start + 1)
            cls.functions[name] = '\n'.join(lines[start:end + 1])

    def check_report(self, name, text, accepted=False, unreadable=False):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'smoke report.txt'
            if text is not None:
                path.write_bytes(text.encode('utf-8'))
            if unreadable:
                path.chmod(0)
                if os.access(path, os.R_OK):
                    self.skipTest('Process can read mode 000 files')
            command = self.functions[name] + f'\n{name} "$1"'
            result = subprocess.run(
                ['bash', '-eu', '-c', command, name, str(path)],
                cwd=directory, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
                stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
            )
            self.assertGreaterEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_complete_report(self):
        for ending in ('\n', '\r\n'):
            with self.subTest(ending=ending):
                self.check_report(INSTRUMENTATION, REPORT.replace('\n', ending), accepted=True)

    def test_runner_status_or_summary_only(self):
        reordered = runner_bundles(reversed(RUNNER_TESTS), vary_order=True)
        for status in ('', ''.join(reordered)):
            for stream in ('', STREAM):
                for ending in ('\n', '\r\n'):
                    with self.subTest(status=bool(status), stream=bool(stream), ending=ending):
                        text = status + stream + ''.join(SUMMARY)
                        self.check_report(INSTRUMENTATION, text.replace('\n', ending), accepted=True)

    def test_identity_is_class_and_method(self):
        # A new method name can recur in another class.
        tests = (('example.OtherTest', 'sameMethod'), (KEYSTORE, 'sameMethod')) + RUNNER_TESTS[2:]
        text = ''.join(runner_bundles(tests)) + ''.join(SUMMARY)
        self.check_report(INSTRUMENTATION, text, accepted=True)

    def check_bad_trace(self, status):
        self.check_report(INSTRUMENTATION, status + ''.join(SUMMARY))

    def test_partial_status_is_not_summary_only(self):
        partial = ('INSTRUMENTATION_STATUS: numtests=9\n'
                   'INSTRUMENTATION_STATUS: current=9\n'
                   'INSTRUMENTATION_STATUS_CODE: 0\n')
        field = 'INSTRUMENTATION_STATUS: current=1\n'
        codes = 'INSTRUMENTATION_STATUS_CODE: 1\nINSTRUMENTATION_STATUS_CODE: 0\n'
        for case, status in (
            ('old single end', partial),
            ('old partial pair', partial.replace('CODE: 0', 'CODE: 1') + partial),
            ('field without code', field),
            ('dangling field', STATUS + field),
            ('codes without fields', codes * 9),
            ('mixed trace', ''.join(BUNDLES[:-2]) + codes),
            ('wrong total throughout', STATUS.replace('numtests=9', 'numtests=8')),
            ('one pair', ''.join(BUNDLES[:2])),
            ('eight pairs', ''.join(BUNDLES[:-2])),
            ('open last test', ''.join(BUNDLES[:-1])),
            ('missing first start', ''.join(BUNDLES[1:])),
            ('extra pair', STATUS + ''.join(BUNDLES[-2:])),
        ):
            with self.subTest(case=case):
                self.check_bad_trace(status)

    def test_bundle_fields_are_required_exactly_once(self):
        for index in (6, 7):
            bundle = BUNDLES[index]
            for line in bundle.splitlines(keepends=True):
                for replacement in ('', line * 2):
                    with self.subTest(index=index, line=line, replacement=replacement):
                        self.check_bad_trace(STATUS.replace(bundle, bundle.replace(line, replacement)))

    def test_field_crosses_bundle_boundary(self):
        start, end = BUNDLES[6:8]
        field = 'INSTRUMENTATION_STATUS: current=4\n'
        shifted = start.replace(field, '') + field + end
        self.check_bad_trace(STATUS.replace(start + end, shifted))

    def test_invalid_or_inconsistent_status_fields(self):
        start, end = BUNDLES[6:8]
        cls, method = RUNNER_TESTS[3]
        for field, invalid in (
            ('current=4', ('current=0', 'current=5', 'current=04', 'current=4x')),
            ('numtests=9', ('numtests=8', 'numtests=09', 'numtests=9x')),
            ('class=' + cls, ('class=', 'class=example.OtherTest')),
            ('test=' + method, ('test=', 'test=otherMethod')),
            ('INSTRUMENTATION_STATUS_CODE: 0', ('INSTRUMENTATION_STATUS_CODE: 1',)),
        ):
            for replacement in invalid:
                with self.subTest(field=field, replacement=replacement):
                    self.check_bad_trace(STATUS.replace(end, end.replace(field, replacement)))
        # Even matching halves must have nonempty names and the next ordinal.
        for identity in (('', method), (cls, '')):
            with self.subTest(identity=identity):
                pair = ''.join(status_bundle(4, identity, code) for code in (1, 0))
                self.check_bad_trace(STATUS.replace(start + end, pair))
        for current in (3, 5, 10):
            with self.subTest(current=current):
                pair = (start + end).replace('current=4', f'current={current}')
                self.check_bad_trace(STATUS.replace(start + end, pair))

    def test_duplicate_identity_with_distinct_ordinals(self):
        tests = RUNNER_TESTS[:-1] + (RUNNER_TESTS[2],)
        self.check_bad_trace(''.join(runner_bundles(tests)))

    def test_status_sequence(self):
        start, end, next_start, next_end = BUNDLES[6:10]
        for case, middle in (
            ('end before start', end + start + next_start + next_end),
            ('overlapping tests', start + next_start + end + next_end),
            ('swapped ordinals', next_start + next_end + start + end),
            ('repeated start', start + start + end + next_start + next_end),
            ('repeated end', start + end + end + next_start + next_end),
            ('end instead of start', end + end + next_start + next_end),
        ):
            with self.subTest(case=case):
                self.check_bad_trace(STATUS.replace(start + end + next_start + next_end, middle))

    def test_status_after_result_begins(self):
        before, last = ''.join(BUNDLES[:-1]), BUNDLES[-1]
        for result, remaining in ((STREAM, SUMMARY), (SUMMARY[0], SUMMARY[1:])):
            with self.subTest(result=result):
                self.check_report(INSTRUMENTATION, before + result + last + ''.join(remaining))

    def test_bad_status_despite_successful_summary(self):
        for suffix in (': -1', ': -2', ': -3', ': -4', ': 2', ':', ': 0x', ': 01', ' 0'):
            bad = 'INSTRUMENTATION_STATUS_CODE' + suffix + '\n'
            with self.subTest(suffix=suffix, position='before'):
                self.check_report(INSTRUMENTATION, bad + REPORT)
            with self.subTest(suffix=suffix, position='first end'):
                self.check_bad_trace(STATUS.replace('INSTRUMENTATION_STATUS_CODE: 0\n', bad, 1))

    def test_status_after_completion(self):
        self.check_report(INSTRUMENTATION, REPORT + STATUS)

    def test_exact_summary(self):
        for line, value, wrong in zip(SUMMARY, ('0', '9', '9', '-1'), ('1', '8', '8', '0')):
            invalid = line.replace(value, wrong)
            for replacement in ('', line * 2, 'prefix ' + line, line.rstrip() + '0\n',
                                line.rstrip() + 'x\n', line.replace(value, '0' + value),
                                invalid, invalid + line):
                with self.subTest(line=line, replacement=replacement):
                    self.check_report(INSTRUMENTATION, REPORT.replace(line, replacement))

    def test_premature_code(self):
        for index in range(3):
            with self.subTest(index=index):
                lines = list(SUMMARY)
                lines.insert(index, lines.pop())
                self.check_report(INSTRUMENTATION, STATUS + ''.join(lines))

    def test_incomplete_or_aborted(self):
        for text in ('', STATUS, 'INSTRUMENTATION_FAILED: runner\n' + REPORT,
                     'INSTRUMENTATION_ABORTED: runner\n' + REPORT):
            with self.subTest(text=text):
                self.check_report(INSTRUMENTATION, text)

    def test_startup(self):
        for text, accepted in (
            ('', True),
            ('I ActivityTaskManager: Displayed io.gitlab.maik3531.magnolienotes/.MainActivity\n', True),
            ('E AndroidRuntime: FATAL EXCEPTION: main\n', False),
            ('E ActivityManager: ANR in io.gitlab.maik3531.magnolienotes\n', False),
        ):
            with self.subTest(text=text):
                self.check_report(STARTUP, text, accepted)

    def test_missing_and_unreadable_files(self):
        for name, text in ((INSTRUMENTATION, REPORT), (STARTUP, '')):
            with self.subTest(name=name, missing=True):
                self.check_report(name, None)
            with self.subTest(name=name, unreadable=True):
                self.check_report(name, text, unreadable=True)


class SmokeAttemptDirectoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lines = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8').splitlines()
        start = lines.index('neues_pruefverzeichnis() {')
        end = lines.index('}', start + 1)
        cls.function = '\n'.join(lines[start:end + 1])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.base = self.root / 'smoke reports'

    def run_attempt(self, fail_mktemp=False):
        command = self.function + '\n'
        if fail_mktemp:
            command += 'mktemp() { return 73; }\n'
        command += '''
status=0
attempt=$(neues_pruefverzeichnis "$1") || status=$?
printf '%s' "$attempt"
exit "$status"
'''
        return subprocess.run(
            ['bash', '-eu', '-c', command, 'neues_pruefverzeichnis', str(self.base)],
            cwd=self.root, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
        )

    def new_attempt(self):
        result = self.run_attempt()
        self.assertEqual(result.returncode, 0, result.stderr)
        path = Path(os.fsdecode(result.stdout))
        self.assertEqual(path.parent, self.base)
        self.assertFalse(path.is_symlink())
        self.assertEqual(path.stat().st_mode & 0o7777, 0o700)
        self.assertEqual(list(path.iterdir()), [])
        return path

    def assert_rejected(self, fail_mktemp=False):
        result = self.run_attempt(fail_mktemp=fail_mktemp)
        self.assertGreater(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'')

    def test_missing_base(self):
        self.new_attempt()

    def test_separate_attempts_preserve_reports(self):
        self.base.mkdir()
        success = self.base / 'connectedReleaseAndroidTest.txt'
        success.write_bytes(b'BUILD SUCCESSFUL\n')
        old_log = self.base / 'emulator.log'
        old_log.write_bytes(b'previous boot\n')
        first = self.new_attempt()
        failure = first / 'upgrade-instrumentation.txt'
        failure.write_bytes(b'INSTRUMENTATION_FAILED: runner\n')
        emulator = first / 'emulator.log'
        emulator.write_bytes(b'first boot\n')
        second = self.new_attempt()
        self.assertNotEqual(first, second)
        self.assertEqual(success.read_bytes(), b'BUILD SUCCESSFUL\n')
        self.assertEqual(old_log.read_bytes(), b'previous boot\n')
        self.assertEqual(failure.read_bytes(), b'INSTRUMENTATION_FAILED: runner\n')
        self.assertEqual(emulator.read_bytes(), b'first boot\n')

    def test_file_base(self):
        self.base.write_bytes(b'keep')
        self.assert_rejected()
        self.assertEqual(self.base.read_bytes(), b'keep')

    def test_symlink_base(self):
        target = self.root / 'target'
        target.mkdir()
        target.chmod(0o750)
        log = target / 'emulator.log'
        log.write_bytes(b'keep')
        self.base.symlink_to(target, target_is_directory=True)
        self.assert_rejected()
        self.assertTrue(self.base.is_symlink())
        self.assertEqual(target.stat().st_mode & 0o7777, 0o750)
        self.assertEqual(list(target.iterdir()), [log])
        self.assertEqual(log.read_bytes(), b'keep')

    def test_symlink_parent(self):
        target = self.root / 'other'
        target.mkdir()
        self.base.symlink_to(target, target_is_directory=True)
        self.base = self.base / 'new folder'
        self.assert_rejected()
        self.assertEqual(list(target.iterdir()), [])

    def test_mktemp_failure(self):
        self.base.mkdir()
        log = self.base / 'emulator.log'
        log.write_bytes(b'keep')
        self.assert_rejected(fail_mktemp=True)
        self.assertEqual(list(self.base.iterdir()), [log])
        self.assertEqual(log.read_bytes(), b'keep')


class SmokeUpgradeTest(unittest.TestCase):
    # Trace the actual install arguments and runner extras, even under redirection.
    signed = [
        'install predecessor', 'start predecessor', 'install -r release', 'start release',
        'remove test', 'install -r release-test', 'sentinel false', 'remove test', 'remove app',
    ]
    fixture = [
        'install fixture', 'start fixture', 'install -r debug-release', 'start debug-release',
        'remove test', 'install -r debug-test', 'sentinel true', 'remove app', 'install release',
    ]
    clean_log = (
        '--------- beginning of main\n'
        '12-26 09:37:01.123  3579  3580 I TestRunner: started: testMigration\n'
        '12-26 09:37:01.456  3579  3580 I TestRunner: finished: testMigration\n'
    )
    log_faults = {
        'fatal': clean_log + '12-26 09:37:02.000  3579  3579 E AndroidRuntime: FATAL EXCEPTION: main\n',
        'anr': clean_log + '12-26 09:37:02.000   812   910 E ActivityManager: ANR in io.gitlab.maik3531.magnolienotes\n',
        'empty': '',
        'whitespace': ' \t\r\n  \n',
        'missing': clean_log,
        'unreadable': clean_log,
        'dump-failed': clean_log,  # Even plausible output cannot override a failed adb.
    }

    @classmethod
    def setUpClass(cls):
        lines = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8').splitlines()
        parts = []
        for name in (INSTRUMENTATION, STARTUP, 'paket_uid', 'smoke_start', 'instrumentiere'):
            if name == 'paket_uid' and 'paket_uid() {' not in lines:
                continue  # Exercise the original inline parser on older revisions.
            start = lines.index(name + '() {')
            end = lines.index('}', start + 1)
            parts.extend(lines[start:end + 1])
        start = lines.index('if [[ -n "${MAGNOLIE_PREDECESSOR_APK:-}" ]]; then')
        end = lines.index('smoke_start r8', start)
        parts.extend(lines[start:end])
        cls.command = r'''
exec 3>&1
readonly adb=synthetic_adb serial=synthetic tmp="$PWD"
readonly paket=io.gitlab.maik3531.magnolienotes
readonly release=release fixture=fixture test_release=debug-release
readonly android_test=release-test debug_android_test=debug-test
sleep() { :; }
date() { printf 'synthetic\n'; }
# PATH points to the empty working directory. Allow only the report filters.
awk() { command -p awk "$@"; }
grep() { command -p grep "$@"; }
sed() { command -p sed "$@"; }
head() { command -p head "$@"; }
tr() { command -p tr "$@"; }
synthetic_adb() {
    [[ $1 == -s && $2 == "$serial" ]] || return 90
    shift 2
    case "$*" in
        install\ *)
            printf '%s\n' "$*" >&3
            case "${!#}" in
                predecessor|release) app_id=123 ;;
                fixture|debug-release) app_id=456 ;;
                release-test|debug-test) return 0 ;;
                *) return 91 ;;
            esac
            app="${!#}"
            started=0
            if [[ $fault == "uid:$app" ]]; then app_id=12; fi ;;
        "uninstall $paket.test") printf 'remove test\n' >&3 ;;
        "uninstall $paket") printf 'remove app\n' >&3 ;;
        "shell dumpsys package $paket")
            case "$fault:$started" in
                "duplicate:$app:0") printf '  appId=%s\n' "$app_id" "$app_id" ;;
                "malformed:$app:0") printf '  appId=%sabc\n' "$app_id" ;;
                "changed:$app:1") printf '  appId=%s4\n' "$app_id" ;;
                *) printf '  appId=%s\n' "$app_id" ;;
            esac ;;
        "shell monkey -p $paket -c android.intent.category.LAUNCHER 1")
            started=1
            printf 'start %s\n' "$app" >&3 ;;
        "shell pidof $paket") printf '2468\n' ;;
        "shell dumpsys activity activities") printf 'mResumedActivity %s/.MainActivity\n' "$paket" ;;
        "logcat --pid=2468 -d")
            if [[ $fault == "startup:$app" ]]; then printf 'FATAL EXCEPTION: main\n'; fi ;;
        "shell am instrument -r -w -e expect_upgrade_sentinel "*" $paket.test/$paket.MagnolieTestRunner")
            printf 'sentinel %s\n' "$8" >&3
            if [[ $fault == "report:$app" ]]; then
                printf '%s' "${report/failures=0/failures=1}"
            else
                printf '%s' "$report"
            fi ;;
        "shell pm grant $paket android.permission.POST_NOTIFICATIONS") : ;;
        "shell am force-stop $paket"|"logcat -c") : ;;
        "logcat -d")
            if [[ $fault == *":$app" ]]; then
                printf '%s' "$fault_log"
                # The shell has already opened the redirected file for this dump.
                case "$fault" in
                    "missing:$app") command -p unlink "$tmp/$target-instrumentation-logcat.txt" || return 93 ;;
                    "unreadable:$app") command -p chmod 000 "$tmp/$target-instrumentation-logcat.txt" || return 94 ;;
                    "dump-failed:$app") return 1 ;;
                esac
            else
                printf '%s' "$clean_log"
            fi ;;
        *) return 92 ;;
    esac
}
readonly -f synthetic_adb
''' + '\n'.join(parts) + '\nprintf "done\\n"'

    def check_upgrade(self, expected, predecessor=True, fault=''):
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': directory, 'LC_ALL': 'C', 'report': REPORT, 'fault': fault}
            failure, _, app = fault.partition(':')
            target = {'release': 'upgrade', 'debug-release': 'upgrade-fixture'}.get(app, '')
            env.update(target=target, clean_log=self.clean_log,
                       fault_log=self.log_faults.get(failure, self.clean_log))
            if predecessor:
                env['MAGNOLIE_PREDECESSOR_APK'] = 'predecessor'
            result = subprocess.run(
                ['/bin/bash', '--noprofile', '--norc', '-euo', 'pipefail', '-c', self.command],
                cwd=directory, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, timeout=5,
            )
            if failure == 'unreadable':
                path = Path(directory) / (target + '-instrumentation-logcat.txt')
                self.assertEqual(path.stat().st_mode & 0o777, 0)
                if os.access(path, os.R_OK):
                    self.skipTest('Process can read mode 000 files')
                path.chmod(0o600)
            self.assertEqual(result.returncode, 1 if fault else 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), expected, result.stderr)
            if not fault or failure in self.log_faults:
                pairs = []
                if predecessor:
                    pairs.append(('vorgaenger', 'upgrade', '123'))
                if target != 'upgrade':
                    pairs.append(('vorgaenger-fixture', 'upgrade-fixture', '456'))
                for before, after, uid in pairs:
                    for name in (before, after):
                        process = Path(directory) / (name + '-process.txt')
                        self.assertIn('uid=' + uid, process.read_text(encoding='utf-8').splitlines())
                        # PID-filtered startup output may legitimately be empty.
                        self.assertEqual((Path(directory) / (name + '-logcat.txt')).read_bytes(), b'')
                    log = Path(directory) / (after + '-instrumentation.txt')
                    self.assertEqual(log.read_bytes(), REPORT.encode('utf-8'))
                    dump = Path(directory) / (after + '-instrumentation-logcat.txt')
                    if after == target and failure == 'missing':
                        self.assertFalse(dump.exists())
                    else:
                        raw = self.log_faults[failure] if after == target else self.clean_log
                        self.assertEqual(dump.read_bytes(), raw.encode('utf-8'))

    def test_bad_instrumentation_log_stops_despite_complete_report(self):
        # Stop at the sentinel, before cleanup, the next install and the
        # sandbox's 'done' marker at the boundary before R8 and Gradle.
        for app, predecessor, expected in (
            ('release', True, self.signed[:7]),
            ('debug-release', True, self.signed + self.fixture[:7]),
            ('debug-release', False, self.fixture[:7]),
        ):
            for failure in self.log_faults:
                with self.subTest(app=app, predecessor=predecessor, failure=failure):
                    self.check_upgrade(expected, predecessor=predecessor, fault=f'{failure}:{app}')

    def test_signed_upgrade_then_independent_fixture(self):
        self.check_upgrade(self.signed + self.fixture + ['done'])

    def test_fixture_without_predecessor(self):
        self.check_upgrade(self.fixture + ['done'], predecessor=False)

    def test_failed_upgrade_stops_before_next_install(self):
        for app, prior, steps in (
            ('release', [], self.signed),
            ('debug-release', self.signed, self.fixture),
        ):
            # Invalid initial appIds stop before launch; later failures must
            # prevent the test install or, for a failed report, the next pair.
            for failure, last in (
                ('duplicate', 3), ('malformed', 3), ('changed', 4),
                ('uid', 4), ('startup', 4), ('report', 7),
            ):
                with self.subTest(app=app, failure=failure):
                    self.check_upgrade(prior + steps[:last], fault=f'{failure}:{app}')


class SmokeDebugSigningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).with_name('installed-smoke.sh').read_bytes()
        lines = source.splitlines(keepends=True)
        stop = lines.index(b'"$adb" -s "$serial" wait-for-device\n')
        # Never copy the boot loop, device operations or Gradle into the sandbox.
        cls.prefix = b''.join(lines[:stop + 1])

    @staticmethod
    def double(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/bash\nset -eu\n' + body, encoding='utf-8')
        path.chmod(0o700)

    def check_start(self, target, expected, *, fault='', status=1, diagnostic='',
                    predecessor=False, original=''):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            script = root / 'werkzeuge/installed-smoke.sh'
            script.parent.mkdir()
            script.write_bytes(self.prefix)
            apk = root / 'app/build/outputs/apk'
            inputs = {
                'release': apk / 'release/app-release.apk',
                'androidTest': apk / 'androidTest/release/app-release-androidTest.apk',
                'fixture': apk / 'fixture/app-fixture.apk',
            }
            if predecessor:
                inputs['predecessor'] = root / 'previous release.apk'
            contents = {}
            for role, path in inputs.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                contents[role] = f'original:{role}'.encode()
                path.write_bytes(contents[role])
            if original:
                victim = inputs[original]
                twin = root / 'identical.apk'
                twin.write_bytes(contents[original])
                if fault in ('absent-input', 'linked-input'):
                    victim.unlink()
                if fault == 'linked-input':
                    victim.symlink_to(twin)
            contents['debugRelease'] = b'release\n'
            contents['debugAndroidTest'] = b'androidTest\n'
            receipt = root / 'expected.sha256'
            receipt.write_bytes(b''.join(
                f'{hashlib.sha256(data).hexdigest()}  {role}\n'.encode('ascii')
                for role, data in contents.items()
            ))

            home = root / 'home'
            home.mkdir()
            if fault != 'no-store':
                (home / '.android').mkdir()
                (home / '.android/debug.keystore').write_bytes(b'dummy store')
            tools = root / 'bin'
            tools.mkdir()
            for name in ('dirname', 'mkdir', 'mktemp', 'grep', 'sort', 'tail', 'ln',
                         'sha256sum', 'cmp'):
                (tools / name).symlink_to(Path('/usr/bin') / name)
            sdk = root / 'sdk'
            events = root / 'events'
            events.touch()
            env = {
                'HOME': str(home), 'PATH': str(tools), 'LC_ALL': 'C',
                'ANDROID_SDK_ROOT': str(sdk), 'EVENTS': str(events),
                'FAULT': fault, 'APK': str(apk), 'EXPECTED_SERIAL': 'synthetic',
                'EXPECTED_RECEIPT': str(receipt),
            }
            if predecessor:
                env['MAGNOLIE_PREDECESSOR_APK'] = str(inputs['predecessor'])
            if original:
                env.update(VICTIM=str(victim), TWIN=str(twin), ORIGINAL=original)
            if target in ('serial', 'unconfirmed'):
                env['MAGNOLIE_ANDROID_TEST_SERIAL'] = 'synthetic'
                if target == 'serial':
                    env['MAGNOLIE_ANDROID_TEST_DEVICE_CONFIRMED'] = '1'
            elif target == 'avd':
                env['MAGNOLIE_ANDROID_TEST_AVD'] = 'synthetic-avd'
                env['MAGNOLIE_ANDROID_TEST_EMULATOR_PORT'] = '5592'
                env['EXPECTED_SERIAL'] = 'emulator-5592'

            check_copies = r'''
check_copies() {
    local dir file
    for dir in "$PWD"/app/build/tmp/installed-smoke/versuch.*; do
        for file in "$dir/app-release-test-signed.apk" "$dir/app-release-androidTest-debug-signed.apk"; do
            [[ -f $file && -s $file && ! -L $file ]] || echo invalid-copy >> "$EVENTS"
        done
        file="$dir/prepared-apks.sha256"
        [[ -f $file && ! -L $file ]] && cmp -s -- "$EXPECTED_RECEIPT" "$file" ||
            echo invalid-receipt >> "$EVENTS"
    done
}
'''
            self.double(sdk / 'emulator/emulator', check_copies + r'''
case "$*" in
    -list-avds)
        echo list >> "$EVENTS"
        if [[ $FAULT == no-avd ]]; then echo synthetic-avd-other; else echo synthetic-avd; fi ;;
    '-avd synthetic-avd -port 5592 -no-snapshot-save -no-window')
        echo start >> "$EVENTS"; check_copies ;;
    *) echo unexpected-emulator >> "$EVENTS"; exit 90 ;;
esac
''')
            self.double(sdk / 'platform-tools/adb', check_copies + r'''
echo "adb $*" >> "$EVENTS"
[[ $# == 3 && $* == "-s $EXPECTED_SERIAL wait-for-device" ]] || exit 91
check_copies
exit 73
''')
            self.double(sdk / 'build-tools/35.0.0/apksigner', r'''
bad() { echo unexpected-signer >> "$EVENTS"; exit 92; }
[[ $# == 12 && $1 == sign && $2 == --ks && $3 == "$HOME/.android/debug.keystore" &&
   -s $3 && ${10} == --out ]] || bad
attempt=("$PWD"/app/build/tmp/installed-smoke/versuch.*)
[[ ${#attempt[@]} == 1 && -d ${attempt[0]} ]] || bad
out=${11}
case "${12}" in
    "$APK/release/app-release.apk")
        role=release
        [[ $out == "${attempt[0]}/app-release-test-signed.apk" ]] || bad ;;
    "$APK/androidTest/release/app-release-androidTest.apk")
        role=androidTest
        [[ $out == "${attempt[0]}/app-release-androidTest-debug-signed.apk" ]] || bad ;;
    *) bad ;;
esac
echo "$role" >> "$EVENTS"
case "$FAULT" in
    "$role:error") echo partial > "$out"; exit 71 ;;
    "$role:missing") : ;;
    "$role:empty") : > "$out" ;;
    "$role:link") ln -s -- "${12}" "$out" ;;
    "$role:directory") mkdir -- "$out" ;;
    *) echo "$role" > "$out" ;;
esac
if [[ $role == androidTest ]]; then
    receipt="${attempt[0]}/prepared-apks.sha256"
    case "$FAULT" in
        changed-input) printf 'modified:%s' "$ORIGINAL" > "$VICTIM" ;;
        relinked-input) ln -sfT -- "$TWIN" "$VICTIM" ;;
        occupied-receipt) printf 'reserved' > "$receipt" ;;
        dangling-receipt) ln -s -- "$PWD/absent" "$receipt" ;;
    esac
fi
''')
            signer = sdk / 'build-tools/35.0.0/apksigner'
            if fault == 'no-signer':
                signer.unlink()
            elif fault == 'not-executable':
                signer.chmod(0o600)
            # Reap the short-lived emulator double before the parent's next command.
            # Otherwise a delayed background process can mask an early launch.
            driver = r'''
reaped=''
trap 'if [[ $BASHPID == $$ && -n ${!:-} && ${!:-} != "$reaped" ]]; then
    reaped=$!
    wait "$reaped"
fi' DEBUG
kill() { [[ $1 == "$reaped" ]]; }
source "$1"
'''
            result = subprocess.run(
                ['/bin/bash', '--noprofile', '--norc', '-T', '-c', driver, 'smoke', str(script)],
                cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, timeout=5,
            )
            trace = events.read_text(encoding='utf-8').splitlines()
            self.assertIn(trace, expected, result.stderr)
            self.assertIn(result.returncode, (1, 71) if fault.endswith(':error') else (status,),
                          result.stderr)
            if diagnostic:
                self.assertIn(diagnostic, result.stderr)
            if fault == 'changed-input':
                changed = victim.read_bytes()
                self.assertEqual(len(changed), len(contents[original]))
                self.assertNotEqual(changed, contents[original])
            elif fault == 'relinked-input':
                self.assertTrue(victim.is_symlink())
                self.assertEqual(victim.read_bytes(), contents[original])
            elif fault in ('occupied-receipt', 'dangling-receipt'):
                attempts = root / 'app/build/tmp/installed-smoke'
                attempt, = attempts.glob('versuch.*')
                actual = attempt / 'prepared-apks.sha256'
                if fault == 'occupied-receipt':
                    self.assertFalse(actual.is_symlink())
                    self.assertEqual(actual.read_bytes(), b'reserved')
                else:
                    self.assertEqual(os.readlink(actual), str(root / 'absent'))
                    self.assertFalse((root / 'absent').exists())

    def test_receipt_with_predecessor_before_device_access(self):
        self.check_start('serial', [['release', 'androidTest', 'adb -s synthetic wait-for-device']],
                         predecessor=True, status=73)
        self.check_start('avd', [['list', 'release', 'androidTest', 'start',
                                  'adb -s emulator-5592 wait-for-device']], predecessor=True, status=73)

    def test_originals_required_before_signing(self):
        for role in ('release', 'androidTest', 'fixture', 'predecessor'):
            for fault in ('absent-input', 'linked-input'):
                with self.subTest(role=role, fault=fault):
                    self.check_start('serial', [[]], predecessor=True, original=role, fault=fault)

    def test_originals_checked_again_after_second_signature(self):
        for role in ('release', 'androidTest', 'fixture', 'predecessor'):
            for fault in ('changed-input', 'relinked-input'):
                with self.subTest(role=role, fault=fault):
                    self.check_start('avd', [['list', 'release', 'androidTest']],
                                     predecessor=True, original=role, fault=fault)

    def test_receipt_path_must_be_unused(self):
        for fault in ('occupied-receipt', 'dangling-receipt'):
            with self.subTest(fault=fault):
                self.check_start('avd', [['list', 'release', 'androidTest']], fault=fault)

    def test_digest_checkpoints_bracket_device_work(self):
        lines = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8').splitlines()
        checks = [i for i, line in enumerate(lines) if line == 'pruefe_paketstand']
        boot = max(i for i, line in enumerate(lines) if 'getprop sys.boot_completed' in line)
        first = next(i for i, line in enumerate(lines) if line.startswith('"$adb" -s "$serial" uninstall'))
        connected = next(i for i, line in enumerate(lines) if line.startswith('ANDROID_SERIAL="$serial" ./gradlew '))
        success = next(i for i, line in enumerate(lines) if line.startswith("printf 'Installed-Smoke erfolgreich;"))
        self.assertTrue(any(boot < i < first for i in checks))
        self.assertTrue(any(lines.index('smoke_start r8') < i < connected for i in checks))
        self.assertTrue(any(connected < i < success for i in checks))

    def test_recheck_blocks_changed_bytes_and_invalid_evidence(self):
        # Reuse the production preparation, but replace the first adb call
        # with a local mutation and the same check used after device work.
        original = self.prefix
        before, wait = original.rsplit(b'"$adb" -s "$serial" wait-for-device\n', 1)
        self.assertEqual(wait, b'')
        # All six replacements have the same size as the originals.
        mutations = {
            'release': 'printf "modified:release" >"$release"',
            'androidTest': 'printf "modified:androidTest" >"$android_test"',
            'fixture': 'printf "modified:fixture" >"$fixture"',
            'predecessor': 'printf "modified:predecessor" >"$MAGNOLIE_PREDECESSOR_APK"',
            'debugRelease': 'printf "Release\\n" >"$test_release"',
            'debugAndroidTest': 'printf "AndroidTest\\n" >"$debug_android_test"',
            'extra newline': 'printf "\\n" >>"$tmp/prepared-apks.sha256"',
            'extra NUL': 'printf "\\0" >>"$tmp/prepared-apks.sha256"',
            'truncated receipt': ': >"$tmp/prepared-apks.sha256"',
            'changed file and matching receipt': r'''
printf "modified:predecessor" >"$MAGNOLIE_PREDECESSOR_APK"
digest=$(sha256sum <"$MAGNOLIE_PREDECESSOR_APK")
while read -r hash role; do
    if [[ $role == predecessor ]]; then hash=${digest%% *}; fi
    printf '%s  %s\n' "$hash" "$role"
done <"$tmp/prepared-apks.sha256" >"$tmp/changed"
printf '%s\n' "$(<"$tmp/changed")" >"$tmp/prepared-apks.sha256"
''',
            'hash read failure': 'sha256sum() { command sha256sum; return 42; }',
        }
        try:
            for name, change in mutations.items():
                with self.subTest(name=name):
                    self.prefix = before + b'pruefe_paketstand\necho checked >>"$EVENTS"\n' + change.encode() + (
                        b'\npruefe_paketstand\necho unexpected >>"$EVENTS"\n')
                    self.check_start('serial', [['release', 'androidTest', 'checked']], predecessor=True)
        finally:
            self.prefix = original

    def test_both_copies_before_device_access(self):
        self.check_start('serial', [['release', 'androidTest', 'adb -s synthetic wait-for-device']],
                         status=73)
        self.check_start('avd', [['list', 'release', 'androidTest', 'start',
                                  'adb -s emulator-5592 wait-for-device']], status=73)

    def test_target_required_before_signing(self):
        self.check_start('none', [[]], diagnostic='MAGNOLIE_ANDROID_TEST_SERIAL oder')
        self.check_start('unconfirmed', [[]], diagnostic='MAGNOLIE_ANDROID_TEST_DEVICE_CONFIRMED=1')
        self.check_start('avd', [['list']], fault='no-avd', diagnostic='AVD nicht vorhanden')

    def test_missing_signer_before_device_access(self):
        for target, before in (('serial', []), ('avd', ['list'])):
            for fault in ('no-signer', 'not-executable'):
                with self.subTest(target=target, fault=fault):
                    self.check_start(target, [before], fault=fault, diagnostic='apksigner fehlt')

    def test_missing_store_before_device_access(self):
        for target, before in (('serial', []), ('avd', ['list'])):
            with self.subTest(target=target):
                self.check_start(target, [before], fault='no-store', diagnostic='Debug-Keystore fehlt')

    def test_failed_signer_or_invalid_copy_blocks_device_access(self):
        for target, before in (('serial', []), ('avd', ['list'])):
            for role in ('release', 'androidTest'):
                for problem in ('error', 'missing', 'empty', 'link', 'directory'):
                    with self.subTest(target=target, role=role, problem=problem):
                        expected = []
                        if role == 'androidTest' or problem != 'error':
                            expected.append(before + ['release', 'androidTest'])
                        if role == 'release':
                            # Validate either immediately or after both successful calls.
                            expected.append(before + ['release'])
                        self.check_start(target, expected, fault=f'{role}:{problem}')


class SmokeConnectedReportTest(unittest.TestCase):
    task = '> Task :app:connectedReleaseAndroidTest'
    success = 'BUILD SUCCESSFUL in 8s\n'
    complete = task + '\n\n' + success
    report = '"$tmp/connectedReleaseAndroidTest.txt"'
    call = 'pruefe_connected_protokoll ' + report

    @classmethod
    def setUpClass(cls):
        lines = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8').splitlines()
        cls.lines = lines
        cls.checks = [i for i, line in enumerate(lines) if line == 'pruefe_paketstand']
        _, _, before, after = cls.checks
        end, = [i for i, line in enumerate(lines) if line.startswith("printf 'Installed-Smoke erfolgreich;")]
        cls.tail = '\n'.join(lines[after + 1:end]).rstrip('\n').split('\n')[-1]
        cls.finish = '\n'.join(lines[before:]) + '\n'

        header = 'pruefe_connected_protokoll() {'
        if cls.tail != cls.call or lines.count(cls.call) != 1 or lines.count(header) != 1:
            raise AssertionError('Unexpected connected report check')
        start = lines.index(header)
        stop = lines.index('}', start + 1, before)
        cls.function = lines[start:stop + 1]
        cls.command = '\n'.join(cls.function + [cls.tail])

    def test_connected_gradle_invocation(self):
        lines = self.lines
        _, _, before, after = self.checks
        uninstall = '"$adb" -s "$serial" uninstall "$paket.test" >/dev/null 2>&1 || true'
        self.assertEqual(lines[before - 2:before], ['smoke_start r8', uninstall])
        self.assertEqual('\n'.join(lines).count('./gradlew'), 1)
        block = '\n'.join(lines[before + 1:after]).replace('\\\n', ' ')
        invocation, = [line for line in block.splitlines() if './gradlew' in line]
        args = invocation.partition('||')[0].split()
        self.assertEqual(args[:2], ['ANDROID_SERIAL="$serial"', './gradlew'])
        self.assertEqual(args[-2:], ['>' + self.report, '2>"$tmp/connectedReleaseAndroidTest.stderr.txt"'])
        self.assertCountEqual(args[2:-2], [
            '--offline', '--no-daemon', '--dependency-verification', 'strict',
            '--console=plain', ':app:connectedReleaseAndroidTest',
        ])
        self.assertEqual(args[args.index('--dependency-verification') + 1], 'strict')
        self.assertEqual(self.tail, self.call)

    def check_report(self, text, accepted=False, symlink=False):
        with tempfile.TemporaryDirectory(prefix='connected smoke ') as directory:
            path = Path(directory) / 'connectedReleaseAndroidTest.txt'
            if symlink:
                target = path.with_name('other.txt')
                path.symlink_to(target)
                path = target
            if text is not None:
                path.write_bytes(text.encode('utf-8'))
            result = subprocess.run(
                ['bash', '-euo', 'pipefail', '-c', self.command],
                cwd=directory, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'tmp': directory},
                stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
            )
            self.assertGreaterEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_connected_complete_reports(self):
        cases = {
            'normal-lf': self.complete,
            'normal-crlf': f'> Task :app:preBuild UP-TO-DATE\r\n{self.task}\r\n\r\nBUILD SUCCESSFUL in 1m 2s\r\n',
            'repeated-target': self.task + '\n' + self.complete,
            'other-task-and-stats': '> Task :app:lintRelease SKIPPED\n' + self.complete
                                    + '2 actionable tasks: 1 executed, 1 up-to-date\n',
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.check_report(text, accepted=True)

    def test_connected_invalid_reports(self):
        task, success = self.task, self.success
        cases = {
            'missing-file': None,
            'empty': '',
            'missing-target': '> Task :app:assembleRelease\n\n' + success,
            'wrong-variant': '> Task :app:connectedDebugAndroidTest\n\n' + success,
            'quoted-target': f'Example: "{task}"\n\n{success}',
            'quoted-success': f'{task}\nExample: "BUILD SUCCESSFUL in 8s"\n',
            'missing-end': task + '\n',
            'truncated-success': task + '\n\nBUILD SUCCESSFUL in \n',
            'success-before-target': success + task + '\n',
            'failure-despite-success': f'{task}\nFAILURE: Build failed with an exception.\n\n{success}',
            'no-tests': f'{task}\nNo tests found, nothing to do.\n\n{success}',
            'repeated-success': self.complete + 'BUILD SUCCESSFUL in 9s\n',
            'missing-final-lf': self.complete[:-1],
            'nul': f'{task}\noutput\0text\n{success}',
            'esc': f'{task}\noutput\x1b[0m\n{success}',
            'embedded-cr': f'{task}\noutput\rtext\n{success}',
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.check_report(text)
        with self.subTest(case='symlink'):
            self.check_report(self.complete, symlink=True)

    def test_connected_target_status(self):
        for status in ('FAILED', 'SKIPPED', 'FROM-CACHE', 'NO-SOURCE', 'UP-TO-DATE', 'UNKNOWN'):
            marked = f'{self.task} {status}'
            for position, headers in (
                ('alone', [marked]),
                ('before', [marked, self.task]),
                ('after', [self.task, marked]),
            ):
                with self.subTest(status=status, position=position):
                    text = '\n'.join(headers) + '\n\nBUILD SUCCESSFUL in 2s\n'
                    if status == 'UP-TO-DATE':
                        text = text.replace('\n', '\r\n')
                    self.check_report(text)

    def check_finish(self, wrapper_status=0, fail_check=0, report=complete, blocked=None):
        # Trace entry into the real validator, including calls that reject the report.
        validator = self.function.copy()
        validator.insert(1, '    echo report >>events')
        command = r'''
check_count=0
pruefe_paketstand() {
    check_count=$((check_count + 1))
    echo "check $check_count" >>events
    if (( check_count == FAIL_CHECK )); then
        echo "package rejected $check_count" >&2
        return 73
    fi
}
''' + '\n'.join(validator) + '\n' + self.finish
        with tempfile.TemporaryDirectory(prefix='connected finish ') as directory:
            root = Path(directory)
            stdout = root / 'connectedReleaseAndroidTest.txt'
            stderr = root / 'connectedReleaseAndroidTest.stderr.txt'
            if blocked:
                {'stdout': stdout, 'stderr': stderr}[blocked].mkdir()
            # Only the report validator's two external tools are on PATH.
            for tool in ('tr', 'awk'):
                (root / tool).symlink_to(Path('/usr/bin') / tool)
            wrapper = root / 'gradlew'
            wrapper.write_text(r'''#!/bin/bash
echo "wrapper $ANDROID_SERIAL" >>events
printf '%s' "$WRAPPER_REPORT"
printf 'private-first\r\n\000\377private-last' >&2
exit "$WRAPPER_STATUS"
''', encoding='utf-8')
            wrapper.chmod(0o700)
            result = subprocess.run(
                ['/bin/bash', '-euo', 'pipefail', '-c', command],
                cwd=directory, env={
                    'PATH': directory, 'LC_ALL': 'C', 'tmp': directory,
                    'serial': 'synthetic-899', 'dediziert': 'false',
                    'WRAPPER_STATUS': str(wrapper_status), 'WRAPPER_REPORT': report,
                    'FAIL_CHECK': str(fail_check),
                },
                stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
            )
            expected = ['check 1']
            if fail_check == 1:
                self.assertFalse(os.path.lexists(stdout))
                self.assertFalse(os.path.lexists(stderr))
            elif blocked:
                expected.append('check 2')
                self.assertNotEqual(result.returncode, 0)
            else:
                expected.extend(['wrapper synthetic-899', 'check 2'])
                if not wrapper_status and not fail_check:
                    expected.append('report')
            self.assertEqual((root / 'events').read_text(encoding='utf-8').splitlines(),
                             expected, result.stderr)
            if not blocked and fail_check != 1:
                self.assertTrue(stdout.is_file() and stderr.is_file())
                self.assertEqual(stdout.read_bytes(), report.encode('utf-8'))
                self.assertEqual(stderr.read_bytes(), b'private-first\r\n\0\xffprivate-last')
            for marker in (b'private-first', b'private-last'):
                self.assertNotIn(marker, result.stdout)
                self.assertNotIn(marker, result.stderr)
            if fail_check:
                self.assertEqual(result.returncode, 73, result.stderr)
                self.assertIn(f'package rejected {fail_check}'.encode(), result.stderr)
            if result.returncode:
                self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'Installed-Smoke erfolgreich', result.stderr)
            else:
                self.assertEqual(result.stdout, (
                    f'Installed-Smoke erfolgreich; Protokolle: {directory} (AVD=false)\n'
                ).encode('utf-8'))
            return result

    def test_connected_precheck_blocks_wrapper(self):
        self.check_finish(fail_check=1)

    def test_connected_redirection_failure_still_checks_package(self):
        for blocked in ('stdout', 'stderr'):
            with self.subTest(blocked=blocked):
                self.check_finish(blocked=blocked)

    def test_connected_wrapper_failure_despite_success_report(self):
        for status in (1, 126, 137):
            with self.subTest(status=status):
                result = self.check_finish(wrapper_status=status)
                self.assertEqual(result.returncode, status, result.stderr)

    def test_connected_postcheck_failure_retains_wrapper_diagnostic(self):
        for status in (1, 126, 137):
            with self.subTest(status=status):
                result = self.check_finish(wrapper_status=status, fail_check=2)
                self.assertRegex(result.stderr, rb'\b%d\b' % status)

    def test_connected_wrapper_success_requires_postcheck(self):
        self.check_finish(fail_check=2)

    def test_connected_wrapper_success_requires_valid_report(self):
        for report in ('', self.task + '\n', self.complete + 'BUILD FAILED\n'):
            with self.subTest(report=report):
                result = self.check_finish(report=report)
                self.assertGreater(result.returncode, 0, result.stderr)

    def test_connected_success_after_both_checks_and_report(self):
        result = self.check_finish(report=self.complete.replace('\n', '\r\n'))
        self.assertEqual(result.returncode, 0, result.stderr)


class BootReadinessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lines = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8').splitlines()
        start = lines.index('"$adb" -s "$serial" wait-for-device') + 1
        stop = lines.index('pruefe_instrumentierung() {', start)
        cls.script = r'''
set -euo pipefail
tmp=$PWD
serial=synthetic-899
adb=boot_probe
replies=("$@")
sleep() { :; }
boot_probe() {
    [[ "$*" == "-s synthetic-899 shell getprop sys.boot_completed" ]] || return 99
    local n
    n=$(<"$tmp/calls")
    printf '%d\n' "$((n + 1))" > "$tmp/calls"
    printf '%b' "${replies[2*n]}"
    return "${replies[2*n+1]}"
}
''' + '\n'.join(lines[start:stop]) + '\n'

    def check_boot(self, replies, *, ready):
        # Pass escaped bytes so the double can emit NUL even though argv cannot.
        args = [arg for data, status in replies
                for arg in (''.join(r'\x%02x' % byte for byte in data), str(status))]
        with tempfile.TemporaryDirectory() as root:
            calls = Path(root) / 'calls'
            calls.write_text('0', encoding='ascii')
            result = subprocess.run(['bash', '-c', self.script, 'boot', *args], cwd=root,
                                    env={'PATH': os.defpath}, capture_output=True, timeout=10)
            self.assertEqual(int(calls.read_text(encoding='ascii')), len(replies), result.stderr)
            if ready:
                self.assertEqual(result.returncode, 0, result.stderr)
            else:
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(b'Installed-Smoke: Testgeraet wurde nicht bereit.', result.stderr)

    def test_exact_ready_reply_requires_confirmation(self):
        for data in (b'1', b'1\n', b'1\r\n'):
            with self.subTest(data=data):
                self.check_boot([(data, 0), (data, 0)], ready=True)

    def test_invalid_confirmation_aborts(self):
        for data, status in (
            (b'1', 7), (b'1\n', 7), (b'1\0\n', 0), (b'\x001', 0),
            (b'1\nextra\n', 0), (b'1\n1\n', 0), (b'\n1\n', 0), (b'1\n\n', 0),
            (b'\r1\n', 0), (b'1\r\r\n', 0), (b'1\r', 0), (b'1 \n', 0),
            (b'0\n', 0), (b'', 0), (b'', 7),
        ):
            with self.subTest(data=data, status=status):
                self.check_boot([(b'1\n', 0), (data, status)], ready=False)

    def test_failed_ready_poll_is_retried_before_confirmation(self):
        self.check_boot([(b'1', 7), (b'0', 0), (b'1', 0), (b'1', 0)], ready=True)

    def test_failed_confirmation_after_120_unready_polls_aborts(self):
        self.check_boot([(b'0\n', 0)] * 120 + [(b'1\n', 7)], ready=False)


class SingleTargetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).with_name('installed-smoke.sh').read_text(encoding='utf-8')
        start = source.index('serial="${MAGNOLIE_ANDROID_TEST_SERIAL:-}"')
        stop = source.index('\napksigner=', start)
        cls.script = r'''
set -euo pipefail
emulator=avd_probe
avd_probe() {
    [[ $# == 1 && $1 == -list-avds ]] || return 99
    printf '%s\n' synthetic-899
}
''' + source[start:stop] + r'''
printf '%s %s\n' "$dediziert" "$serial"
'''

    def select(self, **inputs):
        env = {'PATH': os.defpath}
        env.update({'MAGNOLIE_ANDROID_TEST_' + key: value for key, value in inputs.items()})
        return subprocess.run(['bash', '-c', self.script], env=env, capture_output=True, timeout=10)

    def test_confirmed_serial_and_dedicated_avd(self):
        for serial in ('ABC899', '192.0.2.9:5555', 'adb-ABC899-xyz._adb-tls-connect._tcp'):
            with self.subTest(serial=serial):
                result = self.select(SERIAL=serial, DEVICE_CONFIRMED='1')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'0 {serial}\n'.encode())
        for inputs, port in (({}, '5580'), ({'EMULATOR_PORT': '5588'}, '5588')):
            with self.subTest(port=port):
                result = self.select(AVD='synthetic-899', **inputs)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'1 emulator-{port}\n'.encode())

    def test_serial_requires_confirmation_even_with_avd(self):
        for inputs in ({}, {'AVD': 'synthetic-899'}, {'DEVICE_CONFIRMED': '0'}):
            with self.subTest(inputs=inputs):
                result = self.select(SERIAL='ABC899', **inputs)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b'')
                self.assertIn(b'MAGNOLIE_ANDROID_TEST_DEVICE_CONFIRMED=1', result.stderr)

    def test_rejects_ambiguous_targets_without_echoing_values(self):
        # Environment values cannot contain NUL. ANDROID_SERIAL splits on commas.
        separators = ', \x7f' + ''.join(map(chr, range(1, 32)))
        for value in [f'5588{sep}5580' for sep in separators] + ['5588\n', '5588,emulator-5580']:
            with self.subTest(serial=value):
                self.check_rejected(SERIAL=value, DEVICE_CONFIRMED='1')
            with self.subTest(port=value):
                self.check_rejected(AVD='synthetic-899', EMULATOR_PORT=value)
        self.check_rejected(AVD='synthetic-899', EMULATOR_PORT='55a8')

    def check_rejected(self, **inputs):
        result = self.select(**inputs)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertEqual(result.stderr, b'Installed-Smoke: kein eindeutiges Testziel.\n')


if __name__ == '__main__':
    unittest.main()
