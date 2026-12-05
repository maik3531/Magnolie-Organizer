#!/usr/bin/env python3
"""Explicit, isolated Linux KDE receive regression probe for #756 / #916.

No desktop, phone, discovery service or installed profile is opened. Control and
payload TLS, staging and destination publication use the selected product code.
The destination choice is a backend argument, not a native GTK dialog.
"""

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.metadata
import json
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tempfile
import threading
import time

from kde_receive_probe_transport import LoopbackSender, ProbeBlocked


FIXTURES = (
    ("Prüfung 01.bin", bytes(range(256)) * 257 + b"\x00tail\xff"),
    ("zweite Datei.txt", "Zweite Originaldatei – unverändert.\n".encode("utf-8")),
)
EXISTING = b"Existing destination original: do not replace.\n"
LATER = ("separate Datei.txt", b"Not part of the reviewed selection.\n")
STAGING = ".magnolie-kdeconnect-staging"
POSITIVE = ("stable", "reader-ended", "same-settings")
NEGATIVE = ("unpaired", "receive-disabled", "certificate-changed", "expired", "incomplete")
SCENARIOS = POSITIVE + NEGATIVE + ("later-file",)
EVENTS = {"file_proposal", "file_ready", "receive_error", "receive_expired",
          "connection_changed", "pairing_status"}


class CheckFailed(RuntimeError):
    pass


@dataclass(frozen=True)
class Case:
    scenario: str
    count: int
    destination: str

    @property
    def id(self):
        return f"{self.scenario}-{self.count}-{self.destination}"


def cases_for(scenarios):
    return [Case(scenario, count, destination)
            for scenario in SCENARIOS if scenario in scenarios
            for count in ((1, 2) if scenario in POSITIVE else (2,))
            for destination in ("fixed", "selected")]


