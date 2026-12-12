"""Synthetic controls for the read-only inventory; no native-provider claim."""
import contextlib
import io
import json
import subprocess
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import eds_provider_inventory as inventory


class Source:
    def __init__(self, uid, extension="calendar", enabled=True, config_writable=True):
        self.uid, self.extension, self.enabled = uid, extension, enabled
        self.config_writable = config_writable

    def get_uid(self):
        return self.uid

    def get_display_name(self):
        return "Private account " + self.uid

    def get_extension(self, extension):
        if extension != self.extension:
            raise AssertionError("wrong resource extension")
        return SimpleNamespace(get_backend_name=lambda: "local")

    def has_extension(self, extension):
        return extension == self.extension

    def get_writable(self):
        return self.config_writable


class Registry:
    def __init__(self, sources):
        self.sources = sources
        self.calls = []

    def list_sources(self, extension):
        self.calls.append(("list", extension))
        return [source for source in self.sources if source.extension == extension]

    def check_enabled(self, source):
        self.calls.append(("enabled", source.uid))
        return source.enabled

    def ref_source(self, uid):
        self.calls.append(("ref", uid))
        return next((source for source in self.sources if source.uid == uid), None)


class Item:
    def __init__(self, text="BEGIN:VEVENT\r\nUID:private\r\nEND:VEVENT\r\n", broken=False):
        self.text, self.broken = text, broken

    def as_ical_string(self):
        if self.broken:
            raise RuntimeError("Private calendar secret")
        return self.text

    def to_string(self, fmt):
        assert fmt == "VCARD_30"
        return self.as_ical_string()


class Client:
    def __init__(self, source):
        self.source = source
        self.readonly, self.online, self.refresh_supported = False, True, True
        self.result = (True, [Item()])
        self.calls = []
        self.refresh_ack = True
        self.read_hook = None

    def get_source(self):
        return self.source

    def is_online(self):
        return self.online

    def is_readonly(self):
        return self.readonly

    def check_refresh_supported(self):
        return self.refresh_supported

    def refresh_sync(self, cancel):
        self.calls.append("refresh")
        return self.refresh_ack

    def get_object_list_sync(self, query, cancel):
        assert query == "#t"
        self.calls.append("calendar-read")
        if self.read_hook:
            self.read_hook()
        return self.result

    def get_contacts_sync(self, query, cancel):
        assert query == '(contains "x-evolution-any-field" "")'
        self.calls.append("addressbook-read")
        return self.result


