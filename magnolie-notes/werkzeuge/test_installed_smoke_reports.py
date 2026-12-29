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


if __name__ == '__main__':
    unittest.main()
