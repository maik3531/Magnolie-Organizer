"""Tests of test instrumentation only; no native GTK or duration acceptance."""
import ast
import hashlib
import json
import os
from pathlib import Path
import signal
import tempfile
import threading
import time
import tracemalloc
import types
import unittest

SOURCE = Path(os.environ.get('MAGNOLIE_PROBE_SOURCE', str(Path(__file__).with_name('mcp_native_probe.py'))))
NAMES = {'tray_soak_options', 'TraySoakEvidence', 'tray_soak_wait', 'request_tray_soak_stop', 'tray_soak', 'resource_processes'}


def scope():
    tree = ast.parse(SOURCE.read_text())
    body = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in NAMES]
    assert len(body) == len(NAMES)
    ns = dict(os=os, Path=Path, time=time, json=json, hashlib=hashlib, __file__=str(SOURCE),
              print=lambda *args, **kwargs: None)
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), 'exec'), ns)
    return ns


def env(seconds='30', **kwargs):
    return {'MAGNOLIE_MCP_PROBE_TRAY_SOAK_' + key: value for key, value in dict(SECONDS=seconds, **kwargs).items()}


def sample(elapsed, rss=10, phase='tray-idle', response=None):
    return {'elapsed_s': elapsed, 'rss_bytes': rss, 'cpu_ms': elapsed * 3,
            'response_ms': response, 'phase': phase,
            'processes': [{'pid': 123, 'name': 'owned', 'rss_bytes': rss}]}


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.ns = scope()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'evidence.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def options(self, seconds='30', **kwargs):
        return self.ns['tray_soak_options'](env(seconds, **kwargs))

    def test_resource_snapshot_records_process_start_identity(self):
        process = next(p for p in self.ns['resource_processes'](detailed=False) if p['pid'] == os.getpid())
        expected = int(Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()[19])
        self.assertEqual(process['start_ticks'], expected)

    def test_short_duration_limit_is_unchanged(self):
        for value in ('0', '30', '1800'):
            self.assertEqual(self.options(value)['seconds'], int(value))
        for value in ('-1', '1', '29', '1801', '2592000'):
            with self.assertRaises(ValueError):
                self.options(value)

    def test_long_duration_requires_explicit_flag_and_absolute_fresh_path(self):
        self.assertEqual(self.options('2592000', LONG_RUN='1', JSONL=str(self.path))['seconds'], 2592000)
        for value, kwargs in [('2592001', {'LONG_RUN': '1', 'JSONL': str(self.path)}),
                              ('30', {'LONG_RUN': '1'}),
                              ('30', {'LONG_RUN': '1', 'JSONL': 'relative.jsonl'}),
                              ('0', {'LONG_RUN': '1', 'JSONL': str(self.path)}),
                              ('30', {'LONG_RUN': 'yes'})]:
            with self.assertRaises(ValueError):
                self.options(value, **kwargs)

    def test_warmup_and_idle_validation(self):
        self.assertEqual(self.options('30')['idle_seconds'], 15)
        self.assertEqual(self.options('30', LONG_RUN='1', JSONL=str(self.path))['idle_seconds'], 300)
        for kwargs in ({'WARMUP_SECONDS': '-1'}, {'WARMUP_SECONDS': '30'},
                       {'IDLE_SECONDS': '0'}, {'IDLE_SECONDS': '3601'}):
            with self.assertRaises(ValueError):
                self.options(**kwargs)

    def test_fresh_file_is_private_and_never_truncates_existing_evidence(self):
        evidence = self.ns['TraySoakEvidence'](self.options(JSONL=str(self.path)))
        evidence.write('start', {'planned_duration_s': 30})
        evidence.close()
        original = self.path.read_bytes()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.ns['TraySoakEvidence'](self.options(JSONL=str(self.path)))
        self.assertEqual(self.path.read_bytes(), original)
        target = Path(self.tmp.name) / 'symlink.jsonl'
        target.symlink_to(self.path)
        with self.assertRaises(FileExistsError):
            self.ns['TraySoakEvidence'](self.options(JSONL=str(target)))
        self.assertEqual(self.path.read_bytes(), original)

    def test_jsonl_stream_visible_before_close_and_exact_aggregates(self):
        evidence = self.ns['TraySoakEvidence'](self.options(JSONL=str(self.path), WARMUP_SECONDS='10'))
        try:
            evidence.write('start', {'planned_duration_s': 30})
            for value in (sample(2, 500, response=9), sample(10, 20, response=5), sample(12, 40, response=1)):
                evidence.sample(value)
            records = [json.loads(line) for line in self.path.read_text().splitlines()]
            self.assertEqual([x['record'] for x in records], ['start', 'sample', 'sample', 'sample'])
            result = evidence.summary()
            phase = result['all_phases']['tray-idle']
            self.assertEqual((phase['count'], phase['peak_rss_bytes'], phase['response_count'],
                              phase['response_sum_ms'], phase['response_min_ms'], phase['response_max_ms']),
                             (3, 500, 3, 15, 1, 9))
            after = result['after_warmup_phases']['tray-idle']
            self.assertEqual((after['count'], after['peak_rss_bytes'], after['first']['elapsed_s'],
                              after['last']['elapsed_s']), (2, 40, 10, 12))
            self.assertNotIn('processes', phase['first'])
        finally:
            evidence.close()

    def test_unrecognized_phase_cannot_grow_aggregate_keys(self):
        evidence = self.ns['TraySoakEvidence'](self.options())
        with self.assertRaises(ValueError):
            evidence.sample(sample(5, phase='unexpected'))
        self.assertEqual(evidence.summary()['samples'], 0)
        self.assertEqual(len(evidence.all), 7)

    def test_measurement_retention_is_bounded_while_file_grows(self):
        evidence = self.ns['TraySoakEvidence'](self.options(JSONL=str(self.path)))
        tracemalloc.start()
        try:
            for i in range(2000):
                evidence.sample(sample(i))
            before_current, _ = tracemalloc.get_traced_memory()
            before_bytes = self.path.stat().st_size
            for i in range(2000, 22000):
                evidence.sample(sample(i))
            after_current, _ = tracemalloc.get_traced_memory()
            self.assertLess(after_current - before_current, 100_000)
            self.assertGreater(self.path.stat().st_size, before_bytes * 8)
            self.assertEqual(evidence.summary()['samples'], 22000)
            self.assertEqual(len(evidence.all), 7)
            self.assertEqual(len(evidence.after_warmup), 7)
            self.assertLess(len(json.dumps(evidence.summary())), 8000)
        finally:
            tracemalloc.stop()
            evidence.close()

    def test_signal_requests_abort_without_process_restart(self):
        self.ns['TRAY_SOAK_STOP'] = threading.Event()
        self.ns['state'] = {}
        self.ns['request_tray_soak_stop'](signal.SIGTERM, None)
        self.assertEqual(self.ns['state']['tray_stop_signal'], signal.SIGTERM)
        started = time.monotonic()
        with self.assertRaises(InterruptedError):
            self.ns['tray_soak_wait'](300)
        self.assertLess(time.monotonic() - started, .1)

    def setup_fake_tray(self, failure=None):
        # Synthetic clocks/adapters test recorder status and cleanup, never GTK or uptime.
        clock = {'now': 1000.0}
        stop = threading.Event()
        self.ns.update(TRAY_SOAK_OPTIONS=self.options(JSONL=str(self.path)), TRAY_SOAK_SECONDS=30,
                       TRAY_SOAK_STOP=stop, state={},
                       time=types.SimpleNamespace(monotonic=lambda: clock['now'], time_ns=lambda: 1))
        visible = {'value': True, 'settings': 0, 'cleanup': False}
        def settings(value):
            visible['settings'] += 1
            if visible['settings'] > 1 and failure == 'cleanup':
                raise RuntimeError('controlled cleanup failure')
        menu = types.SimpleNamespace(get_children=lambda: [
            types.SimpleNamespace(activate=lambda: visible.update(value=True)),
            types.SimpleNamespace(activate=lambda: visible.update(value=False))])
        self.ns['window'] = types.SimpleNamespace(_tray_einstellungen_setzen=settings,
            _tray_menu=menu, get_visible=lambda: visible['value'], resize=lambda w, h: None)
        self.ns['native_bus'] = types.SimpleNamespace(unregister_object=lambda value: visible.update(cleanup=True))
        self.ns['gui'] = lambda action: action()
        def fixture():
            if failure == 'setup':
                raise RuntimeError('controlled setup failure')
            ready = threading.Event(); ready.set()
            return {'original': {}, 'registered': ready, 'registration': 1,
                    'previous_desktop': os.environ.get('XDG_CURRENT_DESKTOP'), 'owned': False}
        self.ns['private_tray_host'] = fixture
        self.ns['resource_processes'] = lambda: [{'pid': 100, 'rss_bytes': 50, 'cpu_ms': 5}]
        reads = {'count': 0}
        def javascript(script):
            if 'daten()' in script:
                reads['count'] += 1
                return {'same': not (failure == 'data' and reads['count'] == 2)}
            for section in ('notizen', 'adressen', 'aufgaben', 'planer'):
                if 'register:' + section in script:
                    if failure == 'interrupt': stop.set()
                    return section
            return 'planer'
        self.ns['javascript'] = javascript
        def wait(seconds):
            if stop.is_set():
                raise InterruptedError('controlled signal')
            clock['now'] += max(0, seconds)
        self.ns['tray_soak_wait'] = wait
        return visible

    def test_complete_scope_records_measured_time_and_no_month_claim(self):
        visible = self.setup_fake_tray()
        self.ns['tray_soak']()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        result = records[-1]
        self.assertEqual(result['record'], 'result')
        self.assertEqual(result['status'], 'completed')
        self.assertGreaterEqual(result['duration_s'], 30)
        self.assertTrue(result['data_unchanged'])
        self.assertFalse(result['full_issue_395_acceptance'])
        self.assertTrue(visible['cleanup'])
        self.assertEqual(result['samples'], sum(r['record'] == 'sample' for r in records))

    def test_start_write_failure_closes_evidence_and_records_failure(self):
        self.setup_fake_tray()
        base = self.ns['TraySoakEvidence']
        observed = {}
        class BrokenStart(base):
            def write(self, kind, value):
                if kind == 'start':
                    raise OSError('controlled start write failure')
                return super().write(kind, value)
            def close(self):
                observed['closed'] = True
                super().close()
        self.ns['TraySoakEvidence'] = BrokenStart
        with self.assertRaisesRegex(OSError, 'controlled start write failure'):
            self.ns['tray_soak']()
        self.assertTrue(observed['closed'])
        result = json.loads(self.path.read_text().splitlines()[-1])
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['samples'], 0)

    def test_setup_failure_is_recorded_and_never_passes(self):
        self.setup_fake_tray('setup')
        with self.assertRaisesRegex(RuntimeError, 'controlled setup'):
            self.ns['tray_soak']()
        result = json.loads(self.path.read_text().splitlines()[-1])
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['samples'], 0)
        self.assertFalse(result['data_unchanged'])

    def test_midrun_interrupt_preserves_partial_evidence_and_cleanup(self):
        visible = self.setup_fake_tray('interrupt')
        with self.assertRaises(InterruptedError):
            self.ns['tray_soak']()
        result = json.loads(self.path.read_text().splitlines()[-1])
        self.assertEqual(result['status'], 'interrupted')
        self.assertGreater(result['samples'], 0)
        self.assertLess(result['duration_s'], 30)
        self.assertTrue(visible['cleanup'])
        self.assertFalse(result['data_unchanged'])

    def test_data_change_and_cleanup_failure_cannot_report_completion(self):
        for failure in ('data', 'cleanup'):
            with self.subTest(failure=failure):
                self.path = Path(self.tmp.name) / (failure + '.jsonl')
                self.setup_fake_tray(failure)
                with self.assertRaises((AssertionError, RuntimeError)):
                    self.ns['tray_soak']()
                result = json.loads(self.path.read_text().splitlines()[-1])
                self.assertEqual(result['status'], 'failed')
                self.assertFalse(result['full_issue_395_acceptance'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
