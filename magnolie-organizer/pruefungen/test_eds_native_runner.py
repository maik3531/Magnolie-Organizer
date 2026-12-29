"""Synthetic launcher checks; these are not native EDS/provider acceptance."""
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys

import pytest

from run_eds_native_provider import (NATIVE_SCOPE, PRODUCT, REQUIRED_CASES,
                                     isolated_environment, native_result_passes, run_probe)


def test_native_fixture_environment_does_not_inherit_desktop_accounts(tmp_path, monkeypatch):
    for key, value in {"HOME": "/personal", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/personal/bus",
                       "XDG_CONFIG_HOME": "/personal/config", "XDG_DATA_DIRS": "/personal/data",
                       "DISPLAY": ":0", "SSH_AUTH_SOCK": "/personal/ssh", "PYTHONPATH": "/personal/modules",
                       "GOOGLE_APPLICATION_CREDENTIALS": "/personal/credentials", "TOKEN": "secret"}.items():
        monkeypatch.setenv(key, value)
    before = dict(os.environ)
    env = isolated_environment(tmp_path)
    assert dict(os.environ) == before
    assert "DBUS_SESSION_BUS_ADDRESS" not in env
    assert "DISPLAY" not in env and "PYTHONPATH" not in env and "TOKEN" not in env
    assert "GOOGLE_APPLICATION_CREDENTIALS" not in env
    assert env["HOME"] == str(tmp_path / "home")
    assert env["XDG_CONFIG_HOME"] == str(tmp_path / "config")
    assert env["XDG_CONFIG_DIRS"] == str(tmp_path / "config-dirs")
    assert env["XDG_DATA_DIRS"] == "/usr/local/share:/usr/share"
    assert env["SSH_AUTH_SOCK"].startswith(str(tmp_path) + "/")
    assert all(path.stat().st_mode & 0o777 == 0o700 for path in tmp_path.iterdir())


@pytest.mark.parametrize("result", [
    {}, {"status": "blocked", "cases": []},
    {"status": "passed", "cases": [], "cleanup": {"sources_removed": True}},
    {"status": "passed", "cases": [{"status": "skipped"}], "cleanup": {"sources_removed": True}},
    {"status": "passed", "cases": [{"status": "failed"}], "cleanup": {"sources_removed": True}},
    {"status": "passed", "cases": [{"status": "passed"}], "cleanup": {"sources_removed": False}},
])
def test_unexecuted_or_incomplete_native_checks_do_not_pass(result):
    assert native_result_passes(result) is False


def _passing_evidence():
    return {"scope": NATIVE_SCOPE, "status": "passed",
            "cases": [{"name": name, "status": "passed"} for name in sorted(REQUIRED_CASES)],
            "cleanup": {"sources_removed": True}}


def test_native_gate_requires_each_named_provider_case_once():
    result = _passing_evidence()
    assert native_result_passes(result)
    result["cases"].pop()
    assert native_result_passes(result) is False
    result = _passing_evidence()
    result["cases"].append(result["cases"][0].copy())
    assert native_result_passes(result) is False


@pytest.mark.parametrize("name", [
    "ebook_native_create_and_readback",
    "ebook_native_modify_and_readback",
    "ebook_native_delete_and_absence",
])
@pytest.mark.parametrize("defect", ["missing", "failed", "rejected", "duplicate"])
def test_native_gate_rejects_invalid_ebook_case(name, defect):
    result = _passing_evidence()
    assert native_result_passes(result)
    cases = result["cases"]
    case = next(item for item in cases if item["name"] == name)
    if defect == "missing":
        cases.remove(case)
    elif defect == "duplicate":
        cases.append(case.copy())
    else:
        case["status"] = defect
    assert native_result_passes(result) is False


def test_simulated_or_unrelated_scope_cannot_satisfy_native_gate():
    result = _passing_evidence()
    result["scope"] = "synthetic-eds-double"
    assert native_result_passes(result) is False


def test_missing_probe_is_blocked_and_cannot_claim_native_success(tmp_path):
    result, code = run_probe(tmp_path / "missing.py")
    assert code == 2 and result["status"] == "blocked"
    assert result["reason"] == "native_probe_missing"
    assert "native" not in result


def _surrogate(tmp_path, body):
    script = tmp_path / "fixture.py"
    script.write_text("import argparse, json, os, time\nfrom pathlib import Path\n"
                      "parser=argparse.ArgumentParser(); parser.add_argument('--output'); args=parser.parse_args()\n"
                      + body, encoding="utf-8")
    return script


