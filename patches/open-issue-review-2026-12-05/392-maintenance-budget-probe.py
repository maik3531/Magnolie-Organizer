"""Exercise the exact NativeMediaBackupMaintenance controller with synthetic catalogs.

Usage: python 392-maintenance-budget-probe.py path/to/magnolie_media_backups.py
No actual backup bytes, native permissions or platform acceptance are tested.
"""
import ast
import contextlib
import pathlib
import sys
import threading
import time
import types
import unittest
from unittest.mock import patch

SOURCE = pathlib.Path(sys.argv.pop(1))
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))
CONTROLLER = next(n for n in TREE.body if isinstance(n, ast.ClassDef)
                  and n.name == 'NativeMediaBackupMaintenance')
CODE = compile(ast.Module(body=[CONTROLLER], type_ignores=[]), str(SOURCE), 'exec')


class TransferError(ValueError):
    pass


class NativeBackupIdlePermit:
    def require_current(self):
        pass


class MaintenanceBudget(unittest.TestCase):
    def controller(self, kinds, *, cancel=False):
        calls, visits, active = [], [], [True]
        state = self

        class Catalog:
            def __init__(self, kind):
                self.kind = kind

            def compression_candidates(self, days):
                if self.kind == 'metadata-error':
                    raise OSError('metadata unavailable')
                if self.kind == 'empty':
                    return ()
                return (('object', 401 * 1024**2 if self.kind == 'oversize' else 1),)

            def compress_one(self, key, idle, retention):
                calls.append(self.kind)
                if self.kind == 'error':
                    if cancel:
                        active[0] = False
                    raise OSError('candidate failed')
                return self.kind == 'success'

        class Recovery:
            def __init__(self, directory, current):
                pass

            def sources(self):
                return [{'scope': 'photo', 'source_id': i} for i in range(len(kinds))]

            @contextlib.contextmanager
            def _source(self, scope, source_id):
                visits.append(source_id)
                if kinds[source_id] == 'offline':
                    raise OSError('source unavailable')
                yield self, None

            @contextlib.contextmanager
            def _history(self, default, source_id):
                yield Catalog(kinds[source_id])

        class Policy:
            def __init__(self, directory):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            @contextlib.contextmanager
            def permit(self, current):
                state.assertTrue(current())
                yield types.SimpleNamespace(days=0)

        env = dict(time=time, threading=threading, TransferError=TransferError,
                   NativeBackupIdlePermit=NativeBackupIdlePermit,
                   NativeMediaBackupRecoveryUi=Recovery)
        exec(CODE, env)
        fake = types.SimpleNamespace(NativeMediaRetention=Policy)
        manager = env['NativeMediaBackupMaintenance']('synthetic', clock=lambda: 0)
        def run():
            with patch.dict(sys.modules, {'magnolie_media_retention': fake}):
                return manager.run_once(NativeBackupIdlePermit(), lambda: active[0])
        return run, calls, visits

    def test_failed_attempt_does_not_spend_second_attempt(self):
        run, calls, visits = self.controller(['error', 'success'])
        result = run()
        self.assertEqual((result, calls, visits),
                         (dict(checked=1, attempted=1, compressed=0, held=1), ['error'], [0]))
        self.assertEqual(run(), dict(checked=1, attempted=1, compressed=1, held=0))
        self.assertEqual(calls, ['error', 'success'])

    def test_multiple_failures_still_one_per_pass(self):
        run, calls, visits = self.controller(['error'] * 16)
        self.assertEqual(run(), dict(checked=1, attempted=1, compressed=0, held=1))
        self.assertEqual(visits, [0])

    def test_offline_and_metadata_errors_do_not_spend_attempt(self):
        run, calls, visits = self.controller(['offline', 'metadata-error', 'empty', 'oversize', 'success'])
        self.assertEqual(run(), dict(checked=5, attempted=1, compressed=1, held=2))
        self.assertEqual(calls, ['success'])

    def test_success_and_no_savings_each_spend_one_attempt(self):
        for kind in ('success', 'no-savings'):
            with self.subTest(kind=kind):
                run, calls, visits = self.controller([kind, 'success'])
                self.assertEqual(run(), dict(checked=1, attempted=1, compressed=int(kind == 'success'), held=0))
                self.assertEqual(calls, [kind])

    def test_cancellation_after_failure_propagates(self):
        run, calls, visits = self.controller(['error', 'success'], cancel=True)
        with self.assertRaisesRegex(TransferError, 'maintenance_ended'):
            run()
        self.assertEqual(calls, ['error'])

    def test_source_scan_remains_bounded(self):
        run, calls, visits = self.controller(['offline'] * 20)
        self.assertEqual(run(), dict(checked=16, attempted=0, compressed=0, held=16))
        self.assertEqual(visits, list(range(16)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
