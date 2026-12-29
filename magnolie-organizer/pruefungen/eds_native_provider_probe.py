#!/usr/bin/env python3
"""Issue #156: actual local EDS providers, product wrappers and regular sync.

Run through run_eds_native_provider.py. The runner must establish a fresh
HOME/XDG environment BEFORE starting this process's private dbus-run-session.
Only sources created by this probe are changed. This does not verify a cloud
account, the provider's remote server, a package, or the graphical save path.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
import uuid


CASE_NAMES = (
    "native_source_discovery",
    "source_rights_are_content_rights",
    "complete_native_baselines",
    "native_create_and_disk_readback",
    "native_modify_and_new_client_readback",
    "native_delete_and_typed_absence",
    "native_refresh_contract",
    "regular_sync_create",
    "regular_sync_modify",
    "regular_sync_expired_delete",
    "regular_sync_anniversary",
    "readonly_native_write_rejections",
    "readonly_sync_create_preserves_identity",
    "readonly_sync_modify_preserves_edit",
    "readonly_sync_delete_preserves_tombstone",
    "inventory_native_discovery",
    "inventory_selected_readonly_baseline",
    "ebook_native_create_and_readback",
    "ebook_native_modify_and_readback",
    "ebook_native_delete_and_absence",
    "untouched_sources_and_cleanup",
)
ENV_DIRS = {
    "HOME": "home", "XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "data",
    "XDG_CACHE_HOME": "cache", "XDG_RUNTIME_DIR": "runtime",
    "XDG_STATE_HOME": "state",
}
PRODUCT = Path(__file__).resolve().parents[1] / "bin" / "magnolie-organizer"


class Blocked(RuntimeError):
    """An absent native prerequisite, never a successful skipped test."""


def require(condition, invariant):
    if not condition:
        raise AssertionError(invariant)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_environment():
    require(os.environ.get("MAGNOLIE_EDS_PROBE_ISOLATED") == "1",
            "isolated_runner_marker_required")
    raw_root = os.environ.get("MAGNOLIE_EDS_PROBE_ROOT", "")
    root = Path(raw_root)
    require(bool(raw_root) and root.is_absolute() and root.resolve() == root,
            "absolute_owned_root_required")
    for path in [root] + [root / value for value in ENV_DIRS.values()]:
        info = path.lstat()
        require(stat.S_ISDIR(info.st_mode) and not path.is_symlink()
                and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
                "private_directory_identity_or_mode_invalid")
    for name, suffix in ENV_DIRS.items():
        require(os.environ.get(name) == str(root / suffix),
                "private_environment_route_invalid")
    require(os.environ.get("GSETTINGS_BACKEND") == "memory",
            "memory_settings_backend_required")
    require(bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS")),
            "private_session_bus_required")
    require(os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") ==
            "unix:path=" + str(root / "runtime" / "no-system-bus"),
            "system_bus_must_be_unavailable")
    require(not (root / "runtime" / "no-system-bus").exists(),
            "unexpected_system_bus_socket")
    require(not (root / "config" / "evolution" / "sources").exists()
            and not (root / "data" / "evolution").exists(),
            "fresh_evolution_profile_required")
    return root


def parent_pid(pid):
    return int(Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()[1])


def validate_bus(Gio, GLib):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    result = bus.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "GetConnectionUnixProcessID", GLib.Variant("(s)", ("org.freedesktop.DBus",)),
        GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
    bus_pid = result.unpack()[0]
    ancestors = set()
    ancestor = os.getpid()
    for _ in range(32):
        if ancestor <= 1:
            break
        command = Path("/proc/%d/cmdline" % ancestor).read_bytes().split(b"\0")[0]
        if Path(os.fsdecode(command)).name == "dbus-run-session":
            ancestors.add(ancestor)
        ancestor = parent_pid(ancestor)
    require(parent_pid(bus_pid) in ancestors, "session_bus_is_not_owned_by_runner")
    activation = dict(part.split(b"=", 1) for part in
                      Path("/proc/%d/environ" % bus_pid).read_bytes().split(b"\0")
                      if b"=" in part)
    for key in (*ENV_DIRS, "GSETTINGS_BACKEND", "DBUS_SYSTEM_BUS_ADDRESS"):
        require(activation.get(key.encode()) == os.environ[key].encode(),
                "bus_started_before_environment_isolation")
    return bus


def load_native():
    try:
        import gi
        gi.require_version("Gio", "2.0")
        gi.require_version("GLib", "2.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("EDataServer", "1.2")
        gi.require_version("ECal", "2.0")
        try:
            gi.require_version("ICalGLib", "3.0")
        except ValueError:
            gi.require_version("ICalGLib", "4.0")
        from gi.repository import ECal, EDataServer, Gio, GLib, ICalGLib
    except (ImportError, ValueError) as error:
        raise Blocked("native_gi_prerequisite_missing") from error
    versions = {"pygobject": gi.__version__, "python": sys.version.split()[0],
                "glib": ".".join(str(getattr(GLib, key)) for key in
                                 ("MAJOR_VERSION", "MINOR_VERSION", "MICRO_VERSION"))}
    for module in (EDataServer, ECal, ICalGLib):
        name = module.__name__.rsplit(".", 1)[-1]
        versions[name] = {"api": gi.get_required_version(name)}
        parts = [getattr(module, key, None) for key in
                 ("MAJOR_VERSION", "MINOR_VERSION", "MICRO_VERSION")]
        if all(isinstance(part, int) for part in parts):
            versions[name]["library"] = ".".join(map(str, parts))
    return ECal, EDataServer, Gio, GLib, ICalGLib, versions


def load_product():
    loader = importlib.machinery.SourceFileLoader("magnolie_eds_native_156", str(PRODUCT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    product = importlib.util.module_from_spec(spec)
    loader.exec_module(product)
    if not product.eds_laden():
        raise Blocked("product_native_bindings_unavailable")
    return product


def disk_events(path):
    """Read the provider's backing file independently of EDS and product parsers.

    The owned fixture has no escaped identifiers, attendees or detached events.
    Unfold iCalendar before comparing its ASCII UID/SUMMARY/RRULE properties.
    """
    text = re.sub(r"\r?\n[ \t]", "", Path(path).read_text(encoding="utf-8"))
    lines = text.splitlines()
    require(len(lines) >= 3 and lines[0] == "BEGIN:VCALENDAR"
            and lines[-1] == "END:VCALENDAR"
            and lines.count("BEGIN:VCALENDAR") == 1
            and lines.count("END:VCALENDAR") == 1,
            "disk_calendar_envelope_incomplete")
    stack = []
    for line in lines:
        if line.startswith("BEGIN:"):
            stack.append(line[6:])
        elif line.startswith("END:"):
            require(bool(stack) and stack.pop() == line[4:],
                    "disk_calendar_component_truncated")
    require(not stack, "disk_calendar_component_truncated")
    events = {}
    blocks = re.findall(r"(?ms)^BEGIN:VEVENT\r?\n(.*?)^END:VEVENT\r?$", text)
    require(len(blocks) == lines.count("BEGIN:VEVENT"),
            "disk_calendar_events_incomplete")
    for block in blocks:
        properties = {}
        for line in block.splitlines():
            name, separator, value = line.partition(":")
            if separator:
                properties.setdefault(name.split(";", 1)[0].upper(), []).append(value)
        uid = properties.get("UID", [])
        require(len(uid) == 1 and uid[0] not in events, "disk_uid_missing_or_duplicated")
        events[uid[0]] = properties
    return events


class NativeProbe:
    def __init__(self, root, report, native, product):
        self.root, self.report, self.product = root, report, product
        self.ECal, self.ES, self.Gio, self.GLib, self.ICal, _versions = native
        self.registry = None
        self.sources = {}
        self.clients = {}
        self.intent_uids = []
        self.paths = {}
        self.before = {}
        self.token = "magnolie-native-156-" + uuid.uuid4().hex
        self.ids = {name: self.token + "-" + name for name in
                    ("write", "readonly", "sentinel", "disabled")}
        self.event_ids = {name: self.token + "-event-" + name for name in
                          ("guard", "delete", "sentinel", "readonly", "direct",
                           "sync", "birthday", "readonly-new")}
        self.old_time = int(time.time() * 1000) - product.GRABSTEIN_SCHONFRIST_MS - 20 * 86400000
        self.book_uid = self.token + "-book"
        self.book_pending = False
        self.direct_uid = None
        self.sync_uid = None
        self.sync_state = None

    def call(self, operation):
        cancel = self.Gio.Cancellable()
        expired = threading.Event()

        def abort():
            expired.set()
            cancel.cancel()

        timer = threading.Timer(10, abort)
        timer.daemon = True
        timer.start()
        try:
            result = operation(cancel)
            if expired.is_set() or cancel.is_cancelled():
                raise TimeoutError("native_operation_timeout")
            return result
        finally:
            timer.cancel()

    def wait(self, condition, invariant, timeout=10):
        deadline = time.monotonic() + timeout
        context = self.GLib.MainContext.default()
        while True:
            while context.pending():
                context.iteration(False)
            value = condition()
            if value:
                return value
            require(time.monotonic() < deadline, invariant)
            time.sleep(0.05)

    def wire(self, uid, title, timestamp=None):
        stamp = datetime.fromtimestamp((timestamp or self.old_time) / 1000,
                                       timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return "\r\n".join(("BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:" + stamp,
            "LAST-MODIFIED:" + stamp, "DTSTART:20300517T100000Z",
            "DTEND:20300517T103000Z", "SUMMARY:" + title,
            "DESCRIPTION:Owned Magnolie issue 156 native fixture",
            "END:VEVENT", ""))

    def create_sources(self):
        try:
            self.registry = self.call(lambda cancel: self.ES.SourceRegistry.new_sync(cancel))
        except self.GLib.Error as error:
            raise Blocked("native_source_registry_unavailable") from error
        require(not any(source.get_uid().startswith(self.token) for source in
                        self.registry.list_sources(None)), "fixture_source_collision")
        entries = {
            "write": [("guard", "Owned write guard"), ("delete", "Owned expired deletion")],
            "readonly": [("readonly", "Owned readonly baseline")],
            "sentinel": [("sentinel", "Owned unselected sentinel")],
            "disabled": [],
        }
        for name, events in entries.items():
            path = self.root / (name + ".ics")
            text = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Magnolie//Native156//EN\r\n"
            text += "".join(self.wire(self.event_ids[key], title) for key, title in events)
            text += "END:VCALENDAR\r\n"
            with path.open("x", encoding="utf-8", newline="") as stream:
                stream.write(text)
            path.chmod(0o600)
            self.paths[name] = path
            source = self.ES.Source.new_with_uid(self.ids[name], None)
            source.set_parent("local-stub")
            source.set_enabled(name != "disabled")
            source.set_display_name("Owned Magnolie 156 " + name)
            source.get_extension(self.ES.SOURCE_EXTENSION_CALENDAR).set_backend_name("local")
            extension = source.get_extension(self.ES.SOURCE_EXTENSION_LOCAL_BACKEND)
            if not hasattr(extension, "set_writable"):
                raise Blocked("native_readonly_fixture_requires_source_local_writable")
            extension.set_custom_file(self.Gio.File.new_for_path(str(path)))
            extension.set_writable(name != "readonly")
            self.intent_uids.append(self.ids[name])
            require(self.call(lambda cancel: self.registry.commit_source_sync(source, cancel)) is True,
                    "owned_source_commit_not_acknowledged")
            self.sources[name] = self.wait(lambda: self.registry.ref_source(self.ids[name]),
                                           "owned_source_not_registered")
        for name in ("write", "readonly", "sentinel"):
            try:
                self.clients[name] = self.product.eds_kalender_client(self.registry, self.ids[name])
            except self.GLib.Error as error:
                raise Blocked("native_calendar_service_unavailable") from error

    def snapshot(self, name):
        texts = self.product.eds_events_lesen(self.clients[name])
        result = {}
        for text in texts:
            component = self.product._icomp_aus_text(text)
            uid = component.get_uid()
            require(bool(uid) and uid not in result, "native_snapshot_uid_missing_or_duplicated")
            result[uid] = text
        return result

    def read(self, name, uid, fresh=False):
        client = (self.product.eds_kalender_client(self.registry, self.ids[name])
                  if fresh else self.clients[name])
        result = self.call(lambda cancel: client.get_object_sync(uid, None, cancel))
        require(isinstance(result, tuple) and len(result) == 2 and result[0] is True
                and result[1] is not None, "native_readback_incomplete")
        require(result[1].get_uid() == uid, "native_readback_identity_changed")
        return result[1]

    def persisted(self, uid, title=None, absent=False):
        expected_uids = set(self.snapshot("write"))
        require(self.event_ids["guard"] in expected_uids,
                "native_disk_comparison_lost_guard")

        def observe():
            events = disk_events(self.paths["write"])
            if set(events) != expected_uids:
                return False
            require(events[self.event_ids["guard"]].get("SUMMARY") == ["Owned write guard"],
                    "independent_disk_readback_changed_guard")
            if absent:
                return uid not in events
            return uid in events and (title is None or events[uid].get("SUMMARY") == [title])
        self.wait(observe, "independent_disk_readback_not_confirmed")

    def state(self, name, items=None, tombstones=None, anniversaries=None):
        return {"termine": items or [], "kontakte": [], "aufgaben": [],
                "jahrestage": anniversaries or [],
                "geloescht": {"termine": tombstones or [], "kontakte": []},
                "letzterSync": 100, "letzteSyncs": {"kalender": {self.ids[name]: 100}},
                "syncEpoch": self.token}

    def sync(self, name, state):
        # No mock replaces discovery, clients, parsers, wrappers or providers.
        return self.product.Fenster._sync_ausfuehren(
            object(), {"wahl": {"kalenderUid": self.ids[name],
                                "kalenderUids": [self.ids[name]]},
                       "daten": copy.deepcopy(state)}, antworten=False, snapshot=False)

    def item(self, name, event_name, title):
        return {"uid": self.event_ids[event_name], "id": self.event_ids[event_name],
                "datum": "2030-05-17", "zeit": "10:00", "zeitEnde": "10:30",
                "titel": title, "sync": False, "syncKalenderUid": self.ids[name],
                "geaendert": self.product.jetzt_ms() + 1000}

    def success(self, result, name, prior):
        require(result.get("ok") is True, "regular_sync_reported_failure")
        source_cursor = result["letzteSyncs"]["kalender"][self.ids[name]]
        require(source_cursor > 100 and result["letzterSync"] >= source_cursor
                and result["letzterSync"] >= prior["letzterSync"]
                and source_cursor >=
                prior["letzteSyncs"]["kalender"][self.ids[name]],
                "successful_sync_cursor_not_advanced")

    def failure(self, result, name, prior):
        require(result.get("ok") is False and bool(result.get("fehler")),
                "failed_provider_write_reported_as_sync_success")
        require(result["letzterSync"] == prior["letzterSync"] and
                result["letzteSyncs"]["kalender"][self.ids[name]] ==
                prior["letzteSyncs"]["kalender"][self.ids[name]],
                "failed_provider_write_advanced_cursor")
        require(self.snapshot("readonly") == self.before["readonly"] and
                sha256(self.paths["readonly"]) == self.before["readonly_file"],
                "readonly_provider_baseline_changed")

    def native_source_discovery(self):
        calendars, _books = self.product.eds_quellen(self.registry)
        offered = {source["uid"] for source in calendars}
        require({self.ids[name] for name in ("write", "readonly", "sentinel")} <= offered,
                "enabled_fixture_source_not_discovered")
        require(self.ids["disabled"] not in offered and
                not self.registry.check_enabled(self.sources["disabled"]),
                "disabled_fixture_source_offered")
        try:
            self.product.eds_kalender_client(self.registry, self.ids["disabled"])
        except RuntimeError:
            pass
        else:
            raise AssertionError("disabled_fixture_source_opened")
        return {"enabled_owned_sources": 3, "disabled_owned_sources": 1}

    def source_rights_are_content_rights(self):
        for name in ("write", "readonly", "sentinel"):
            client = self.clients[name]
            require(client.is_online() is True, "native_fixture_client_offline")
            require(client.is_readonly() is (name == "readonly"),
                    "native_content_rights_do_not_match_fixture")
        # The source record can be editable while its calendar content is not.
        require(self.sources["readonly"].get_writable() is True,
                "readonly_fixture_source_configuration_not_writable")
        return {"readonly_content": True, "readonly_source_configuration_writable": True,
                "rights_api": "EDataServer.Client.is_readonly"}

    def complete_native_baselines(self):
        expected = {"write": {self.event_ids["guard"], self.event_ids["delete"]},
                    "readonly": {self.event_ids["readonly"]},
                    "sentinel": {self.event_ids["sentinel"]}}
        for name, identifiers in expected.items():
            self.before[name] = self.snapshot(name)
            require(set(self.before[name]) == identifiers, "native_baseline_incomplete")
        self.before["readonly_file"] = sha256(self.paths["readonly"])
        self.before["sentinel_file"] = sha256(self.paths["sentinel"])
        return {"write_count": 2, "readonly_count": 1, "unselected_count": 1}

    def native_create_and_disk_readback(self):
        self.direct_uid = self.product.eds_event_anlegen(self.clients["write"],
            self.wire(self.event_ids["direct"], "Owned direct create"))
        require(isinstance(self.direct_uid, str) and bool(self.direct_uid),
                "create_ack_missing_native_uid")
        require(self.read("write", self.direct_uid).get_summary() == "Owned direct create",
                "created_native_content_mismatch")
        self.persisted(self.direct_uid, "Owned direct create")
        return {"assigned_uid_retained": True, "independent_disk_readback": True}

    def native_modify_and_new_client_readback(self):
        self.product.eds_event_aendern(self.clients["write"],
            self.wire(self.direct_uid, "Owned direct modify"))
        require(self.read("write", self.direct_uid, fresh=True).get_summary() == "Owned direct modify",
                "modified_native_content_mismatch")
        self.persisted(self.direct_uid, "Owned direct modify")
        return {"new_client_readback": True, "independent_disk_readback": True}

    def native_delete_and_typed_absence(self):
        self.product.eds_event_loeschen(self.clients["write"], self.direct_uid)
        try:
            self.call(lambda cancel: self.clients["write"].get_object_sync(
                self.direct_uid, None, cancel))
        except self.GLib.Error as error:
            require(error.matches(self.ECal.Client.error_quark(),
                                  self.ECal.ClientError.OBJECT_NOT_FOUND),
                    "delete_readback_error_is_not_typed_object_not_found")
        else:
            raise AssertionError("deleted_object_still_readable")
        require(self.product.eds_event_fehlend_bestaetigt(self.clients["write"], self.direct_uid),
                "product_did_not_confirm_typed_absence")
        self.persisted(self.direct_uid, absent=True)
        return {"typed_object_not_found": True, "independent_disk_absence": True}

    def native_refresh_contract(self):
        client = self.clients["write"]
        supported = client.check_refresh_supported()
        require(type(supported) is bool, "refresh_capability_not_boolean")
        if supported:
            require(self.call(client.refresh_sync) is True, "native_refresh_not_started")
        require(self.read("write", self.event_ids["guard"]).get_summary() == "Owned write guard",
                "refresh_lost_existing_baseline")
        return {"supported": supported, "refresh_start_acknowledged": supported,
                "refresh_completion_inferred": False}

    def regular_sync_create(self):
        state = self.state("write", [self.item("write", "sync", "Owned regular create")])
        result = self.sync("write", state)
        self.success(result, "write", state)
        candidates = [item for item in result["termine"] if item.get("titel") == "Owned regular create"]
        require(len(candidates) == 1 and candidates[0].get("sync") is True,
                "regular_create_identity_or_ack_missing")
        self.sync_uid = candidates[0]["uid"]
        require(candidates[0]["syncKalenderUid"] == self.ids["write"],
                "regular_create_wrong_source_binding")
        require(self.read("write", self.sync_uid).get_summary() == "Owned regular create",
                "regular_create_native_readback_failed")
        self.persisted(self.sync_uid, "Owned regular create")
        self.sync_state = result
        return {"regular_sync": True, "assigned_uid_retained": True,
                "independent_disk_readback": True}

    def regular_sync_modify(self):
        state = copy.deepcopy(self.sync_state)
        local = next(item for item in state["termine"] if item.get("uid") == self.sync_uid)
        local.update(titel="Owned regular modify", geaendert=self.product.jetzt_ms() + 1000,
                     sync=False)
        result = self.sync("write", state)
        self.success(result, "write", state)
        item = next(item for item in result["termine"] if item.get("uid") == self.sync_uid)
        require(item.get("sync") is True and item["titel"] == "Owned regular modify",
                "regular_modify_not_acknowledged")
        require(self.read("write", self.sync_uid, fresh=True).get_summary() == "Owned regular modify",
                "regular_modify_native_readback_failed")
        self.persisted(self.sync_uid, "Owned regular modify")
        self.sync_state = result
        return {"regular_sync": True, "new_client_readback": True,
                "independent_disk_readback": True}

    def deletion_state(self, name, uid, state=None):
        state = copy.deepcopy(state or self.state(name))
        text = self.read(name, uid).as_ical_string()
        parsed = self.product.ics_lesen(text)
        require(parsed.get("uebersprungen") == 0 and len(parsed["termine"]) == 1,
                "deletion_fixture_parse_incomplete")
        marker = self.product.jetzt_ms() - self.product.GRABSTEIN_SCHONFRIST_MS - 5000
        require(0 < parsed["termine"][0]["geaendert"] <= marker,
                "deletion_fixture_stamp_newer_than_expired_marker")
        state["termine"] = [item for item in state["termine"] if item.get("uid") != uid]
        state["geloescht"]["termine"] = [{"uid": uid, "zeit": marker,
                                           "syncKalenderUid": self.ids[name]}]
        return state

    def regular_sync_expired_delete(self):
        uid = self.event_ids["delete"]
        state = self.deletion_state("write", uid, self.sync_state)
        result = self.sync("write", state)
        self.success(result, "write", state)
        require(not any(item.get("uid") == uid for item in result["geloescht"]["termine"]),
                "confirmed_delete_kept_expired_marker")
        require(self.product.eds_event_fehlend_bestaetigt(self.clients["write"], uid),
                "regular_delete_native_absence_not_confirmed")
        self.persisted(uid, absent=True)
        self.sync_state = result
        return {"expired_marker_dropped_after_ack": True,
                "independent_disk_absence": True}

    def regular_sync_anniversary(self):
        state = copy.deepcopy(self.sync_state)
        state["jahrestage"].append({"uid": self.event_ids["birthday"],
            "name": "Owned Native156 Birthday", "datum": "--05-17", "typ": "birthday"})
        result = self.sync("write", state)
        self.success(result, "write", state)
        matches = [item for item in result["jahrestage"] if item.get("name") == "Owned Native156 Birthday"]
        require(len(matches) == 1, "anniversary_identity_missing_or_duplicated")
        item = matches[0]
        binding = item.get("syncQuellen", {}).get("eds:" + self.ids["write"], {})
        require(binding.get("id") == item["uid"] and
                item.get("syncKalenderUid") == self.ids["write"],
                "anniversary_native_source_binding_not_acknowledged")
        require(self.read("write", item["uid"]).get_uid() == item["uid"],
                "anniversary_native_readback_failed")
        self.persisted(item["uid"])
        require(any("FREQ=YEARLY" in rule for rule in
                    disk_events(self.paths["write"])[item["uid"]].get("RRULE", [])),
                "anniversary_not_persisted_as_yearly_event")
        self.sync_state = result
        return {"regular_sync": True, "source_binding_confirmed": True,
                "independent_disk_readback": True}

    def readonly_native_write_rejections(self):
        client = self.clients["readonly"]
        uid = self.event_ids["readonly"]
        operations = {
            "create": lambda: self.product.eds_event_anlegen(client,
                self.wire(self.event_ids["readonly-new"], "Owned readonly denied create")),
            "modify": lambda: self.product.eds_event_aendern(client,
                self.wire(uid, "Owned readonly denied modify")),
            "remove": lambda: self.product.eds_event_loeschen(client, uid),
            "remove_guarded": lambda: self.product.eds_event_loeschen_abgesichert(client, uid),
        }
        observations = self.report.setdefault("readonly_write_observations", [])
        for operation_name, operation in operations.items():
            before = self.snapshot("readonly")
            source = self.registry.ref_source(self.ids["readonly"])
            extension = source.get_extension(self.ES.SOURCE_EXTENSION_LOCAL_BACKEND)
            custom_file = extension.get_custom_file()
            observation = {
                "operation": operation_name,
                "call_boundary": "original_product_wrapper",
                "readonly_before": client.is_readonly(),
                "online_before": client.is_online(),
                "source_configuration_writable": source.get_writable(),
                "custom_file_writable": extension.get_writable(),
                "custom_file_matches_owned_fixture": custom_file is not None and
                    custom_file.get_path() == str(self.paths["readonly"]),
                "native_count_before": len(before),
                "file_sha256_before": sha256(self.paths["readonly"]),
                "wrapper_returned_without_error": False,
                "native_provider_permission_error": False,
            }
            observations.append(observation)
            require(observation["readonly_before"] is True
                    and observation["custom_file_writable"] is False
                    and observation["custom_file_matches_owned_fixture"] is True,
                    "readonly_fixture_identity_or_rights_changed")
            guard_denied = False
            returned = None
            try:
                returned = operation()
            except PermissionError as error:
                guard_denied = (type(error) is PermissionError and
                                str(error) == self.product._nur_lesen_text())
                observation["rejection_origin"] = ("product_native_rights_guard" if guard_denied
                                                    else "unexpected_product_permission_error")
                observation["product_error"] = {
                    "type": type(error).__name__,
                    "exact_readonly_message": str(error) == self.product._nur_lesen_text()}
            except self.GLib.Error as error:
                native_denied = error.matches(self.ES.Client.error_quark(),
                                              self.ES.ClientError.PERMISSION_DENIED)
                observation["rejection_origin"] = "native_provider"
                observation["native_provider_permission_error"] = native_denied
                observation["native_error"] = {
                    "domain": error.domain, "code": error.code,
                    "typed_permission_denied": native_denied}
            else:
                observation["wrapper_returned_without_error"] = True
                observation["wrapper_return_type"] = type(returned).__name__
                # This UID is generated inside the private synthetic fixture.
                # The wrapper return is not labelled a captured raw GI return.
                if isinstance(returned, (str, bool)) or returned is None:
                    observation["wrapper_return"] = returned
            after = self.snapshot("readonly")
            observation.update(
                readonly_after=client.is_readonly(), online_after=client.is_online(),
                native_count_after=len(after), native_snapshot_changed=after != before,
                native_added_uids=sorted(set(after) - set(before)),
                native_removed_uids=sorted(set(before) - set(after)),
                native_changed_uids=sorted(key for key in set(before) & set(after)
                                           if before[key] != after[key]))
            # A local EDS backend can acknowledge a cache change while refusing
            # its later disk save. Keep these observations separate. A bounded
            # observation is not a claim that a future flush can never happen.
            observed_for = 0.0
            if observation["wrapper_returned_without_error"]:
                start = time.monotonic()
                context = self.GLib.MainContext.default()
                while time.monotonic() - start < 1.0:
                    while context.pending():
                        context.iteration(False)
                    time.sleep(0.05)
                observed_for = time.monotonic() - start
            file_hash = sha256(self.paths["readonly"])
            file_state = disk_events(self.paths["readonly"])
            attempted_uid = (returned if operation_name == "create" and
                             isinstance(returned, str) and returned else
                             self.event_ids["readonly-new"] if operation_name == "create" else uid)
            observation.update(
                file_sha256_after=file_hash,
                file_changed=file_hash != observation["file_sha256_before"],
                file_event_count=len(file_state),
                attempted_uid_present_in_native_snapshot=attempted_uid in after,
                attempted_uid_present_in_file=attempted_uid in file_state,
                disk_observation_seconds=round(observed_for, 3),
                readonly_after_disk_observation=client.is_readonly())
            if observation["wrapper_returned_without_error"]:
                raise AssertionError("readonly_provider_accepted_write")
            require(guard_denied, "readonly_rejection_is_not_product_native_rights_guard")
            require(observation["readonly_after"] is True
                    and observation["readonly_after_disk_observation"] is True
                    and after == before and not observation["file_changed"],
                    "readonly_guard_changed_provider_baseline_or_rights")
        require(self.snapshot("readonly") == self.before["readonly"] and
                sha256(self.paths["readonly"]) == self.before["readonly_file"],
                "readonly_native_rejection_changed_baseline")
        return {"rejected_operations": ["create", "modify", "remove", "remove_guarded"],
                "rejection_origin": "product_native_rights_guard",
                "native_provider_permission_error": False,
                "baseline_and_file_unchanged": True}

    def readonly_sync_create_preserves_identity(self):
        original = self.item("readonly", "readonly-new", "Owned pending readonly create")
        state = self.state("readonly", [original])
        result = self.sync("readonly", state)
        self.failure(result, "readonly", state)
        matches = [item for item in result["termine"] if item.get("uid") == original["uid"]]
        require(len(matches) == 1 and matches[0].get("sync") is False and
                matches[0].get("id") == original["id"] and
                matches[0].get("titel") == original["titel"],
                "rejected_create_lost_local_identity_or_content")
        return {"pending_identity_retained": True, "cursors_unchanged": True}

    def readonly_sync_modify_preserves_edit(self):
        uid = self.event_ids["readonly"]
        parsed = self.product.ics_lesen(self.read("readonly", uid).as_ical_string())
        require(len(parsed["termine"]) == 1, "readonly_modify_fixture_incomplete")
        original = parsed["termine"][0]
        original.update(titel="Owned pending readonly modification", sync=True,
                        syncKalenderUid=self.ids["readonly"],
                        geaendert=self.product.jetzt_ms() + 1000)
        state = self.state("readonly", [original])
        result = self.sync("readonly", state)
        self.failure(result, "readonly", state)
        item = next(item for item in result["termine"] if item.get("uid") == uid)
        require(item.get("sync") is False and item.get("titel") == original["titel"],
                "rejected_modify_lost_pending_local_edit")
        return {"pending_edit_retained": True, "cursors_unchanged": True}

    def readonly_sync_delete_preserves_tombstone(self):
        state = self.deletion_state("readonly", self.event_ids["readonly"])
        result = self.sync("readonly", state)
        self.failure(result, "readonly", state)
        require(result["geloescht"]["termine"] == state["geloescht"]["termine"],
                "rejected_delete_lost_expired_tombstone")
        return {"expired_tombstone_retained": True, "cursors_unchanged": True}

    def inventory_native_discovery(self):
        import eds_provider_inventory as inventory

        result = inventory.inventory(inventory.load_native())
        require(result.get("status") == "ok" and result.get("discovery_complete") is True,
                "inventory_native_discovery_failed")
        by_uid = {item["uid_sha256"]: item for item in result["sources"]
                  if item["kind"] == "calendar"}
        for name, uid in self.ids.items():
            item = by_uid.get(inventory.identifier_digest(uid))
            require(item is not None and item["enabled"] is (name != "disabled"),
                    "inventory_native_source_membership_incorrect")
        require("selected" not in result and result["write_probe_performed"] is False
                and result["source_mutations_performed"] is False
                and result["provider_acceptance"] is False
                and result["server_readback_verified"] is False,
                "inventory_discovery_overstates_its_scope")
        self.report["inventory_probe_sha256"] = result["probe_sha256"]
        return {"owned_sources_found": 4, "disabled_source_reported": True,
                "clients_selected": False, "write_probe_performed": False}

    def inventory_selected_readonly_baseline(self):
        import eds_provider_inventory as inventory

        result = inventory.inventory(inventory.load_native(),
            source_uid=self.ids["readonly"], read_baseline=True)
        require(result.get("status") == "ok", "inventory_selected_native_read_failed")
        selected = result.get("selected", {})
        baseline = selected.get("baseline", {})
        hashes = sorted(hashlib.sha256(text.encode("utf-8")).digest()
                        for text in self.before["readonly"].values())
        expected = hashlib.sha256(b"".join(hashes)).hexdigest()
        require(selected.get("uid_sha256") == inventory.identifier_digest(self.ids["readonly"])
                and selected.get("online") is True and selected.get("readonly") is True
                and selected.get("configuration_writable") is True,
                "inventory_selected_source_or_rights_incorrect")
        require(baseline.get("status") == "complete_native_snapshot"
                and baseline.get("count") == 1 and baseline.get("sha256") == expected
                and baseline.get("server_completeness_verified") is False
                and baseline.get("content_included") is False,
                "inventory_selected_baseline_incomplete_or_overstated")
        require(selected.get("write_methods_tested") is False
                and selected.get("refresh_completion_verified") is False,
                "inventory_selected_read_overstates_write_or_refresh_evidence")
        return {"readonly": True, "configuration_writable": True,
                "baseline_count": 1, "baseline_sha256": expected,
                "server_readback_verified": False}

    def check_book(self, source):
        extension = self.ES.SOURCE_EXTENSION_ADDRESS_BOOK
        require(source is not None and source.get_uid() == self.book_uid
                and source.get_display_name() == "Owned " + self.book_uid
                and source.get_parent() == "local-stub" and source.has_extension(extension)
                and source.get_extension(extension).get_backend_name() == "local",
                "owned_local_book_identity_changed")

    def book_client(self):
        self.check_book(self.registry.ref_source(self.book_uid))
        client = self.product.eds_buch_client(self.registry, self.book_uid)
        self.check_book(client.get_source())
        return client

    def book_snapshot(self):
        reader = self.book_client()
        require(reader is not self.book_writer, "book_reader_reused_writer")
        result = self.call(lambda cancel: reader.get_contacts_sync(
            '(contains "x-evolution-any-field" "")', cancel))
        require(isinstance(result, tuple) and len(result) == 2 and result[0] is True
                and isinstance(result[1], list), "book_snapshot_not_confirmed")
        return result[1]

    def check_contact(self, name):
        contacts = self.book_snapshot()
        require(len(contacts) == 1, "unexpected_owned_contact_count")
        lines = contacts[0].to_string(self.product._vcard_format()).splitlines()
        require([line for line in lines if line.startswith("UID:")] == ["UID:" + self.contact_uid]
                and [line for line in lines if line.startswith("FN:")] == ["FN:" + name],
                "book_contact_readback_mismatch")

    def ebook_native_create_and_readback(self):
        if not self.product._EDS.get("buch_ok"):
            raise Blocked("native_ebook_bindings_unavailable")
        source = self.ES.Source.new_with_uid(self.book_uid, None)
        source.set_parent("local-stub")
        source.set_enabled(True)
        source.set_display_name("Owned " + self.book_uid)
        source.get_extension(self.ES.SOURCE_EXTENSION_ADDRESS_BOOK).set_backend_name("local")
        require(self.registry.ref_source(self.book_uid) is None, "book_source_collision")
        self.intent_uids.append(self.book_uid)
        self.book_pending = True
        require(self.call(lambda cancel: self.registry.commit_source_sync(source, cancel)) is True,
                "book_source_commit_not_acknowledged")
        self.wait(lambda: self.registry.ref_source(self.book_uid), "book_source_not_registered")
        self.book_pending = False
        self.book_writer = self.book_client()
        require(self.book_snapshot() == [], "owned_book_not_empty")
        self.contact_uid = self.product.eds_kontakt_anlegen(self.book_writer,
            "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Fixture;Initial;;;\r\nFN:Initial Fixture\r\nEND:VCARD\r\n")
        require(isinstance(self.contact_uid, str) and self.contact_uid.strip()
                and self.contact_uid.splitlines() == [self.contact_uid], "invalid_book_contact_uid")
        self.check_contact("Initial Fixture")
        return {"assigned_uid_retained": True, "new_client_readback": True}

    def ebook_native_modify_and_readback(self):
        self.check_book(self.book_writer.get_source())
        self.product.eds_kontakt_aendern(self.book_writer,
            f"BEGIN:VCARD\r\nVERSION:3.0\r\nUID:{self.contact_uid}\r\n"
            "N:Fixture;Updated;;;\r\nFN:Updated Fixture\r\nEND:VCARD\r\n")
        self.check_contact("Updated Fixture")
        return {"assigned_uid_retained": True, "new_client_readback": True}

    def ebook_native_delete_and_absence(self):
        self.check_book(self.book_writer.get_source())
        self.product.eds_kontakt_loeschen(self.book_writer, self.contact_uid)
        require(self.book_snapshot() == [], "deleted_contact_still_present")
        return {"new_client_readback": True, "empty_book_confirmed": True}

    def verify_untouched(self):
        if not self.before:
            return False
        require(self.snapshot("readonly") == self.before["readonly"] and
                sha256(self.paths["readonly"]) == self.before["readonly_file"],
                "readonly_baseline_changed_at_end")
        require(self.snapshot("sentinel") == self.before["sentinel"] and
                sha256(self.paths["sentinel"]) == self.before["sentinel_file"],
                "unselected_source_changed")
        require(self.read("write", self.event_ids["guard"]).as_ical_string() ==
                self.before["write"][self.event_ids["guard"]],
                "unrelated_event_in_selected_source_changed")
        return True

    def cleanup(self):
        failures = []
        if self.registry is not None:
            for uid in reversed(self.intent_uids):
                try:
                    if uid == self.book_uid and self.book_pending:
                        # A timed-out commit may still register the source asynchronously.
                        self.wait(lambda: self.registry.ref_source(uid),
                                  "book_registration_unresolved", timeout=5)
                        self.book_pending = False
                    source = self.registry.ref_source(uid)
                    if source is not None:
                        if uid == self.book_uid:
                            self.check_book(source)
                        require(source.get_uid() == uid and uid.startswith(self.token + "-"),
                                "cleanup_source_identity_changed")
                        require(self.call(source.remove_sync) is True,
                                "owned_source_removal_not_acknowledged")
                    self.wait(lambda: self.registry.ref_source(uid) is None,
                              "owned_source_removal_not_observed", timeout=5)
                except Exception as error:
                    failures.append({"source_kind": uid.rsplit("-", 1)[-1],
                                     "error_type": type(error).__name__})
        self.report["cleanup"] = {"sources_removed": not failures,
                                   "owned_sources_attempted": len(self.intent_uids),
                                   "failures": failures}
        return not failures


def error_record(error):
    result = {"error_type": type(error).__name__}
    if isinstance(error, (AssertionError, Blocked)):
        result["code"] = str(error)
    else:
        result["code"] = "native_operation_failed"
    # Do not copy external error messages or tracebacks into public evidence.
    if isinstance(getattr(error, "code", None), int):
        result["native_error_code"] = error.code
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = {"schema": "magnolie-eds-native-provider-156-v1", "status": "blocked",
              "scope": "native-eds-local-fixtures-v1", "live_provider_verified": False,
              "independent_server_readback": False,
              "product_sha256": sha256(PRODUCT), "probe_sha256": sha256(__file__),
              "native_versions": {}, "cases": [],
              "cleanup": {"sources_removed": False, "owned_sources_attempted": 0},
              "limitations": ["No Google, Nextcloud, Exchange or Microsoft365 live account",
                              "No package or graphical save-path acceptance",
                              "Native readback and independent local ICS readback only"]}
    started = time.monotonic()
    output = None
    probe = None
    current_case = None
    try:
        root = validate_environment()
        require(args.output.is_absolute() and args.output.parent.resolve() == root
                and args.output.parent == root and not args.output.exists()
                and not args.output.is_symlink(), "fresh_private_output_path_required")
        output = args.output
        native = load_native()
        report["native_versions"] = native[-1]
        validate_bus(native[2], native[3])
        report["isolation_verified"] = True
        product = load_product()
        probe = NativeProbe(root, report, native, product)
        probe.create_sources()
        report["cases"] = [{"name": name, "status": "not_run"} for name in CASE_NAMES]
        for case in report["cases"][:-1]:
            current_case = case
            case_started = time.monotonic()
            details = getattr(probe, case["name"])()
            case.update(status="passed", elapsed_seconds=round(time.monotonic() - case_started, 3),
                        details=details)
            print("EDS_NATIVE_CASE " + case["name"] + " passed", flush=True)
        current_case = report["cases"][-1]
        require(probe.verify_untouched(), "final_baseline_unavailable")
        require(probe.cleanup(), "owned_source_cleanup_failed")
        current_case.update(status="passed", details={"unselected_source_unchanged": True,
                            "selected_source_guard_unchanged": True, "sources_removed": True})
        report["status"] = "passed"
    except Blocked as error:
        report.update(status="blocked", error=error_record(error))
        if current_case is not None:
            current_case.update(status="blocked", **error_record(error))
    except Exception as error:
        report.update(status="failed", error=error_record(error))
        if current_case is not None:
            current_case.update(status="failed", **error_record(error))
    finally:
        if probe is not None and not report["cleanup"].get("sources_removed"):
            if not probe.cleanup():
                report["status"] = "failed"
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        report["passed"] = sum(case["status"] == "passed" for case in report["cases"])
        report["expected_cases"] = len(CASE_NAMES)
        if report["status"] == "passed":
            require(report["passed"] == len(CASE_NAMES) and
                    report["cleanup"]["sources_removed"], "incomplete_native_success")
        if output is not None:
            fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(report, stream, indent=2, ensure_ascii=False, allow_nan=False)
                stream.write("\n")
        print(json.dumps({"status": report["status"], "passed": report["passed"],
                          "expected_cases": len(CASE_NAMES), "error": report.get("error")}), flush=True)
    return {"passed": 0, "failed": 1, "blocked": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
