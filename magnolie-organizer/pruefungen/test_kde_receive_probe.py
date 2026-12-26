"""Checks that #756/#916 probe evidence cannot turn failed checks into a pass."""

import json
from pathlib import Path
import sys

import pytest

import kde_receive_probe as probe


SOURCE_BIN = Path(__file__).resolve().parents[1] / "bin"


@pytest.mark.parametrize("statuses,expected", [
    ([], ("BLOCKED", 2)),
    (["PASS"], ("PASS", 0)),
    (["PASS", "FAIL"], ("FAIL", 1)),
    (["PASS", "ERROR"], ("BLOCKED", 2)),
    (["PASS", "BLOCKED"], ("BLOCKED", 2)),
    (["FAIL", "ERROR"], ("BLOCKED", 2)),
    (["PASS", "SKIP"], ("BLOCKED", 2)),
])
def test_summary_never_passes_missing_failed_or_unknown_evidence(statuses, expected):
    status, code, counts = probe.summarize([{"status": value} for value in statuses])
    assert (status, code) == expected
    assert sum(counts.values()) == len(statuses)


@pytest.mark.parametrize("change", ["different_bytes", "extra_file", "symlink"])
def test_destination_witness_detects_wrong_bytes_and_unexpected_items(tmp_path, change):
    target = tmp_path / "target"
    target.mkdir()
    (target / "original.bin").write_bytes(b"reviewed")
    staging = target / probe.STAGING
    staging.mkdir()
    (staging / "private-stage").write_bytes(b"not published")
    expected = {"original.bin": probe.witness(b"reviewed")}
    assert probe.output_files(target) == expected

    if change == "different_bytes":
        (target / "original.bin").write_bytes(b"tampered")  # Equal byte length.
    elif change == "extra_file":
        (target / "unexpected.bin").write_bytes(b"extra")
    else:
        outside = tmp_path / "outside.bin"
        outside.write_bytes(b"outside original")
        (target / "unexpected-link").symlink_to(outside)
    actual = probe.output_files(target)
    assert actual != expected
    assert probe.STAGING not in actual
    if change == "symlink":
        assert actual["unexpected-link"] == {"unexpected_kind": "symlink"}
        assert outside.read_bytes() == b"outside original"


@pytest.fixture
def isolated_product_imports(monkeypatch):
    """Keep synthetic loader fixtures out of other real product test modules."""
    saved = {name: module for name, module in sys.modules.items()
             if name.startswith("magnolie_")}
    for name in saved:
        del sys.modules[name]
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "dont_write_bytecode", sys.dont_write_bytecode)
    try:
        yield
    finally:
        for name in tuple(sys.modules):
            if name.startswith("magnolie_"):
                del sys.modules[name]
        sys.modules.update(saved)


def test_cli_preserves_existing_report_without_starting_product(tmp_path, monkeypatch):
    report = tmp_path / "earlier.json"
    previous = b'{"previous": "unaltered evidence"}\n'
    report.write_bytes(previous)

    def forbidden_load(_source):
        pytest.fail("Existing evidence must be rejected before product startup")

    monkeypatch.setattr(probe, "load_product", forbidden_load)
    with pytest.raises(SystemExit) as stopped:
        probe.main(["--report", str(report)])
    assert stopped.value.code == 2
    assert report.read_bytes() == previous


@pytest.mark.parametrize("problem", ["missing_directory", "missing_module", "missing_tls"])
def test_cli_unavailable_source_or_tls_is_blocked_not_passed(
        tmp_path, isolated_product_imports, problem):
    source = tmp_path / "source"
    if problem != "missing_directory":
        source.mkdir()
    if problem == "missing_tls":
        (source / "magnolie_kdeconnect.py").write_text("SSL = None\n", encoding="utf-8")
    report = tmp_path / "result.json"
    code = probe.main(["--source-bin", str(source), "--report", str(report)])
    result = json.loads(report.read_text(encoding="utf-8"))
    assert code == result["exit_code"] == 2
    assert result["status"] == "BLOCKED"
    assert result["cases"] == [] and result["counts"] == {}
    if problem == "missing_module":
        assert result["probe_error"] == "kde_backend_source_missing"
    if problem == "missing_tls":
        assert result["probe_error"] == "pyopenssl_unavailable"


def test_loader_refuses_cached_product_from_another_source(
        tmp_path, isolated_product_imports):
    first, second = tmp_path / "first", tmp_path / "second"
    for directory in (first, second):
        directory.mkdir()
        (directory / "magnolie_kdeconnect.py").write_text("SSL = object()\n", encoding="utf-8")
    original = probe.load_product(first)
    assert Path(original.__file__).parent == first
    with pytest.raises(probe.ProbeBlocked, match="mixed_product_module_directories"):
        probe.load_product(second)


def test_cli_rejects_source_changes_during_an_otherwise_passing_run(
        tmp_path, monkeypatch, isolated_product_imports):
    source = tmp_path / "source"
    source.mkdir()
    module = source / "magnolie_kdeconnect.py"
    module.write_text("SSL = object()\n", encoding="utf-8")
    case = probe.Case("stable", 2, "selected")
    monkeypatch.setattr(probe, "cases_for", lambda _scenarios: [case])
    monkeypatch.setattr(probe, "git_revision", lambda _source: None)
    monkeypatch.setattr(probe.importlib.metadata, "version", lambda _name: "fixture-version")

    def change_source(_product, running_case):
        module.write_text("SSL = object()\n# changed during test\n", encoding="utf-8")
        return {"id": running_case.id, "status": "PASS", "checks": {"fixture_check": True}}

    monkeypatch.setattr(probe, "run_case", change_source)
    report = tmp_path / "result.json"
    assert probe.main(["--source-bin", str(source), "--report", str(report)]) == 2
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["status"] == "BLOCKED"
    assert result["probe_error"] == "product_sources_changed_during_probe"
    assert result["source"]["unchanged_during_probe"] is False
    assert result["counts"] == {"PASS": 1}


def test_stable_two_file_selected_destination_uses_real_control_and_payload_tls():
    product = probe.load_product(SOURCE_BIN)
    result = probe.run_case(product, probe.Case("stable", 2, "selected"))
    assert result["status"] == "PASS", result
    assert result["control_mutual_tls"] is True
    assert result["payload_tls_transfers"] == 2
    assert result["accept_calls"] == 1 and result["replay_accept_calls"] == 1
    assert result["cleanup_complete"] is True
    assert result["events"]["file_proposal"] == 1
    assert result["events"]["file_ready"] == 2
    assert result["checks"]["exact_destination_bytes"]
    assert result["checks"]["existing_original_preserved"]
    assert result["checks"]["no_wrong_destination"]
    assert result["checks"]["replay_rejected"]


def test_cleanup_failure_cannot_leave_a_passing_case(monkeypatch):
    product = probe.load_product(SOURCE_BIN)
    original_close = probe.LoopbackSender.close

    def failed_cleanup(sender):
        original_close(sender)
        raise RuntimeError("synthetic cleanup failure after actual cleanup")

    monkeypatch.setattr(probe.LoopbackSender, "close", failed_cleanup)
    result = probe.run_case(product, probe.Case("stable", 2, "fixed"))
    assert result["checks"]["exact_destination_bytes"] is True, result
    assert result["status"] == "ERROR"
    assert result["cleanup_complete"] is False
    assert result["cleanup_error_classes"] == ["RuntimeError"]
