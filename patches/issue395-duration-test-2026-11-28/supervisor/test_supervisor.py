#!/usr/bin/env python3
"""Short real subprocess tests; never a product soak test."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

SOURCE = Path(__file__).with_name("run_supervisor.py")
spec = importlib.util.spec_from_file_location("supervisor_under_test", SOURCE)
supervisor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(supervisor)


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="issue395-supervisor-test-")
        self.root = Path(self.temp.name)
        self.script = self.root / "run_supervisor.py"
        shutil.copy2(SOURCE, self.script)
        self.processes = []
        self.counter = 0

    def tearDown(self):
        for process, output in self.processes:
            if process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate(timeout=3)
            try:
                state = json.loads((output / "state.json").read_text())
                if supervisor.alive(state.get("child")):
                    os.killpg(state["child"]["pid"], signal.SIGKILL)
            except (OSError, KeyError, ValueError):
                pass
        self.temp.cleanup()

    def launch(self, code, **changes):
        self.counter += 1
        output = self.root / f"result-{self.counter}"
        config = {"argv": [sys.executable, "-c", code], "cwd": str(self.root),
                  "env_delta": {}, "output_dir": str(output), "source_sha": "a" * 40,
                  "patch_sha": "b" * 64, "timeout_seconds": 10,
                  "heartbeat_seconds": 0.05, "grace_seconds": 0.15}
        config.update(changes)
        output = Path(config["output_dir"])
        path = self.root / f"config-{self.counter}.json"
        path.write_text(json.dumps(config))
        environment = os.environ.copy()
        environment["TEST_SECRET_SENTINEL"] = "not-a-real-secret"
        process = subprocess.Popen([sys.executable, str(self.script), "run", str(path)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        self.processes.append((process, output))
        return process, output

    def wait_running(self, process, output):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = supervisor.inspect(output)
            if result["status"] == "running":
                return result["state"]
            if process.poll() is not None:
                self.fail(f"Supervisor ended before running: {process.communicate()!r}")
            time.sleep(0.01)
        self.fail("No verified running state within 3 seconds")

    def finish(self, process, output, expected_exit):
        stdout, stderr = process.communicate(timeout=4)
        self.assertEqual(process.returncode, expected_exit, (stdout, stderr))
        state = json.loads((output / "state.json").read_text())
        self.assertEqual(state["launch_count"], 1)
        self.assertEqual(state["product_acceptance"], "not_assessed")
        self.assertGreaterEqual(state["ended_monotonic_ns"], state["started_monotonic_ns"])
        self.assertGreater(state["elapsed_seconds"], 0)
        self.assertFalse(supervisor.alive(state["child"]))
        return state

    def test_success_logs_env_and_refused_append(self):
        code = ("import os,sys; assert os.environ['PROBE_MARKER']=='present'; "
                "assert 'TEST_SECRET_SENTINEL' not in os.environ; "
                "print('out-ok'); print('err-ok',file=sys.stderr)")
        process, output = self.launch(code, env_delta={"PROBE_MARKER": "present"})
        state = self.finish(process, output, 0)
        self.assertEqual((state["status"], state["returncode"]), ("exited", 0))
        self.assertEqual((output / "stdout.log").read_text(), "out-ok\n")
        self.assertEqual((output / "stderr.log").read_text(), "err-ok\n")
        before = (output / "state.json").read_bytes()
        refused, _ = self.launch("raise SystemExit(99)", output_dir=str(output))
        refused.communicate(timeout=3)
        self.assertEqual(refused.returncode, 2)
        self.assertEqual((output / "state.json").read_bytes(), before)
        self.assertEqual(supervisor.inspect(output)["status"], "exited")

    def test_early_failure(self):
        process, output = self.launch("raise SystemExit(7)")
        state = self.finish(process, output, 1)
        self.assertEqual((state["status"], state["returncode"]), ("failed", 7))

    def test_start_failure_is_recorded(self):
        process, output = self.launch("unused", argv=[str(self.root / "missing-executable")])
        process.communicate(timeout=3)
        self.assertEqual(process.returncode, 2)
        state = json.loads((output / "state.json").read_text())
        self.assertEqual(state["status"], "start_failed")
        self.assertEqual(state["launch_count"], 0)
        self.assertIsNone(state["returncode"])
        self.assertEqual(supervisor.inspect(output)["status"], "start_failed")

    def test_incomplete_previous_start_blocks_new_launch(self):
        previous = self.root / "incomplete-start"
        previous.mkdir()
        (previous / "state.json").write_text(json.dumps({
            "status": "starting", "host": supervisor.host_identity(),
            "supervisor": {"pid": 2147483647, "start_ticks": 1}, "child": None,
            "updated_monotonic_ns": time.monotonic_ns(), "heartbeat_seconds": 0.05}))
        (self.root / "active-run.lock").write_text(json.dumps({"output_dir": str(previous)}))
        process, output = self.launch("raise SystemExit(99)")
        process.communicate(timeout=3)
        self.assertEqual(process.returncode, 2)
        self.assertFalse(output.exists())

    def test_timeout_kills_own_group_only(self):
        decoy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            code = ("import signal,subprocess,sys,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); "
                    "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); "
                    "print(p.pid,flush=True); time.sleep(30)")
            process, output = self.launch(code, timeout_seconds=0.4)
            state = self.finish(process, output, 124)
            self.assertEqual(state["status"], "timed_out")
            self.assertEqual(state["returncode"], -signal.SIGKILL)
            descendant = supervisor.proc_info(int((output / "stdout.log").read_text().strip()))
            self.assertTrue(descendant is None or descendant["state"] == "Z")
            self.assertIsNone(decoy.poll(), "Unrelated process must remain untouched")
        finally:
            decoy.terminate()
            decoy.wait(timeout=3)

    def test_supervisor_signals(self):
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=signum):
                process, output = self.launch("import time; time.sleep(30)")
                self.wait_running(process, output)
                os.kill(process.pid, signum)
                state = self.finish(process, output, 128 + signum)
                self.assertEqual(state["status"], "interrupted")
                self.assertEqual(state["supervisor_signal"], signum)

    def test_duplicate_active_run(self):
        first, output = self.launch("import time; time.sleep(30)")
        self.wait_running(first, output)
        second, other_output = self.launch("raise SystemExit(99)")
        second.communicate(timeout=3)
        self.assertEqual(second.returncode, 2)
        self.assertFalse(other_output.exists())
        self.assertIsNone(first.poll())

    def test_inspector_identity_heartbeat_and_host(self):
        process, output = self.launch("import time; time.sleep(30)")
        state = self.wait_running(process, output)
        copy_dir = self.root / "inspection-only"
        copy_dir.mkdir()
        cases = [
            (lambda s: s["supervisor"].update(start_ticks=s["supervisor"]["start_ticks"] + 1), "interrupted"),
            (lambda s: s["child"].update(start_ticks=s["child"]["start_ticks"] + 1), "interrupted"),
            (lambda s: s.update(updated_monotonic_ns=s["updated_monotonic_ns"] - 100_000_000_000), "unknown"),
            (lambda s: s.pop("host"), "unknown"),
            (lambda s: s["host"].update(hostname="different-host"), "unknown"),
            (lambda s: s["host"].update(boot_id="different-boot"), "interrupted"),
        ]
        for mutate, expected in cases:
            candidate = json.loads(json.dumps(state))
            mutate(candidate)
            (copy_dir / "state.json").write_text(json.dumps(candidate))
            self.assertEqual(supervisor.inspect(copy_dir)["status"], expected)

    def test_killed_supervisor_is_interrupted_and_orphan_blocks_duplicate(self):
        process, output = self.launch("import time; time.sleep(30)")
        self.wait_running(process, output)
        process.kill()
        process.communicate(timeout=3)
        observed = supervisor.inspect(output)
        self.assertEqual(observed["status"], "interrupted")
        self.assertTrue(observed["child_alive"])
        duplicate, other_output = self.launch("raise SystemExit(99)")
        duplicate.communicate(timeout=3)
        self.assertEqual(duplicate.returncode, 2)
        self.assertFalse(other_output.exists())

    def test_invalid_or_missing_state_is_unknown(self):
        self.assertEqual(supervisor.inspect(self.root / "absent")["status"], "unknown")
        (self.root / "state.json").write_text("{partial")
        self.assertEqual(supervisor.inspect(self.root)["status"], "unknown")


if __name__ == "__main__":
    unittest.main(verbosity=2)
