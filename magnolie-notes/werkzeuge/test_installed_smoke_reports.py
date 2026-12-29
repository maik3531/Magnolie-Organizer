"""Exercise only the two report readers with synthetic files."""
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


if __name__ == '__main__':
    unittest.main()
