"""Synthetic evidence-reader tests, not native GTK or month-long acceptance."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tracemalloc
import unittest

from tray_soak_report import Analysis, DOMAINS, analyze, report_file


RUN = "a" * 32
SHA = "b" * 64
COUNTS = {key: 10_000 for key in DOMAINS}


def process(pid=123, ticks=456, cpu=0, rss=100):
    return {"pid": pid, "start_ticks": ticks, "cpu_ms": cpu, "rss_bytes": rss,
            "name": "synthetic-owned", "threads": 1, "fds": 4, "pss_bytes": rss}


def sample(elapsed, phase, *, cycle=0, hidden=None, visible=None, processes=None):
    processes = processes or [process(cpu=elapsed * 10, rss=100 + int(elapsed * 2))]
    return {
        "record": "sample", "run_id": RUN, "elapsed_s": elapsed, "phase": phase,
        "cycle": cycle, "hidden_elapsed_s": hidden, "window_visible": visible,
        "processes": processes, "rss_bytes": sum(p["rss_bytes"] for p in processes),
        "cpu_ms": sum(p["cpu_ms"] for p in processes), "response_ms": None,
    }


def book():
    return {"sha256": SHA, "counts": dict(COUNTS), "chunk_rows": 256}


def fixture_records():
    return [
        {"record": "start", "run_id": RUN, "schema_version": 2,
         "planned_duration_s": 30, "pid": 123, "pid_start_ticks": 456,
         "boot_id": "synthetic-boot", "probe_sha256": SHA,
         "options": {"warmup_seconds": 5, "sample_seconds": 5, "idle_seconds": 25}},
        {"record": "ready", "run_id": RUN, "started_monotonic_s": 1000,
         "preparation_s": 90, "fixture": dict(book(), bytes=1000),
         "source": {"sha256": SHA, "files": [{"path": "synthetic"}]},
         "renderer": book(), "disk": {"sha256": SHA, "bytes": 2000}},
        sample(0, "navigate-notizen"),
        sample(5, "tray-hidden", hidden=0, visible=False),
        sample(10, "tray-idle-sample", hidden=5, visible=False),
        sample(20, "tray-idle-sample", hidden=15, visible=False),
        sample(29.5, "tray-idle", hidden=24.5, visible=False),
        sample(30, "tray-restored", visible=True),
        {"record": "result", "run_id": RUN, "status": "completed", "duration_s": 30,
         "planned_duration_s": 30, "cycles": 1, "data_unchanged": True,
         "source_unchanged": True, "disk_unchanged": True, "renderer_terminations": [],
         "full_issue_395_acceptance": False, "error": None,
         "source_after": {"sha256": SHA}, "renderer_after": book(),
         "disk_after": {"sha256": SHA, "bytes": 2000}},
        {"record": "cleanup", "run_id": RUN, "passed": True, "cleanup_verified": True},
    ]


def lines(records):
    return (json.dumps(record, allow_nan=False) + "\n" for record in records)


class ReportTests(unittest.TestCase):
    def test_real_recorder_schema_roundtrip_with_controlled_driver(self):
        # Exercise recorder/report integration, using the explicitly synthetic
        # GTK adapters and clock from the existing driver-instrumentation tests.
        import test_tray_soak_evidence as evidence_tests
        case = evidence_tests.EvidenceTests()
        case.setUp()
        try:
            case.setup_fake_tray()
            case.ns['tray_soak']()
            self.assertFalse(report_file(case.path)["recorded_scope_completed"])
            case.ns['TRAY_SOAK_EVIDENCE'].finish_cleanup({"passed": True, "cleanup_verified": True})
            report = report_file(case.path)
            self.assertTrue(report["recorded_scope_completed"], report["problems"])
            self.assertFalse(report["full_issue_395_acceptance"])
            self.assertGreaterEqual(report["duration"]["reported_active_s"], 30)
        finally:
            case.tearDown()

    def test_complete_run_separates_active_time_and_descriptive_trends(self):
        result = analyze(lines(fixture_records()))
        self.assertEqual(result["evidence_status"], "completed", result["problems"])
        self.assertTrue(result["recorded_scope_completed"])
        self.assertFalse(result["full_issue_395_acceptance"])
        self.assertEqual(result["duration"]["reported_active_s"], 30)
        self.assertEqual(result["ready"]["preparation_s"], 90)
        self.assertFalse(result["duration"]["preparation_and_cleanup_count_towards_active_duration"])
        trend = result["idle_after_warmup"]["tray-idle-sample"]
        self.assertEqual(trend["samples"], 2)
        self.assertAlmostEqual(trend["observed_rss_slope_bytes_per_second"], 2)
        self.assertEqual(trend["hidden_elapsed_min_s"], 5)
        self.assertEqual(trend["hidden_elapsed_max_s"], 15)
        self.assertEqual(result["idle_after_warmup"]["tray-idle"]["samples"], 0)
        self.assertEqual(result["idle_after_warmup"]["tray-idle-shortened"]["samples"], 1)
        self.assertEqual(result["duration"]["max_hidden_sample_gap_s"], 10)
        self.assertEqual(result["duration"]["completed_hidden_intervals_s"], 24.5)
        self.assertEqual(result["cpu"]["complete_intervals"], 5)
        self.assertAlmostEqual(result["cpu"]["mean_percent_complete_intervals"], 1)

    def test_missing_cleanup_is_not_a_completed_run(self):
        result = analyze(lines(fixture_records()[:-1]))
        self.assertEqual(result["evidence_status"], "failed")
        self.assertFalse(result["recorded_scope_completed"])
        self.assertTrue(any("cleanup" in problem for problem in result["problems"]))

    def test_live_partial_file_reports_no_success(self):
        result = analyze(lines(fixture_records()[:5]))
        self.assertEqual(result["evidence_status"], "incomplete")
        self.assertEqual(result["samples"], 3)
        self.assertFalse(result["recorded_scope_completed"])
        self.assertIsNone(result["duration"]["reported_active_s"])

    def test_preparation_failure_without_ready_is_reported_as_failed(self):
        records = fixture_records()
        result_record = dict(records[-2], status="failed", duration_s=0, cycles=0,
                             error={"type": "RuntimeError", "message": "synthetic setup failure"})
        result = analyze(lines([records[0], result_record,
                                dict(records[-1], passed=False, cleanup_verified=True)]))
        self.assertEqual(result["evidence_status"], "failed")
        self.assertEqual(result["samples"], 0)
        self.assertFalse(result["recorded_scope_completed"])

    def test_forged_duration_cannot_replace_elapsed_samples(self):
        records = fixture_records()
        records[0]["planned_duration_s"] = 2592000
        records[-2].update(planned_duration_s=2592000, duration_s=2592000)
        result = analyze(lines(records))
        self.assertEqual(result["evidence_status"], "failed")
        self.assertIn("planned duration is not covered by active samples", result["problems"])

    def test_multiple_starts_and_concatenated_runs_are_rejected(self):
        for records in (fixture_records() + fixture_records(),
                        fixture_records()[:3] + [fixture_records()[0]]):
            with self.subTest(count=len(records)):
                result = analyze(lines(records))
                self.assertEqual(result["evidence_status"], "invalid")
                self.assertFalse(result["recorded_scope_completed"])

    def test_mixed_run_identity_is_rejected(self):
        records = fixture_records()
        records[4]["run_id"] = "different-run"
        result = analyze(lines(records))
        self.assertEqual(result["evidence_status"], "invalid")
        self.assertIn("run_id changed", result["problems"][0])

    def test_time_order_and_root_process_identity_are_enforced(self):
        for mutation, expected in (("time", "went backwards"), ("pid", "identity is absent"),
                                    ("ticks", "identity is absent")):
            records = fixture_records()
            if mutation == "time":
                records[5]["elapsed_s"] = 9
            elif mutation == "pid":
                records[5]["processes"][0]["pid"] = 999
            else:
                records[5]["processes"][0]["start_ticks"] = 999
            with self.subTest(mutation=mutation):
                result = analyze(lines(records))
                self.assertEqual(result["evidence_status"], "invalid")
                self.assertIn(expected, result["problems"][0])

    def test_same_pid_new_start_ticks_is_churn_not_counter_subtraction(self):
        records = fixture_records()
        records[3] = sample(5, "tray-hidden", hidden=0, visible=False,
                            processes=[process(cpu=50, rss=100), process(456, 100, cpu=900, rss=50)])
        records[4] = sample(10, "tray-idle-sample", hidden=5, visible=False,
                            processes=[process(cpu=100, rss=100), process(456, 200, cpu=1, rss=50)])
        result = analyze(lines(records))
        self.assertEqual(result["evidence_status"], "completed", result["problems"])
        self.assertEqual(result["cpu"]["incomplete_intervals"], 3)
        self.assertEqual(result["cpu"]["joined_identities"], 2)
        self.assertEqual(result["cpu"]["left_identities"], 2)
        self.assertEqual(result["cpu"]["counter_regressions"], 0)
        self.assertGreaterEqual(result["cpu"]["matched_identity_cpu_ms"], 0)

    def test_counter_regression_makes_interval_incomplete_not_zero_cpu(self):
        records = fixture_records()
        records[4]["processes"][0]["cpu_ms"] = 0
        records[4]["cpu_ms"] = 0
        result = analyze(lines(records))
        self.assertEqual(result["evidence_status"], "completed", result["problems"])
        self.assertEqual(result["cpu"]["counter_regressions"], 1)
        self.assertEqual(result["cpu"]["incomplete_intervals"], 1)

    def test_source_renderer_and_persisted_fingerprints_are_compared(self):
        for key in ("source_after", "renderer_after", "disk_after"):
            records = fixture_records()
            records[-2][key]["sha256"] = "c" * 64
            with self.subTest(key=key):
                result = analyze(lines(records))
                self.assertEqual(result["evidence_status"], "failed")
                self.assertTrue(any("fingerprint" in value and "changed" in value for value in result["problems"]))

    def test_fixture_counts_and_final_flags_do_not_replace_hashes(self):
        records = fixture_records()
        records[1]["renderer"]["counts"]["kontakte"] -= 1
        self.assertEqual(analyze(lines(records))["evidence_status"], "invalid")
        records = fixture_records()
        del records[-2]["renderer_after"]
        self.assertEqual(analyze(lines(records))["evidence_status"], "invalid")

    def test_renderer_crash_or_failed_cleanup_prevents_completion(self):
        for kind in ("crash", "cleanup"):
            records = fixture_records()
            if kind == "crash":
                records[-2]["renderer_terminations"] = [{"reason": "synthetic crash"}]
            else:
                records[-1]["cleanup_verified"] = False
            with self.subTest(kind=kind):
                self.assertEqual(analyze(lines(records))["evidence_status"], "failed")

    def test_idle_requires_hidden_confirmation_and_matching_restore(self):
        for kind in ("visible", "no-endpoint", "no-hide", "zero-idle"):
            records = fixture_records()
            if kind == "visible":
                records[4]["window_visible"] = True
            elif kind == "no-endpoint":
                del records[6]
            elif kind == "no-hide":
                del records[3]
            else:
                records[6]["hidden_elapsed_s"] = 0
            with self.subTest(kind=kind):
                result = analyze(lines(records))
                self.assertNotEqual(result["evidence_status"], "completed")

    def test_nonfinite_duplicate_keys_and_truncated_lines_are_invalid(self):
        for suffix in ('{"record":"sample","elapsed_s":NaN}\n',
                       '{"record":"sample","elapsed_s":1e999}\n',
                       '{"record":"sample","record":"result"}\n',
                       '{"record":"sample"'):
            with self.subTest(suffix=suffix):
                result = analyze([*lines(fixture_records()[:2]), suffix])
                self.assertEqual(result["evidence_status"], "invalid")

    def test_wrong_aggregate_and_short_result_are_invalid(self):
        for kind in ("rss", "cpu", "duration"):
            records = fixture_records()
            if kind == "duration":
                records[-2]["duration_s"] = 29
            else:
                records[4]["rss_bytes" if kind == "rss" else "cpu_ms"] += 1
            with self.subTest(kind=kind):
                self.assertEqual(analyze(lines(records))["evidence_status"], "invalid")

    def test_streaming_retention_does_not_grow_with_sample_count(self):
        analysis = Analysis()
        for record in fixture_records()[:4]:
            analysis.feed(record)
        tracemalloc.start()
        try:
            for index in range(2000):
                elapsed = index + 10
                analysis.feed(sample(elapsed, "tray-idle-sample", hidden=elapsed - 5, visible=False))
            initial, _ = tracemalloc.get_traced_memory()
            for index in range(2000, 22000):
                elapsed = index + 10
                analysis.feed(sample(elapsed, "tray-idle-sample", hidden=elapsed - 5, visible=False))
            current, _ = tracemalloc.get_traced_memory()
            self.assertLess(current - initial, 100_000)
            self.assertEqual(len(analysis.previous_processes), 1)
            self.assertEqual(len(analysis.idle), 3)
            self.assertEqual(analysis.samples, 22002)
        finally:
            tracemalloc.stop()

    def test_cli_returns_distinct_completed_partial_and_invalid_codes(self):
        script = Path(__file__).with_name("tray_soak_report.py")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.jsonl"
            for records, expected in ((fixture_records(), 0), (fixture_records()[:5], 1)):
                path.write_text("".join(lines(records)), encoding="utf-8")
                result = subprocess.run([sys.executable, str(script), str(path)],
                                        capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertFalse(json.loads(result.stdout)["full_issue_395_acceptance"])
            path.write_text("{truncated", encoding="utf-8")
            result = subprocess.run([sys.executable, str(script), str(path)],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(report_file(path)["evidence_status"], "invalid")


if __name__ == "__main__":
    unittest.main(verbosity=2)
