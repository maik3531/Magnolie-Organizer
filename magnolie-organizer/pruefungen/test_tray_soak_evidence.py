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

    def test_sample_interval_is_bounded_by_idle_interval(self):
        self.assertEqual(self.options()['sample_seconds'], 15)
        self.assertEqual(self.options('30', LONG_RUN='1', JSONL=str(self.path))['sample_seconds'], 60)
        for value in ('0', '-1', '16'):
            with self.assertRaises(ValueError):
                self.options(SAMPLE_SECONDS=value)

    def test_large_book_tray_rejects_silently_skipped_submodes(self):
        for suffix in ('STARTUP_ONLY', 'SAVE_ONLY', 'ANNIVERSARIES_ONLY', 'SAVE_TRACE', 'PHASE_TRACE'):
            environment = env()
            environment['MAGNOLIE_MCP_PROBE_LARGE_BOOK_ROWS'] = '50000'
            self.assertEqual(self.ns['tray_soak_options'](environment)['seconds'], 30)
            environment['MAGNOLIE_MCP_PROBE_LARGE_BOOK_' + suffix] = '1'
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                self.ns['tray_soak_options'](environment)

    def test_large_tray_duration_is_not_cut_off_at_240_seconds(self):
        tree = ast.parse(SOURCE.read_text())
        assignment = next(node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(t, ast.Name) and t.id == 'PROBE_TIMEOUT' for t in node.targets))
        for seconds in (30, 2592000):
            ns = {'TRAY_SOAK_SECONDS': seconds, 'LARGE_BOOK_ROWS': 50000}
            exec(compile(ast.Module(body=[assignment], type_ignores=[]), str(SOURCE), 'exec'), ns)
            self.assertGreaterEqual(ns['PROBE_TIMEOUT'], seconds + 480)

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
        self.assertEqual(len(evidence.all), 10)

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
            self.assertEqual(len(evidence.all), 10)
            self.assertEqual(len(evidence.after_warmup), 10)
            self.assertLess(len(json.dumps(evidence.summary())), 10000)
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

    def setup_fake_tray(self, failure=None, **options):
        # Controlled clocks/adapters prove recorder control flow, never GTK/uptime.
        clock = {'now': 1000.0}
        stop = threading.Event()
        counts = {key: 50_000 for key in ('termine', 'aufgaben', 'kontakte', 'notizen', 'jahrestage')}
        source = {'sha256': 'a' * 64, 'files': [], 'scope': 'controlled fixture'}
        self.ns.update(TRAY_SOAK_OPTIONS=self.options(JSONL=str(self.path), **options), TRAY_SOAK_SECONDS=30,
                       TRAY_SOAK_STOP=stop, state={}, LARGE_BOOK_ROWS=50_000, ROOT=Path(self.tmp.name),
                       TRAY_SOAK_SOURCE=source, state_fixture={'counts': counts, 'bytes': 123, 'sha256': 'd' * 64},
                       time=types.SimpleNamespace(monotonic=lambda: clock['now'], time_ns=lambda: 1),
                       data_file=Path(self.tmp.name) / 'data.json')
        visible = {'value': True, 'settings': 0, 'cleanup': False, 'disconnected': False,
                   'hidden_js_calls': 0, 'save_calls': 0, 'count_reads': 0, 'clock': clock}
        def settings(value):
            visible['settings'] += 1
            if visible['settings'] > 1 and failure == 'cleanup':
                raise RuntimeError('controlled cleanup failure')
        menu = types.SimpleNamespace(get_children=lambda: [
            types.SimpleNamespace(activate=lambda: visible.update(value=True)),
            types.SimpleNamespace(activate=lambda: visible.update(value=False))])
        def connect(name, callback):
            self.assertEqual(name, 'web-process-terminated')
            visible['termination_callback'] = callback
            return 19
        self.ns['window'] = types.SimpleNamespace(_tray_einstellungen_setzen=settings,
            _tray_menu=menu, get_visible=lambda: visible['value'], resize=lambda w, h: None,
            ansicht=types.SimpleNamespace(connect=connect,
                disconnect=lambda identifier: visible.update(disconnected=identifier == 19)))
        self.ns['native_bus'] = types.SimpleNamespace(unregister_object=lambda value: visible.update(cleanup=True))
        self.ns['gui'] = lambda action: action()
        def fixture():
            if failure == 'setup':
                raise RuntimeError('controlled setup failure')
            ready = threading.Event(); ready.set()
            return {'original': {}, 'registered': ready, 'registration': 1,
                    'previous_desktop': os.environ.get('XDG_CURRENT_DESKTOP'), 'owned': False}
        self.ns['private_tray_host'] = fixture
        ticks = int(Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()[19])
        self.ns['resource_processes'] = lambda: [{'pid': os.getpid(), 'start_ticks': ticks,
            'name': 'controlled-probe', 'rss_bytes': 50, 'cpu_ms': clock['now'], 'threads': 1, 'fds': 3, 'pss_bytes': 40}]
        reads = {'renderer': 0, 'disk': 0, 'source': 0}
        def fingerprint(_javascript, check):
            check()
            reads['renderer'] += 1
            return {'counts': dict(counts), 'sha256': ('c' if failure == 'data' and reads['renderer'] == 2 else 'b') * 64,
                    'chunk_rows': 256}
        self.ns['renderer_fingerprint'] = fingerprint
        def disk(_path):
            self.assertGreater(visible['save_calls'], 0, 'disk baseline must follow SaveACK')
            reads['disk'] += 1
            return {'bytes': 123, 'sha256': ('c' if failure == 'disk' and reads['disk'] == 2 else 'd') * 64}
        self.ns['file_fingerprint'] = disk
        def sources(_root, _probe):
            reads['source'] += 1
            return dict(source, sha256=('c' if failure == 'source' and reads['source'] == 2 else 'a') * 64)
        self.ns['source_fingerprint'] = sources
        def javascript(script):
            if not visible['value']:
                visible['hidden_js_calls'] += 1
            clock['now'] += .01
            if 'Object.fromEntries' in script:
                visible['count_reads'] += 1
                if failure == 'counts':
                    return dict(counts, notizen=49_999)
                return dict(counts)
            if 'nachDauerhaftemSpeichern' in script:
                visible['save_calls'] += 1
                # Model a genuinely delayed preparation save, excluded from uptime.
                clock['now'] += 17 if visible['save_calls'] == 1 else 5
                return True
            if 'window.magnolieTraySave' in script:
                return {'status': 'failed' if failure == 'save' else 'saved'}
            for section in ('kalender', 'jahrestage', 'notizen', 'adressen', 'aufgaben', 'planer'):
                if 'register:' + section in script:
                    if failure == 'interrupt' and self.ns['TRAY_SOAK_EVIDENCE'].count:
                        stop.set()
                    return section
            return 'planer'
        self.ns['javascript'] = javascript
        def wait(seconds):
            if stop.is_set():
                raise InterruptedError('controlled signal')
            clock['now'] += max(0, seconds)
            if seconds > 0 and not visible['value']:
                if failure == 'visible':
                    visible['value'] = True
                if failure == 'renderer':
                    visible['termination_callback'](None, 'controlled renderer crash')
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

    def test_preparation_and_final_save_are_not_counted_as_active_uptime(self):
        visible = self.setup_fake_tray()
        self.ns['tray_soak']()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        ready = next(r for r in records if r['record'] == 'ready')
        result = records[-1]
        self.assertGreaterEqual(ready['preparation_s'], 19)
        self.assertGreaterEqual(result['verification_s'], 5)
        self.assertGreaterEqual(result['duration_s'], 30)
        self.assertLess(result['duration_s'], 32)
        self.assertEqual(visible['save_calls'], 2)
        self.assertTrue(result['disk_unchanged'])
        self.assertTrue(result['source_unchanged'])
        self.assertTrue(visible['disconnected'])

    def test_periodic_hidden_sampling_does_not_evaluate_javascript(self):
        visible = self.setup_fake_tray(IDLE_SECONDS='15', SAMPLE_SECONDS='3')
        self.ns['tray_soak']()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        middle = [r for r in records if r.get('phase') == 'tray-idle-sample']
        self.assertGreaterEqual(len(middle), 4)
        self.assertTrue(all(r['window_visible'] is False and r['hidden_elapsed_s'] > 0 for r in middle))
        self.assertEqual(visible['hidden_js_calls'], 0)

    def test_idle_endpoint_survives_resource_sampling_crossing_deadline(self):
        visible = self.setup_fake_tray(IDLE_SECONDS='5', SAMPLE_SECONDS='3')
        original = self.ns['resource_processes']
        def slow_snapshot():
            if not visible['value']:
                visible['clock']['now'] += 4
            return original()
        self.ns['resource_processes'] = slow_snapshot
        self.ns['tray_soak']()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        hidden = [r['cycle'] for r in records if r.get('phase') == 'tray-hidden']
        ended = [r['cycle'] for r in records if r.get('phase') == 'tray-idle']
        self.assertEqual(ended, hidden)

    def test_renderer_exit_is_failure_and_observer_disconnects(self):
        visible = self.setup_fake_tray('renderer')
        with self.assertRaisesRegex(RuntimeError, 'renderer terminated'):
            self.ns['tray_soak']()
        result = json.loads(self.path.read_text().splitlines()[-1])
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(len(result['renderer_terminations']), 1)
        self.assertTrue(visible['disconnected'])
        self.assertTrue(visible['cleanup'])

    def test_data_file_source_visibility_or_save_error_cannot_complete(self):
        for failure in ('disk', 'source', 'visible', 'save'):
            with self.subTest(failure=failure):
                self.path = Path(self.tmp.name) / (failure + '.jsonl')
                self.setup_fake_tray(failure)
                with self.assertRaises((AssertionError, RuntimeError)):
                    self.ns['tray_soak']()
                result = json.loads(self.path.read_text().splitlines()[-1])
                self.assertEqual(result['status'], 'failed')

    def test_wrong_live_counts_do_not_start_active_duration(self):
        self.setup_fake_tray('counts')
        with self.assertRaises(TimeoutError):
            self.ns['tray_soak']()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertNotIn('ready', [r['record'] for r in records])
        self.assertEqual(records[-1]['duration_s'], 0)
        self.assertEqual(records[-1]['samples'], 0)

    def test_cleanup_receipt_is_required_by_streaming_report(self):
        from tray_soak_report import report_file
        self.setup_fake_tray(SAMPLE_SECONDS='3')
        self.ns['tray_soak']()
        incomplete = report_file(self.path)
        self.assertNotEqual(incomplete['evidence_status'], 'completed')
        evidence = self.ns['TRAY_SOAK_EVIDENCE']
        evidence.finish_cleanup({'passed': True, 'cleanup_verified': True})
        report = report_file(self.path)
        self.assertEqual(report['evidence_status'], 'completed', report)
        self.assertFalse(report['full_issue_395_acceptance'])
        with self.assertRaises(ValueError):
            evidence.finish_cleanup({'passed': True, 'cleanup_verified': True})

    def test_cleanup_receipt_refuses_replaced_or_modified_evidence(self):
        for action in ('replace', 'append', 'symlink'):
            with self.subTest(action=action):
                self.path = Path(self.tmp.name) / (action + '.jsonl')
                evidence = self.ns['TraySoakEvidence'](self.options(JSONL=str(self.path)))
                evidence.write('result', {'status': 'failed'})
                evidence.close()
                if action == 'append':
                    with self.path.open('a') as target:
                        target.write('{}\n')
                else:
                    other = self.path.with_suffix('.other')
                    other.write_text('different evidence\n')
                    if action == 'replace':
                        other.replace(self.path)
                    else:
                        self.path.unlink()
                        self.path.symlink_to(other)
                before = self.path.read_bytes()
                with self.assertRaises((OSError, ValueError)):
                    evidence.finish_cleanup({'passed': True, 'cleanup_verified': True})
                self.assertEqual(self.path.read_bytes(), before)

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
