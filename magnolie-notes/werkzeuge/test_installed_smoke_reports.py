"""Exercise isolated smoke helpers with synthetic files."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


INSTRUMENTATION = 'pruefe_instrumentierung'
STARTUP = 'pruefe_startprotokoll'
STATUS = (
    'INSTRUMENTATION_STATUS: numtests=9\n'
    'INSTRUMENTATION_STATUS: current=9\n'
    'INSTRUMENTATION_STATUS_CODE: 0\n'
)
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
        "shell am force-stop $paket"|"logcat -c"|"logcat -d") : ;;
        *) return 92 ;;
    esac
}
readonly -f synthetic_adb
''' + '\n'.join(parts) + '\nprintf "done\\n"'

    def check_upgrade(self, expected, predecessor=True, fault=''):
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': directory, 'LC_ALL': 'C', 'report': REPORT, 'fault': fault}
            if predecessor:
                env['MAGNOLIE_PREDECESSOR_APK'] = 'predecessor'
            result = subprocess.run(
                ['/bin/bash', '--noprofile', '--norc', '-euo', 'pipefail', '-c', self.command],
                cwd=directory, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, timeout=5,
            )
            self.assertEqual(result.returncode, 1 if fault else 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), expected, result.stderr)
            if not fault:
                pairs = [('vorgaenger-fixture', 'upgrade-fixture', '456')]
                if predecessor:
                    pairs.append(('vorgaenger', 'upgrade', '123'))
                for before, after, uid in pairs:
                    for name in (before, after):
                        process = Path(directory) / (name + '-process.txt')
                        self.assertIn('uid=' + uid, process.read_text(encoding='utf-8').splitlines())
                    log = Path(directory) / (after + '-instrumentation.txt')
                    self.assertEqual(log.read_text(encoding='utf-8'), REPORT)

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


if __name__ == '__main__':
    unittest.main()