def witness(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def output_files(directory):
    """Record only this probe's private destination, including unexpected items."""
    result = {}
    for path in sorted(directory.iterdir()):
        if path.name == STAGING:
            continue
        mode = path.lstat().st_mode
        if stat.S_ISREG(mode):
            result[path.name] = witness(path.read_bytes())
        else:
            result[path.name] = {"unexpected_kind": "symlink" if stat.S_ISLNK(mode) else "directory"}
    return result


class EventLog:
    def __init__(self):
        self.condition = threading.Condition()
        self.entries = []

    def __call__(self, event, value):
        with self.condition:
            self.entries.append((event, deepcopy(value)))
            self.condition.notify_all()

    def values(self, event):
        with self.condition:
            return [deepcopy(value) for kind, value in self.entries if kind == event]

    def wait(self, event, count=1, timeout=5):
        with self.condition:
            if not self.condition.wait_for(lambda: len(self.values(event)) >= count, timeout):
                raise CheckFailed("missing_" + event)
            return self.values(event)

    def counts(self):
        with self.condition:
            counts = Counter(kind for kind, _ in self.entries if kind in EVENTS)
            return dict(sorted(counts.items()))


def wait_until(predicate, reason, timeout=5):
    deadline = time.monotonic() + timeout
    while not predicate():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CheckFailed(reason)
        threading.Event().wait(min(0.01, remaining))


def loaded_sources(source_bin):
    sources = {}
    for name, module in tuple(sys.modules.items()):
        if not name.startswith("magnolie_") or not getattr(module, "__file__", None):
            continue
        path = Path(module.__file__).resolve()
        if path.parent != source_bin:
            raise ProbeBlocked("mixed_product_module_directories")
        sources[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return dict(sorted(sources.items()))


def load_product(source_bin):
    source_bin = source_bin.resolve(strict=True)
    if not (source_bin / "magnolie_kdeconnect.py").is_file():
        raise ProbeBlocked("kde_backend_source_missing")
    sys.path.insert(0, str(source_bin))
    kde = importlib.import_module("magnolie_kdeconnect")
    loaded_sources(source_bin)  # Reject cached modules from a different checkout.
    if kde.SSL is None:
        raise ProbeBlocked("pyopenssl_unavailable")
    return kde


def git_revision(source_bin):
    try:
        return subprocess.check_output(["git", "-C", str(source_bin), "rev-parse", "HEAD"],
                                       stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def replace_fixture_certificate(kde, backend, sender, root):
    # A new valid key/certificate for the SAME synthetic device ID. This is a
    # pairing-state fixture change, not a second actual pairing/UI acceptance.
    directory = root / "replacement-identity"
    directory.mkdir(mode=0o700)
    identity = directory / "identity.json"
    identity.write_text(json.dumps({"deviceId": sender.device_id}), encoding="ascii")
    identity.chmod(0o600)
    replacement = kde.IdentityStore(str(directory), "Probe replacement")
    with backend._state_lock:
        backend.store.confirm_peer_and_cleanup(sender.device_id, "Probe replacement",
            replacement.certificate, "127.0.0.1", kde.MIN_TCP_PORT)


def run_case(kde, case):
    started = time.monotonic()
    result = {"id": case.id, "scenario": case.scenario, "members": case.count,
              "destination": case.destination, "status": "ERROR", "phase": "setup",
              "checks": {}, "accept_calls": 0, "replay_accept_calls": 0}
    events = EventLog()
    backend = sender = None
    clock_offset = [0.0]
    transfer_threads = set()

    def check(name, passed):
        result["checks"][name] = bool(passed)
        if not passed:
            result.setdefault("failure_phases", {})[name] = result["phase"]

    def require(name, passed):
        check(name, passed)
        if not passed:
            raise CheckFailed(name)

    with tempfile.TemporaryDirectory(prefix="magnolie-kde-756-") as temporary:
        root = Path(temporary).resolve()
        download, selected = root / "downloads", root / "selected"
        download.mkdir(mode=0o700)
        selected.mkdir(mode=0o700)
        target = download if case.destination == "fixed" else selected
        other = selected if case.destination == "fixed" else download
        (target / FIXTURES[0][0]).write_bytes(EXISTING)
        before = {FIXTURES[0][0]: witness(EXISTING)}
        fixtures = FIXTURES[:case.count]
        expected = dict(before)
        first = Path(FIXTURES[0][0])
        expected[first.stem + " (1)" + first.suffix] = witness(fixtures[0][1])
        expected.update({name: witness(data) for name, data in fixtures[1:]})
        try:
            backend = kde.KDEConnectSMSBackend(str(root / "receiver"), "Probe desktop",
                callback=events, clock=lambda: time.monotonic() + clock_offset[0])
            sender = LoopbackSender(kde, backend, root)
            sender.connect()
            settings = dict(file_enabled=True, device_id=sender.device_id,
                            file_mode="confirm", download_directory=str(download))
            configured = backend.configure_receive(**settings)
            result["phase"] = "transfer"
            transmitted = fixtures[:1] if case.scenario == "incomplete" else fixtures
            for name, data in transmitted:
                # Identical millisecond packet IDs are valid and must not drop a member.
                sender.send_file(name, data, case.count,
                                 sum(len(value) for _, value in fixtures), packet_id=1)
                if backend._transfer_thread is not None:
                    transfer_threads.add(backend._transfer_thread)
            if case.scenario == "incomplete":
                def first_member_staged():
                    with backend._state_lock:
                        return any(any(entry.get("staged") for entry in batch._entries)
                                   for batch in backend._receive_batches.values())
                wait_until(first_member_staged, "incomplete_member_not_staged")
                result["phase"] = "reader-end-before-completion"
                sender.close_control()
                require("reader_stopped", not sender.worker.thread.is_alive())
                check("no_incomplete_proposal", not events.values("file_proposal"))
                check("no_incomplete_output", output_files(target) == before)
                check("no_wrong_destination", output_files(other) == {})
                check("incomplete_collection_removed", not backend._receive_batches)
            else:
                proposals = events.wait("file_proposal")
                result["phase"] = "offer"
                require("one_complete_proposal", len(proposals) == 1)
                offer = proposals[0]
                displayed = offer.get("files", [{"name": offer["name"], "size": offer["size"]}])
                require("exact_reviewed_list", displayed == [
                    {"name": name, "size": len(data)} for name, data in fixtures])
                require("no_publication_before_accept", output_files(target) == before)
                result["phase"] = "transition"
                if case.scenario == "reader-ended":
                    sender.close_control()
                    require("reader_stopped", not sender.worker.thread.is_alive())
                    require("pairing_preserved", backend._is_confirmed(sender.device_id))
                elif case.scenario == "same-settings":
                    require("same_settings_returned", backend.configure_receive(**settings) == configured)
                elif case.scenario == "unpaired":
                    sender.send_packet(kde.network_packet("kdeconnect.pair", {"pair": False}))
                    wait_until(lambda: not backend._is_confirmed(sender.device_id), "unpair_not_processed")
                elif case.scenario == "receive-disabled":
                    backend.configure_receive()
                elif case.scenario == "certificate-changed":
                    replace_fixture_certificate(kde, backend, sender, root)
                elif case.scenario == "expired":
                    clock_offset[0] += kde.RECEIVE_PROPOSAL_SECONDS + 1
                    backend._expire_state(backend.clock())
                elif case.scenario == "later-file":
                    sender.send_file(LATER[0], LATER[1], 1, len(LATER[1]), packet_id=1)
                    if backend._transfer_thread is not None:
                        transfer_threads.add(backend._transfer_thread)
                    later = events.wait("file_proposal", 2)[1]
                    require("separate_later_offer", later["id"] != offer["id"])

                result["phase"] = "accept"
                accepted = None
                result["accept_calls"] += 1
                try:
                    accepted = backend.accept_receive(offer["id"],
                        str(selected) if case.destination == "selected" else None)
                except (kde.ProtocolError, OSError, ValueError) as error:
                    result["accept_error_class"] = type(error).__name__

                positive = case.scenario in POSITIVE or case.scenario == "later-file"
                actual = output_files(target)
                result["output_files"] = actual
                check("accept_result", (accepted is not None) == positive)
                check("exact_destination_bytes", actual == (expected if positive else before))
                check("existing_original_preserved", (target / FIXTURES[0][0]).read_bytes() == EXISTING)
                check("no_wrong_destination", output_files(other) == {})
                ready = events.values("file_ready")
                check("exact_ready_events", len(ready) == (case.count if positive else 0))
                if positive and accepted is not None:
                    returned = accepted.get("files", [accepted])
                    check("exact_accept_members", len(returned) == case.count)
                    check("ready_paths_match_output", {Path(item["path"]).name for item in ready} ==
                          set(expected) - set(before))
                    # A second click/late caller must not publish the same offer again.
                    result["replay_accept_calls"] += 1
                    try:
                        backend.accept_receive(offer["id"],
                            str(selected) if case.destination == "selected" else None)
                    except kde.ProtocolError:
                        check("replay_rejected", True)
                    else:
                        check("replay_rejected", False)
                    check("no_duplicate_output", output_files(target) == expected and
                          len(events.values("file_ready")) == case.count)
                if case.scenario == "later-file":
                    check("later_file_not_published", not (target / LATER[0]).exists())
                    check("later_offer_still_pending", later["id"] in backend._receive_pending)
                    backend.reject_receive(later["id"])
                check("exact_proposal_count", len(events.values("file_proposal")) ==
                      (2 if case.scenario == "later-file" else 1))

            result["phase"] = "postconditions"
            check("receive_slots_released", backend._receive_slots == 0)
            check("no_remaining_offers", not backend._receive_pending and not backend._receive_inflight)
            check("staging_clean", not list((download / STAGING).iterdir()))
            result["status"] = "PASS" if all(result["checks"].values()) else "FAIL"
        except ProbeBlocked as error:
            result.update(status="BLOCKED", reason=str(error))
        except CheckFailed as error:
            result.update(status="FAIL", reason=str(error))
        except Exception as error:
            # Do not expose paths/keys/payloads via arbitrary exception strings.
            result.update(status="ERROR", error_class=type(error).__name__)
        finally:
            result["events"] = events.counts()
            result["control_mutual_tls"] = bool(sender and sender.control_authenticated)
            result["payload_tls_transfers"] = sender.payload_transfers if sender else 0
            cleanup_errors = []
            for owner in (backend, sender.phone if sender else None):
                if owner is not None and owner._transfer_thread is not None:
                    transfer_threads.add(owner._transfer_thread)
            for resource in (sender, backend):
                if resource is not None:
                    try:
                        resource.close() if resource is sender else resource.stop()
                    except Exception as error:
                        cleanup_errors.append(type(error).__name__)
            if any(thread.is_alive() for thread in transfer_threads):
                cleanup_errors.append("TransferThreadStillRunning")
            if cleanup_errors:
                result.update(status="ERROR", cleanup_error_classes=cleanup_errors)
            result["cleanup_complete"] = not cleanup_errors
    result["elapsed_seconds"] = round(time.monotonic() - started, 4)
    return result


def summarize(results):
    counts = dict(Counter(result["status"] for result in results))
    if not results or set(counts) - {"PASS", "FAIL"}:
        return "BLOCKED", 2, counts
    if counts.get("FAIL", 0):
        return "FAIL", 1, counts
    return "PASS", 0, counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-bin", type=Path, default=Path(__file__).resolve().parents[1] / "bin",
                        help="Exact checkout or extracted package module directory; no installation.")
    parser.add_argument("--scenario", action="append", choices=SCENARIOS,
                        help="Repeat to select cases; default is the complete matrix.")
    parser.add_argument("--report", type=Path, required=True, help="New JSON report file (never overwritten).")
    args = parser.parse_args(argv)
    if args.report.exists():
        parser.error("report already exists; choose a fresh filename")
    sys.dont_write_bytecode = True
    results = []
    report = {"schema": 1, "issues": [756, 916], "scope": "linux-backend-loopback-tls",
              "utc": datetime.now(timezone.utc).isoformat(),
              "limits": {"phone_app": False, "installed_package": False, "gtk_chooser": False,
                         "notification_ui": False, "pairing_setup": "synthetic private fixture",
                         "destination_choice": "explicit backend argument",
                         "certificate_change": "synthetic private pairing-store replacement"},
              "python": platform.python_version(), "platform": platform.system(),
              "fixture_files": [{"name": name, **witness(data)} for name, data in FIXTURES],
              "cases": results}
    try:
        source_bin = args.source_bin.resolve(strict=True)
        kde = load_product(source_bin)
        before = loaded_sources(source_bin)
        report["source"] = {"git_head": git_revision(source_bin), "modules_sha256": before}
        report["probe_sha256"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (Path(__file__).resolve(), Path(__file__).with_name("kde_receive_probe_transport.py"))}
        report["dependencies"] = {name: importlib.metadata.version(name)
                                  for name in ("cryptography", "pyOpenSSL")}
        for case in cases_for(args.scenario or SCENARIOS):
            result = run_case(kde, case)
            results.append(result)
            failed = [name for name, passed in result["checks"].items() if not passed]
            print(f"{result['status']:7} {case.id}" + (" : " + ", ".join(failed) if failed else ""), flush=True)
        report["source"]["unchanged_during_probe"] = before == loaded_sources(source_bin)
        if not report["source"]["unchanged_during_probe"]:
            raise ProbeBlocked("product_sources_changed_during_probe")
        status, code, counts = summarize(results)
    except Exception as error:
        status, code, counts = "BLOCKED", 2, dict(Counter(row["status"] for row in results))
        report["probe_error_class"] = type(error).__name__
        if isinstance(error, ProbeBlocked):
            report["probe_error"] = str(error)
    report.update(status=status, exit_code=code, counts=counts)
    # New evidence only: never replace an older result with a partial rerun.
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")
    print(f"{status}: {counts}; report={args.report}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
