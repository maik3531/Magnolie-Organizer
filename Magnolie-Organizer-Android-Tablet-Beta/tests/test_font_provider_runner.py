"""Offline #471 checks: synthetic runner responses, no Android processes."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / 'tools' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


session = load('session', 'emulator-session.py')
native = load('native_checks', 'native-checks.py')


class FontProviderRunnerTests(unittest.TestCase):
    state = {'runtimeApi': 34, 'image': 'google_apis', 'expectedSourceHash': 'fixture'}
    stage = 'calendar-files'

    def receipt(self, **overrides):
        proof = dict(stage=self.stage, passed=True, sourceHash='fixture')
        proof.update(overrides)
        return 'INSTRUMENTATION_RESULT: stream=' + json.dumps(proof) + '\nINSTRUMENTATION_CODE: -1\n'

    def run_case(self, *, stage=None, state=None, diagnostics=True, output=None, failure=None):
        owner = Mock()
        with patch.object(session, 'prepare_test_process') as prepare, \
             patch.object(session, 'adb', return_value=output if output is not None else self.receipt(), side_effect=failure) as adb, \
             contextlib.redirect_stdout(io.StringIO()) as stdout:
            session.run_test(owner, self.state.copy() if state is None else state, stage or self.stage, 120,
                             font_provider_diagnostics=diagnostics)
        return owner, prepare, adb, stdout.getvalue()

    def test_opt_in_only_on_exact_admitted_stage(self):
        owner, prepare, adb, _ = self.run_case()
        prepare.assert_called_once()
        args = adb.call_args.args
        self.assertEqual(args[2][0:10], ['shell', 'am', 'instrument', '-w', '-r', '-e', 'stage', self.stage, '-e', 'fontProviderDiagnostics'])
        self.assertEqual(args[2][10], '1')
        self.assertEqual(args[3], 120)
        self.assertEqual(owner.record.call_args.args[0], 'test-passed')

    def test_default_does_not_send_diagnostic_flag(self):
        _, _, adb, _ = self.run_case(diagnostics=False)
        self.assertNotIn('fontProviderDiagnostics', adb.call_args.args[2])

    def test_wrong_targets_rejected_before_side_effects(self):
        for stage, state in [('layout', self.state), (self.stage, dict(self.state, runtimeApi=35)),
                             (self.stage, dict(self.state, image='default')), (self.stage, {})]:
            with self.subTest(stage=stage, state=state), patch.object(session, 'prepare_test_process') as prepare, \
                 patch.object(session, 'adb') as adb:
                owner = Mock()
                with self.assertRaisesRegex(ValueError, 'Font provider diagnostics require'):
                    session.run_test(owner, state, stage, 120, font_provider_diagnostics=True)
                prepare.assert_not_called(); adb.assert_not_called(); owner.record.assert_not_called()

    def test_wrong_source_and_unsuccessful_receipts_still_fail(self):
        for output in (self.receipt(sourceHash='old'), self.receipt(passed=False), self.receipt(stage='layout'),
                       self.receipt().replace('CODE: -1', 'CODE: 0'), 'FONT_PROVIDER_SNAPSHOT {}'):
            with self.subTest(output=output), self.assertRaises(RuntimeError):
                self.run_case(output=output)

    def test_timeout_remains_failure(self):
        for exception in (session.Deadline('fixture deadline'), session.Stopped('fixture stop')):
            with self.subTest(exception=type(exception)), self.assertRaises(type(exception)) as got:
                self.run_case(failure=exception)
            self.assertIs(got.exception, exception)

    def test_snapshot_log_retained_and_unrelated_tag_excluded(self):
        line = '12-12 12:00:00.000 111 222 I TabletNativeTest: FONT_PROVIDER_SNAPSHOT {"status":"unavailable"}'
        self.assertEqual(native.technical_failure_log(line+'\n'+line.replace('TabletNativeTest', 'OtherApp')), line)

    def test_snapshot_log_output_remains_bounded(self):
        line = '12-12 12:00:00.000 111 222 I TabletNativeTest: FONT_PROVIDER_SNAPSHOT {"status":"observed"}'
        output = native.technical_failure_log((line+'\n')*500)
        self.assertLessEqual(len(output), 16000)
        self.assertLessEqual(len(output.splitlines()), 160)
        self.assertTrue(output.endswith(line))


if __name__ == '__main__':
    unittest.main(verbosity=2)
