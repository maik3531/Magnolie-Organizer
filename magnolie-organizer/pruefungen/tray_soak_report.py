#!/usr/bin/env python3
"""Read one v2 tray JSONL run with bounded memory; never certify issue #395.

The report describes the observed source-fixture run. A completed recorder is
not evidence that memory is stable, that an installed package was tested, or
that transports, reminders and suspend/resume worked. A partial live file is
reportable, but exits nonzero. Separate files/runs are never joined.
"""
import argparse
import json
import math
from pathlib import Path
import re
import sys


PHASES = (
    "navigate-notizen", "navigate-adressen", "navigate-aufgaben",
    "navigate-planer", "navigate-kalender", "navigate-jahrestage",
    "tray-hidden", "tray-idle-sample", "tray-idle", "tray-restored",
)
IDLE_PHASES = ("tray-idle-sample", "tray-idle")
IDLE_GROUPS = (*IDLE_PHASES, "tray-idle-shortened")
DOMAINS = ("termine", "aufgaben", "kontakte", "notizen", "jahrestage")
MAX_LINE_CHARS = 8 * 1024 * 1024
MAX_PROCESSES = 4096


class EvidenceError(ValueError):
    """The evidence cannot describe one internally consistent run."""


def _number(value, label, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EvidenceError(label + " must be a finite number")
    if value > 2**63 - 1 or value < minimum or not math.isfinite(value):
        raise EvidenceError(label + " is out of range")
    return value


def _integer(value, label, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= 2**63 - 1:
        raise EvidenceError(label + " must be an integer >= " + str(minimum))
    return value


def _sha(value, label):
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise EvidenceError(label + " must be a SHA-256 hex digest")
    return value


def _fingerprint(value, label, *, counts=False, size=False):
    if not isinstance(value, dict):
        raise EvidenceError(label + " fingerprint is missing")
    result = {"sha256": _sha(value.get("sha256"), label + ".sha256")}
    if size:
        result["bytes"] = _integer(value.get("bytes"), label + ".bytes")
    if counts:
        if not isinstance(value.get("counts"), dict):
            raise EvidenceError(label + ".counts is missing")
        result["counts"] = {
            key: _integer(count, label + ".counts." + key)
            for key, count in value["counts"].items()
        }
        if any(key not in result["counts"] for key in DOMAINS):
            raise EvidenceError(label + ".counts omits a fixture domain")
    return result


class PhaseStatistics:
    """Online least squares with fixed state and no retained sample list."""
    def __init__(self):
        self.count = 0
        self.first = self.last = None
        self.peak = 0
        self.mean_x = self.mean_y = self.xx = self.xy = 0.0
        self.hidden_min = self.hidden_max = None

    def add(self, elapsed, rss, hidden):
        self.count += 1
        value = {"elapsed_s": elapsed, "rss_bytes": rss,
                 "hidden_elapsed_s": hidden}
        if self.first is None:
            self.first = value
        self.last = value
        self.peak = max(self.peak, rss)
        dx = elapsed - self.mean_x
        dy = rss - self.mean_y
        self.mean_x += dx / self.count
        self.mean_y += dy / self.count
        self.xx += dx * (elapsed - self.mean_x)
        self.xy += dx * (rss - self.mean_y)
        if hidden is not None:
            self.hidden_min = hidden if self.hidden_min is None else min(self.hidden_min, hidden)
            self.hidden_max = hidden if self.hidden_max is None else max(self.hidden_max, hidden)

    def report(self):
        slope = self.xy / self.xx if self.count >= 2 and self.xx > 0 else None
        return {
            "samples": self.count, "first": self.first, "last": self.last,
            "peak_rss_bytes": self.peak if self.count else None,
            "mean_rss_bytes": self.mean_y if self.count else None,
            "rss_change_bytes": self.last["rss_bytes"] - self.first["rss_bytes"] if self.count else None,
            "observed_rss_slope_bytes_per_second": slope,
            "hidden_elapsed_min_s": self.hidden_min,
            "hidden_elapsed_max_s": self.hidden_max,
            "interpretation": "descriptive samples, not a memory-leak or stability verdict",
        }


class Analysis:
    def __init__(self):
        self.start = self.ready = self.result = self.cleanup = None
        self.stage = "empty"
        self.error = None
        self.lines = self.samples = self.restored_cycles = 0
        self.first_elapsed = self.last_elapsed = None
        self.max_gap = self.max_hidden_gap = 0.0
        self.previous_processes = None
        self.previous_elapsed = None
        self.cpu_complete_intervals = self.cpu_incomplete_intervals = 0
        self.cpu_complete_ms = self.cpu_complete_s = self.cpu_matched_ms = 0.0
        self.cpu_peak_percent = None
        self.cpu_counter_regressions = 0
        self.process_joins = self.process_leaves = 0
        self.hidden_cycle = None
        self.hidden_previous = None
        self.hidden_endpoint = False
        self.last_hidden_elapsed = 0.0
        self.hidden_seconds = 0.0
        self.positive_hidden_endpoints = 0
        self.last_cycle = -1
        self.phase_counts = {phase: 0 for phase in PHASES}
        self.idle = {phase: PhaseStatistics() for phase in IDLE_GROUPS}

    def feed(self, record):
        if not isinstance(record, dict):
            raise EvidenceError("JSONL record must be an object")
        kind = record.get("record")
        if self.start is not None and record.get("run_id", self.start["run_id"]) != self.start["run_id"]:
            raise EvidenceError("run_id changed; do not join separate runs")
        if self.stage == "cleanup":
            raise EvidenceError("records after final cleanup; do not concatenate runs")
        if kind == "start":
            self._start(record)
        elif kind == "ready":
            self._ready(record)
        elif kind == "sample":
            self._sample(record)
        elif kind == "result":
            self._result(record)
        elif kind == "cleanup":
            self._cleanup(record)
        else:
            raise EvidenceError("unknown JSONL record kind")

    def _start(self, value):
        if self.stage != "empty":
            raise EvidenceError("multiple starts; do not join separate runs")
        if value.get("schema_version") != 2:
            raise EvidenceError("unsupported schema_version; expected 2")
        if not isinstance(value.get("run_id"), str) or not value["run_id"]:
            raise EvidenceError("run_id is missing")
        target = _number(value.get("planned_duration_s"), "planned_duration_s", 30)
        if target > 30 * 24 * 60 * 60:
            raise EvidenceError("planned_duration_s exceeds the 30-day scope")
        _integer(value.get("pid"), "pid", 1)
        _integer(value.get("pid_start_ticks"), "pid_start_ticks", 1)
        if not isinstance(value.get("boot_id"), str) or not value["boot_id"]:
            raise EvidenceError("boot_id is missing")
        _sha(value.get("probe_sha256"), "probe_sha256")
        options = value.get("options")
        if not isinstance(options, dict):
            raise EvidenceError("start.options is missing")
        warmup = _number(options.get("warmup_seconds"), "warmup_seconds")
        if warmup >= target:
            raise EvidenceError("warmup consumes the whole planned run")
        _number(options.get("sample_seconds"), "sample_seconds", 1)
        _number(options.get("idle_seconds"), "idle_seconds", 1)
        self.start = {key: value[key] for key in (
            "schema_version", "run_id", "planned_duration_s", "pid", "pid_start_ticks",
            "boot_id", "probe_sha256", "options",
        )}
        self.stage = "start"

    def _ready(self, value):
        if self.stage != "start":
            raise EvidenceError("ready must occur once after start and before samples")
        _number(value.get("started_monotonic_s"), "started_monotonic_s")
        _number(value.get("preparation_s"), "preparation_s")
        fixture = _fingerprint(value.get("fixture"), "fixture", counts=True, size=True)
        source = _fingerprint(value.get("source"), "source")
        renderer = _fingerprint(value.get("renderer"), "renderer", counts=True)
        disk = _fingerprint(value.get("disk"), "disk", size=True)
        if any(fixture["counts"][key] != renderer["counts"][key] for key in DOMAINS):
            raise EvidenceError("live renderer counts differ from the generated fixture")
        self.ready = {
            "started_monotonic_s": value["started_monotonic_s"],
            "preparation_s": value["preparation_s"],
            "fixture": fixture, "source": source, "renderer": renderer, "disk": disk,
        }
        self.stage = "samples"

    def _sample(self, value):
        if self.stage != "samples":
            raise EvidenceError("sample outside the active ready/result interval")
        elapsed = _number(value.get("elapsed_s"), "sample.elapsed_s")
        if self.last_elapsed is not None and elapsed < self.last_elapsed:
            raise EvidenceError("sample time went backwards")
        phase = value.get("phase")
        if phase not in self.phase_counts:
            raise EvidenceError("unknown measurement phase")
        rss = _integer(value.get("rss_bytes"), "sample.rss_bytes")
        if value.get("response_ms") is not None:
            _number(value["response_ms"], "sample.response_ms")
        cycle = _integer(value.get("cycle"), "sample.cycle")
        if cycle < self.last_cycle:
            raise EvidenceError("tray cycle went backwards")
        processes = value.get("processes")
        if not isinstance(processes, list) or not 1 <= len(processes) <= MAX_PROCESSES:
            raise EvidenceError("sample process list is absent or unbounded")
        current = {}
        pids = set()
        for process in processes:
            if not isinstance(process, dict):
                raise EvidenceError("process entry is not an object")
            identity = (
                _integer(process.get("pid"), "process.pid", 1),
                _integer(process.get("start_ticks"), "process.start_ticks", 1),
            )
            if identity[0] in pids:
                raise EvidenceError("duplicate PID in one snapshot")
            pids.add(identity[0])
            current[identity] = {
                "cpu_ms": _number(process.get("cpu_ms"), "process.cpu_ms"),
                "rss_bytes": _integer(process.get("rss_bytes"), "process.rss_bytes"),
            }
        identity = (self.start["pid"], self.start["pid_start_ticks"])
        if identity not in current:
            raise EvidenceError("original probe process identity is absent or replaced")
        if sum(item["rss_bytes"] for item in current.values()) != rss:
            raise EvidenceError("sample RSS does not equal its process snapshot")
        counter = _number(value.get("cpu_ms"), "sample.cpu_ms")
        if not math.isclose(sum(item["cpu_ms"] for item in current.values()), counter, rel_tol=1e-9, abs_tol=1e-6):
            raise EvidenceError("sample CPU counter does not equal its process snapshot")

        hidden = value.get("hidden_elapsed_s")
        if phase == "tray-hidden":
            if self.hidden_cycle is not None:
                raise EvidenceError("tray hidden twice without a restore")
            if value.get("window_visible") is not False:
                raise EvidenceError("tray hide has no hidden-window confirmation")
            self.hidden_cycle = cycle
            self.hidden_previous = elapsed
            self.hidden_endpoint = False
            self.last_hidden_elapsed = 0.0
        elif phase in IDLE_PHASES:
            hidden = _number(hidden, "sample.hidden_elapsed_s")
            if hidden > elapsed or hidden < self.last_hidden_elapsed or self.hidden_cycle != cycle or self.hidden_endpoint:
                raise EvidenceError("idle sample is not inside the recorded hidden cycle")
            if value.get("window_visible") is not False:
                raise EvidenceError("idle sample has no hidden-window confirmation")
            self.max_hidden_gap = max(self.max_hidden_gap, elapsed - self.hidden_previous)
            self.hidden_previous = elapsed
            self.last_hidden_elapsed = hidden
            if phase == "tray-idle":
                self.hidden_endpoint = True
                self.hidden_seconds += hidden
                self.positive_hidden_endpoints += hidden > 0
        elif phase == "tray-restored":
            if self.hidden_cycle != cycle or not self.hidden_endpoint:
                raise EvidenceError("restore has no matching hidden interval endpoint")
            if value.get("window_visible") is not True:
                raise EvidenceError("restore has no visible-window confirmation")
            self.hidden_cycle = self.hidden_previous = None
            self.hidden_endpoint = False
            self.restored_cycles += 1
        elif self.hidden_cycle is not None:
            raise EvidenceError("navigation recorded while the window is hidden")

        self._cpu_interval(current, elapsed)
        self.previous_processes = current
        self.previous_elapsed = elapsed
        self.samples += 1
        self.phase_counts[phase] += 1
        if self.first_elapsed is None:
            self.first_elapsed = elapsed
        if self.last_elapsed is not None:
            self.max_gap = max(self.max_gap, elapsed - self.last_elapsed)
        self.last_elapsed = elapsed
        self.last_cycle = cycle
        if phase in IDLE_PHASES and elapsed >= self.start["options"]["warmup_seconds"]:
            group = "tray-idle-shortened" if phase == "tray-idle" and hidden < self.start["options"]["idle_seconds"] else phase
            self.idle[group].add(elapsed, rss, hidden)

    def _cpu_interval(self, current, elapsed):
        before = self.previous_processes
        if before is None:
            return
        added = current.keys() - before.keys()
        removed = before.keys() - current.keys()
        self.process_joins += len(added)
        self.process_leaves += len(removed)
        delta = elapsed - self.previous_elapsed
        matched_ms = 0.0
        regressed = False
        for identity in current.keys() & before.keys():
            change = current[identity]["cpu_ms"] - before[identity]["cpu_ms"]
            if change < 0:
                self.cpu_counter_regressions += 1
                regressed = True
            else:
                matched_ms += change
        self.cpu_matched_ms += matched_ms
        if added or removed or regressed or delta <= 0:
            self.cpu_incomplete_intervals += 1
            return
        self.cpu_complete_intervals += 1
        self.cpu_complete_ms += matched_ms
        self.cpu_complete_s += delta
        percent = matched_ms / (delta * 10)
        self.cpu_peak_percent = percent if self.cpu_peak_percent is None else max(self.cpu_peak_percent, percent)

    def _result(self, value):
        if self.stage not in ("start", "samples"):
            raise EvidenceError("result must occur once after start/active samples")
        if value.get("status") not in ("completed", "failed", "interrupted"):
            raise EvidenceError("unknown result status")
        duration = _number(value.get("duration_s"), "result.duration_s")
        if value.get("planned_duration_s") != self.start["planned_duration_s"]:
            raise EvidenceError("planned duration changed during the run")
        if self.last_elapsed is not None and duration + 1e-6 < self.last_elapsed:
            raise EvidenceError("result duration is shorter than the last active sample")
        if value.get("full_issue_395_acceptance") is not False:
            raise EvidenceError("recorder must not assert full issue #395 acceptance")
        self.result = dict(value)
        self.stage = "result"

    def _cleanup(self, value):
        if self.stage != "result":
            raise EvidenceError("cleanup must occur once after result")
        if not isinstance(value.get("passed"), bool) or not isinstance(value.get("cleanup_verified"), bool):
            raise EvidenceError("cleanup receipt lacks boolean outcome fields")
        self.cleanup = {"passed": value["passed"], "cleanup_verified": value["cleanup_verified"]}
        self.stage = "cleanup"

    def finish(self):
        problems = []
        if self.error:
            problems.append(self.error)
        if self.start is None:
            problems.append("start receipt is missing")
        if self.ready is None:
            problems.append("active run never became ready")
        if self.result is None:
            problems.append("result receipt is missing; the run may still be active or truncated")
        elif self.result["status"] != "completed":
            problems.append("recorder reported " + self.result["status"])
        else:
            try:
                problems.extend(self._completion_problems())
            except EvidenceError as error:
                problems.append(str(error))
                self.error = self.error or str(error)
        if self.cleanup is None:
            problems.append("final process/profile cleanup receipt is missing")
        elif not self.cleanup["passed"] or not self.cleanup["cleanup_verified"]:
            problems.append("final process/profile cleanup was not verified as successful")
        status = "completed"
        if self.error:
            status = "invalid"
        elif problems:
            status = "failed" if self.result is not None else "incomplete"
        complete_cpu_percent = self.cpu_complete_ms / (self.cpu_complete_s * 10) if self.cpu_complete_s > 0 else None
        return {
            "schema_version": 2, "evidence_status": status,
            "recorded_scope_completed": status == "completed",
            "full_issue_395_acceptance": False,
            "memory_stability_verdict": "not established by this report",
            "limits": [
                "One source-fixture run; not installed-package or reference-device acceptance.",
                "Sampled RSS is not a leak diagnosis; phase and hidden-time differences matter.",
                "Full idle endpoints and shortened final idle endpoints are reported separately.",
                "Process membership can change normally; incomplete CPU intervals are not zero usage.",
                "No claim for transports, reminders, real suspend/resume or physical tray input.",
            ],
            "problems": problems, "lines_read": self.lines,
            "run": self.start, "ready": self.ready,
            "recorded_result": {key: self.result.get(key) for key in (
                "status", "error", "data_unchanged", "source_unchanged", "disk_unchanged",
                "renderer_terminations",
            )} if self.result else None,
            "duration": {
                "planned_s": self.start["planned_duration_s"] if self.start else None,
                "reported_active_s": self.result.get("duration_s") if self.result else None,
                "first_sample_s": self.first_elapsed, "last_sample_s": self.last_elapsed,
                "observed_sample_span_s": self.last_elapsed - self.first_elapsed if self.samples else 0,
                "max_sample_gap_s": self.max_gap,
                "max_hidden_sample_gap_s": self.max_hidden_gap,
                "completed_hidden_intervals_s": self.hidden_seconds,
                "preparation_and_cleanup_count_towards_active_duration": False,
            },
            "samples": self.samples, "restored_cycles": self.restored_cycles,
            "phase_counts": self.phase_counts,
            "idle_after_warmup": {phase: aggregate.report() for phase, aggregate in self.idle.items()},
            "cpu": {
                "unit": "percent of one CPU core; values above 100 are valid",
                "complete_intervals": self.cpu_complete_intervals,
                "incomplete_intervals": self.cpu_incomplete_intervals,
                "complete_interval_seconds": self.cpu_complete_s,
                "complete_interval_cpu_ms": self.cpu_complete_ms,
                "matched_identity_cpu_ms": self.cpu_matched_ms,
                "mean_percent_complete_intervals": complete_cpu_percent,
                "peak_percent_complete_intervals": self.cpu_peak_percent,
                "counter_regressions": self.cpu_counter_regressions,
                "joined_identities": self.process_joins, "left_identities": self.process_leaves,
            },
            "cleanup": self.cleanup,
        }

    def _completion_problems(self):
        problems = []
        if self.ready is None:
            return ["completed result has no ready receipt"]
        target = self.start["planned_duration_s"]
        if self.result["duration_s"] < target or self.last_elapsed is None or self.last_elapsed < target:
            problems.append("planned duration is not covered by active samples")
        if self.restored_cycles < 1 or self.hidden_cycle is not None or not self.positive_hidden_endpoints:
            problems.append("no completed hide/idle/restore cycle at the end of the run")
        cycles = _integer(self.result.get("cycles"), "result.cycles")
        if cycles != self.restored_cycles:
            problems.append("result cycle count differs from sampled restores")
        for key in ("data_unchanged", "source_unchanged", "disk_unchanged"):
            if self.result.get(key) is not True:
                problems.append(key + " is not confirmed")
        if self.result.get("renderer_terminations") != []:
            problems.append("renderer termination evidence is nonempty or missing")
        if self.result.get("error") is not None:
            problems.append("completed result contains an error")
        final_source = _fingerprint(self.result.get("source_after"), "source_after")
        final_renderer = _fingerprint(self.result.get("renderer_after"), "renderer_after", counts=True)
        final_disk = _fingerprint(self.result.get("disk_after"), "disk_after", size=True)
        if final_source != self.ready["source"]:
            problems.append("product/probe source fingerprint changed")
        if final_renderer != self.ready["renderer"]:
            problems.append("renderer fingerprint/counts changed")
        if final_disk != self.ready["disk"]:
            problems.append("persisted book fingerprint/size changed")
        return problems


def _reject_constant(value):
    raise EvidenceError("non-finite JSON constant " + value)


def _finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise EvidenceError("non-finite JSON number")
    return result


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError("duplicate JSON object key")
        result[key] = value
    return result


def analyze(lines):
    """Consume complete JSONL lines once; memory is independent of run length."""
    analysis = Analysis()
    try:
        for index, line in enumerate(lines, 1):
            analysis.lines = index
            if len(line) > MAX_LINE_CHARS:
                raise EvidenceError("JSONL line exceeds the bounded record limit")
            if not line.endswith("\n"):
                raise EvidenceError("truncated final JSONL line")
            value = json.loads(line, parse_constant=_reject_constant, parse_float=_finite_float,
                               object_pairs_hook=_unique_object)
            analysis.feed(value)
    except (EvidenceError, ValueError, TypeError, KeyError, OSError, UnicodeError, RecursionError) as error:
        analysis.error = "line %d: %s" % (analysis.lines, str(error))
    return analysis.finish()


def report_file(path):
    with Path(path).open("r", encoding="utf-8") as source:
        return analyze(iter(lambda: source.readline(MAX_LINE_CHARS + 1), ""))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path, help="One schema-v2 tray run; never a concatenation")
    arguments = parser.parse_args(argv)
    try:
        report = report_file(arguments.jsonl)
    except (OSError, UnicodeError) as error:
        report = {"evidence_status": "invalid", "recorded_scope_completed": False,
                  "full_issue_395_acceptance": False, "problems": [str(error)]}
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return 0 if report["evidence_status"] == "completed" else 2 if report["evidence_status"] == "invalid" else 1


if __name__ == "__main__":
    sys.exit(main())
