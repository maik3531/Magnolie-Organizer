#!/usr/bin/env python3
"""Read installed EDS capabilities without creating sources or writing content.

Refs #156. This is diagnostic evidence, not provider/server acceptance. A native
baseline is the complete *client response*; it can still be an EDS cache. The
default inventory never opens a calendar or address book. Identifiers, names,
and content are omitted unless the corresponding explicit option permits them.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import threading
from types import SimpleNamespace


SCHEMA = "magnolie-eds-provider-inventory-v1"
WORKER_MARKER = "MAGNOLIE_EDS_INVENTORY_JSON="


class InventoryError(Exception):
    def __init__(self, code, stage, blocked=False):
        super().__init__(code)
        self.code, self.stage, self.blocked = code, stage, blocked


def identifier_digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_report():
    return {"schema": SCHEMA, "status": "ok", "sources": [],
            "probe_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "write_probe_performed": False, "source_mutations_performed": False,
            "authentication_ui_requested": False,
            "provider_acceptance": False, "server_readback_verified": False}


def report_error(report, error):
    report.update(status="blocked" if error.blocked else "failed",
                  error={"code": error.code, "stage": error.stage})
    return report


def load_native():
    try:
        import gi
        gi.require_version("EDataServer", "1.2")
        gi.require_version("ECal", "2.0")
        from gi.repository import EDataServer, ECal, Gio
    except (ImportError, ValueError):
        raise InventoryError("native_dependencies_missing", "load", True) from None
    book = contacts = None
    try:
        gi.require_version("EBook", "1.2")
        gi.require_version("EBookContacts", "1.2")
        from gi.repository import EBook, EBookContacts
        book, contacts = EBook, EBookContacts
    except (ImportError, ValueError):
        pass
    return SimpleNamespace(ES=EDataServer, ECal=ECal, EBook=book,
                           EBookContacts=contacts, Gio=Gio,
                           versions={"pygobject": gi.__version__, "ecal_api": "2.0",
                                     "edataserver_api": "1.2",
                                     "ebook_api": "1.2" if book is not None else None})


class NativeCalls:
    """Cancel each native operation; the CLI adds an outer process deadline."""
    def __init__(self, gio, timeout):
        self.gio, self.timeout = gio, timeout

    def call(self, operation, stage, blocked=False):
        cancel = self.gio.Cancellable()
        expired = threading.Event()

        def abort():
            expired.set()
            cancel.cancel()

        timer = threading.Timer(self.timeout, abort)
        timer.daemon = True
        timer.start()
        try:
            result = operation(cancel)
            if expired.is_set() or cancel.is_cancelled():
                raise InventoryError("native_operation_timeout", stage, True)
            return result
        except InventoryError:
            raise
        except Exception:
            if expired.is_set() or cancel.is_cancelled():
                raise InventoryError("native_operation_timeout", stage, True) from None
            raise InventoryError("native_operation_failed", stage, blocked) from None
        finally:
            timer.cancel()


def strict_flag(operation, stage):
    try:
        value = operation()
    except Exception:
        raise InventoryError("native_state_unavailable", stage, True) from None
    if value is not True and value is not False:
        raise InventoryError("native_state_unknown", stage, True)
    return value


def describe_source(registry, source, kind, extension, include_identifiers):
    try:
        uid = source.get_uid()
        if not isinstance(uid, str) or not uid:
            raise InventoryError("source_identity_missing", "discovery", True)
        backend = source.get_extension(extension).get_backend_name()
        descriptor = {"kind": kind, "uid_sha256": identifier_digest(uid),
                      "enabled": strict_flag(lambda: registry.check_enabled(source),
                                             "source_enabled"),
                      "configuration_writable": strict_flag(source.get_writable,
                                                            "source_configuration")}
        if isinstance(backend, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", backend):
            descriptor["backend"] = backend
        elif isinstance(backend, str) and backend:
            descriptor["backend_sha256"] = identifier_digest(backend)
        else:
            descriptor["backend"] = None
        if include_identifiers:
            descriptor.update(uid=uid, name=source.get_display_name())
        return uid, descriptor
    except InventoryError:
        raise
    except Exception:
        raise InventoryError("source_metadata_unavailable", "discovery", True) from None


def explicit_snapshot(result, serialize):
    """No failed/unknown return or dropped serialization becomes an empty list."""
    if not isinstance(result, tuple) or len(result) != 2 or result[0] is not True:
        raise InventoryError("incomplete_native_response", "baseline")
    items = [] if result[1] is None else result[1]
    if not isinstance(items, (list, tuple)):
        raise InventoryError("invalid_native_response", "baseline")
    hashes = []
    for item in items:
        try:
            text = serialize(item)
            if not isinstance(text, str) or not text.strip():
                raise ValueError("empty serialization")
            hashes.append(hashlib.sha256(text.encode("utf-8")).digest())
        except Exception:
            raise InventoryError("incomplete_native_serialization", "baseline") from None
    # Sorting fixed-size item digests is stable across provider list order and
    # preserves duplicate entries; no content or event/contact UID is emitted.
    digest = hashlib.sha256(b"".join(sorted(hashes))).hexdigest()
    return {"status": "complete_native_snapshot", "scope": "eds_client_response",
            "count": len(items),
            "sha256": digest, "content_included": False,
            "server_completeness_verified": False}


def inspect_selected(api, registry, selection, uid, kind, read_baseline,
                     refresh, calls, timeout):
    # Re-resolve the exact UID and its extension. Never substitute another
    # source after the user chose it, even when the source disappeared.
    extension = (api.ES.SOURCE_EXTENSION_CALENDAR if kind == "calendar"
                 else api.ES.SOURCE_EXTENSION_ADDRESS_BOOK)
    source = registry.ref_source(uid)
    if source is None or source.get_uid() != uid or not source.has_extension(extension):
        raise InventoryError("selected_source_missing", "selection", True)
    if not strict_flag(lambda: registry.check_enabled(source), "source_enabled"):
        raise InventoryError("selected_source_disabled", "selection", True)
    if kind == "addressbook" and api.EBook is None:
        raise InventoryError("addressbook_bindings_missing", "connect", True)
    wait_seconds = min(5, max(1, int(timeout)))
    if kind == "calendar":
        client = calls.call(lambda cancel: api.ECal.Client.connect_sync(
            source, api.ECal.ClientSourceType.EVENTS, wait_seconds, cancel),
            "connect", blocked=True)
    else:
        client = calls.call(lambda cancel: api.EBook.BookClient.connect_sync(
            source, wait_seconds, cancel), "connect", blocked=True)
    if client is None:
        raise InventoryError("native_client_missing", "connect", True)
    actual = client.get_source()
    if actual is None or actual.get_uid() != uid:
        raise InventoryError("native_source_mismatch", "connect")
    selection["online"] = strict_flag(client.is_online, "online")
    selection["readonly"] = strict_flag(client.is_readonly, "content_rights")
    selection["refresh_supported"] = strict_flag(client.check_refresh_supported, "refresh_capability")
    selection.update(refresh_requested=False, refresh_request_accepted=False,
                     refresh_completion_verified=False, write_methods_tested=False)
    if not selection["online"]:
        raise InventoryError("selected_source_offline", "online", True)
    if refresh:
        if not selection["refresh_supported"]:
            raise InventoryError("refresh_unsupported", "refresh", True)
        selection["refresh_requested"] = True
        ack = calls.call(client.refresh_sync, "refresh")
        if ack is not True:
            raise InventoryError("refresh_not_acknowledged", "refresh")
        selection["refresh_request_accepted"] = True
    if read_baseline:
        if kind == "calendar":
            result = calls.call(lambda cancel: client.get_object_list_sync("#t", cancel), "baseline")
            baseline = explicit_snapshot(result, lambda item: item.as_ical_string())
        else:
            result = calls.call(lambda cancel: client.get_contacts_sync(
                '(contains "x-evolution-any-field" "")', cancel), "baseline")
            try:
                fmt = api.EBookContacts.VCardFormat.VCARD_30
            except AttributeError:
                raise InventoryError("vcard_serialization_unavailable", "baseline", True) from None
            baseline = explicit_snapshot(result, lambda item: item.to_string(fmt))
        # A complete read cannot certify a now disabled, replaced or offline
        # source. Publish the baseline only after those postconditions hold.
        current = registry.ref_source(uid)
        if current is None or current.get_uid() != uid or not current.has_extension(extension):
            raise InventoryError("selected_source_changed", "baseline", True)
        if not strict_flag(lambda: registry.check_enabled(current), "source_enabled"):
            raise InventoryError("selected_source_disabled", "baseline", True)
        if not strict_flag(client.is_online, "online"):
            raise InventoryError("selected_source_offline", "baseline", True)
        if strict_flag(client.is_readonly, "content_rights") != selection["readonly"]:
            raise InventoryError("content_rights_changed", "baseline", True)
        selection["baseline"] = baseline


def inventory(api, *, source_uid=None, kind="calendar", read_baseline=False,
              refresh=False, include_identifiers=False, timeout=10.0, calls=None):
    report = new_report()
    report["native_versions"] = api.versions
    report["addressbook_bindings_available"] = api.EBook is not None
    calls = calls or NativeCalls(api.Gio, timeout)
    try:
        if source_uid is not None and (not isinstance(source_uid, str) or not source_uid.strip()):
            raise InventoryError("selected_source_invalid", "selection", True)
        if (read_baseline or refresh) and not source_uid:
            raise InventoryError("explicit_source_required", "selection", True)
        registry = calls.call(api.ES.SourceRegistry.new_sync, "registry", blocked=True)
        by_key = {}
        for resource_kind, extension in (("calendar", api.ES.SOURCE_EXTENSION_CALENDAR),
                                         ("addressbook", api.ES.SOURCE_EXTENSION_ADDRESS_BOOK)):
            sources = registry.list_sources(extension)
            if not isinstance(sources, (list, tuple)):
                raise InventoryError("discovery_response_unknown", "discovery", True)
            for source in sources:
                uid, descriptor = describe_source(registry, source, resource_kind,
                                                  extension, include_identifiers)
                if (resource_kind, uid) in by_key:
                    raise InventoryError("duplicate_source_identity", "discovery")
                by_key[resource_kind, uid] = descriptor
                report["sources"].append(descriptor)
        report["sources"].sort(key=lambda source: (source["kind"], source["uid_sha256"]))
        report["discovery_complete"] = True
        if source_uid:
            found = by_key.get((kind, source_uid))
            if found is None:
                raise InventoryError("selected_source_not_offered", "selection", True)
            report["selected"] = dict(found)
            inspect_selected(api, registry, report["selected"], source_uid, kind,
                             read_baseline, refresh, calls, timeout)
    except InventoryError as error:
        report_error(report, error)
    except Exception:
        # Native exception strings often contain account names, server URLs or
        # local cache paths. Keep them out of exportable evidence.
        report_error(report, InventoryError("native_inventory_failed", "inventory"))
    return report


def exit_code(report):
    return {"ok": 0, "blocked": 2, "failed": 1}[report["status"]]


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-uid", help="Open exactly this existing native UID")
    parser.add_argument("--kind", choices=("calendar", "addressbook"), default="calendar")
    parser.add_argument("--read-baseline", action="store_true", help="Read all selected-source items; export only count/hash")
    parser.add_argument("--refresh", action="store_true", help="Request refresh, without claiming server completion")
    parser.add_argument("--include-source-identifiers", action="store_true", help="Include private UIDs/names for local source selection")
    parser.add_argument("--timeout", type=float, default=10.0, help="Native operation timeout in seconds (0.05–60)")
    parser.add_argument("--output", type=Path, help="Write the same evidence JSON to this file")
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or not 0.05 <= args.timeout <= 60:
        parser.error("--timeout must be between 0.05 and 60 seconds")
    if args.source_uid is not None and not args.source_uid.strip():
        parser.error("--source-uid must not be empty")
    if (args.read_baseline or args.refresh) and not args.source_uid:
        parser.error("--read-baseline and --refresh require --source-uid")
    return args


def execute_worker(args):
    try:
        api = load_native()
    except InventoryError as error:
        return report_error(new_report(), error)
    return inventory(api, source_uid=args.source_uid, kind=args.kind,
                     read_baseline=args.read_baseline, refresh=args.refresh,
                     include_identifiers=args.include_source_identifiers, timeout=args.timeout)


def main(argv=None):
    args = options(sys.argv[1:] if argv is None else argv)
    if args._worker:
        report = execute_worker(args)
        print(WORKER_MARKER + json.dumps(report, ensure_ascii=False, sort_keys=True))
        return exit_code(report)
    # Keep a stuck native service bounded even if it ignores GCancellable.
    command = [sys.executable, str(Path(__file__).resolve()), "--_worker",
               "--kind", args.kind, "--timeout", str(args.timeout)]
    if args.source_uid is not None:
        command.extend(("--source-uid", args.source_uid))
    for enabled, flag in ((args.read_baseline, "--read-baseline"),
                          (args.refresh, "--refresh"),
                          (args.include_source_identifiers, "--include-source-identifiers")):
        if enabled:
            command.append(flag)
    try:
        process = subprocess.run(command, capture_output=True, text=True,
                                 timeout=4 * args.timeout + 5, check=False)
        lines = [line[len(WORKER_MARKER):] for line in process.stdout.splitlines()
                 if line.startswith(WORKER_MARKER)]
        if len(lines) != 1:
            raise ValueError("invalid worker report")
        report = json.loads(lines[0])
        if report.get("schema") != SCHEMA or process.returncode != exit_code(report):
            raise ValueError("inconsistent worker result")
    except subprocess.TimeoutExpired:
        report = report_error(new_report(), InventoryError("native_process_timeout", "worker", True))
    except (OSError, ValueError, KeyError, TypeError):
        report = report_error(new_report(), InventoryError("native_worker_failed", "worker"))
    serialized = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.output is not None:
        try:
            args.output.write_text(serialized, encoding="utf-8")
        except OSError:
            report_error(report, InventoryError("evidence_write_failed", "output"))
            serialized = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    print(serialized, end="")
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