@pytest.fixture
def synthetic_launcher(tmp_path, monkeypatch):
    # These are process/receipt tests, not DBus or EDS acceptance. The native
    # job uses the real dbus-run-session. A stub lets the gate tests execute
    # even on hosts that prohibit creating a Unix-domain bus socket.
    assert hasattr(os, "pidfd_open")
    launcher = tmp_path / "synthetic-session"
    launcher.write_text("#!/usr/bin/python3\nimport os,sys\n"
                        "assert sys.argv[1]=='--'\n"
                        "os.environ['DBUS_SESSION_BUS_ADDRESS']='unix:path=/synthetic-unit-bus'\n"
                        "os.execv(sys.argv[2], sys.argv[2:])\n")
    launcher.chmod(0o700)
    monkeypatch.setattr("run_eds_native_provider.shutil.which", lambda *_args, **_kwargs: str(launcher))
    return launcher


def test_existing_desktop_environment_is_not_used_by_the_private_child(tmp_path, monkeypatch, synthetic_launcher):
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/not-the-test-bus")
    monkeypatch.setenv("PRIVATE_TEST_SENTINEL", "do-not-inherit")
    script = _surrogate(tmp_path, """
import hashlib
root=Path(os.environ['MAGNOLIE_EDS_PROBE_ROOT'])
assert os.environ['HOME']==str(root/'home')
assert 'PRIVATE_TEST_SENTINEL' not in os.environ
assert os.environ['DBUS_SESSION_BUS_ADDRESS']!='unix:path=/not-the-test-bus'
assert os.environ['DBUS_SYSTEM_BUS_ADDRESS'].startswith('unix:path='+str(root))
""" + "report=" + repr(_passing_evidence()) + "\n"
        + "report['probe_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()\n"
        + "report['product_sha256']=hashlib.sha256(Path(" + repr(str(PRODUCT)) + ").read_bytes()).hexdigest()\n"
        + "Path(args.output).write_text(json.dumps(report))\n")
    result, code = run_probe(script, timeout=5, interpreter="/usr/bin/python3")
    assert code == 0, result
    assert result["private_processes_stopped"] and result["fixture_directory_removed"]


def test_private_child_blocked_result_is_preserved_as_blocked(tmp_path, synthetic_launcher):
    script = _surrogate(tmp_path, """
Path(args.output).write_text(json.dumps({'status':'blocked', 'reason':'missing_native_fixture', 'cases':[]}))
raise SystemExit(2)
""")
    result, code = run_probe(script, timeout=5, interpreter="/usr/bin/python3")
    assert code == 2 and result["status"] == "blocked"
    assert result["native"]["reason"] == "missing_native_fixture"


def test_native_receipt_from_another_source_revision_is_rejected(tmp_path, synthetic_launcher):
    report = _passing_evidence()
    report.update(product_sha256="0" * 64, probe_sha256="1" * 64)
    script = _surrogate(tmp_path, "Path(args.output).write_text(json.dumps(" + repr(report) + "))\n")
    result, code = run_probe(script, timeout=5, interpreter="/usr/bin/python3")
    assert code == 1 and result["reason"] == "native_source_binding_mismatch"


def test_child_exit_zero_without_native_evidence_is_failure(tmp_path, synthetic_launcher):
    script = _surrogate(tmp_path, "pass\n")
    result, code = run_probe(script, timeout=5, interpreter="/usr/bin/python3")
    assert code == 1 and result["status"] == "failed"
    assert result["reason"] == "native_evidence_missing_or_oversized"


def test_timeout_stops_only_its_owned_process_group(tmp_path, synthetic_launcher):
    script = _surrogate(tmp_path, "time.sleep(30)\n")
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                 start_new_session=True)
    try:
        result, code = run_probe(script, timeout=0.2, interpreter="/usr/bin/python3")
        assert code == 1 and result["reason"] == "native_probe_timeout", result
        assert result["private_processes_stopped"] and result["fixture_directory_removed"]
        assert unrelated.poll() is None
    finally:
        unrelated.terminate()
        unrelated.wait(timeout=5)


def test_detached_owned_service_blocks_cleanup_instead_of_deleting_its_tree(tmp_path, synthetic_launcher):
    script = _surrogate(tmp_path, """
import subprocess, sys
child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'], start_new_session=True)
root=Path(os.environ['MAGNOLIE_EDS_PROBE_ROOT'])
(root/'escaped.pid').write_text(str(child.pid))
Path(args.output).write_text(json.dumps({'status':'blocked','cases':[]}))
raise SystemExit(2)
""")
    result, code = run_probe(script, timeout=5, interpreter="/usr/bin/python3")
    retained = Path(result["retained_fixture_root"])
    try:
        assert code == 1 and result["reason"] == "fixture_cleanup_incomplete"
        assert result["private_processes_stopped"] is False
        assert result["fixture_directory_removed"] is False and retained.is_dir()
    finally:
        # This test owns the escaped fixture PID. The production runner did
        # not extend its authority from one process group to all user daemons.
        handle = os.pidfd_open(int((retained / "escaped.pid").read_text()))
        try:
            signal.pidfd_send_signal(handle, signal.SIGTERM)
            assert select.select([handle], [], [], 5)[0]
        finally:
            os.close(handle)
        shutil.rmtree(retained)
