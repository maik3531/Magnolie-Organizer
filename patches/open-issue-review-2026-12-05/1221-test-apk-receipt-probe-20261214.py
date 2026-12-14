#!/usr/bin/env python3
"""Independent host probe for #1217/#1221. No Android or APK installation."""
import ast
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SOURCE = Path(sys.argv.pop(1)).read_text()
TREE = ast.parse(SOURCE)


def function(name):
    nodes = [n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(nodes) == 1, name
    return compile(ast.Module(body=nodes, type_ignores=[]), '<actual-runner-function>', 'exec')


class Probe(unittest.TestCase):
    def run_case(self, suite='contact-photo-choice', failure=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'artifacts').mkdir()
            (root / 'evidence').mkdir()
            app = root / 'artifacts/app.apk'
            test = root / 'artifacts/test.apk'
            app.write_bytes(b'synthetic app')
            test.write_bytes(b'synthetic test')
            digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            source = 'a' * 64
            candidate = dict(stale=False, signing='debug only', sourceHash=source,
                applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta',
                instrumentationTestOnly=True, apkAssetsVerified=True,
                name=app.name, sha256=digest(app), testApk=test.name, testApkSha256=digest(test))
            calls, records = [], []
            def adb(owner, state, args, timeout):
                calls.append(args)
                if args[0] == 'install':
                    if failure == 'install-app' and args[-1] == str(app):
                        return 'Failure'
                    if failure == 'install-test' and args[-1] == str(test):
                        return 'Failure'
                    return 'Success\n'
                return 'synthetic diagnostics'
            def record(phase, **fields):
                records.append(dict(phase=phase, **fields))
            if failure == 'test-hash':
                test.write_bytes(b'changed test')
            if failure == 'app-hash':
                app.write_bytes(b'changed app')
            if failure == 'test-symlink':
                original = test.with_suffix('.copy')
                test.rename(original)
                test.symlink_to(original)
            env = dict(ROOT=root, Path=Path, hashlib=hashlib, candidate=candidate,
                projection={'sourceHash': source}, session=SimpleNamespace(adb=adb),
                opts=SimpleNamespace(suite=suite), private_receipts_only=suite != 'ui')
            exec(function('candidate_files'), env)
            exec(function('install'), env)
            owner = SimpleNamespace(record=record)
            if failure:
                with self.assertRaises(RuntimeError):
                    env['install'](owner, {'run': str(root)})
                self.assertEqual(records, [])
                if failure.endswith('hash') or failure == 'test-symlink':
                    self.assertEqual(calls, [])
            else:
                env['install'](owner, {'run': str(root)})
                self.assertEqual(calls[:2], [['install', '-t', str(app)], ['install', '-t', str(test)]])
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]['sha256'], candidate['sha256'])
                if suite in ('contact-photo-choice', 'print-saf-readback'):
                    self.assertEqual(records[0].get('testApkSha256'), candidate['testApkSha256'])
                else:
                    self.assertNotIn('testApkSha256', records[0])
                if suite != 'ui':
                    self.assertEqual(len(calls), 2)
                    self.assertEqual(list((root / 'evidence').iterdir()), [])
                else:
                    self.assertEqual(len(calls), 4)

    def test_photo_choice(self): self.run_case()
    def test_print(self): self.run_case('print-saf-readback')
    def test_unrelated_private(self): self.run_case('contact-photo')
    def test_unrelated_ui(self): self.run_case('ui')
    def test_bad_app(self): self.run_case(failure='app-hash')
    def test_bad_test(self): self.run_case(failure='test-hash')
    def test_symlink(self): self.run_case(failure='test-symlink')
    def test_install_app(self): self.run_case(failure='install-app')
    def test_install_test(self): self.run_case(failure='install-test')


if __name__ == '__main__':
    unittest.main(verbosity=2)