class Cancellable:
    def __init__(self):
        self.event = threading.Event()

    def cancel(self):
        self.event.set()

    def is_cancelled(self):
        return self.event.is_set()


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.calendar = Source("private-calendar")
        self.book = Source("private-book", "addressbook")
        self.disabled = Source("disabled-calendar", enabled=False)
        self.registry = Registry([self.calendar, self.book, self.disabled])
        self.clients = {source.uid: Client(source) for source in self.registry.sources}
        self.connections = []

        def calendar_connect(source, source_type, wait, cancel):
            self.assertEqual(source_type, "EVENTS")
            self.assertGreaterEqual(wait, 1)
            self.connections.append(("calendar", source.uid))
            return self.clients[source.uid]

        def book_connect(source, wait, cancel):
            self.connections.append(("addressbook", source.uid))
            return self.clients[source.uid]

        self.api = SimpleNamespace(
            ES=SimpleNamespace(SOURCE_EXTENSION_CALENDAR="calendar",
                SOURCE_EXTENSION_ADDRESS_BOOK="addressbook",
                SourceRegistry=SimpleNamespace(new_sync=lambda cancel: self.registry)),
            ECal=SimpleNamespace(Client=SimpleNamespace(connect_sync=calendar_connect),
                                 ClientSourceType=SimpleNamespace(EVENTS="EVENTS")),
            EBook=SimpleNamespace(BookClient=SimpleNamespace(connect_sync=book_connect)),
            EBookContacts=SimpleNamespace(VCardFormat=SimpleNamespace(VCARD_30="VCARD_30")),
            Gio=SimpleNamespace(Cancellable=Cancellable), versions={"test_double": True})

    def run_inventory(self, **kwargs):
        return inventory.inventory(self.api, **kwargs)

    def selected(self, **kwargs):
        return self.run_inventory(source_uid=self.calendar.uid, **kwargs)

    def test_default_discovery_does_not_open_any_provider(self):
        report = self.run_inventory()
        self.assertEqual(report["status"], "ok")
        self.assertEqual(len(report["sources"]), 3)
        self.assertFalse(self.connections)
        self.assertNotIn("selected", report)
        self.assertTrue(report["discovery_complete"])

    def test_default_report_does_not_contain_private_identifiers_or_names(self):
        serialized = json.dumps(self.run_inventory())
        self.assertNotIn(self.calendar.uid, serialized)
        self.assertNotIn(self.book.uid, serialized)
        self.assertNotIn("Private account", serialized)
        self.assertIn(inventory.identifier_digest(self.calendar.uid), serialized)

    def test_identifiers_are_available_only_by_explicit_opt_in(self):
        report = self.run_inventory(include_identifiers=True)
        entry = next(item for item in report["sources"] if item["uid"] == self.calendar.uid)
        self.assertEqual(entry["name"], "Private account " + self.calendar.uid)

    def test_disabled_source_is_reported_but_not_opened(self):
        report = self.run_inventory(source_uid=self.disabled.uid)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["error"]["code"], "selected_source_disabled")
        self.assertFalse(self.connections)

    def test_unknown_selection_never_falls_back_to_first_calendar(self):
        report = self.run_inventory(source_uid="not-offered")
        self.assertEqual(report["error"]["code"], "selected_source_not_offered")
        self.assertEqual(inventory.exit_code(report), 2)
        self.assertFalse(self.connections)

    def test_explicit_empty_selection_never_becomes_discovery_success(self):
        for uid in ("", " ", "\t"):
            with self.subTest(uid=uid):
                report = self.run_inventory(source_uid=uid)
                self.assertEqual(report["error"]["code"], "selected_source_invalid")
                self.assertEqual(inventory.exit_code(report), 2)
        self.assertFalse(self.registry.calls)
        self.assertFalse(self.connections)

    def test_calendar_selection_cannot_be_substituted_by_addressbook(self):
        report = self.run_inventory(source_uid=self.book.uid, kind="calendar")
        self.assertEqual(report["error"]["code"], "selected_source_not_offered")
        self.assertFalse(self.connections)

    def test_native_client_identity_mismatch_fails(self):
        self.clients[self.calendar.uid].source = self.book
        report = self.selected()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"]["code"], "native_source_mismatch")

    def test_configuration_write_flag_does_not_grant_content_rights(self):
        self.clients[self.calendar.uid].readonly = True
        report = self.selected()
        self.assertEqual(report["status"], "ok")
        self.assertTrue(report["selected"]["configuration_writable"])
        self.assertTrue(report["selected"]["readonly"])
        self.assertFalse(report["write_probe_performed"])
        self.assertFalse(report["selected"]["write_methods_tested"])

    def test_unknown_native_rights_are_blocked(self):
        self.clients[self.calendar.uid].readonly = None
        report = self.selected(read_baseline=True)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["error"]["stage"], "content_rights")
        self.assertFalse(self.clients[self.calendar.uid].calls)
        self.assertNotIn("baseline", report["selected"])

    def test_offline_client_does_not_certify_cached_snapshot(self):
        self.clients[self.calendar.uid].online = False
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "selected_source_offline")
        self.assertFalse(self.clients[self.calendar.uid].calls)

    def test_no_baseline_without_explicit_request(self):
        report = self.selected()
        self.assertEqual(report["status"], "ok")
        self.assertFalse(self.clients[self.calendar.uid].calls)
        self.assertNotIn("baseline", report["selected"])

    def test_baseline_requires_explicit_source(self):
        report = self.run_inventory(read_baseline=True)
        self.assertEqual(report["error"]["code"], "explicit_source_required")
        self.assertFalse(self.registry.calls)

    def test_complete_native_baseline_exports_only_count_and_digest(self):
        report = self.selected(read_baseline=True)
        self.assertEqual(report["status"], "ok")
        baseline = report["selected"]["baseline"]
        self.assertEqual(baseline["count"], 1)
        self.assertEqual(len(baseline["sha256"]), 64)
        self.assertFalse(baseline["content_included"])
        self.assertFalse(baseline["server_completeness_verified"])
        self.assertNotIn("BEGIN:VEVENT", json.dumps(report))
        self.assertEqual(self.connections, [("calendar", self.calendar.uid)])

    def test_negative_native_ack_is_not_an_empty_baseline(self):
        self.clients[self.calendar.uid].result = (False, [])
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "incomplete_native_response")
        self.assertEqual(inventory.exit_code(report), 1)
        self.assertNotIn("baseline", report["selected"])

    def test_unknown_native_response_is_not_an_empty_baseline(self):
        self.clients[self.calendar.uid].result = None
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "incomplete_native_response")
        self.assertNotIn("baseline", report["selected"])

    def test_partial_serialization_fails_without_content_or_exception_leak(self):
        self.clients[self.calendar.uid].result = (True, [Item(), Item(broken=True)])
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "incomplete_native_serialization")
        self.assertNotIn("baseline", report["selected"])
        self.assertNotIn("Private calendar secret", json.dumps(report))

    def test_genuine_empty_snapshot_is_distinct_from_failed_read(self):
        self.clients[self.calendar.uid].result = (True, [])
        report = self.selected(read_baseline=True)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["selected"]["baseline"]["count"], 0)

    def test_snapshot_digest_is_order_independent_and_preserves_duplicates(self):
        first, second = Item("first"), Item("second")
        serialize = lambda item: item.as_ical_string()
        a = inventory.explicit_snapshot((True, [first, second]), serialize)
        b = inventory.explicit_snapshot((True, [second, first]), serialize)
        c = inventory.explicit_snapshot((True, [first, second, first]), serialize)
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertNotEqual(a["sha256"], c["sha256"])
        self.assertEqual(c["count"], 3)

    def test_source_disabling_during_read_rejects_complete_baseline(self):
        self.clients[self.calendar.uid].read_hook = lambda: setattr(self.calendar, "enabled", False)
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "selected_source_disabled")
        self.assertNotIn("baseline", report["selected"])

    def test_source_disappearance_during_read_rejects_complete_baseline(self):
        self.clients[self.calendar.uid].read_hook = lambda: self.registry.sources.remove(self.calendar)
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "selected_source_changed")
        self.assertNotIn("baseline", report["selected"])

    def test_disconnect_during_read_rejects_complete_baseline(self):
        client = self.clients[self.calendar.uid]
        client.read_hook = lambda: setattr(client, "online", False)
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "selected_source_offline")
        self.assertNotIn("baseline", report["selected"])

    def test_rights_change_during_read_rejects_stale_capability_report(self):
        client = self.clients[self.calendar.uid]
        client.read_hook = lambda: setattr(client, "readonly", True)
        report = self.selected(read_baseline=True)
        self.assertEqual(report["error"]["code"], "content_rights_changed")
        self.assertNotIn("baseline", report["selected"])

    def test_refresh_ack_is_not_server_completion(self):
        report = self.selected(read_baseline=True, refresh=True)
        self.assertEqual(report["status"], "ok")
        self.assertTrue(report["selected"]["refresh_request_accepted"])
        self.assertFalse(report["selected"]["refresh_completion_verified"])
        self.assertFalse(report["server_readback_verified"])
        self.assertFalse(report["provider_acceptance"])
        self.assertEqual(self.clients[self.calendar.uid].calls, ["refresh", "calendar-read"])

    def test_unsupported_refresh_is_blocked_without_call(self):
        self.clients[self.calendar.uid].refresh_supported = False
        report = self.selected(refresh=True)
        self.assertEqual(report["error"]["code"], "refresh_unsupported")
        self.assertFalse(self.clients[self.calendar.uid].calls)

    def test_negative_refresh_ack_prevents_baseline_claim(self):
        self.clients[self.calendar.uid].refresh_ack = False
        report = self.selected(read_baseline=True, refresh=True)
        self.assertEqual(report["error"]["code"], "refresh_not_acknowledged")
        self.assertEqual(self.clients[self.calendar.uid].calls, ["refresh"])
        self.assertNotIn("baseline", report["selected"])

    def test_native_addressbook_selection_reads_only_selected_book(self):
        self.clients[self.book.uid].result = (True, [Item("BEGIN:VCARD\r\nFN:Private\r\nEND:VCARD")])
        report = self.run_inventory(source_uid=self.book.uid, kind="addressbook", read_baseline=True)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["selected"]["baseline"]["count"], 1)
        self.assertEqual(self.connections, [("addressbook", self.book.uid)])
        self.assertNotIn("BEGIN:VCARD", json.dumps(report))

    def test_missing_optional_book_bindings_preserve_discovery_but_block_connect(self):
        self.api.EBook = None
        report = self.run_inventory()
        self.assertEqual(report["status"], "ok")
        self.assertTrue(any(source["kind"] == "addressbook" for source in report["sources"]))
        report = self.run_inventory(source_uid=self.book.uid, kind="addressbook")
        self.assertEqual(report["error"]["code"], "addressbook_bindings_missing")
        self.assertFalse(self.connections)

    def test_duplicate_source_identity_fails_discovery(self):
        self.registry.sources.append(self.calendar)
        report = self.run_inventory()
        self.assertEqual(report["error"]["code"], "duplicate_source_identity")
        self.assertNotIn("discovery_complete", report)

    def test_registry_failure_has_no_private_error_text(self):
        def fail(_cancel):
            raise RuntimeError("Credentials for private@example.test failed")
        self.api.ES.SourceRegistry.new_sync = fail
        report = self.run_inventory()
        self.assertEqual(report["status"], "blocked")
        self.assertNotIn("private@example.test", json.dumps(report))
        self.assertNotIn("discovery_complete", report)

    def test_cancellable_timeout_is_not_returned_as_success(self):
        calls = inventory.NativeCalls(self.api.Gio, 0.02)
        observed = []

        def wait_for_cancel(cancel):
            observed.append(cancel)
            self.assertTrue(cancel.event.wait(1))
            return True

        with self.assertRaises(inventory.InventoryError) as raised:
            calls.call(wait_for_cancel, "test")
        self.assertEqual(raised.exception.code, "native_operation_timeout")
        self.assertTrue(observed[0].is_cancelled())

    def test_worker_missing_dependencies_are_blocked(self):
        args = inventory.options([])
        with patch.object(inventory, "load_native", side_effect=inventory.InventoryError(
                "native_dependencies_missing", "load", True)):
            report = inventory.execute_worker(args)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(inventory.exit_code(report), 2)

    def test_outer_deadline_terminates_uncooperative_worker(self):
        with patch.object(inventory.subprocess, "run", side_effect=subprocess.TimeoutExpired("native", 1)):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                code = inventory.main([])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(report["error"]["code"], "native_process_timeout")

    def test_native_worker_stderr_is_not_exported(self):
        process = SimpleNamespace(returncode=1, stdout="", stderr="private@example.test")
        with patch.object(inventory.subprocess, "run", return_value=process):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                code = inventory.main([])
        self.assertEqual(code, 1)
        self.assertNotIn("private@example.test", output.getvalue())


if __name__ == "__main__":
    unittest.main()
