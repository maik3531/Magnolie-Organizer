#!/usr/bin/env python3
"""Bounded Xvfb probe of the real source GTK/WebKit/native save/MCP stdio path."""
import importlib.machinery
import importlib.util
import base64
from contextlib import contextmanager
from datetime import date, timedelta
from functools import wraps
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
from pathlib import Path
import selectors
import shutil
import sqlite3
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zlib
import zipfile
import xml.etree.ElementTree as ET
from tray_soak_support import file_fingerprint, source_fingerprint, renderer_fingerprint

def tray_soak_options(environment):
    """Long probes require an explicit opt-in and a fresh persistent evidence file.

    This extends only the isolated GTK/Tray fixture. It does not add
    handset transports, reminders, suspend/resume or a complete #395 acceptance.
    """
    prefix = "MAGNOLIE_MCP_PROBE_TRAY_SOAK_"
    seconds = int(environment.get(prefix + "SECONDS", "0"))
    flag = environment.get(prefix + "LONG_RUN", "0")
    if flag not in ("0", "1"):
        raise ValueError("TRAY_SOAK_LONG_RUN must be 0 or 1")
    long_run = flag == "1"
    limit = 30 * 24 * 60 * 60 if long_run else 1800
    if seconds != 0 and not 30 <= seconds <= limit:
        raise ValueError("Tray duration must be 0 or between 30 and %d seconds" % limit)
    evidence = environment.get(prefix + "JSONL", "")
    if long_run and (seconds == 0 or not evidence or not Path(evidence).is_absolute()):
        raise ValueError("Long tray probes require a duration and an absolute fresh TRAY_SOAK_JSONL file")
    warmup = int(environment.get(prefix + "WARMUP_SECONDS", str(min(60, seconds // 10))))
    if warmup < 0 or (seconds and warmup >= seconds) or (not seconds and warmup):
        raise ValueError("Tray warmup must be nonnegative and shorter than the probe")
    idle = int(environment.get(prefix + "IDLE_SECONDS", "300" if long_run else "15"))
    if not 1 <= idle <= 3600:
        raise ValueError("Tray idle interval must be between 1 and 3600 seconds")
    sample_seconds = int(environment.get(prefix + "SAMPLE_SECONDS", str(min(60, idle))))
    if not 1 <= sample_seconds <= idle:
        raise ValueError("Tray sample interval must be between 1 second and the idle interval")
    if seconds:
        for suffix in ("STARTUP_ONLY", "SAVE_ONLY", "ANNIVERSARIES_ONLY", "SAVE_TRACE", "PHASE_TRACE"):
            if environment.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_" + suffix) == "1":
                raise ValueError("Tray duration and separate large-book modes cannot be combined")
    return {"seconds": seconds, "long_run": long_run, "jsonl": evidence,
            "warmup_seconds": warmup, "idle_seconds": idle, "sample_seconds": sample_seconds}


class TraySoakEvidence:
    """Stream every record; retain only fixed-size aggregate/first/last values."""
    PHASES = ("navigate-notizen", "navigate-adressen", "navigate-aufgaben",
              "navigate-planer", "navigate-kalender", "navigate-jahrestage",
              "tray-hidden", "tray-idle-sample", "tray-idle", "tray-restored")

    def __init__(self, options):
        self.options = dict(options)
        self.stream = None
        self.count = 0
        self.run_id = os.urandom(16).hex()
        self.closed_identity = None
        self.finalized = False
        self.all = {phase: self.empty() for phase in self.PHASES}
        self.after_warmup = {phase: self.empty() for phase in self.PHASES}
        self.last_sync = time.monotonic()
        if options["jsonl"]:
            # Refuse reuse/symlinks: appending to an old run could fake uptime.
            fd = os.open(options["jsonl"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            self.stream = os.fdopen(fd, "w", encoding="utf-8", buffering=1)

    @staticmethod
    def empty():
        return {"count": 0, "first": None, "last": None, "peak_rss_bytes": 0,
                "peak_process_count": 0, "response_count": 0, "response_sum_ms": 0.0,
                "response_min_ms": None, "response_max_ms": None}

    @staticmethod
    def update(group, value):
        group["count"] += 1
        if group["first"] is None:
            group["first"] = dict(value)
        group["last"] = dict(value)
        group["peak_rss_bytes"] = max(group["peak_rss_bytes"], value["rss_bytes"])
        group["peak_process_count"] = max(group["peak_process_count"], value["process_count"])
        response = value["response_ms"]
        if response is not None:
            group["response_count"] += 1
            group["response_sum_ms"] += response
            group["response_min_ms"] = response if group["response_min_ms"] is None else min(group["response_min_ms"], response)
            group["response_max_ms"] = response if group["response_max_ms"] is None else max(group["response_max_ms"], response)

    def write(self, kind, value):
        record = dict(value, record=kind, run_id=self.run_id)
        if self.stream is not None:
            self.stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            self.stream.flush()
            now = time.monotonic()
            if now - self.last_sync >= 60 or kind in ("start", "ready", "result", "cleanup"):
                os.fsync(self.stream.fileno())
                self.last_sync = now
        # Preserve the existing line protocol for short-run consumers/pipes.
        print("TRAY_SOAK_" + kind.upper() + " " + json.dumps(value, allow_nan=False), flush=True)

    def sample(self, value):
        phase = value["phase"]
        if phase not in self.PHASES:
            raise ValueError("Unknown tray measurement phase: " + str(phase))
        compact = {key: value[key] for key in ("elapsed_s", "rss_bytes", "cpu_ms", "response_ms")}
        compact["process_count"] = len(value["processes"])
        self.update(self.all[phase], compact)
        if value["elapsed_s"] >= self.options["warmup_seconds"]:
            self.update(self.after_warmup[phase], compact)
        self.count += 1
        self.write("sample", value)

    def summary(self):
        return {"samples": self.count, "warmup_seconds": self.options["warmup_seconds"],
                "all_phases": self.all, "after_warmup_phases": self.after_warmup}

    def close(self):
        if self.stream is not None:
            self.stream.flush()
            st = os.fstat(self.stream.fileno())
            self.closed_identity = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
            self.stream.close()
            self.stream = None

    def finish_cleanup(self, value):
        """Only the original, unmodified evidence file may receive final cleanup."""
        if self.finalized or self.stream is not None:
            raise ValueError("Tray cleanup receipt may be written once after the result is closed")
        self.finalized = True
        if self.options["jsonl"]:
            fd = os.open(self.options["jsonl"], os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
            try:
                st = os.fstat(fd)
                if (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) != self.closed_identity:
                    raise ValueError("Tray evidence changed before final cleanup receipt")
                self.stream = os.fdopen(fd, "w", encoding="utf-8", buffering=1)
            except BaseException:
                os.close(fd)
                raise
        try:
            self.write("cleanup", value)
        finally:
            self.close()


BACKGROUND_PROBE = os.environ.get("MAGNOLIE_MCP_PROBE_BACKGROUND") == "1"
TRAY_SOAK_OPTIONS = tray_soak_options(os.environ)
TRAY_SOAK_SECONDS = TRAY_SOAK_OPTIONS["seconds"]
TRAY_SOAK_STOP = threading.Event()
TRAY_SOAK_EVIDENCE = None
LARGE_BOOK_ROWS = int(os.environ.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_ROWS", "0"))
LARGE_BOOK_STARTUP_ONLY = os.environ.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_STARTUP_ONLY") == "1"
LARGE_BOOK_SAVE_ONLY = os.environ.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_SAVE_ONLY") == "1"
LARGE_BOOK_SAVE_TRACE = os.environ.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_SAVE_TRACE") == "1"
LARGE_BOOK_PHASE_TRACE = os.environ.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_PHASE_TRACE") == "1"
LARGE_BOOK_ANNIVERSARIES_ONLY = os.environ.get("MAGNOLIE_MCP_PROBE_LARGE_BOOK_ANNIVERSARIES_ONLY") == "1"
assert LARGE_BOOK_ROWS in (0, 10_000, 50_000)
assert sum((LARGE_BOOK_STARTUP_ONLY, LARGE_BOOK_SAVE_ONLY, LARGE_BOOK_ANNIVERSARIES_ONLY)) <= 1
assert not (LARGE_BOOK_STARTUP_ONLY or LARGE_BOOK_SAVE_ONLY or LARGE_BOOK_ANNIVERSARIES_ONLY) or LARGE_BOOK_ROWS
assert not LARGE_BOOK_SAVE_TRACE or LARGE_BOOK_SAVE_ONLY
assert not LARGE_BOOK_PHASE_TRACE or LARGE_BOOK_ROWS
PROBE_TIMEOUT = TRAY_SOAK_SECONDS + 600 if TRAY_SOAK_SECONDS else (240 if LARGE_BOOK_ROWS else 90)
if BACKGROUND_PROBE:
    current_network = os.readlink("/proc/self/ns/net")
    outer_network = os.environ.get("MAGNOLIE_MCP_PROBE_OUTER_NETNS")
    if outer_network is None:
        os.environ["MAGNOLIE_MCP_PROBE_OUTER_NETNS"] = current_network
        os.environ["MAGNOLIE_MCP_PROBE_OUTER_UID"] = str(os.getuid())
        os.execvp("unshare", ["unshare", "--user", "--map-current-user", "--net", "--keep-caps", "--",
            "dbus-run-session", "--", sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
    assert outer_network != current_network and os.environ["MAGNOLIE_MCP_PROBE_OUTER_UID"] == str(os.getuid()), "Background probe requires a private network namespace with unchanged UID"
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True, timeout=5)

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
TRAY_SOAK_SOURCE = source_fingerprint(ROOT, Path(__file__)) if TRAY_SOAK_SECONDS else None
temporary = tempfile.TemporaryDirectory(prefix="magnolie-mcp-native-", dir="/tmp/opencode")
for variable, directory in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"),
                            ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"),
                            ("XDG_RUNTIME_DIR", "runtime"), ("XDG_STATE_HOME", "state")):
    target = Path(temporary.name) / directory
    target.mkdir(mode=0o700)
    os.environ[variable] = str(target)
os.environ["GSETTINGS_BACKEND"] = "memory"
os.environ["NO_AT_BRIDGE"] = "1"
os.environ["GIO_USE_VFS"] = "local"
os.environ["MESA_SHADER_CACHE_DISABLE"] = "true"
os.environ["SSH_AUTH_SOCK"] = str(Path(os.environ["XDG_RUNTIME_DIR"]) / "unused-ssh-agent.sock")
os.environ["GNOME_KEYRING_CONTROL"] = str(Path(os.environ["XDG_RUNTIME_DIR"]) / "keyring")
os.environ["WAYLAND_DISPLAY"] = ""
os.environ["GDK_BACKEND"] = "x11"
os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]

# dbus-run-session starts before Python replaces HOME/XDG. Validate its ownership
# before changing only this bus's activation environment, including display/socket
# paths so activated services cannot discover the user's session or keyring.
from gi.repository import Gio, GLib
native_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
def bus_pid(name, connection=None):
    return (connection if connection is not None else native_bus).call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
        "org.freedesktop.DBus", "GetConnectionUnixProcessID", GLib.Variant("(s)", (name,)),
        GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
def parent_pid(pid):
    return int(Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()[1])
ancestors = set()
ancestor = os.getpid()
for _ in range(16):
    if ancestor <= 1:
        break
    command = Path("/proc/%d/cmdline" % ancestor).read_bytes().split(b"\0")[0]
    if Path(os.fsdecode(command)).name == "dbus-run-session":
        ancestors.add(ancestor)
    ancestor = parent_pid(ancestor)
assert parent_pid(bus_pid("org.freedesktop.DBus")) in ancestors, "Probe requires its own dbus-run-session ancestor"
activation_keys = ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
    "SSH_AUTH_SOCK", "GNOME_KEYRING_CONTROL", "WAYLAND_DISPLAY", "GDK_BACKEND", "DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS")
if os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_SETTINGS_ONLY") == "1":
    os.environ["KRB5CCNAME"] = "FILE:" + str(Path(os.environ["XDG_RUNTIME_DIR"]) / "owned-krb5-cache")
    activation_keys += ("KRB5CCNAME",)
activation_environment = {key: os.environ.get(key, "") for key in activation_keys}
native_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
    "UpdateActivationEnvironment", GLib.Variant("(a{ss})", (activation_environment,)),
    None, Gio.DBusCallFlags.NONE, 5000, None)
private_service_handles = {}
def capture_private_pid(pid):
    if pid in private_service_handles:
        return
    handle = os.pidfd_open(pid)
    try:
        assert Path("/proc/%d" % pid).stat().st_uid == os.getuid(), "Private service has another owner"
        environment = dict(item.split(b"=", 1) for item in Path("/proc/%d/environ" % pid).read_bytes().split(b"\0") if b"=" in item)
        keys = ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK", "GNOME_KEYRING_CONTROL", "DISPLAY") + (("KRB5CCNAME",) if "KRB5CCNAME" in activation_environment else ())
        for key in keys:
            assert environment.get(key.encode()) == activation_environment[key].encode(), "Activated service escaped private " + key
        private_service_handles[pid] = handle
    except BaseException:
        os.close(handle)
        raise
def capture_private_service(name, connection=None):
    try:
        pid = bus_pid(name, connection)
    except GLib.Error:
        return
    capture_private_pid(pid)
def capture_private_accessibility():
    present = native_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "NameHasOwner", GLib.Variant("(s)", ("org.a11y.Bus",)), GLib.VariantType.new("(b)"),
        Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
    if not present:
        return
    capture_private_service("org.a11y.Bus")
    address = native_bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress",
        None, GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NO_AUTO_START, 5000, None).unpack()[0]
    prefix = "unix:path=" + str(Path(activation_environment["XDG_RUNTIME_DIR"]).resolve() / "at-spi" / "bus_")
    assert re.fullmatch(re.escape(prefix) + r"[0-9]+(?:,guid=[a-fA-F0-9]+)?", address), "Refusing a non-private accessibility bus"
    nested = Gio.DBusConnection.new_for_address_sync(address,
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    nested.set_exit_on_close(False)
    try:
        capture_private_service("org.a11y.atspi.Registry", nested)
        nested_pid = bus_pid("org.freedesktop.DBus", nested)
        capture_private_pid(nested_pid)
        state["private_accessibility_tracked"] = True
    finally:
        nested.close_sync(None)
def capture_private_secret_service():
    capture_private_service("org.freedesktop.secrets")
def release_private_gvfs_mount():
    runtime = Path(activation_environment["XDG_RUNTIME_DIR"]).resolve()
    assert runtime.is_relative_to(Path(temporary.name).resolve()), "Refusing a non-fixture runtime mount"
    mountpoint = runtime / "gvfs"
    findmnt = shutil.which("findmnt")
    assert findmnt, "Private FUSE cleanup requires the existing findmnt tool"
    def mounted_type():
        result = subprocess.run([findmnt, "--nocanonicalize", "--mountpoint", str(mountpoint), "--noheadings", "--output", "FSTYPE"], capture_output=True, text=True, timeout=5)
        assert result.returncode in (0, 1), "Could not inspect the private runtime mount"
        return result.stdout.strip() if result.returncode == 0 else None
    kind = mounted_type()
    if kind is None:
        return
    assert kind == "fuse.gvfsd-fuse", "Refusing an unexpected private mount type"
    unmount = shutil.which("fusermount3") or shutil.which("fusermount")
    assert unmount, "Private GVFS FUSE cleanup requires the existing fusermount tool"
    subprocess.run([unmount, "-u", str(mountpoint)], capture_output=True, timeout=5)
    assert mounted_type() is None, "Owned GVFS FUSE fixture did not unmount"
def stop_private_secret_service():
    capture_private_accessibility()
    names = native_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "ListNames", None, None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
    order = lambda name: (0 if name.startswith("org.gnome.evolution.dataserver.") else 1 if name == "org.gnome.OnlineAccounts" else 2 if name == "org.gnome.Identity" else 3 if name.startswith("org.gtk.vfs.") else 4, name)
    for name in sorted(names, key=order):
        if name.startswith(("org.gnome.evolution.dataserver.", "org.gtk.vfs.")) or name in ("org.gnome.OnlineAccounts", "org.gnome.Identity", "ca.desrt.dconf"):
            capture_private_service(name)
    capture_private_secret_service()
    for handle in private_service_handles.values():
        try:
            try:
                signal.pidfd_send_signal(handle, signal.SIGTERM)
            except ProcessLookupError:
                continue
            with selectors.DefaultSelector() as waiter:
                waiter.register(handle, selectors.EVENT_READ)
                if not waiter.select(3):
                    signal.pidfd_send_signal(handle, signal.SIGKILL)
                    assert waiter.select(3), "Private activated service did not exit"
        finally:
            os.close(handle)
    private_service_handles.clear()
    release_private_gvfs_mount()
sys.path.insert(0, str(ROOT / "bin"))
profile = Path(os.environ["XDG_DATA_HOME"]) / "magnolie-organizer"
profile.mkdir(mode=0o700)
data_file = profile / "daten.json"
data_file.write_text(json.dumps({"version": 6,
    **({"kontakte": [{"id": "owned-send-recipient", "vorname": "Owned", "nachname": "Recipient", "emails": ["owned@example.test"],
        "telefone": [{"wert": "+49305550123", "typen": ["FAX"]}]}]}
       if os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_ONLY") == "1" else {}),
    **({"kontakte": [{"id": "owned-excluded-person", "vorname": "Owned", "nachname": "Patient", "vcardRoundtrip": ["CATEGORIES:Work,Patients", "X-OWNED:keep"]},
        {"id": "owned-included-person", "vorname": "Owned", "nachname": "Colleague", "vcardRoundtrip": ["CATEGORIES:Colleagues"]},
        *([{"id": "owned-no-group", "vorname": "Owned", "nachname": "Ungrouped", "vcardRoundtrip": ["CATEGORIES:MY CONTACTS"]},
            {"id": "owned-custom-group", "vorname": "Owned", "nachname": "Custom", "vcardRoundtrip": ["CATEGORIES:Owned\\, custom"]}]
           if os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_FILTER_ONLY") == "1" else [])],
        "jahrestage": [{"id": "owned-excluded-birthday", "kontaktId": "owned-excluded-person", "name": "Owned Patient", "datum": "1980-11-18", "typ": "birthday"},
            {"id": "owned-included-birthday", "kontaktId": "owned-included-person", "name": "Owned Colleague", "datum": "1981-11-18", "typ": "birthday"}]}
       if os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_EXCLUSIONS_ONLY") == "1" or os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_FILTER_ONLY") == "1" else {}),
    **({"kontakte": [{"id": "owned-provider-review", "uid": "owned-review-local-uid", "vorname": "Local", "nachname": "Review", "sync": True,
        "telefone": [{"wert": "+49305550123", "typen": ["CELL"]}],
        "syncQuellen": {"generic-dav-addressbook:owned-review": {"id": "/owned-person.vcf", "etag": '"v1"'}, "unrelated": {"id": "preserve"}},
        "kontaktProviderKonflikte": {"generic-dav-addressbook:owned-review": {"transport": "dav", "entfernt": False,
            "kontakt": {"uid": "owned-review-local-uid", "vorname": "Remote", "nachname": "Review", "telefone": [{"wert": "+49305550124", "typen": ["CELL"]}]},
            "mapping": {"id": "/owned-person.vcf", "etag": '"v2"', "inhaltFormat": "linux-1", "inhaltSha256": "owned-review-hash"}}}}]}
       if os.environ.get("MAGNOLIE_MCP_PROBE_PROVIDER_REVIEW") == "1" else {}),
    "notizen": [{"id": "owned-native-fixture", "titel": "Owned fixture",
    "text": "No user data", "html": "No user data"},
        *([{"id": "owned-native-unselected", "titel": "Unselected owned fixture", "text": "UNSELECTED MUST NOT BE SENT", "html": "UNSELECTED MUST NOT BE SENT"}]
          if os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_PDF_ONLY") == "1" or os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_ONLY") == "1" else [])], "aufgaben": [{"id": "owned-native-series",
    "uid": "owned-native-series-uid", "titel": "Owned series fixture", "startDatum": "2026-01-01",
    "faellig": "2026-01-01", "startZeit": "08:00", "faelligZeit": "09:00", "icsRoundtrip": [
      "BEGIN:VTODO", "UID:owned-native-series-uid", "DTSTART:20260101T080000Z", "DUE:20260101T090000Z",
    "RRULE:FREQ=DAILY", "END:VTODO"]}], "termine": [
    {"id": "owned-readonly-event", "uid": "owned-readonly-event-uid", "datum": "2026-11-15", "titel": "Owned read-only event", "icsReadOnly": True},
    {"id": "owned-provider-event", "uid": "owned-provider-event-uid", "datum": "2026-11-16", "titel": "Owned provider event",
     "sync": True, "syncKalenderUid": "owned-source", "kalenderQuelle": {"id": "owned-source", "name": "Owned source"},
     "syncQuellen": {"owned-source": {"marker": "owned-native"}}, "providerMetadaten": {"fixture": {"marker": "owned-native"}},
     "icsRoundtrip": ["BEGIN:VEVENT", "UID:owned-provider-event-uid", "DTSTART;VALUE=DATE:20261116", "X-OWNED-FIXTURE:preserve", "END:VEVENT"]}
    ], "schichten": [{"id": "owned-cleanup-shift", "name": "Owned cleanup shift", "von": "22:00", "bis": "06:00", "farbe": "#aabbcc", "art": "night"}],
    "zyklusmarker": [{"id": "owned-cleanup-cycle", "name": "Owned cleanup cycle", "symbol": "🌱", "farbe": "#b86f8e", "art": "custom"}],
    "zeiterfassung": {"enabled": False, "actor": "22222222-2222-4222-8222-222222222222", "counter": 1,
        "entries": [{"id": "23232323-2323-4323-8323-232323232323", "startMinute": 30590000, "endMinute": 30590060,
            "pauseMinute": None, "pauseMinutes": 0, "zone": "UTC", "type": "Owned local conflict", "note": "Owned local version",
            "modifiedMs": 1, "deleted": False, "clock": {"22222222-2222-4222-8222-222222222222": 1}, "pausePlan": None}],
        "conflicts": {"23232323-2323-4323-8323-232323232323": [{"id": "23232323-2323-4323-8323-232323232323", "startMinute": 30590000, "endMinute": 30590060,
            "pauseMinute": None, "pauseMinutes": 0, "zone": "UTC", "type": "Owned remote conflict", "note": "Owned competing version",
            "modifiedMs": 1, "deleted": False, "clock": {"33333333-3333-4333-8333-333333333333": 1}, "pausePlan": None}]}}, "einstellungen": {
    "allgemein": {"wiederherstellungsintervall": "manual", "tray": {"aktiv": False},
        **({"handbuchHinweisGezeigt": True} if TRAY_SOAK_SECONDS else {})},
    **({"notizUebersicht": {"view": "default", "sort": "manual", "collapsed": False, "groups": {}}}
       if TRAY_SOAK_SECONDS else {}),
    "update": {"automatisch": False}, "sync": {"beimStart": False,
        **({"kalenderUid": "owned-offline-sync", "kalenderUids": ["owned-offline-sync"]} if os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_SETTINGS_ONLY") == "1" else {})},
    "ort": {"land": "DE", "region": "DE-BE", "ferien": False, "alleRegionen": False},
    "erinnerung": {"an": False, "wecken": False, "jahrestage": {"an": False}}}}))
if LARGE_BOOK_ROWS:
    book = json.loads(data_file.read_text())
    book["einstellungen"]["allgemein"]["handbuchHinweisGezeigt"] = True
    book["kontakte"] = []
    book["jahrestage"] = []
    days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(365)]
    for i in range(LARGE_BOOK_ROWS):
        day = days[i % len(days)]
        suffix = f"{i:05d}"
        appointment = {"id": "scale-event-" + suffix, "titel": "Fixture event " + suffix,
                       "datum": day, "zeit": "10:00", "endZeit": "10:30"}
        if i % 500 == 0:
            appointment.update(uid=appointment["id"], icsRoundtrip=[
                "BEGIN:VEVENT", "UID:" + appointment["id"], "DTSTART:" + day.replace("-", "") + "T100000",
                "DTEND:" + day.replace("-", "") + "T103000", "RRULE:FREQ=WEEKLY;COUNT=3", "END:VEVENT"])
        book["termine"].append(appointment)
        book["aufgaben"].append({"id": "scale-task-" + suffix, "titel": "Fixture task " + suffix, "faellig": day})
        book["kontakte"].append({"id": "scale-contact-" + suffix, "vorname": "Fixture", "nachname": "Contact " + suffix,
                                "emails": [f"contact-{suffix}@example.test"]})
        book["notizen"].append({"id": "scale-note-" + suffix, "titel": "Fixture note " + suffix,
                               "text": "Synthetic book data.", "html": "<p>Synthetic book data.</p>"})
        book["jahrestage"].append({"id": "scale-anniversary-" + suffix, "name": "Fixture anniversary " + suffix,
                                  "datum": "1990" + day[4:], "typ": "other"})
    domains = ("termine", "aufgaben", "kontakte", "notizen", "jahrestage")
    for key in domains:
        del book[key][LARGE_BOOK_ROWS:]
    data_file.write_text(json.dumps(book, separators=(",", ":")), encoding="utf-8")
    with data_file.open("rb") as source:
        fixture_sha = hashlib.file_digest(source, "sha256").hexdigest()
    state_fixture = {"bytes": data_file.stat().st_size, "sha256": fixture_sha,
                     "counts": {key: len(book[key]) for key in domains},
                     "generated_appointment_series": sum(
                         any(line.startswith("RRULE:") for line in item.get("icsRoundtrip", ()))
                         for item in book["termine"])}
    del book
elif TRAY_SOAK_SECONDS:
    fixture_data = json.loads(data_file.read_text())
    state_fixture = {**file_fingerprint(data_file),
                     "counts": {key: len(fixture_data.get(key, [])) for key in
                                ("termine", "aufgaben", "kontakte", "notizen", "jahrestage")}}
    del fixture_data
loader = importlib.machinery.SourceFileLoader("magnolie_mcp_native_product", str(ROOT / "bin/magnolie-organizer"))
spec = importlib.util.spec_from_loader(loader.name, loader)
product = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = product
loader.exec_module(product)
assert product.GTK_OK and product.WEBKIT_OK
if LARGE_BOOK_SAVE_TRACE or LARGE_BOOK_PHASE_TRACE:
    import magnolie_native_book_json

    def trace_save(function):
        @wraps(function)
        def measured(*args, **kwargs):
            start = time.monotonic()
            structured = None
            if function.__name__ == "bei_nachricht" and len(args) > 2 and args[2] is not None:
                result = args[2]
                structured = (result.get_js_value() if hasattr(result, "get_js_value") else result).is_array()

            def emit(marker):
                fields = ({"phase": function.__qualname__, "marker": marker, "monotonic": time.monotonic(),
                           "duration_ms": (time.monotonic() - start) * 1000,
                           "thread": threading.current_thread().name, "file_bytes": data_file.stat().st_size})
                rss = next((line for line in Path("/proc/self/status").read_text().splitlines()
                            if line.startswith("VmRSS:")), "")
                fields["host_rss"] = rss
                if structured is not None:
                    fields["structured_bridge"] = structured
                print("LARGE_BOOK_SAVE_PHASE " + json.dumps(fields), flush=True)

            emit("begin")
            try:
                return function(*args, **kwargs)
            finally:
                emit("end")
        return measured

    for module, names in ((product, ("journal_inhalt_geaendert", "speichere_text", "erinnerungsdaten_schreiben")),
                          (magnolie_native_book_json, ("book_hash",))):
        for name in names:
            setattr(module, name, trace_save(getattr(module, name)))
    product.BaumSyncSnapshot.fingerprint = staticmethod(trace_save(product.BaumSyncSnapshot.fingerprint))
    product.Fenster._journal_snapshot = trace_save(product.Fenster._journal_snapshot)
    if LARGE_BOOK_PHASE_TRACE:
        product.Fenster.bei_nachricht = trace_save(product.Fenster.bei_nachricht)
product._REGIONAL = product.regional_einstellungen(dict(product._REGIONAL, timeZone="UTC", language="en", formatLocale="en-GB"))
state = {"started": False, "passed": False, "error": None, "transport_blocked": False, "activation_private": True, "network_isolated": BACKGROUND_PROBE}
def unrelated_transport(*_args, **_kwargs):
    state["transport_blocked"] = True
    raise RuntimeError("Handset transports are unavailable in this native book fixture")
if os.environ.get("MAGNOLIE_MCP_PROBE_KDE_ONLY") != "1":
    product._kdeconnect_backend = unrelated_transport
SMS_PROBE = os.environ.get("MAGNOLIE_MCP_PROBE_SMS_PREFERENCES_ONLY") == "1"
if SMS_PROBE:
    assert product._kdeconnect_backend is unrelated_transport
    dispatch = product.Fenster.bei_nachricht
    receive = product.Fenster._kde_receive_settings
    initial_receive = {"cmd": "kde_receive_settings", "deviceId": "", "files": False,
                       "clipboard": False, "clipboardAutomatic": False, "chooseDirectory": False, "directory": ""}
    startup = ["debug_startphase", "kde_receive_settings", "baum_stand", "telefon_stand"]
    sms = state["sms_native"] = {"active": False, "startup": [], "blocked": [], "commands": [], "rejected": []}
    startup_blocked = threading.Event()

    def sms_backend(*args, **kwargs):
        # The dispatcher starts a worker. Require both the exact native caller
        # and its dispatch closure, not just a thread name or an early timestamp.
        kind = "unexpected"
        try:
            caller = sys._getframe(1)
            source = caller.f_back
            if (not sms["active"] and sms["startup"][:2] == startup[:2]
                    and caller.f_code is receive.__code__ and caller.f_locals["self"] is window
                    and any(source.f_code is code for code in dispatch.__code__.co_consts)
                    and source.f_locals["nachricht"] == initial_receive
                    and args == (window._kde_ereignis,) and not kwargs):
                kind = "startup_receive_disabled"
        finally:
            sms["blocked"].append(kind)
            try:
                unrelated_transport(*args, **kwargs)
            finally:
                startup_blocked.set()

    def sms_dispatch(self, inhalte, ergebnis=None):
        # This small book uses JSON envelopes only. Fail closed even when
        # WebKit swallows a callback exception or a command would run async.
        cmd = None
        try:
            value = ergebnis.get_js_value() if hasattr(ergebnis, "get_js_value") else ergebnis
            message = json.loads(inhalte if ergebnis is None else value.to_string())
            cmd = message["cmd"]
            if not isinstance(cmd, str) or not cmd:
                raise ValueError
            if sms["active"]:
                if cmd == "speichern":
                    if set(message) != {"cmd", "id", "text", "baumSyncLauf"} or message["baumSyncLauf"] is not None:
                        raise ValueError
                    book = json.loads(message["text"])
                    if book["smsPlanung"] != [] or book["einstellungen"]["adressen"]["smsSchedulingEnabled"] is not False:
                        raise ValueError
                elif cmd != "mcp_antwort" or set(message) != {"cmd", "session", "invocation", "response"}:
                    raise ValueError
                sms["commands"].append(cmd)
            elif cmd in startup:
                if cmd != startup[len(sms["startup"])]:
                    raise ValueError
                if cmd == "kde_receive_settings" and (message != initial_receive or any(
                        message[key] is not False for key in initial_receive if initial_receive[key] is False)):
                    raise ValueError
                sms["startup"].append(cmd)
            elif cmd.startswith(("kde_", "telefon_", "sms_")):
                raise ValueError
        except Exception:
            sms["rejected"].append(cmd if isinstance(cmd, str) else "unclassified")
            return
        return dispatch(self, inhalte, ergebnis)

    product._kdeconnect_backend = sms_backend
    product.Fenster.bei_nachricht = sms_dispatch

    def check_sms_native():
        assert state["transport_blocked"] and sms["blocked"] == ["startup_receive_disabled"], sms
        assert sms["startup"] == startup and not sms["rejected"], sms
        # Duration: read, write, read, write, stale, read. Then route
        # snapshot and twice (write, read, stale, read). Each write saves first.
        reply, save = ["mcp_antwort"], ["speichern", "mcp_antwort"]
        assert sms["commands"] == reply + save + reply + save + reply * 3 + (save + reply * 3) * 2, sms

product.kdeconnect_sms_stand = lambda *_args, **_kwargs: {
    "available": False, "device_count": 0, "device_id": "", "reason": "isolated_book_fixture", "pairing_state": "idle"}
if os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_SETTINGS_ONLY") == "1":
    try:
        # This owned-source fixture exercises real EDS, not an Akonadi server.
        product.akonadi_helper_finden = lambda: None
        state["akonadi_transport_blocked"] = True
        assert product.eds_laden() and product._EDS["buch_ok"], "Owned EDS fixture requires installed calendar/address-book types"
        owned_registry = product.eds_registry()
        for source_id, extension, label in (
                ("owned-mcp-calendar", product._EDS["EDataServer"].SOURCE_EXTENSION_CALENDAR, "Owned MCP calendar"),
                ("owned-mcp-addressbook", product._EDS["EDataServer"].SOURCE_EXTENSION_ADDRESS_BOOK, "Owned MCP address book")):
            source = product._EDS["EDataServer"].Source.new_with_uid(source_id, None)
            source.set_parent("local-stub"); source.set_enabled(True); source.set_display_name(label)
            source.get_extension(extension).set_backend_name("local")
            assert owned_registry.commit_source_sync(source, None), "Owned EDS source was not committed"
    except BaseException:
        try:
            stop_private_secret_service()
            temporary.cleanup()
        except BaseException:
            temporary._finalizer.detach()  # Keep an uncertain mounted tree for diagnosis.
            raise
        raise
tree_fixture = None
if os.environ.get("MAGNOLIE_MCP_PROBE_TREE_ONLY") == "1":
    tree_state = product.baum_schluessel_erzeugen("Owned native tree")
    tree_remote = product.baum_schluessel_erzeugen("Owned sender")
    tree_peer = product.baum_partner_aufnehmen(tree_state, tree_remote["name"], tree_remote["kennung"], tree_remote["oeffentlich"], "127.0.0.1", product.BAUM_PORT)
    tree_peer["bestaetigt"] = True; tree_peer["wartet"] = False; tree_peer["vertraut"] = False; tree_peer["kontaktLoeschen"] = True
    product.baum_schreiben(tree_state)
    tree_fixture = {"id": "owned-native-tree-inbox", "von": tree_peer["kennung"], "vonName": "Owned sender",
        "inhalt": {"art": "aufgabe", "id": "owned-native-remote-task", "titel": "Owned native tree 🌸 task", "notiz": "Owned incoming body", "herkunft": tree_peer["kennung"], "geaendert": 1792281600000}}
    tree_contact_fixture = {"id": "owned-native-tree-contact", "von": tree_peer["kennung"], "vonName": "Owned sender",
        "inhalt": {"art": "kontakt_sync", "fassung": 2, "freigabeId": "owned-native-contact-share", "quelle": tree_peer["kennung"], "version": 1,
            "kontakt": {"vorname": "OwnedTree", "nachname": "Contact", "notiz": "Owned contact body", "telefone": [], "emailEintraege": [], "anschriften": []}}}
    product.baum_eingang_schreiben([tree_fixture, tree_contact_fixture])
window_started = time.monotonic()
if LARGE_BOOK_ROWS and not TRAY_SOAK_SECONDS:
    product.debug_einrichten()
window = product.Fenster(str(ROOT / "web"))
# This fixture proves the book/MCP/save path, not handset or tree transport.
# Keep unrelated startup transports inactive instead of binding another host listener.
window._telefon_stand_melden = lambda: None
window._telefon_dienst_pflegen = lambda: None
window._baum_dienst_pflegen = lambda: None
phone_fixture = None
kde_fixture = None
if any(os.environ.get(flag) == "1" for flag in ("MAGNOLIE_MCP_PROBE_PHONE_ONLY", "MAGNOLIE_MCP_PROBE_NOTES_SETTINGS_ONLY", "MAGNOLIE_MCP_PROBE_NOTES_LEGACY_ONLY")):
    import magnolie_telefon as phone_protocol
    class OwnedNoBluetooth:
        def availability(self): return False, "owned_fixture"
        def paired_devices(self): return []
        def paired(self, _address): return False
    phone_fixture = phone_protocol.PhoneService(str(data_file.parent / "telefon"), "Owned native phone-control desktop", callback=window._telefon_ereignis, bluetooth_backend=OwnedNoBluetooth())
    phone_fixture.enabled = False; phone_fixture.store.save_settings(False)
    phone_fixture.store.peers = [{"device_id": "11111111-1111-4111-8111-111111111111", "display_name": "Owned native phone-control fixture", "static_public": phone_protocol.b64(os.urandom(32)), "state": "paired",
        "grants": phone_protocol.desktop_grants(), "local_grants": phone_protocol.desktop_grants(), "capabilities": {}, "last_contact_ms": 0,
        "bluetooth": {"enabled": False, "address": ""}, "personal_sync": {"own_device": False, "remote_own_device": False, "auto_wifi": False, "last_report": {}}}]
    phone_fixture.store.save_peers()
    if os.environ.get("MAGNOLIE_MCP_PROBE_NOTES_SETTINGS_ONLY") == "1":
        phone_fixture.store.peers[0]["capabilities"] = phone_protocol.desktop_capabilities()
        phone_fixture.store.save_peers()
    if os.environ.get("MAGNOLIE_MCP_PROBE_NOTES_LEGACY_ONLY") == "1":
        phone_fixture.store.peers[0]["capabilities"] = phone_protocol.desktop_capabilities()
        for name in ("personal_notes_sync", "personal_tasks_sync"):
            phone_fixture.store.peers[0]["capabilities"]["items"][name]["versions"] = [1, 2, 3, 4, 5, 7]
        phone_fixture.store.save_peers()
    window._telefon = phone_fixture
    window._telefon_dienst_pflegen = lambda start_listener=True: False
call_fixture = None
if os.environ.get("MAGNOLIE_MCP_PROBE_CALL_ONLY") == "1":
    import magnolie_telefon as phone_protocol
    class OwnedCallBluetooth:
        def availability(self): return False, "owned_fixture"
        def paired_devices(self): return []
        def paired(self, _address): return False
    call_events, call_requests = [], []
    phone_fixture = phone_protocol.PhoneService(str(data_file.parent / "telefon"), "Owned call desktop",
        callback=lambda *args: call_events.append(args), bluetooth_backend=OwnedCallBluetooth())
    call_peer = {"device_id": "11111111-1111-4111-8111-111111111111", "display_name": "Owned synthetic call peer",
        "static_public": phone_protocol.b64(os.urandom(32)), "state": "paired", "capabilities": phone_protocol.desktop_capabilities(),
        "grants": phone_protocol.desktop_grants(), "local_grants": phone_protocol.desktop_grants(), "last_contact_ms": 0,
        "bluetooth": {"enabled": False, "address": ""}, "personal_sync": {"own_device": False, "remote_own_device": False, "auto_wifi": False, "last_report": {}}}
    for name in ("incoming_call_state", "answer_call", "end_call"):
        call_peer["grants"]["grants"][name] = True; call_peer["local_grants"]["grants"][name] = True
    phone_fixture.store.peers = [call_peer]; phone_fixture.store.save_peers()
    phone_fixture.enabled = True; phone_fixture.store.save_settings(True)
    class OwnedCallChannel:
        def __init__(self): self.sock = self
        def close(self): pass
        def shutdown(self, _how): pass
        def send(self, value):
            if value.get("kind") not in ("dial_request.command", "answer_call.command", "end_call.command"): return
            assert not phone_fixture.lock._is_owned()
            call_requests.append(json.loads(json.dumps(value)))
            body = value["body"]; now = phone_protocol.now_ms()
            result = {"state": "submitted", "error": "none", "occurred_ms": now}
            if value["kind"] == "dial_request.command": result["client_ref"] = body["client_ref"]
            else: result.update(command_ref=body["command_ref"], call_ref=body["call_ref"])
            phone_fixture._payload(call_peer, self, {"type": "message", "v": 1, "message_id": str(__import__("uuid").uuid4()),
                "kind": value["kind"].replace(".command", ".result"), "created_ms": now, "expires_ms": now + 60000, "body": result})
    call_channel = OwnedCallChannel(); phone_fixture.connections[call_peer["device_id"]] = call_channel
    phone_fixture.connection_transports[call_peer["device_id"]] = "wifi"
    for kind, body in (("capabilities.update", call_peer["capabilities"]), ("grants.update", call_peer["grants"])):
        phone_fixture._observe_note_control(call_peer, call_channel, kind, body)
    window._telefon = phone_fixture; window._telefon_dienst_pflegen = lambda start_listener=True: False
    call_fixture = (call_peer, call_channel, call_requests, call_events)
device_status_fixture = None
if os.environ.get("MAGNOLIE_MCP_PROBE_DEVICE_STATUS_ONLY") == "1":
    import magnolie_telefon as status_phone
    class OwnedStatusBluetooth:
        def availability(self): return False, "owned_fixture"
        def paired_devices(self): return []
        def paired(self, _address): return False
    status_events = []
    phone_fixture = status_phone.PhoneService(str(data_file.parent / "telefon"), "Owned native device-status desktop",
        callback=lambda *args: status_events.append(args), bluetooth_backend=OwnedStatusBluetooth())
    status_peer = {"device_id": "11111111-1111-4111-8111-111111111111", "display_name": "Owned synthetic status phone",
        "static_public": status_phone.b64(os.urandom(32)), "state": "paired", "capabilities": status_phone.desktop_capabilities(),
        "grants": status_phone.desktop_grants(), "local_grants": status_phone.desktop_grants(), "last_contact_ms": 0,
        "bluetooth": {"enabled": False, "address": ""}, "personal_sync": {"own_device": True, "remote_own_device": True, "auto_wifi": False, "last_report": {}}}
    status_peer["capabilities"]["items"]["device_status"] = {"available": True, "versions": [1, 2, 3, 4]}
    status_peer["grants"]["grants"]["device_status"] = True
    status_peer["local_grants"]["grants"]["device_status"] = True
    phone_fixture.store.peers = [status_peer]; phone_fixture.store.save_peers(); phone_fixture.enabled = True; phone_fixture.store.save_settings(True)
    status_requests = []
    class OwnedStatusChannel:
        def __init__(self): self.sock = self
        def send(self, value):
            if value.get("kind") != "device_status.request": return
            body = value["body"]; status_requests.append(dict(body))
            report = json.loads((ROOT / "pruefungen/telefon-control-contract.json").read_text())["device_status_v3"]
            report.update(request_id=body["request_id"], captured_ms=status_phone.now_ms())
            if body.get("version") == 4:
                assert body["include_identifiers"] is True
                report.update(version=4, identifiers={"phone_number": {"status": "permission_missing", "value": ""},
                    "serial": {"status": "os_restricted", "value": ""}, "imei": {"status": "available", "value": "000000000000001"}})
            now = status_phone.now_ms()
            phone_fixture._payload(status_peer, self, {"type": "message", "v": 1, "message_id": str(__import__("uuid").uuid4()),
                "kind": "device_status.report", "created_ms": now, "expires_ms": now + 60000, "body": report})
        def close(self): pass
        def shutdown(self, _how): pass
    status_channel = OwnedStatusChannel(); phone_fixture.connections[status_peer["device_id"]] = status_channel
    phone_fixture.connection_transports[status_peer["device_id"]] = "wifi"
    phone_fixture.note_controls[status_channel] = {"capabilities.update": status_peer["capabilities"], "grants.update": status_peer["grants"],
        "personal_sync.settings": {"format": 1, "own_device": True}}
    window._telefon = phone_fixture; window._telefon_dienst_pflegen = lambda start_listener=True: False
    device_status_fixture = (status_peer, status_requests, status_events)
if os.environ.get("MAGNOLIE_MCP_PROBE_KDE_ONLY") == "1":
    import magnolie_kdeconnect as kde_protocol
    kde_fixture = kde_protocol.KDEConnectSMSBackend(str(data_file.parent / "kdeconnect"), "Owned native KDE-control desktop")
    kde_remote = kde_protocol.IdentityStore(str(data_file.parent / "owned-kde-remote"), "Owned native KDE-control peer")
    kde_fixture.store.confirm_peer_and_cleanup(kde_remote.device_id, kde_remote.device_name, kde_remote.certificate, "127.0.0.1", 1716)
    product._KDECONNECT_BACKEND = kde_fixture
note_send_handoffs = []
if os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_ONLY") == "1":
    import magnolie_versand as note_sender
    def owned_send_settings():
        with window._daten_sperre:
            assert not window._gesperrt and isinstance(window._aktuelle_daten, dict)
            return dict((window._aktuelle_daten.get("einstellungen") or {}).get("versand") or {})
    def owned_send_pdf(html, path, callback):
        return product.drucken(html, name="selected-notes", ordner=str(Path(path).parent), rueckmeldung=callback, pdf_ziel=path)
    def owned_send_adapter(arguments):
        kind = "fax" if arguments[0].endswith("sendfax") else "email"
        pdf = Path(arguments[-1] if kind == "fax" else arguments[-2])
        text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, timeout=5, check=True).stdout
        assert "No user data" in text and "UNSELECTED MUST NOT BE SENT" not in text
        note_send_handoffs.append({"kind": kind, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(), "arguments": arguments})
        return subprocess.CompletedProcess(arguments, 0)
    window._notiz_versand_dienst = note_sender.SendJobs(Path(os.environ["XDG_CACHE_HOME"]) / "magnolie-organizer" / "versand",
        owned_send_settings, owned_send_pdf, which=lambda name: "/owned/" + name,
        discover_mail=lambda: {"id": "owned-mail.desktop", "name": "Owned synthetic mail adapter"}, runner=owned_send_adapter)
window.show_all()
owned = []


def private_tray_host():
    """Same private StatusNotifierWatcher used by the native tray settings check."""
    ready, registered = threading.Event(), threading.Event()
    fixture = {"previous_desktop": os.environ.get("XDG_CURRENT_DESKTOP"),
               "original": dict(window._tray_einstellungen), "registered": registered}
    def setup():
        try:
            os.environ["XDG_CURRENT_DESKTOP"] = "KDE"
            xml = """<node><interface name="org.kde.StatusNotifierWatcher">
              <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
              <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
              <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
              <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
              <property name="ProtocolVersion" type="i" access="read"/>
              <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
            </interface></node>"""
            def method(connection, sender, object_path, interface, name, parameters, invocation):
                if name == "RegisterStatusNotifierItem":
                    item = parameters.unpack()[0]
                    fixture["item"] = (sender, item) if item.startswith("/") else (item, "/StatusNotifierItem")
                    registered.set()
                invocation.return_value(GLib.Variant("()", ()))
            def prop(_connection, _sender, _path, _interface, name):
                if name == "IsStatusNotifierHostRegistered": return GLib.Variant("b", True)
                if name == "ProtocolVersion": return GLib.Variant("i", 0)
                return GLib.Variant("as", [])
            fixture["registration"] = native_bus.register_object("/StatusNotifierWatcher",
                Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], method, prop, None)
            result = native_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                GLib.Variant("(su)", ("org.kde.StatusNotifierWatcher", 0)), GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
            assert result.unpack()[0] == 1
            fixture["owned"] = True
        except BaseException:
            fixture["error"] = traceback.format_exc(limit=3)
        ready.set()
        return False
    GLib.idle_add(setup)
    assert ready.wait(5) and "error" not in fixture, fixture
    return fixture


def gui(action):
    # Worker-side waits leave GTK/WebKit and native callbacks running normally.
    done, result = threading.Event(), {}
    def run():
        try: result["value"] = action()
        except BaseException: result["error"] = traceback.format_exc(limit=4)
        finally: done.set()
        return False
    GLib.idle_add(run)
    assert done.wait(10) and "error" not in result, result
    return result.get("value")


def javascript(script):
    done, result = threading.Event(), {}
    def finished(view, task, *_args):
        try: result["value"] = json.loads(view.evaluate_javascript_finish(task).to_string())
        except BaseException: result["error"] = traceback.format_exc(limit=4)
        finally: done.set()
    gui(lambda: window.ansicht.evaluate_javascript(script, -1, None, None, None, finished, None))
    assert done.wait(20 if LARGE_BOOK_ROWS else 10) and "error" not in result, result
    return result["value"]


def resource_processes(*, detailed=True):
    # Walk only this probe's process tree, including its WebKit renderer.
    pending, processes, seen = [os.getpid()], [], set()
    ticks = os.sysconf("SC_CLK_TCK")
    while pending:
        pid = pending.pop()
        if pid in seen: continue
        seen.add(pid)
        try:
            base = Path("/proc") / str(pid)
            status = dict(line.split(":", 1) for line in (base / "status").read_text().splitlines() if ":" in line)
            stat = (base / "stat").read_text().rsplit(")", 1)[1].split()
            fds = pss = None
            if detailed:
                try: fds = len(list((base / "fd").iterdir()))
                except PermissionError: pass
                try:
                    rollup = dict(line.split(":", 1) for line in (base / "smaps_rollup").read_text().splitlines() if ":" in line)
                    pss = int(rollup["Pss"].split()[0]) * 1024
                except PermissionError: pass
            processes.append({"pid": pid, "start_ticks": int(stat[19]), "name": status["Name"].strip(),
                "rss_bytes": int(status.get("VmRSS", "0 kB").split()[0]) * 1024,
                "rss_peak_bytes": int(status.get("VmHWM", "0 kB").split()[0]) * 1024,
                "pss_bytes": pss, "cpu_ms": (int(stat[11]) + int(stat[12])) * 1000 / ticks,
                "threads": int(status["Threads"]), "fds": fds})
            for task in (base / "task").iterdir():
                pending.extend(int(child) for child in (task / "children").read_text().split())
        except (FileNotFoundError, ProcessLookupError):
            continue
    return processes


def tray_soak_wait(seconds):
    if TRAY_SOAK_STOP.wait(max(0, seconds)):
        raise InterruptedError("Tray probe interrupted; this is not a completed duration test")


def request_tray_soak_stop(signum, _frame):
    state["tray_stop_signal"] = signum
    TRAY_SOAK_STOP.set()


def tray_soak():
    global TRAY_SOAK_EVIDENCE
    evidence = TRAY_SOAK_EVIDENCE = TraySoakEvidence(TRAY_SOAK_OPTIONS)
    fixture = None
    prepared = time.monotonic()
    started = finished = None
    cycle = 0
    completed = False
    data_unchanged = disk_unchanged = source_unchanged = None
    renderer_after = disk_after = source_after = None
    renderer_terminations = []
    termination_handler = None
    failure = None
    sections = ("kalender", "jahrestage", "notizen", "adressen", "aufgaben", "planer")

    def check_running():
        if renderer_terminations:
            raise RuntimeError("WebKit renderer terminated during tray probe: " + str(renderer_terminations[0]))
        tray_soak_wait(0)

    def wait(seconds):
        try:
            tray_soak_wait(seconds)
        finally:
            check_running()

    def renderer_terminated(_view, reason):
        if not renderer_terminations:
            renderer_terminations.append({"reason": str(reason),
                "elapsed_s": None if started is None else time.monotonic() - started})
        TRAY_SOAK_STOP.set()

    def timed_check(deadline):
        check_running()
        if time.monotonic() >= deadline:
            raise TimeoutError("Tray preparation or final verification exceeded 240 seconds")

    def saved_baseline(deadline):
        # Use the product's real acknowledgement, including pending startup saves.
        # No cache clearing, data reset or forced garbage collection is performed.
        javascript("""(() => {
          window.magnolieTraySave = {status: 'pending'};
          OrganizerTest.nachDauerhaftemSpeichern(
            () => { window.magnolieTraySave = {status: 'saved'}; },
            error => { window.magnolieTraySave = {status: 'failed', error: String(error)}; });
          return JSON.stringify(true);
        })()""")
        while True:
            timed_check(deadline)
            result = javascript("JSON.stringify(window.magnolieTraySave)")
            if result["status"] == "saved":
                return
            if result["status"] != "pending":
                raise RuntimeError("Tray baseline SaveACK failed: " + str(result))
            wait(0.1)

    def navigate(section):
        before = time.monotonic()
        actual = javascript("(() => { document.querySelector('[data-fokus=\"register:" + section + "\"]').click(); return JSON.stringify(OrganizerTest.zustand().sektion); })()")
        assert actual == section, (section, actual)
        return (time.monotonic() - before) * 1000

    def resources(phase, response=None, hidden_since=None, visible=None):
        check_running()
        processes = resource_processes()
        sample = {"elapsed_s": time.monotonic() - started, "phase": phase,
            "response_ms": response, "processes": processes, "cycle": cycle,
            "hidden_elapsed_s": None if hidden_since is None else time.monotonic() - hidden_since,
            "rss_bytes": sum(p["rss_bytes"] for p in processes),
            "cpu_ms": sum(p["cpu_ms"] for p in processes)}
        if visible is not None:
            sample["window_visible"] = visible
        evidence.sample(sample)

    try:
        evidence.write("start", {
            "schema_version": 2, "started_unix_ns": time.time_ns(),
            "preparation_monotonic_s": prepared,
            "planned_duration_s": TRAY_SOAK_SECONDS, "pid": os.getpid(),
            "pid_start_ticks": int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19]),
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "probe_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "options": TRAY_SOAK_OPTIONS,
            "scope": "isolated source GTK/Tray fixture; not complete issue #395 acceptance",
            "transports_tested": False, "reminders_tested": False,
            "suspend_resume_tested": False, "large_book_tested": bool(LARGE_BOOK_ROWS),
            "host_persistence_guaranteed": False,
            "response_scope": "synthetic section selection and GTK visibility acknowledgement; not paint latency",
            "cpu_counter_scope": "sum of currently live sampled processes; compare matching pid/start_ticks only"})
        termination_handler = gui(lambda: window.ansicht.connect("web-process-terminated", renderer_terminated))
        prepare_deadline = prepared + 240
        # The native MCP server exists before App.init finishes. Verify the actual
        # live fixture, without exporting its entire normalized 250k-entry book.
        count_script = "JSON.stringify(Object.fromEntries(" + json.dumps(list(state_fixture["counts"])) + ".map(key => [key, (OrganizerTest.daten()[key] || []).length])))"
        while True:
            timed_check(prepare_deadline)
            counts = javascript(count_script)
            if counts == state_fixture["counts"]:
                break
            wait(0.1)
        fixture = private_tray_host()
        gui(lambda: window._tray_einstellungen_setzen(dict(fixture["original"], aktiv=True, autostart=False)))
        assert fixture["registered"].wait(5), "Real tray indicator did not register"
        javascript("(() => { document.querySelector('#deckel').click(); return JSON.stringify(true); })()")
        wait(2)
        # Initialize the same views once before establishing an acknowledged
        # baseline; lazy view settings must not look like unexplained data loss.
        for section in sections:
            navigate(section)
        saved_baseline(prepare_deadline)
        original = renderer_fingerprint(javascript, lambda: timed_check(prepare_deadline))
        assert all(original["counts"].get(key) == count for key, count in state_fixture["counts"].items()), original["counts"]
        disk_before = file_fingerprint(data_file)
        source_before = source_fingerprint(ROOT, Path(__file__))
        assert source_before == TRAY_SOAK_SOURCE, "Product sources changed during preparation"
        timed_check(prepare_deadline)
        started = time.monotonic()
        evidence.write("ready", {"started_monotonic_s": started,
            "preparation_s": started - prepared, "fixture": state_fixture,
            "source": source_before, "renderer": original, "disk": disk_before})
        until = started + TRAY_SOAK_SECONDS
        while time.monotonic() < until:
            check_running()
            for section in sections:
                resources("navigate-" + section, navigate(section))
            width, height = ((1000, 720), (1440, 900), (1200, 800))[cycle % 3]
            gui(lambda: window.resize(width, height))
            wait(0.5)
            before = time.monotonic()
            gui(lambda: window._tray_menu.get_children()[1].activate())
            assert not gui(window.get_visible), "Product tray hide did not hide the window"
            hidden_since = time.monotonic()
            resources("tray-hidden", (hidden_since - before) * 1000, hidden_since, False)
            # Complete the final hide/idle/restore cycle even if slow navigation
            # consumed the remaining budget. Its minimum idle adds at most 1 s.
            idle_until = hidden_since + min(TRAY_SOAK_OPTIONS["idle_seconds"], max(1, until - hidden_since))
            while time.monotonic() < idle_until:
                wait(min(TRAY_SOAK_OPTIONS["sample_seconds"], max(0, idle_until - time.monotonic())))
                # Read only native visibility and process resources. Do not evaluate
                # JavaScript or interact with a hidden page to keep its timers awake.
                visible = gui(window.get_visible)
                assert not visible, "Product window became visible during tray idle"
                if time.monotonic() < idle_until:
                    resources("tray-idle-sample", hidden_since=hidden_since, visible=visible)
            # Sampling itself takes time and may cross idle_until. Always write
            # an explicit endpoint instead of losing it at that boundary.
            visible = gui(window.get_visible)
            assert not visible, "Product window became visible at the end of tray idle"
            resources("tray-idle", hidden_since=hidden_since, visible=visible)
            before = time.monotonic()
            gui(lambda: window._tray_menu.get_children()[0].activate())
            assert gui(window.get_visible), "Actual tray menu did not restore the window"
            response = (time.monotonic() - before) * 1000
            wait(0.5)
            assert javascript("JSON.stringify(OrganizerTest.zustand().sektion)") == "planer"
            resources("tray-restored", response, visible=True)
            cycle += 1
        # Freeze active duration before final SaveACK, fingerprints and cleanup.
        finished = time.monotonic()
        verify_deadline = finished + 240
        saved_baseline(verify_deadline)
        renderer_after = renderer_fingerprint(javascript, lambda: timed_check(verify_deadline))
        data_unchanged = renderer_after == original
        disk_after = file_fingerprint(data_file)
        disk_unchanged = disk_after == disk_before
        source_after = {"sha256": source_fingerprint(ROOT, Path(__file__))["sha256"]}
        source_unchanged = source_after["sha256"] == source_before["sha256"]
        assert cycle and evidence.all["tray-idle"]["count"], "No completed tray idle cycle was measured"
        assert data_unchanged, "Tray/navigation changed live book content or counts"
        assert disk_unchanged, "Tray/navigation changed the acknowledged book file"
        assert source_unchanged, "Product sources changed during tray probe"
        timed_check(verify_deadline)
        completed = True
    except BaseException as error:
        failure = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        if started is not None and finished is None:
            finished = time.monotonic()
        verification_finished = time.monotonic()
        try:
            if termination_handler is not None:
                gui(lambda: window.ansicht.disconnect(termination_handler))
            if fixture is not None:
                def cleanup():
                    window._tray_einstellungen_setzen(fixture["original"])
                    native_bus.unregister_object(fixture["registration"])
                    if fixture.get("owned"):
                        native_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReleaseName",
                            GLib.Variant("(s)", ("org.kde.StatusNotifierWatcher",)), None, Gio.DBusCallFlags.NONE, 5000, None)
                    if fixture["previous_desktop"] is None: os.environ.pop("XDG_CURRENT_DESKTOP", None)
                    else: os.environ["XDG_CURRENT_DESKTOP"] = fixture["previous_desktop"]
                gui(cleanup)
            if completed and renderer_terminations:
                raise RuntimeError("WebKit renderer terminated before tray cleanup finished")
        except BaseException as error:
            completed = False
            failure = {"type": type(error).__name__, "message": "Tray cleanup: " + str(error),
                       "previous_error": failure}
            raise
        finally:
            result = {"status": "completed" if completed else ("interrupted" if TRAY_SOAK_STOP.is_set() and not renderer_terminations else "failed"),
                "duration_s": 0 if started is None else finished - started,
                "planned_duration_s": TRAY_SOAK_SECONDS,
                "preparation_s": (started or verification_finished) - prepared,
                "verification_s": 0 if finished is None else verification_finished - finished,
                "tray_cleanup_s": time.monotonic() - verification_finished,
                "cycles": cycle, "data_unchanged": data_unchanged,
                "disk_unchanged": disk_unchanged, "source_unchanged": source_unchanged,
                "renderer_after": renderer_after, "disk_after": disk_after, "source_after": source_after,
                "renderer_terminations": renderer_terminations,
                "window_resize_only": True, "synthetic_clicks": True,
                "physical_display_scaling_tested": False,
                "full_issue_395_acceptance": False, "error": failure, **evidence.summary()}
            state["tray_soak"] = result
            try:
                evidence.write("result", result)
            finally:
                evidence.close()


def client():
    process = None
    try:
        capture_private_accessibility()
        if TRAY_SOAK_SECONDS:
            tray_soak()
            state["passed"] = True
            return
        process = subprocess.Popen([sys.executable, "-B", str(ROOT / "bin/magnolie-organizer"), "--mcp-stdio"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        owned.append(process)
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        sequence = 0
        def send(value):
            process.stdin.write(json.dumps(value, ensure_ascii=False).encode() + b"\n")
            process.stdin.flush()
        def call(method, params=None):
            nonlocal sequence
            sequence += 1
            request = {"jsonrpc": "2.0", "id": sequence, "method": method}
            if params is not None:
                request["params"] = params
            send(request)
            if not selector.select(20):
                if not LARGE_BOOK_ROWS or method != "initialize":
                    raise AssertionError("Native MCP response timed out")
                # Preserve the first timeout as a measurement, then observe the
                # slow startup separately without raising the normal MCP gate.
                startup = state["large_book"]["startup"]
                startup["mcp_initialize_exceeded_20s"] = True
                until = time.monotonic() + 85
                while True:
                    startup["slow_start_samples"].append({"elapsed_ms": round((time.monotonic() - window_started) * 1000),
                        "processes": resource_processes()})
                    if selector.select(5):
                        break
                    assert time.monotonic() < until, "Large-book startup observation ended without MCP initialize"
            # Read a bounded record without buffered read-ahead across responses.
            frame = bytearray()
            while not frame.endswith(b"\n"):
                block = process.stdout.read(1)
                assert block, "Native MCP process closed stdout"
                frame.extend(block)
                assert len(frame) <= 1024 * 1024
            response = json.loads(frame)
            assert response["id"] == sequence, response
            assert "error" not in response, response
            return response["result"]
        def check_print_dialog(revision, tool="organizer_cards_print", arguments=None):
            print_probe = {"seen": False, "timer_active": True, "deadline": time.monotonic() + 12}
            def cancel_owned_print_dialog():
                for dialog in product.Gtk.Window.list_toplevels():
                    if dialog.__gtype__.name == "GtkPrintUnixDialog" and dialog.get_visible():
                        print_probe["seen"] = True
                        print_probe["timer_active"] = False
                        dialog.response(product.Gtk.ResponseType.CANCEL)
                        return False
                if time.monotonic() > print_probe["deadline"]:
                    print_probe["timer_active"] = False
                    print("Owned print dialog not observed: " + repr([(dialog.__gtype__.name, dialog.get_visible()) for dialog in product.Gtk.Window.list_toplevels()]), flush=True)
                    return False
                return True
            print_timer = product.GLib.timeout_add(50, cancel_owned_print_dialog)
            try:
                printed = call("tools/call", {"name": tool, "arguments": {
                    "expected_book_revision": revision, **(arguments if arguments is not None else {"section": "notes", "ids": ["owned-native-fixture"]})}})
                assert print_probe["seen"] and not printed["isError"], printed
                assert printed["structuredContent"]["stage"] == "dialog_returned" and printed["structuredContent"]["dialog_action"] == "cancel" and printed["structuredContent"]["paper_output_confirmed"] is False, printed
                state["print_dialog_verified"] = True
                state.setdefault("print_dialog_tools", []).append(tool)
            finally:
                if print_probe["timer_active"]:
                    product.GLib.source_remove(print_timer)
        if LARGE_BOOK_ROWS:
            state["large_book"] = {"fixture": state_fixture, "actions": [],
                                  "startup": {"mcp_initialize_exceeded_20s": False, "slow_start_samples": []}}
        result = call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "owned-native-fixture", "version": "1"}})
        assert result["serverInfo"]["name"] == "magnolie-organizer"
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        tool_page = call("tools/list")
        tools = list(tool_page["tools"])
        cursors = set()
        while "nextCursor" in tool_page:
            cursor = tool_page["nextCursor"]
            assert cursor not in cursors and len(cursors) < 100
            cursors.add(cursor)
            tool_page = call("tools/list", {"cursor": cursor})
            tools.extend(tool_page["tools"])
        assert cursors, "Native MCP fixture must exercise tool-list pagination"
        assert any(tool["name"] == "organizer_note_create" for tool in tools)
        status = call("tools/call", {"name": "organizer_status"})
        assert status["structuredContent"]["ready"] and not status["structuredContent"]["locked"], status
        if LARGE_BOOK_ROWS:
            startup_ms = round((time.monotonic() - window_started) * 1000, 2)
            counts = javascript("JSON.stringify(Object.fromEntries(" + json.dumps(list(state_fixture["counts"])) +
                                ".map(key => [key, OrganizerTest.daten()[key].length])))")
            assert counts == state_fixture["counts"], counts
            state["large_book"]["source_gtk_ready_ms"] = startup_ms
            print("LARGE_BOOK_READY " + json.dumps({"fixture": state_fixture, "source_gtk_ready_ms": startup_ms,
                  "mcp_initialize_exceeded_20s": state["large_book"]["startup"]["mcp_initialize_exceeded_20s"]}), flush=True)
            if LARGE_BOOK_STARTUP_ONLY:
                process.stdin.close()
                assert process.wait(timeout=5) == 0
                selector.close()
                state["passed"] = not state["large_book"]["startup"]["mcp_initialize_exceeded_20s"]
                return
            cgroup = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                          if line.startswith("0::"))
            memory_cgroup = Path("/sys/fs/cgroup") / cgroup.lstrip("/")
            memory_peak = memory_cgroup / "memory.peak"
            javascript("""(() => {
              let last = performance.now();
              const meter = window.magnolieScaleMeter = { gap: 0, frames: 0, result: null };
              function frame(now) {
                meter.gap = Math.max(meter.gap, now - last);
                meter.frames++;
                last = now;
                requestAnimationFrame(frame);
              }
              requestAnimationFrame(frame);
              meter.reset = () => { last = performance.now(); meter.gap = meter.frames = 0; meter.result = null; };
              return JSON.stringify(true);
            })()""")

            def sample(name, started, frame, result=None):
                record = {"action": name, "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
                          "longest_frame_gap_ms": frame["gap"], "animation_frames": frame["frames"],
                          "processes": resource_processes()}
                if memory_peak.is_file():
                    record["cgroup_memory_peak_bytes"] = int(memory_peak.read_text())
                if result is not None:
                    record["observed"] = result
                state["large_book"]["actions"].append(record)
                print("LARGE_BOOK_SAMPLE " + json.dumps(record), flush=True)

            @contextmanager
            def phase_samples(name):
                if not LARGE_BOOK_PHASE_TRACE:
                    yield
                    return
                stopped = threading.Event()

                def capture(marker):
                    memory = {}
                    for key in ("memory.current", "memory.peak", "memory.events"):
                        path = memory_cgroup / key
                        if path.is_file():
                            memory[key] = path.read_text().strip()
                    path = memory_cgroup / "memory.stat"
                    if path.is_file():
                        memory["memory.stat"] = {key: int(value) for key, value in map(str.split, path.read_text().splitlines())
                            if key in ("anon", "file", "shmem", "kernel", "pagetables")}
                    print("LARGE_BOOK_PHASE " + json.dumps({"phase": name, "marker": marker, "monotonic": time.monotonic(),
                        "memory": memory, "processes": resource_processes(detailed=False)}), flush=True)

                def capture_during():
                    while not stopped.wait(0.25):
                        capture("sample")

                capture("begin")
                worker = threading.Thread(target=capture_during, name="owned-phase-sampler", daemon=True)
                worker.start()
                try:
                    yield
                finally:
                    stopped.set()
                    worker.join(2)
                    capture("end")

            def measure(name, action):
                with phase_samples(name):
                    return measure_in_phase(name, action)

            def measure_in_phase(name, action):
                started = time.monotonic()
                javascript("""(() => {
                  const meter = window.magnolieScaleMeter;
                  meter.reset();
                  const start = performance.now();
                  Promise.resolve().then(async () => { """ + action + """ }).then(value => {
                    requestAnimationFrame(() => requestAnimationFrame(() => {
                      meter.result = { value, gap: meter.gap, frames: meter.frames,
                        browser_ms: performance.now() - start };
                    }));
                  }).catch(error => { meter.result = { error: String(error) }; });
                  return JSON.stringify(true);
                })()""")
                until = time.monotonic() + 20
                while True:
                    frame = javascript("JSON.stringify(window.magnolieScaleMeter.result)")
                    if frame is not None:
                        break
                    assert time.monotonic() < until, name
                    time.sleep(0.02)
                assert "error" not in frame and frame["frames"] >= 2, (name, frame)
                sample(name, started, frame, {"browser_ms": frame["browser_ms"], "value": frame["value"]})
                return frame["value"]

            assert measure("open-cover", """document.querySelector('#deckel').click();
                return document.querySelector('#buch').classList.contains('offen');""")
            if LARGE_BOOK_ANNIVERSARIES_ONLY:
                rows = """Array.from(document.querySelectorAll('.jahrestage-liste .zeile .obm'), node => node.textContent)"""
                first = measure("navigate-jahrestage",
                    """document.querySelector('[data-fokus="register:jahrestage"]').click(); return """ + rows + ";")
                expanded = measure("show-more-jahrestage", """const more = Array.from(document.querySelectorAll('.jahrestage-liste button'))
                    .find(button => button.textContent === 'Show more');
                    if (!more) throw new Error('Missing Show more');
                    more.click(); return """ + rows + ";")
                assert first and len(first) < len(expanded) < counts["jahrestage"]
                assert expanded[:len(first)] == first
                state["large_book"]["anniversary_order_sha256"] = hashlib.sha256(
                    json.dumps(expanded, ensure_ascii=False).encode()).hexdigest()
                process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
                return
            if not LARGE_BOOK_SAVE_ONLY:
                for section in ("kalender", "aufgaben", "adressen", "planer", "jahrestage", "notizen"):
                    selector_text = json.dumps(f'[data-fokus="register:{section}"]')
                    assert measure("navigate-" + section, f"document.querySelector({selector_text}).click(); "
                                   "return OrganizerTest.zustand().sektion;") == section
                assert measure("scroll-notes", """const list = document.querySelector('.notiz-uebersicht');
                    list.scrollTop = list.scrollHeight;
                    return list.scrollTop;""") > 0
                title = "Fixture note " + f"{LARGE_BOOK_ROWS // 2:05d}"
                assert measure("search-notes", f"""const search = document.querySelector('#notiz-suche');
                    search.value = {json.dumps(title)};
                    search.dispatchEvent(new Event('input', {{bubbles:true}}));
                    return document.querySelector('.notiz-uebersicht').textContent.includes({json.dumps(title)});""")

            note_id = "owned-native-fixture"
            note = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id}})
            javascript("window.magnolieScaleMeter.reset(); JSON.stringify(true)")
            started = time.monotonic()
            new_title = "Owned native fixture updated at scale"
            stop_sampling = threading.Event()

            def save_samples():
                while not stop_sampling.is_set():
                    used = memory_cgroup / "memory.current"
                    print("LARGE_BOOK_SAVE_SAMPLE " + json.dumps({
                        "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
                        "cgroup_bytes": int(used.read_text()) if used.is_file() else None,
                        "file_bytes": data_file.stat().st_size,
                        "processes": resource_processes(detailed=False)}), flush=True)
                    stop_sampling.wait(0.5)

            sampler = threading.Thread(target=save_samples, name="owned-book-save-sampler") if LARGE_BOOK_SAVE_ONLY else None
            if sampler is not None:
                sampler.start()
            try:
                with phase_samples("save-one-note"):
                    save = call("tools/call", {"name": "organizer_note_update", "arguments": {
                        "id": note_id, "expected_revision": note["structuredContent"]["revision"], "title": new_title}})
            finally:
                stop_sampling.set()
                if sampler is not None:
                    sampler.join(3)
            assert not save["isError"] and save["structuredContent"]["persisted"], save
            frame = javascript("JSON.stringify({ gap: window.magnolieScaleMeter.gap, frames: window.magnolieScaleMeter.frames })")
            sample("save-one-note", started, frame)
            durable = json.loads(data_file.read_text())
            assert {key: len(durable[key]) for key in counts} == counts
            assert next(note for note in durable["notizen"] if note["id"] == note_id)["titel"] == new_title
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        notes = call("tools/call", {"name": "organizer_data_read", "arguments": {"section": "notizen"}})
        assert any(note["id"] == "owned-native-fixture" for note in notes["structuredContent"]["entries"])
        if os.environ.get("MAGNOLIE_MCP_PROBE_FAIL_AFTER_READY") == "1":
            raise RuntimeError("Owned fixture intentional failure after ready")
        if SMS_PROBE:
            assert startup_blocked.wait(5), sms
            gui(lambda: sms.update(active=True))
            assert sms["startup"] == startup and sms["blocked"] == ["startup_receive_disabled"] and not sms["rejected"], sms
            def preferences():
                result = call("tools/call", {"name": "organizer_communication_settings_read"})
                assert not result["isError"], result
                return result["structuredContent"]

            def change(revision, seconds):
                return call("tools/call", {"name": "organizer_sms_notification_settings_update", "arguments": {
                    "expected_revision": revision, "duration_seconds": seconds}})

            first = change(preferences()["revision"], 30)
            assert not first["isError"] and first["structuredContent"]["persisted"], first
            before = json.loads(data_file.read_text())
            expected = before["einstellungen"]["adressen"]["smsBenachrichtigungDauer"]
            assert expected == 30
            current = preferences()
            saved = change(current["revision"], 0)
            assert not saved["isError"] and saved["structuredContent"]["persisted"], saved
            durable = json.loads(data_file.read_text())
            assert durable["einstellungen"]["adressen"]["smsBenachrichtigungDauer"] == 0
            durable["einstellungen"]["adressen"]["smsBenachrichtigungDauer"] = expected
            assert durable == before
            before_stale = data_file.read_bytes()
            stale = change(current["revision"], 60)
            assert stale["isError"] and stale["structuredContent"]["code"] == "conflict", stale
            assert preferences()["settings"]["sms_notification_duration_seconds"] == 0
            assert data_file.read_bytes() == before_stale
            def route(revision, selected):
                return call("tools/call", {"name": "organizer_sms_route_update", "arguments": {
                    "expected_revision": revision, "sms_route": selected}})

            snapshot = preferences()
            assert snapshot["settings"]["sms_route"] == "kde"
            for selected in ("system", "kde"):
                old = json.loads(data_file.read_text())
                update = route(snapshot["revision"], selected)
                assert not update["isError"], update
                assert update["structuredContent"] == {"persisted": True,
                    "settings": {**snapshot["settings"], "sms_route": selected}}
                actual = json.loads(data_file.read_text())
                old["einstellungen"]["adressen"]["kommunikation"]["sms"]["art"] = selected
                assert actual == old, "Only the local default SMS route may change"
                now = preferences()
                assert now["settings"] == update["structuredContent"]["settings"] and now["revision"] != snapshot["revision"]
                written = data_file.read_bytes()
                stale = route(snapshot["revision"], snapshot["settings"]["sms_route"])
                assert stale["isError"] and stale["structuredContent"]["code"] == "conflict", stale
                assert preferences() == now and data_file.read_bytes() == written
                snapshot = now
            check_sms_native()
            state["sms_route_native_save_readback"] = True
            state["sms_preferences_native_save_readback"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_CALL_ONLY") == "1":
            def call_tool(name, arguments=None):
                result = call("tools/call", {"name": name, "arguments": arguments or {}})
                assert not result["isError"], result
                return result["structuredContent"]
            palette = call_tool("organizer_category_colors_read")
            call_tool("organizer_category_colors_update", {"expected_revision": palette["revision"], "colors": []})
            unchanged = data_file.read_bytes()
            native_peer, channel, captured, events = call_fixture
            target = {"peer_id": native_peer["device_id"], "fingerprint": phone_protocol.fingerprint(phone_protocol.unb64(native_peer["static_public"], 32))}
            for command in ("dial", "answer", "end"):
                current_ref = str(__import__("uuid").uuid4())
                if command != "dial":
                    now = phone_protocol.now_ms()
                    body = {"call_ref": current_ref, "revision": 9007199254740993, "state": "offhook" if command == "end" else "ringing", "direction": "incoming",
                        "number": "", "number_status": "not_shared", "started_ms": now, "offhook_ms": now if command == "end" else 0, "ended_ms": 0,
                        "occurred_ms": now, "spam_status": "unknown", "control_origin": "phone", "battery_percent": -1, "battery_captured_ms": 0}
                    phone_fixture._payload(native_peer, channel, {"type": "message", "v": 1, "message_id": str(__import__("uuid").uuid4()),
                        "kind": "incoming_call_state.event", "created_ms": now, "expires_ms": now + 60000, "body": body})
                context = call_tool("organizer_phone_call_read", target)
                assert not context["phone_status_queried"] and not context["persisted"]
                args = {**target, "expected_source_revision": context["source_revision"], "command_id": str(__import__("uuid").uuid4()), "command": command}
                if command == "dial": args["to"] = "+49301234567"
                else:
                    assert context["call"]["revision"] == "9007199254740993"
                    args.update(call_ref=current_ref, expected_call_revision=context["call"]["revision"])
                job = call_tool("organizer_phone_call_command_start", args)
                deadline_at = time.monotonic() + 8
                while job["phase"] not in ("reported", "failed", "cancelled"):
                    assert time.monotonic() < deadline_at, job
                    time.sleep(0.02)
                    job = call_tool("organizer_phone_call_command_status", {"operation_id": job["operation_id"]})
                assert job["phase"] == "reported" and job["phone_result_received"] and job["receipt_persisted"], job
                assert job["phone_result"]["state"] == "submitted" and not job["remote_recall_confirmed"]
                assert phone_fixture.store.command_origin(native_peer["device_id"], args["command_id"]) == "mcp"
            assert len(captured) == 3 and not any(kind in ("dial_status", "answer_status", "end_status") for kind, _ in events)
            assert data_file.read_bytes() == unchanged and phone_fixture.server is None and phone_fixture.thread is None
            state["native_call_actor_three_handlers_verified"] = True
            state["native_call_actor_private_results_verified"] = True
            state["native_call_actor_64bit_revision_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_NOTES_LEGACY_ONLY") == "1":
            def legacy_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            palette = legacy_tool("organizer_category_colors_read")
            legacy_tool("organizer_category_colors_update", {"expected_revision": palette["revision"], "colors": []})
            unchanged = data_file.read_bytes()
            peer = legacy_tool("organizer_phone_connection_read")["peers"][0]
            target = {"peer_id": peer["id"], "fingerprint": peer["fingerprint"]}
            for auto, skip in ((True, False), (False, True)):
                current = legacy_tool("organizer_notes_settings_read", target)
                assert not current["shared"]["supported"]
                saved = legacy_tool("organizer_notes_legacy_mode_update", {**target, "expected_revision": current["revision"], "auto_wifi": auto, "skip_deletions": skip})
                assert saved["persisted"] and saved["state"]["auto_wifi"] is auto and saved["state"]["skip_deletions"] is skip
                stored = phone_fixture.store._load_peers()[0]
                assert stored["personal_sync"]["own_device"] and not stored["personal_sync"]["remote_own_device"]
                assert stored["local_grants"]["grants"]["personal_deletions_sync"] is not skip
            for mode in ("phone_import", "two_way", "phone_import"):
                current = legacy_tool("organizer_notes_settings_read", target)
                changed = legacy_tool("organizer_notes_legacy_direction_update", {**target, "expected_revision": current["revision"], "mode": mode})
                assert changed["state"]["note_direction"]["local_mode"] == mode and changed["persisted"]
                assert phone_fixture.store._load_peers()[0]["note_sync"]["local"]["mode"] == mode
            for policy in ("custom", "time"):
                for enabled in (True, False):
                    current = legacy_tool("organizer_notes_settings_read", target)
                    changed = legacy_tool("organizer_notes_legacy_policy_update", {**target, "expected_revision": current["revision"], "policy": policy, "enabled": enabled})
                    assert changed["state"]["policies"][policy]["local_enabled"] is enabled and changed["persisted"]
                    assert phone_fixture.store._load_peers()[0][policy + "_sync"]["local"]["enabled"] is enabled
            assert data_file.read_bytes() == unchanged and phone_fixture.server is None
            current = legacy_tool("organizer_notes_settings_read", target)
            legacy_tool("organizer_notes_legacy_policy_update", {**target, "expected_revision": current["revision"], "policy": "time", "enabled": True})
            old_policy = phone_fixture.store._load_peers()[0]["time_sync"]["local"]
            direction = legacy_tool("organizer_notes_legacy_time_direction_read", target)
            expected_book = json.loads(data_file.read_text())
            expected_book["einstellungen"]["sync"].setdefault("timeDirections", {})[target["peer_id"]] = "two_way"
            job = legacy_tool("organizer_notes_legacy_time_direction_start", {**target, "expected_book_revision": direction["book_revision"], "expected_notes_revision": direction["state"]["revision"], "mode": "two_way"})
            deadline = time.monotonic() + 30
            while job["phase"] not in ("completed", "failed", "cancelled"):
                assert time.monotonic() < deadline, job
                time.sleep(0.05)
                job = legacy_tool("organizer_notes_legacy_time_direction_status", {"operation_id": job["operation_id"]})
            assert job["phase"] == "completed" and job["book_persisted"] and job["policy_reset"] and not job["native_outcome_unknown"], job
            new_policy = phone_fixture.store._load_peers()[0]["time_sync"]["local"]
            assert new_policy["enabled"] and new_policy["revision"] == old_policy["revision"] + 2 and new_policy["epoch"] != old_policy["epoch"]
            assert json.loads(data_file.read_text()) == expected_book
            state["notes_legacy_mode_store_verified"] = True
            state["notes_time_direction_save_and_epoch_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_NOTES_SETTINGS_ONLY") == "1":
            def settings_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            book_source = window._telefon_actor_buchquelle()
            assert isinstance(book_source, str) and len(book_source) == 64
            palette = settings_tool("organizer_category_colors_read")
            settings_tool("organizer_category_colors_update", {"expected_revision": palette["revision"], "colors": [{"name": "Owned save proof", "color": "#3366AA"}]})
            changed_palette = settings_tool("organizer_category_colors_read")
            settings_tool("organizer_category_colors_update", {"expected_revision": changed_palette["revision"], "colors": []})
            assert window._telefon_actor_buchquelle() == book_source, "Normal SaveACK changed native book ownership"
            saved_book = window._telefon_actor_buchnachweis()
            assert saved_book and saved_book["book_source"] == book_source and saved_book["sequence"] > 0
            assert saved_book["sha256"] == hashlib.sha256(data_file.read_bytes()).hexdigest()
            window._aktuelle_daten["owned_unsaved_receipt_probe"] = True
            assert window._telefon_actor_buchnachweis() is None, "Unsaved native cache change inherited actual-store proof"
            del window._aktuelle_daten["owned_unsaved_receipt_probe"]
            assert window._telefon_actor_buchnachweis() == saved_book
            state["native_actor_actual_save_observation_verified"] = True
            product._organizer_gui_bereitschaft(window, False)
            assert window._telefon_actor_buchquelle() is None
            product._organizer_gui_bereitschaft(window, True)
            reopened_source = window._telefon_actor_buchquelle()
            assert reopened_source and reopened_source != book_source
            assert window._telefon_actor_buchnachweis() is None, "Reopened book inherited an earlier save observation"
            state["native_actor_book_owner_verified"] = True
            import magnolie_hintergrund as actor_background
            from test_hintergrunddienst import FakeBackend as ActorBookBackend
            with tempfile.TemporaryDirectory(prefix="native-actor-book-") as actor_directory:
                actor_socket = str(Path(actor_directory) / "bridge.sock")
                actor_server = actor_background.IPCServer(ActorBookBackend(), actor_socket, phone_backend=phone_fixture).start()
                actor_proxy = actor_background.PhoneServiceProxy(actor_socket)
                actor_proxy.native_actor_book_source = window._telefon_actor_buchquelle
                try:
                    actor_proxy.start(); actor_proxy.set_visible(True); actor_proxy.set_ready(True)
                    published = actor_proxy._publish_actor_book_source()
                    assert published == reopened_source
                    assert actor_server.gui_actor_book_source(actor_proxy._subscriber, published)
                    product._organizer_gui_bereitschaft(window, False)
                    assert actor_proxy._publish_actor_book_source() is None
                    assert actor_server.gui_actor_book_source(actor_proxy._subscriber, published) is None
                    product._organizer_gui_bereitschaft(window, True)
                    assert actor_proxy._publish_actor_book_source() != published
                    state["native_actor_daemon_book_owner_verified"] = True
                finally:
                    actor_proxy.stop()
                    if actor_proxy._event_thread is not None: actor_proxy._event_thread.join(timeout=3)
                    actor_server.close()
            import pytest
            from test_personal_actor_source import actor_source_fixture
            from test_personal_actor_transport import record as actor_record
            import magnolie_personal_actor as actor_wire
            def actor_js(script):
                value = {}; done = threading.Event()
                def finished(view, result, *_args):
                    try: value["text"] = view.evaluate_javascript_finish(result).to_string()
                    except Exception as error: value["error"] = str(error)
                    finally: done.set()
                GLib.idle_add(lambda: (window.ansicht.evaluate_javascript(script, -1, None, None, None, finished, None), False)[1])
                assert done.wait(10), "Actor frontend JavaScript callback timed out"
                assert "error" not in value, value
                return value["text"]
            with tempfile.TemporaryDirectory(prefix="native-actor-review-", dir="/tmp/opencode") as actor_directory, pytest.MonkeyPatch.context() as patches:
                actor_service, actor_peer, actor_channel, actor_fingerprint, _ = actor_source_fixture(Path(actor_directory), patches)
                actor_service.native_actor_book_source = window._telefon_actor_buchquelle
                original_channel_send = actor_channel.send
                actor_started = []
                def actor_send(message):
                    assert not actor_service.lock._is_owned(), "Native actor bridge held the source guard during send"
                    original_channel_send(message)
                    if message.get("kind") != actor_wire.START_KIND: return
                    run = message["body"]["run_id"]
                    admission = actor_service.personal_actor_admissions[run]
                    actor_started.append((admission["registry"], admission["handle"]))
                    request = {"format": 3, "run_id": run, "trigger": "manual", "modules": ["notes", "tasks"]}
                    incoming = actor_record(); incoming["value"]["text"] = "Actual native private actor review"
                    incoming["hash"] = phone_protocol.personal_sync_contract.projection_hash(incoming["value"])
                    batch = {"format": 3, "run_id": run, "batch_id": str(__import__("uuid").uuid4()), "sequence": 0, "last": True,
                        "reply": False, "records": [incoming], "records_hash": phone_protocol.personal_sync_contract.records_hash([incoming])}
                    for kind, body in [("personal_sync.request", request), ("personal_sync.batch", batch)]:
                        actor_service._payload(actor_peer, actor_channel, actor_wire.wire_message(phone_protocol.PhoneService._actor_control_message(kind, body), run))
                actor_channel.send = actor_send
                window._telefon = actor_service
                actor_unchanged = data_file.read_bytes()
                try:
                    actor_target = json.dumps({"peer_id": actor_peer["device_id"], "fingerprint": actor_fingerprint})
                    actor_js("void (async()=>{const t=OrganizerTest, before=JSON.stringify(t.daten()), args=" + actor_target + "; args.expected_book_revision=await t.personalSyncHash(before); const started=await t.mcpNotesActorStart('owned-native-actor-probe',args,new AbortController().signal); window.__ownedActorProbe={id:started.operation_id,before};})().catch(error=>window.__ownedActorProbe={error:String(error)}); 'scheduled'")
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        actor_value = json.loads(actor_js("JSON.stringify((()=>{const value=window.__ownedActorProbe;if(!value||value.error)return value||{};return {...value,status:OrganizerTest.mcpNotesActorStatus('owned-native-actor-probe',value.id)};})())"))
                        assert "error" not in actor_value, actor_value
                        if actor_value.get("status", {}).get("phase") in ("review", "failed", "cancelled"): break
                        time.sleep(0.05)
                    assert actor_value.get("status", {}).get("phase") == "review", actor_value
                    check = json.loads(actor_js("JSON.stringify((()=>{const t=OrganizerTest,v=window.__ownedActorProbe,r=t.mcpNotesActorReview('owned-native-actor-probe',v.id);return {unchanged:JSON.stringify(t.daten())===v.before,text:r.book.notizen.find(n=>n.id==='note-one')?.text,reply:r.batches.flatMap(b=>b.records).find(n=>n.kind==='note')?.value.text};})())"))
                    assert check == {"unchanged": True, "text": "Actual native private actor review", "reply": "Actual native private actor review"}, check
                    assert data_file.read_bytes() == actor_unchanged
                    actor_js("JSON.stringify(OrganizerTest.mcpNotesActorCommit('owned-native-actor-probe',window.__ownedActorProbe.id,OrganizerTest.mcpNotesActorStatus('owned-native-actor-probe',window.__ownedActorProbe.id).review_revision))")
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        committed = json.loads(actor_js("JSON.stringify(OrganizerTest.mcpNotesActorStatus('owned-native-actor-probe',window.__ownedActorProbe.id))"))
                        if committed.get("phase") in ("committed", "failed", "cancelled"): break
                        time.sleep(0.05)
                    assert committed.get("phase") == "committed" and committed["book_persisted"] and committed["core_committed"] and not committed["phone_persisted"], committed
                    stored_actor_book = json.loads(data_file.read_text())
                    assert next(note for note in stored_actor_book["notizen"] if note["id"] == "note-one")["text"] == "Actual native private actor review"
                    assert not any(not batch["reply"] for _owner, batch in actor_service.store.ready_personal_batches())
                    queued_actor_reply = [wire for wire in actor_service.store.pending(actor_peer["device_id"])
                        if wire.get("kind") == actor_wire.DATA_KIND and actor_wire.unwrap(wire["body"])[0] == "personal_sync.batch"]
                    assert committed["reply_queued"] and queued_actor_reply
                    for wire in queued_actor_reply:
                        assert actor_wire.unwrap(wire["body"])[1]["reply"] is True
                        assert actor_service._send_message(actor_channel, actor_peer["device_id"], wire)
                    state["native_actor_saved_reply_queue_verified"] = True
                    saved_actor_book = window._telefon_actor_buchnachweis()
                    assert saved_actor_book and saved_actor_book["sha256"] == hashlib.sha256(data_file.read_bytes()).hexdigest()
                    state["native_actor_checkpoint_save_commit_verified"] = True
                    actor_js("JSON.stringify(OrganizerTest.mcpNotesActorCancel('owned-native-actor-probe',window.__ownedActorProbe.id))")
                    deadline = time.monotonic() + 5
                    assert actor_started
                    while time.monotonic() < deadline and any(registry.status(handle)["phase"] != "cancelled" for registry, handle in actor_started): time.sleep(0.05)
                    assert all(registry.status(handle)["phase"] == "cancelled" for registry, handle in actor_started)
                    assert actor_service.server is None
                    state["native_actor_private_review_job_verified"] = True
                finally:
                    window._telefon = phone_fixture
                    actor_service.connections.clear()
            unchanged = data_file.read_bytes()
            peer = settings_tool("organizer_phone_connection_read")["peers"][0]
            target = {"peer_id": peer["id"], "fingerprint": peer["fingerprint"]}
            actor_gate = window._telefon_actor_mcp(phone_fixture, {"action": "notes_actor_source", "peerId": target["peer_id"], "fingerprint": target["fingerprint"]})
            assert actor_gate == {"ok": False, "code": "unsupported_feature"}
            state["native_actor_bridge_activation_gate_verified"] = True
            timer_permission = call("tools/call", {"name": "organizer_notes_timer_read", "arguments": target})
            assert timer_permission["isError"] and timer_permission["structuredContent"]["code"] == "not_granted", timer_permission
            with phone_fixture.lock:
                timer_peer = phone_fixture.store.peer(target["peer_id"])
                timer_versions = list(timer_peer["capabilities"]["items"]["personal_tasks_sync"]["versions"])
                timer_peer["capabilities"]["items"]["personal_tasks_sync"]["versions"] = [version for version in timer_versions if version != 13]
                phone_fixture.store.save_peers()
            try:
                timer_gate = call("tools/call", {"name": "organizer_notes_timer_read", "arguments": target})
                assert timer_gate["isError"] and timer_gate["structuredContent"]["code"] == "unsupported_feature", timer_gate
            finally:
                with phone_fixture.lock:
                    timer_peer["capabilities"]["items"]["personal_tasks_sync"]["versions"] = timer_versions
                    phone_fixture.store.save_peers()
            state["native_timer_current_permissions_gate_verified"] = True
            state["native_timer_old_peer_gate_verified"] = True
            first = settings_tool("organizer_notes_settings_read", target)
            assert not first["own_device"] and first["shared"]["supported"] and not first["shared"]["initialized"]
            seed = dict(phone_protocol.shared_sync_contract.DEFAULTS)
            args = {**target, "expected_revision": first["revision"], "field": "auto_mode", "value": "wifi", "initial": seed}
            saved = settings_tool("organizer_notes_settings_update", args)
            assert saved["persisted"] and saved["local_verified"] and not saved["delivery_confirmed"]
            assert saved["state"]["own_device"] and not saved["state"]["remote_own_device"]
            assert phone_fixture.store._load_peers()[0]["personal_sync"]["auto_wifi"]
            stale = call("tools/call", {"name": "organizer_notes_settings_update", "arguments": args})
            assert stale["isError"] and stale["structuredContent"]["code"] == "conflict"
            deletion = settings_tool("organizer_notes_settings_update", {**args, "expected_revision": saved["state"]["revision"], "field": "skip_deletions", "value": False})
            assert deletion["state"]["shared"]["values"]["auto_mode"] == "wifi"
            assert phone_fixture.store._load_peers()[0]["local_grants"]["grants"]["personal_deletions_sync"]
            withdrawn = settings_tool("organizer_notes_ownership_update", {**target, "expected_revision": deletion["state"]["revision"], "own_device": False})
            assert not withdrawn["state"]["own_device"] and not withdrawn["state"]["auto_wifi"]
            assert phone_fixture.store._load_peers()[0]["state"] == "paired"
            confirmed = settings_tool("organizer_notes_ownership_update", {**target, "expected_revision": withdrawn["state"]["revision"], "own_device": True})
            assert confirmed["state"]["own_device"] and confirmed["state"]["auto_wifi"] and not confirmed["state"]["remote_own_device"]
            assert data_file.read_bytes() == unchanged and phone_fixture.server is None and phone_fixture.thread is None
            state["notes_settings_store_and_cas_verified"] = True
            state["notes_ownership_withdraw_and_confirm_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_DEVICE_STATUS_ONLY") == "1":
            def status_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            # Settle startup normalization before proving unchanged saved bytes.
            palette = status_tool("organizer_category_colors_read")
            status_tool("organizer_category_colors_update", {"expected_revision": palette["revision"], "colors": []})
            unchanged_book = data_file.read_bytes()
            native = status_tool("organizer_phone_connection_read"); peer = native["peers"][0]
            args = {"expected_revision": native["revision"], "peer_id": peer["id"], "fingerprint": peer["fingerprint"]}
            ordinary = status_tool("organizer_phone_device_status_read", args)
            assert ordinary["source_verified"] and ordinary["request_correlated"] and ordinary["identifiers"] is None and ordinary["protocol_version"] == 3
            assert status_requests[-1] == {"request_id": status_requests[-1]["request_id"], "version": 3}
            explicit = status_tool("organizer_phone_device_status_read", {**args, "include_identifiers": True})
            assert explicit["identifiers"]["imei"]["value"] == "000000000000001" and explicit["persisted"] is False
            status_peer["personal_sync"]["own_device"] = False
            denied = call("tools/call", {"name": "organizer_phone_device_status_read", "arguments": {**args, "include_identifiers": True}})
            assert denied["isError"] and denied["structuredContent"]["code"] == "not_granted" and len(status_requests) == 2
            assert not status_events and phone_fixture.store.status(status_peer["device_id"]) == {} and not phone_fixture.identifier_requests and not phone_fixture.transient_identifiers
            assert data_file.read_bytes() == unchanged_book and phone_fixture.server is None and phone_fixture.thread is None
            state["device_status_native_scoped_query_verified"] = True
            state["device_status_no_gui_cache_or_listener_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_ONLY") == "1":
            def send_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            initial = send_tool("organizer_note_send_settings_read")
            assert initial["settings"]["enabled"] is False
            native = send_tool("organizer_note_send_state_read")
            book = send_tool("organizer_book_revision_read")
            disabled = call("tools/call", {"name": "organizer_note_send_start", "arguments": {"expected_book_revision": book["revision"], "expected_state_revision": native["revision"],
                "ids": ["owned-native-fixture"], "kind": "email", "recipient": "owned@example.test"}})
            assert disabled["isError"] and disabled["structuredContent"]["code"] == "feature_disabled" and not note_send_handoffs
            changed = send_tool("organizer_note_send_settings_update", {"expected_revision": initial["revision"], "enabled": True, "fax_server": "FAX.EXAMPLE.TEST:04559"})
            assert changed["persisted"]
            durable = json.loads(data_file.read_text())
            assert durable["einstellungen"]["versand"] == {"enabled": True, "faxServer": "fax.example.test:4559"}
            unchanged = data_file.read_bytes()
            for kind, recipient in (("email", "owned@example.test"), ("fax", "+49305550123")):
                native = send_tool("organizer_note_send_state_read")
                book = send_tool("organizer_book_revision_read")
                begun = send_tool("organizer_note_send_start", {"expected_book_revision": book["revision"], "expected_state_revision": native["revision"],
                    "ids": ["owned-native-fixture"], "kind": kind, "recipient": recipient, "contact_id": "owned-send-recipient", "subject": "Owned 🌸 selected notes"})
                deadline = time.monotonic() + 30
                job = begun
                while job["phase"] in ("saving", "preparing", "ready", "external_pending"):
                    assert time.monotonic() < deadline, job
                    time.sleep(0.05)
                    job = send_tool("organizer_note_send_status", {"operation_id": begun["operation_id"]})
                assert job["phase"] == "handed_off" and job["delivery_confirmed"] is False and note_send_handoffs[-1]["kind"] == kind and job["document"]["sha256"] == note_send_handoffs[-1]["sha256"], job
                assert data_file.read_bytes() == unchanged
            assert len(note_send_handoffs) == 2
            current = send_tool("organizer_note_send_settings_read")
            send_tool("organizer_note_send_settings_update", {"expected_revision": current["revision"], "enabled": False})
            assert json.loads(data_file.read_text())["einstellungen"]["versand"] == {"enabled": False, "faxServer": "fax.example.test:4559"}
            state["note_send_native_mcp_save_pdf_and_adapter_verified"] = True
            state["note_send_selected_content_and_no_delivery_claim_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_PDF_ONLY") == "1":
            import magnolie_versand as sender
            document = {"ready": threading.Event(), "html": None, "error": None}
            def evaluate_document():
                def evaluated(view, result, _data):
                    try:
                        document["html"] = view.evaluate_javascript_finish(result).to_string()
                    except BaseException as error:
                        document["error"] = str(error)
                    document["ready"].set()
                window.ansicht.evaluate_javascript("(() => { const t = OrganizerTest, s = t.druckStoff('notizen'); return t.druckSeite(s.liste.filter(n => n.id === 'owned-native-fixture'), s); })()",
                    -1, None, None, None, evaluated, None)
                return False
            product.GLib.idle_add(evaluate_document)
            assert document["ready"].wait(5) and document["error"] is None, document
            assert "No user data" in document["html"] and "UNSELECTED MUST NOT BE SENT" not in document["html"]
            handed = []
            def render_pdf(html, path, callback):
                handle = {}
                def create_pdf():
                    def completed(result):
                        document["pdf_native"] = result
                        callback(result)
                    handle["native"] = product.drucken(html, name="owned-selected-notes", ordner=str(Path(path).parent), rueckmeldung=completed, pdf_ziel=path)
                    if handle["native"].get("ok") is False:
                        callback(handle["native"])
                    return False
                product.GLib.idle_add(create_pdf)
                return handle
            def adapter(arguments):
                pdf = Path(arguments[-2])
                assert pdf.read_bytes().startswith(b"%PDF-")
                text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, timeout=5, check=True).stdout
                assert "No user data" in text and "UNSELECTED MUST NOT BE SENT" not in text
                handed.append({"arguments": arguments, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()})
                return subprocess.CompletedProcess(arguments, 0)
            service = sender.SendJobs(Path(temporary.name) / "owned-send-spool", lambda: {"enabled": True}, render_pdf,
                which=lambda name: "/owned/" + name, discover_mail=lambda: {"id": "owned-mail.desktop", "name": "Owned test adapter"}, runner=adapter)
            begun = service.begin(document["html"], "email", "owned@example.test", "Owned selected notes", service.read()["revision"])
            deadline = time.monotonic() + 35
            job = begun
            while job["phase"] in ("preparing", "ready", "external_pending"):
                assert time.monotonic() < deadline, job
                time.sleep(0.05)
                job = service.status(begun["operation_id"])
            assert job["phase"] == "handed_off" and len(handed) == 1 and job["document"]["sha256"] == handed[0]["sha256"] and job["delivery_confirmed"] is False, (job, document.get("pdf_native"))
            state["note_send_actual_selected_pdf_verified"] = True
            state["note_send_synthetic_adapter_only"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_CATEGORY_COLORS_ONLY") == "1":
            def category_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            # First commit also settles any startup normalization before comparing records.
            palette = category_tool("organizer_category_colors_read")
            category_tool("organizer_category_colors_update", {"expected_revision": palette["revision"], "colors": []})
            records_before = json.loads(data_file.read_text())
            palette = category_tool("organizer_category_colors_read")
            saved = category_tool("organizer_category_colors_update", {"expected_revision": palette["revision"],
                "colors": [{"name": "Owned 🌸", "color": "#112233"}]})
            assert saved["persisted"]
            records_after = json.loads(data_file.read_text())
            assert records_after["termine"] == records_before["termine"] and records_after["aufgaben"] == records_before["aufgaben"]
            task = category_tool("organizer_task_create", {"title": "Owned color task", "due_date": "2026-11-18", "categories": "Owned 🌸"})
            appointment = category_tool("organizer_appointment_create", {"title": "Owned color appointment", "start_date": "2026-11-18", "all_day": True,
                "categories": "Owned 🌸", "accent_color": "#ff0000"})
            durable = json.loads(data_file.read_text())
            assert durable["einstellungen"]["kalender"]["kategorieFarben"] == [{"name": "Owned 🌸", "farbe": "#112233"}]
            assert any(item["id"] == task["id"] and item["kategorien"] == "Owned 🌸" for item in durable["aufgaben"])
            assert any(item["id"] == appointment["id"] and item["akzentFarbe"] == "#ff0000" for item in durable["termine"])
            revision = category_tool("organizer_book_revision_read")["revision"]
            for layout in ("month", "year"):
                target = Path(temporary.name) / ("owned-category-planner-" + layout + ".ods")
                category_tool("organizer_planner_export", {"expected_book_revision": revision, "year": 2026, "layout": layout,
                    "path": str(target), **({"month": 11} if layout == "month" else {})})
                with zipfile.ZipFile(target) as archive:
                    content = archive.read("content.xml").decode()
                assert "Owned color task" in content and "Owned color appointment" in content
                assert 'fo:background-color="#112233"' in content and 'fo:background-color="#ff0000"' in content
            for format_, section in (("ics-aufgaben", "aufgaben"), ("ics-termine", "termine")):
                target = Path(temporary.name) / ("owned-category-" + format_ + ".ics")
                category_tool("organizer_records_export", {"expected_book_revision": revision, "format": format_, "path": str(target)})
                restored = product.ics_lesen(target.read_text())[section]
                assert any(item.get("kategorien") == "Owned 🌸" for item in restored)
                if section == "termine":
                    assert any(item.get("akzentFarbe") == "#ff0000" for item in restored)
            check_print_dialog(revision, "organizer_planner_print", {"year": 2026, "layout": "month", "month": 11})
            assert json.loads(data_file.read_text()) == durable
            state["category_palette_native_save_readback"] = True
            state["category_planner_ods_and_ics_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_FILTER_ONLY") == "1":
            def group_search_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            policy = group_search_tool("organizer_contact_group_exclusions_read")
            group_search_tool("organizer_contact_group_exclusions_update", {"expected_revision": policy["revision"], "enabled": False})
            unchanged_book = data_file.read_bytes()
            catalog = group_search_tool("organizer_contact_groups_list", {"limit": 2})
            assert catalog["next_offset"] == 2
            rest = group_search_tool("organizer_contact_groups_list", {"offset": 2, "expected_revision": catalog["revision"]})
            assert any(group["name"] == "Doctor" and group["count"] == 0 for group in catalog["entries"] + rest["entries"])
            patients = group_search_tool("organizer_contacts_search", {"group_mode": "group", "group": "Patienten", "query": "Owned"})
            assert [item["id"] for item in patients["entries"]] == ["owned-excluded-person"]
            work = group_search_tool("organizer_contacts_search", {"group_mode": "group", "group": "Work"})
            assert [item["id"] for item in work["entries"]] == ["owned-excluded-person"]
            ungrouped = group_search_tool("organizer_contacts_search", {"group_mode": "none"})
            assert [item["id"] for item in ungrouped["entries"]] == ["owned-no-group"]
            custom = group_search_tool("organizer_contacts_search", {"group_mode": "group", "group": "Owned, custom"})
            assert [item["id"] for item in custom["entries"]] == ["owned-custom-group"]
            first = group_search_tool("organizer_contacts_search", {"limit": 2})
            second = group_search_tool("organizer_contacts_search", {"offset": first["next_offset"], "expected_revision": first["revision"]})
            assert first["total"] == 4 and len({item["id"] for item in first["entries"] + second["entries"]}) == 4
            assert data_file.read_bytes() == unchanged_book
            state["group_filter_native_readonly_and_pagination_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_EXCLUSIONS_ONLY") == "1":
            def group_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            initial = group_tool("organizer_contact_group_exclusions_read")
            group_tool("organizer_contact_group_exclusions_update", {"expected_revision": initial["revision"], "enabled": False})
            before = json.loads(data_file.read_text())
            initial = group_tool("organizer_contact_group_exclusions_read")
            saved = group_tool("organizer_contact_group_exclusions_update", {"expected_revision": initial["revision"], "enabled": True,
                "notifications": {"scope": "birthdays", "groups": ["Patients"]},
                "overview": {"scope": "birthdays", "groups": ["Patients"], "calendar": False}})
            assert saved["persisted"]
            durable = json.loads(data_file.read_text())
            assert durable["kontakte"] == before["kontakte"] and durable["jahrestage"] == before["jahrestage"]
            assert durable["einstellungen"]["adressen"]["gruppenAusschluss"]["enabled"] is True
            import datetime
            due = product.faellige_jahrestage(durable, datetime.datetime(2026, 11, 18, 8, 1))
            assert not any("owned-excluded-birthday" in item["id"] for item in due["faellig"])
            assert any("owned-included-birthday" in item["id"] for item in due["faellig"])
            projection_input = json.loads(json.dumps(durable))
            projection_input["einstellungen"].setdefault("sicherheit", {})["erinnernTrotzKennwort"] = True
            projection = product.erinnerungsdaten_auswaehlen(projection_input)
            assert "kontakte" not in projection and "kontaktId" not in json.dumps(projection)
            assert not any(item["id"] == "owned-excluded-birthday" for item in projection["jahrestage"])
            stale = call("tools/call", {"name": "organizer_contact_group_exclusions_update", "arguments": {"expected_revision": initial["revision"], "enabled": False}})
            assert stale["isError"] and stale["structuredContent"]["code"] == "conflict"
            current = group_tool("organizer_contact_group_exclusions_read")
            group_tool("organizer_contact_group_exclusions_update", {"expected_revision": current["revision"], "enabled": False})
            disabled = json.loads(data_file.read_text())
            policy = disabled["einstellungen"]["adressen"]["gruppenAusschluss"]
            assert not policy["enabled"] and policy["notifications"]["groups"] == ["Patients"]
            assert any("owned-excluded-birthday" in item["id"] for item in product.faellige_jahrestage(disabled, datetime.datetime(2026, 11, 18, 8, 1))["faellig"])
            state["group_exclusion_native_save_and_reminder_verified"] = True
            state["group_exclusion_privacy_and_retained_choices_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_KDE_ONLY") == "1":
            def kde_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            sync = kde_tool("organizer_sync_settings_read")
            kde_tool("organizer_sync_settings_update", {"expected_revision": sync["revision"], "at_startup": sync["settings"]["at_startup"]})
            unchanged_book = data_file.read_bytes()
            current = kde_tool("organizer_kde_connection_read")
            assert current["integration"] == "direct" and not current["running"] and not current["listening"] and current["peer_total"] == 1
            assert current["local_id"] == kde_fixture.store.device_id and current["peers"][0]["fingerprint"] == kde_remote.certificate.fingerprint(kde_protocol.hashes.SHA256()).hex()
            assert not current["capabilities"]["remove"] and not kde_fixture._service_thread
            target = current["peers"][0]
            unsupported = call("tools/call", {"name": "organizer_kde_connection_remove", "arguments": {"expected_revision": current["revision"], "peer_id": target["id"], "fingerprint": target["fingerprint"]}})
            assert unsupported["isError"] and unsupported["structuredContent"]["code"] == "unsupported_feature" and len(kde_fixture.store._load_peers()) == 1
            begun = kde_tool("organizer_kde_pairing_begin", {"action": "begin", "expected_revision": current["revision"], "candidate_id": "owned-missing-candidate", "source_token": "0" * 64})
            until = time.monotonic() + 5
            status = begun
            while status["phase"] == "dispatching":
                assert time.monotonic() < until
                status = kde_tool("organizer_kde_pairing_status", {"operation_id": begun["operation_id"]})
            assert status["phase"] == "failed" and status["error_code"] == "conflict"
            assert kde_fixture._service_thread is None and not kde_fixture.listening and kde_fixture._listener is None
            assert data_file.read_bytes() == unchanged_book and product._KDECONNECT_BACKEND is kde_fixture
            state["actual_kde_selected_snapshot_store_verified"] = True
            state["kde_fixture_listener_inactive"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_PHONE_ONLY") == "1":
            def phone_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            sync = phone_tool("organizer_sync_settings_read")
            phone_tool("organizer_sync_settings_update", {"expected_revision": sync["revision"], "at_startup": sync["settings"]["at_startup"]})
            unchanged_book = data_file.read_bytes()
            initial_phone = phone_tool("organizer_phone_connection_read")
            assert initial_phone["available"] and not initial_phone["enabled"] and not initial_phone["listening"] and initial_phone["peer_total"] == 1
            assert initial_phone["bluetooth"]["paired_devices_supported"] and not initial_phone["bluetooth"]["available"]
            target = initial_phone["peers"][0]
            def phone_action(previous, action, **extra):
                return phone_tool("organizer_phone_connection_action", {"action": action, "expected_revision": previous["revision"], **extra})
            disabled = phone_action(initial_phone, "settings", enabled=False)
            assert disabled["persisted"] and disabled["local_verified"] and not phone_fixture.store.settings()["enabled"]
            granted = phone_action(disabled["state"], "grant", peer_id=target["id"], fingerprint=target["fingerprint"], permission="selected_notifications_readonly", enabled=True)
            assert granted["persisted"] and granted["local_verified"] and not granted["delivery_confirmed"]
            assert phone_fixture.store._load_peers()[0]["local_grants"]["grants"]["selected_notifications_readonly"]
            wrong = call("tools/call", {"name": "organizer_phone_connection_action", "arguments": {"action": "remove", "expected_revision": granted["state"]["revision"], "peer_id": target["id"], "fingerprint": "wrong"}})
            assert wrong["isError"] and wrong["structuredContent"]["code"] == "conflict" and len(phone_fixture.store._load_peers()) == 1
            bluetooth = phone_action(granted["state"], "bluetooth", peer_id=target["id"], fingerprint=target["fingerprint"], enabled=False)
            assert bluetooth["persisted"] and not phone_fixture.store._load_peers()[0]["bluetooth"]["enabled"]
            removed = phone_action(bluetooth["state"], "remove", peer_id=target["id"], fingerprint=target["fingerprint"])
            assert removed["persisted"] and removed["state"]["peer_total"] == 0 and phone_fixture.store._load_peers() == []
            assert data_file.read_bytes() == unchanged_book and phone_fixture.server is None and not phone_fixture._workers
            state["actual_phone_control_store_readback_verified"] = True
            state["phone_fixture_listener_inactive"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_TREE_ONLY") == "1":
            def tree_tool(name, arguments=None):
                result = call("tools/call", {"name": name, **({"arguments": arguments} if arguments is not None else {})})
                assert not result["isError"], result
                return result["structuredContent"]
            initial_tree = tree_tool("organizer_tree_status")
            assert not initial_tree["enabled"] and not initial_tree["running"] and initial_tree["peer_total"] == 1
            peer = initial_tree["peers"][0]
            renamed = tree_tool("organizer_tree_action", {"action": "settings", "enabled": False, "name": "Owned renamed native tree", "expected_revision": initial_tree["revision"]})
            assert renamed["local_verified"] and product.baum_lesen()["name"] == "Owned renamed native tree"
            assert renamed["state"]["revision"] != initial_tree["revision"]
            pairing_path = data_file.parent / "owned-native.magnolie-paarung"
            created = tree_tool("organizer_tree_pairing_document", {"action": "create", "expected_revision": renamed["state"]["revision"], "address": "127.0.0.1", "port": product.BAUM_PORT, "path": str(pairing_path)})
            document = json.loads(created["document_json"])
            assert document and "privat" not in document and created["local_verified"] and not created["delivery_confirmed"]
            assert json.loads(pairing_path.read_bytes()) == document and hashlib.sha256(pairing_path.read_bytes()).hexdigest() == created["file"]["sha256"]
            inspected_pairing = tree_tool("organizer_tree_pairing_document", {"action": "read_file", "expected_revision": created["state"]["revision"], "path": str(pairing_path)})
            assert json.loads(inspected_pairing["document_json"]) == document and inspected_pairing["file"] == created["file"]
            inbox = tree_tool("organizer_tree_inbox_read", {"id": tree_fixture["id"], "limit": 7})
            assert inbox["next_offset"] == 7
            raw = bytearray(base64.b64decode(inbox["data_base64"]))
            while inbox["next_offset"] is not None:
                inbox = tree_tool("organizer_tree_inbox_read", {"id": tree_fixture["id"], "offset": inbox["next_offset"], "limit": 7, "expected_sha256": inbox["sha256"]})
                raw.extend(base64.b64decode(inbox["data_base64"]))
            assert json.loads(raw)["inhalt"]["titel"] == tree_fixture["inhalt"]["titel"]
            book = tree_tool("organizer_book_revision_read")
            accepted = tree_tool("organizer_tree_inbox_apply", {"id": tree_fixture["id"], "expected_sha256": inbox["sha256"],
                "expected_book_revision": book["revision"], "expected_tree_revision": created["state"]["revision"], "sender_fingerprint": peer["fingerprint"]})
            assert accepted["persisted"] and accepted["inbox_removed"] and [item["id"] for item in product.baum_eingang_lesen()] == [tree_contact_fixture["id"]]
            stored = json.loads(data_file.read_text())
            task = next(task for task in stored["aufgaben"] if task.get("fremdId") == "owned-native-remote-task")
            assert task["titel"] == tree_fixture["inhalt"]["titel"] and task["herkunft"] == tree_fixture["von"]
            assert any(item["integrity"] == "ok" for item in product.journal_liste())
            assert any(note["id"] == "owned-native-fixture" for note in stored["notizen"])
            contact_chunk = tree_tool("organizer_tree_inbox_read", {"id": tree_contact_fixture["id"]})
            contact_accepted = tree_tool("organizer_tree_inbox_apply", {"id": tree_contact_fixture["id"], "expected_sha256": contact_chunk["sha256"],
                "expected_book_revision": tree_tool("organizer_book_revision_read")["revision"], "expected_tree_revision": created["state"]["revision"],
                "sender_fingerprint": peer["fingerprint"], "contact_decision": "auto"})
            assert contact_accepted["persisted"] and product.baum_eingang_lesen() == []
            contact = next(contact for contact in json.loads(data_file.read_text())["kontakte"] if contact["vorname"] == "OwnedTree")
            assert contact["baumKontakt"]["freigabeId"] == "owned-native-contact-share" and contact["baumKontakt"]["partner"] == [tree_fixture["von"]]
            changed_fixture = json.loads(json.dumps(tree_contact_fixture))
            changed_fixture["id"] = "owned-native-tree-contact-update"
            changed_fixture["inhalt"]["version"] = 2; changed_fixture["inhalt"]["kontakt"]["vorname"] = "UpdatedTree"
            product.baum_eingang_schreiben([changed_fixture])
            update_chunk = tree_tool("organizer_tree_inbox_read", {"id": changed_fixture["id"]})
            updated_contact = tree_tool("organizer_tree_inbox_apply", {"id": changed_fixture["id"], "expected_sha256": update_chunk["sha256"],
                "expected_book_revision": tree_tool("organizer_book_revision_read")["revision"], "expected_tree_revision": created["state"]["revision"],
                "sender_fingerprint": peer["fingerprint"], "contact_decision": "merge", "contact_id": contact["id"], "field_choices": [{"field": "vorname", "choice": "incoming"}]})
            assert updated_contact["persisted"] and product.baum_eingang_lesen() == []
            stored_contact = next(item for item in json.loads(data_file.read_text())["kontakte"] if item["id"] == contact["id"])
            assert stored_contact["vorname"] == "UpdatedTree" and stored_contact["uid"] == contact["uid"] and stored_contact["baumKontakt"]["version"] == 2
            state["actual_tree_contact_decision_checkpoint_save_verified"] = True
            qr_path = data_file.parent / "owned-native-pairing.svg"
            qr = tree_tool("organizer_tree_pairing_document", {"action": "create", "expected_revision": created["state"]["revision"], "address": "127.0.0.1", "port": product.BAUM_PORT, "format": "qr_svg", "path": str(qr_path)})
            assert qr["local_verified"] and qr["qr_image"].startswith("data:image/svg+xml;base64,")
            assert qr_path.read_bytes() == base64.b64decode(qr["qr_image"].split(",", 1)[1]) and hashlib.sha256(qr_path.read_bytes()).hexdigest() == qr["file"]["sha256"]
            state["actual_tree_pairing_file_qr_readback_verified"] = True
            assert window._baumdienst is None
            state["actual_tree_store_pairing_inbox_checkpoint_save_verified"] = True
            process.stdin.close(); assert process.wait(timeout=5) == 0; selector.close(); state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_DAV_WRITE_ONLY") == "1":
            initial_sync = call("tools/call", {"name": "organizer_sync_settings_read"})["structuredContent"]
            ready_save = call("tools/call", {"name": "organizer_sync_settings_update", "arguments": {"expected_revision": initial_sync["revision"], "at_startup": initial_sync["settings"]["at_startup"]}})
            assert not ready_save["isError"] and ready_save["structuredContent"]["persisted"], ready_save
            unchanged_book = data_file.read_text()
            initial_account = call("tools/call", {"name": "organizer_dav_account_read"})["structuredContent"]
            account_args = {"account_type": "generic-dav", "dav_enabled": False, "mailbox_enabled": False,
                "server": "https://owned-write.example.test", "user": "owned-write-user", "application_password": ""}
            def update_account(revision, **extra):
                return call("tools/call", {"name": "organizer_dav_account_update", "arguments": {**account_args, "expected_revision": revision, **extra}})
            stored_account = update_account(initial_account["revision"])
            assert not stored_account["isError"] and stored_account["structuredContent"]["persisted"] and stored_account["structuredContent"]["verified"], stored_account
            stored_account = stored_account["structuredContent"]
            assert stored_account["settings"]["account_type"] == "generic-dav" and stored_account["credential_present"] is False and not stored_account["connectivity_checked"]
            actual_cfg = product.nextcloud_speicher().load()
            assert actual_cfg == {"kontoArt": "generic-dav", "davAktiv": False, "briefkastenAktiv": False, "server": account_args["server"], "benutzer": account_args["user"]}, actual_cfg
            config_before = Path(product.nextcloud_einstellungsdatei()).read_bytes()
            stale_account = update_account(initial_account["revision"])
            assert stale_account["isError"] and stale_account["structuredContent"]["code"] == "conflict", stale_account
            assert Path(product.nextcloud_einstellungsdatei()).read_bytes() == config_before
            same_account = update_account(stored_account["revision"])
            assert not same_account["isError"] and same_account["structuredContent"]["revision"] != stored_account["revision"], same_account
            current = same_account["structuredContent"]
            invalid_active = update_account(current["revision"], dav_enabled=True)
            assert invalid_active["isError"] and invalid_active["structuredContent"]["code"] == "native_operation_failed", invalid_active
            assert Path(product.nextcloud_einstellungsdatei()).read_bytes() == config_before
            cleared_account = update_account(current["revision"], clear_password=True)
            assert not cleared_account["isError"] and cleared_account["structuredContent"]["persisted"] and cleared_account["structuredContent"]["credential_present"] is False, cleared_account
            actual_read = call("tools/call", {"name": "organizer_dav_account_read"})["structuredContent"]
            assert actual_read["revision"] == cleared_account["structuredContent"]["revision"] and actual_read["settings"] == cleared_account["structuredContent"]["settings"]
            inactive_test = call("tools/call", {"name": "organizer_dav_connection_test", "arguments": {"expected_revision": actual_read["revision"]}})
            assert inactive_test["isError"] and inactive_test["structuredContent"]["code"] == "not_active", inactive_test
            stale_test = call("tools/call", {"name": "organizer_dav_connection_test", "arguments": {"expected_revision": initial_account["revision"]}})
            assert stale_test["isError"] and stale_test["structuredContent"]["code"] == "conflict", stale_test
            assert Path(product.nextcloud_einstellungsdatei()).read_bytes() == config_before
            state["dav_discovery_inactive_revision_gates_verified"] = True
            inactive_mailbox = call("tools/call", {"name": "organizer_mailbox_write_test", "arguments": {"expected_revision": actual_read["revision"]}})
            assert inactive_mailbox["isError"] and inactive_mailbox["structuredContent"]["code"] == "not_active", inactive_mailbox
            stale_mailbox = call("tools/call", {"name": "organizer_mailbox_write_test", "arguments": {"expected_revision": initial_account["revision"]}})
            assert stale_mailbox["isError"] and stale_mailbox["structuredContent"]["code"] == "conflict", stale_mailbox
            state["mailbox_write_inactive_revision_gates_verified"] = True
            graph_status = call("tools/call", {"name": "organizer_microsoft_account_read"})
            assert graph_status["isError"] and graph_status["structuredContent"]["code"] == "unsupported_feature", graph_status
            state["direct_graph_platform_gate_verified"] = True
            graph_begin = call("tools/call", {"name": "organizer_microsoft_sign_in_begin", "arguments": {"expected_client_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"}})
            assert graph_begin["isError"] and graph_begin["structuredContent"]["code"] == "unsupported_feature", graph_begin
            state["direct_graph_flow_platform_gate_verified"] = True
            managed_accounts = call("tools/call", {"name": "organizer_internet_accounts_read"})
            assert managed_accounts["isError"] and managed_accounts["structuredContent"]["code"] == "unsupported_feature", managed_accounts
            managed_change = call("tools/call", {"name": "organizer_internet_account_action", "arguments": {"action": "remove", "provider": "google", "account_id": "owned@example.test", "expected_revision": "e" * 64}})
            assert managed_change["isError"] and managed_change["structuredContent"]["code"] == "unsupported_feature", managed_change
            state["managed_accounts_platform_gate_verified"] = True
            graph_change = call("tools/call", {"name": "organizer_microsoft_account_action", "arguments": {"action": "sign_out", "expected_revision": "a" * 64}})
            assert graph_change["isError"] and graph_change["structuredContent"]["code"] == "unsupported_feature", graph_change
            state["direct_graph_account_action_platform_gate_verified"] = True
            assert data_file.read_text() == unchanged_book
            state["dav_write_verified"] = True
            process.stdin.close()
            assert process.wait(timeout=5) == 0
            selector.close()
            state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_DAV_ACCOUNT_ONLY") == "1":
            state["dav_initial_save_pending"] = call("tools/call", {"name": "organizer_status"})["structuredContent"]["pendingSave"]
            # Establish an acknowledged normalized book before a byte-level
            # read-only comparison; the initial fixture file predates App.init.
            initial_sync = call("tools/call", {"name": "organizer_sync_settings_read"})["structuredContent"]
            normalized = call("tools/call", {"name": "organizer_sync_settings_update", "arguments": {
                "expected_revision": initial_sync["revision"], "at_startup": initial_sync["settings"]["at_startup"]}})
            assert not normalized["isError"] and normalized["structuredContent"]["persisted"], normalized
            unchanged_book = data_file.read_text()
            def read_dav_account():
                result = call("tools/call", {"name": "organizer_dav_account_read"})
                assert not result["isError"], result
                return result["structuredContent"]
            empty_account = read_dav_account()
            assert not empty_account["settings"]["configured"] and empty_account["credential_present"] is False
            assert re.fullmatch(r"[a-f0-9]{64}", empty_account["revision"]) and not empty_account["connectivity_checked"]
            account_store = product.nextcloud_speicher()
            account_store.save(False, False, "https://owned-dav.example.test", "owned-reader")
            configured_account = read_dav_account()
            assert configured_account["settings"] == {"configured": True, "account_type": "nextcloud", "dav_enabled": False,
                "mailbox_enabled": False, "server": "https://owned-dav.example.test", "user": "owned-reader"}, configured_account
            if configured_account["error_present"]:
                assert configured_account["error_code"] == "secret_service_unavailable" and configured_account["revision"] is None and configured_account["credential_present"] is None, configured_account
                state["dav_credential_metadata_available"] = False
            else:
                assert configured_account["credential_present"] is False and re.fullmatch(r"[a-f0-9]{64}", configured_account["revision"]), configured_account
                assert configured_account["revision"] != empty_account["revision"] and read_dav_account()["revision"] == configured_account["revision"]
                state["dav_credential_metadata_available"] = True
            assert not configured_account["connectivity_checked"]
            if data_file.read_text() != unchanged_book:
                before_model, after_model = json.loads(unchanged_book), json.loads(data_file.read_text())
                state["dav_book_changed_fields"] = sorted(key for key in set(before_model) | set(after_model) if before_model.get(key) != after_model.get(key))
            assert data_file.read_text() == unchanged_book
            Path(account_store.path).write_text("{owned-invalid-config", encoding="utf-8")
            damaged_account = read_dav_account()
            assert damaged_account["error_present"] and damaged_account["error_code"] == "invalid_config" and damaged_account["revision"] is None
            assert not damaged_account["settings"]["configured"] and damaged_account["credential_present"] is None
            assert data_file.read_text() == unchanged_book
            state["dav_account_read_verified"] = True
            process.stdin.close()
            assert process.wait(timeout=5) == 0
            selector.close()
            state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_SETTINGS_ONLY") == "1":
            available = call("tools/call", {"name": "organizer_sync_sources_read"})["structuredContent"]["status"]
            assert any(source["uid"] == "owned-mcp-calendar" for source in available["alleKalender"]), available
            assert any(source["uid"] == "owned-mcp-addressbook" for source in available["alleAdressbuecher"]), available
            def read_sync_settings():
                result = call("tools/call", {"name": "organizer_sync_settings_read"})
                assert not result["isError"], result
                return result["structuredContent"]
            def write_sync_settings(previous, **fields):
                return call("tools/call", {"name": "organizer_sync_settings_update", "arguments": {"expected_revision": previous["revision"], **fields}})
            sync_before = read_sync_settings()
            assert sync_before["settings"]["primary_calendar_id"] == "owned-offline-sync", sync_before
            flags = write_sync_settings(sync_before, at_startup=False, success_notifications=True, prefer_newer_contacts=True)
            assert not flags["isError"] and flags["structuredContent"]["persisted"], flags
            selected = write_sync_settings(read_sync_settings(), calendar_ids=["owned-offline-sync", "owned-mcp-calendar"], address_book_id="owned-mcp-addressbook")
            assert not selected["isError"] and selected["structuredContent"]["persisted"], selected
            stored_sync = json.loads(data_file.read_text())["einstellungen"]["sync"]
            assert stored_sync["kalenderUids"] == ["owned-offline-sync", "owned-mcp-calendar"] and stored_sync["kalenderUid"] == "owned-offline-sync"
            assert stored_sync["adressbuchUid"] == "owned-mcp-addressbook" and stored_sync["erfolgsmeldungen"] and stored_sync["kontaktNeuereBevorzugen"] and not stored_sync["beimStart"]
            before_invalid = data_file.read_text()
            stale_sync = write_sync_settings(sync_before, success_notifications=False)
            assert stale_sync["isError"] and stale_sync["structuredContent"]["code"] == "conflict", stale_sync
            invalid_sync = write_sync_settings(read_sync_settings(), calendar_ids=["owned-not-offered"])
            assert invalid_sync["isError"] and invalid_sync["structuredContent"]["code"] == "invalid_settings", invalid_sync
            assert data_file.read_text() == before_invalid
            if os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_RUN") == "1":
                actual_selection = write_sync_settings(read_sync_settings(), calendar_ids=["owned-mcp-calendar"], address_book_id="")
                assert not actual_selection["isError"], actual_selection
                created = call("tools/call", {"name": "organizer_appointment_create", "arguments": {"title": "Owned native MCP synchronization", "start_date": "2026-11-17", "all_day": True, "calendar_uid": "owned-mcp-calendar"}})
                assert not created["isError"] and created["structuredContent"]["persisted"], created
                appointment = call("tools/call", {"name": "organizer_appointment_read", "arguments": {"id": created["structuredContent"]["id"]}})["structuredContent"]["appointment"]
                assert appointment["syncKalenderUid"] == "owned-mcp-calendar", appointment
                sync_revision = call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]
                started_sync = call("tools/call", {"name": "organizer_sync_start", "arguments": {"expected_book_revision": sync_revision}})
                assert not started_sync["isError"] and started_sync["structuredContent"]["job"], started_sync
                run_id = started_sync["structuredContent"]["job"]["run_id"]
                sync_deadline = time.monotonic() + 40
                while True:
                    actual_run = call("tools/call", {"name": "organizer_sync_status", "arguments": {"run_id": run_id}})
                    assert not actual_run["isError"], actual_run
                    actual_job = actual_run["structuredContent"]["job"]
                    if actual_job["phase"] in ("completed", "failed"):
                        break
                    assert time.monotonic() < sync_deadline, actual_run
                    time.sleep(.1)
                assert actual_job["phase"] == "completed" and actual_job["provider_success"] and actual_job["data_saved"], actual_run
                assert not actual_job["commit_required"] and not actual_job["native_commit_confirmed"], actual_run
                actual_calendar = product.eds_kalender_client(owned_registry, "owned-mcp-calendar")
                calendar_texts = product.eds_events_lesen(actual_calendar)
                assert any("UID:" + appointment["uid"] in text and "Owned native MCP synchronization" in text for text in calendar_texts), "Owned actual EDS backend did not contain the synchronized appointment"
                stored_after_sync = json.loads(data_file.read_text())
                assert any(item["id"] == appointment["id"] and item.get("syncKalenderUid") == "owned-mcp-calendar" for item in stored_after_sync["termine"])
                assert any(item["id"] == "owned-provider-event" and item.get("providerMetadaten", {}).get("fixture", {}).get("marker") == "owned-native" for item in stored_after_sync["termine"])
                state["actual_eds_sync_run_verified"] = True
            if os.environ.get("MAGNOLIE_MCP_PROBE_PROVIDER_REVIEW") == "1":
                review_args = {"contact_id": "owned-provider-review", "source_id": "generic-dav-addressbook:owned-review"}
                inspected = call("tools/call", {"name": "organizer_contact_provider_conflict_read", "arguments": review_args})
                assert not inspected["isError"], inspected
                reviewed = call("tools/call", {"name": "organizer_contact_provider_conflict_resolve", "arguments": {**review_args,
                    "expected_revision": inspected["structuredContent"]["revision"], "decision": "merge",
                    "fields": [{"field": "vorname", "choice": "incoming"}], "lists": [{"field": "telefone", "incoming_index": 0, "choice": "replace", "existing_index": 0}]}})
                assert not reviewed["isError"] and reviewed["structuredContent"]["persisted"] and reviewed["structuredContent"]["recovery_snapshot_confirmed"] and not reviewed["structuredContent"]["remote_write_performed"], reviewed
                actual_contact = next(item for item in json.loads(data_file.read_text())["kontakte"] if item["id"] == "owned-provider-review")
                assert actual_contact["vorname"] == "Remote" and actual_contact["uid"] == "owned-review-local-uid" and not actual_contact.get("kontaktProviderKonflikte"), actual_contact
                assert actual_contact["syncQuellen"][review_args["source_id"]]["etag"] == '"v2"' and actual_contact["syncQuellen"]["unrelated"]["id"] == "preserve", actual_contact
                state["actual_provider_review_checkpoint_save_verified"] = True
            unlinked = write_sync_settings(read_sync_settings(), calendar_ids=[], address_book_id="")
            assert not unlinked["isError"] and unlinked["structuredContent"]["persisted"] and unlinked["structuredContent"]["settings"]["primary_calendar_id"] == "", unlinked
            assert any(note["id"] == "owned-native-fixture" and note["text"] == "No user data" for note in json.loads(data_file.read_text())["notizen"])
            state["sync_settings_verified"] = True
            process.stdin.close()
            assert process.wait(timeout=5) == 0
            selector.close()
            state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_LOCAL_ONLY") == "1":
            profile = Path(os.environ["HOME"]) / ".thunderbird" / "owned.default"
            (profile / "calendar-data").mkdir(parents=True)
            (profile.parent / "profiles.ini").write_text("[Profile0]\nIsRelative=1\nPath=owned.default\n", encoding="utf-8")
            local_book = profile / "abook.sqlite"
            with sqlite3.connect(local_book) as db:
                db.execute("CREATE TABLE properties (card TEXT,name TEXT,value TEXT)")
                db.executemany("INSERT INTO properties VALUES ('owned-native-local-card',?,?)", [
                    ("FirstName", "Owned native"), ("LastName", "Local import"), ("PrimaryEmail", "owned-local@example.test"),
                    ("BirthMonth", "3"), ("BirthDay", "4"), ("Notes", "Owned native local note")])
            local_ics = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:owned-native-local-event\r\nDTSTART:20300304T090000Z\r\nSUMMARY:Owned native local appointment\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
            with sqlite3.connect(profile / "calendar-data" / "local.sqlite") as db:
                db.execute("CREATE TABLE owned_events (ical TEXT)")
                db.execute("INSERT INTO owned_events VALUES (?)", (local_ics,))
            evolution = Path(os.environ["HOME"]) / ".local/share/evolution/calendar/owned"
            evolution.mkdir(parents=True)
            (evolution / "calendar.ics").write_text(local_ics.replace("owned-native-local-event", "owned-native-evolution-event").replace("local appointment", "Evolution appointment"), encoding="utf-8")
            before_local = call("tools/call", {"name": "organizer_data_read", "arguments": {"section": "termine"}})["structuredContent"]["entries"]
            before_local_contacts = call("tools/call", {"name": "organizer_data_read", "arguments": {"section": "kontakte"}})["structuredContent"]["entries"]
            def local_review(source, scope):
                revision = call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]
                result = call("tools/call", {"name": "organizer_import_review_begin", "arguments": {"local_source": source, "local_scope": scope, "expected_book_revision": revision}})
                assert not result["isError"], result
                return result["structuredContent"]
            def local_apply(review):
                return call("tools/call", {"name": "organizer_import_review_apply", "arguments": {
                    "token": review["token"], "expected_book_revision": review["book_revision"], "expected_selection_revision": review["selection_revision"]}})
            def choose_local(review, action):
                result = call("tools/call", {"name": "organizer_import_review_decide", "arguments": {
                    "token": review["token"], "expected_selection_revision": review["selection_revision"], "decisions": [{"index": 0, "action": action}]}})
                assert not result["isError"], result
                return result["structuredContent"]
            contacts_review = local_review("thunderbird", "contacts")
            assert contacts_review["contacts_total"] == 1 and contacts_review["counts"]["appointments"] == 0, contacts_review
            source_card = call("tools/call", {"name": "organizer_import_review_content_read", "arguments": {"token": contacts_review["token"], "section": "kontakte", "index": 0}})
            assert not source_card["isError"], source_card
            source_card = json.loads(base64.b64decode(source_card["structuredContent"]["data"]))
            assert source_card["email"] == "owned-local@example.test" and source_card["notiz"] == "Owned native local note"
            contacts_applied = local_apply(choose_local(contacts_review, "new"))
            assert not contacts_applied["isError"] and contacts_applied["structuredContent"]["persisted"], contacts_applied
            local_durable = json.loads(data_file.read_text())
            assert contacts_applied["structuredContent"]["counts"]["contacts"] == 1
            assert all(contact in local_durable["kontakte"] for contact in before_local_contacts)
            local_contact = next(contact for contact in local_durable["kontakte"] if contact["email"] == "owned-local@example.test")
            assert local_contact["notiz"] == "Owned native local note" and len([entry for entry in local_durable["jahrestage"] if entry.get("kontaktId") == local_contact["id"]]) == 1
            all_review = choose_local(local_review("thunderbird", "all"), "skip")
            assert all_review["counts"]["appointments"] == 1, all_review
            before_stale = data_file.read_text()
            with sqlite3.connect(local_book) as db: db.execute("UPDATE properties SET value='Owned changed local note' WHERE name='Notes'")
            stale_local = local_apply(all_review)
            assert stale_local["isError"] and stale_local["structuredContent"]["code"] == "conflict", stale_local
            assert data_file.read_text() == before_stale
            assert not call("tools/call", {"name": "organizer_import_review_cancel", "arguments": {"token": all_review["token"]}})["isError"]
            fresh_local = choose_local(local_review("thunderbird", "all"), "skip")
            assert fresh_local["source_revision"] != all_review["source_revision"]
            local_applied = local_apply(fresh_local)
            assert not local_applied["isError"] and local_applied["structuredContent"]["persisted"], local_applied
            evolution_review = local_review("evolution", "all")
            assert evolution_review["contacts_total"] == 0 and evolution_review["counts"]["appointments"] == 1, evolution_review
            assert not local_apply(evolution_review)["isError"]
            replay_evolution = local_review("evolution", "all")
            assert replay_evolution["source_revision"] == evolution_review["source_revision"]
            assert not local_apply(replay_evolution)["isError"]
            stored_local = json.loads(data_file.read_text())
            assert all(event in stored_local["termine"] for event in before_local)
            assert len([event for event in stored_local["termine"] if event["titel"] == "Owned native local appointment"]) == 1
            assert len([event for event in stored_local["termine"] if event["titel"] == "Owned native Evolution appointment"]) == 1
            assert len([contact for contact in stored_local["kontakte"] if contact["email"] == "owned-local@example.test"]) == 1
            unsupported_local = call("tools/call", {"name": "organizer_import_review_begin", "arguments": {"local_source": "windows_contacts", "expected_book_revision": call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]}})
            assert unsupported_local["isError"] and unsupported_local["structuredContent"]["code"] == "unsupported_feature", unsupported_local
            state["local_import_verified"] = True
            process.stdin.close()
            assert process.wait(timeout=5) == 0
            selector.close()
            state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_WASTE_ONLY") == "1" or os.environ.get("MAGNOLIE_MCP_PROBE_WASTE_SOURCE_ONLY") == "1":
            waste_path = Path(temporary.name) / "owned-waste.csv"
            waste_path.write_text("Datum;Abfallart;Ort;Notiz;UID\n04.02.2030;Biotonne;Owned point;Owned note;owned-bio\n05.02.2030;Papier;Owned point;;owned-paper\n", encoding="utf-8")
            source_book_revision = call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]
            source_first = call("tools/call", {"name": "organizer_waste_import_source_read", "arguments": {"path": str(waste_path), "limit": 19}})
            assert not source_first["isError"], source_first
            source_first = source_first["structuredContent"]
            source_tail = call("tools/call", {"name": "organizer_waste_import_source_read", "arguments": {"path": str(waste_path), "offset": source_first["next_offset"], "expected_revision": source_first["source_revision"], "expected_content_sha256": source_first["content_sha256"]}})
            assert not source_tail["isError"] and source_tail["structuredContent"]["next_offset"] is None, source_tail
            source_bytes = base64.b64decode(source_first["data"]) + base64.b64decode(source_tail["structuredContent"]["data"])
            assert hashlib.sha256(source_bytes).hexdigest() == source_first["content_sha256"] and json.loads(source_bytes)[0] == ["Datum", "Abfallart", "Ort", "Notiz", "UID"]
            if os.environ.get("MAGNOLIE_MCP_PROBE_WASTE_SOURCE_ONLY") == "1":
                source_ics_path = Path(temporary.name) / "owned-source-waste.ics"
                source_ics_path.write_text(json.loads((ROOT.parent / "contracts/waste-calendar-v1.json").read_text())["ics"], encoding="utf-8")
                source_ics = call("tools/call", {"name": "organizer_waste_import_source_read", "arguments": {"path": str(source_ics_path), "limit": 65536}})
                assert not source_ics["isError"] and source_ics["structuredContent"]["kind"] == "appointments" and source_ics["structuredContent"]["total_records"] == 7, source_ics
                source_events = json.loads(base64.b64decode(source_ics["structuredContent"]["data"]))
                assert len(source_events) == 7 and source_events[0]["datum"] == "2026-01-12" and set(source_events[0]) == {"datum", "zeit", "titel", "ort", "notiz"}
                assert call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"] == source_book_revision
                state["waste_source_verified"] = True
                process.stdin.close()
                assert process.wait(timeout=5) == 0
                selector.close()
                state["passed"] = True
                return
            waste_csv = {"has_header": True, "date_column": 0, "type_column": 1, "location_column": 2, "note_column": 3, "uid_column": 4, "date_format": "dot"}
            waste_preview = call("tools/call", {"name": "organizer_waste_import_preview", "arguments": {"path": str(waste_path), "csv": waste_csv}})
            assert not waste_preview["isError"] and len(waste_preview["structuredContent"]["groups"]) == 2, waste_preview
            preview_data = waste_preview["structuredContent"]
            organic = next(group for group in preview_data["groups"] if group["kind"] == "organic")
            ordinary_before = call("tools/call", {"name": "organizer_data_read", "arguments": {"section": "termine"}})["structuredContent"]["entries"]
            def apply_waste(preview, target, mapping, choices):
                arguments = {"path": str(target), "expected_revision": preview["revision"], "expected_book_revision": preview["book_revision"], "expected_mapping_revision": preview["mapping_revision"], "groups": choices}
                if mapping is not None: arguments["csv"] = mapping
                return call("tools/call", {"name": "organizer_waste_import_apply", "arguments": arguments})
            waste_choices = [{"type": organic["type"], "name": "Owned organic", "kind": "organic", "color": "#aabbcc"}]
            waste_applied = apply_waste(preview_data, waste_path, waste_csv, waste_choices)
            assert not waste_applied["isError"] and waste_applied["structuredContent"]["persisted"] and waste_applied["structuredContent"]["recovery_snapshot_confirmed"], waste_applied
            durable_waste = json.loads(data_file.read_text())
            assert durable_waste["termine"] == ordinary_before
            waste_group = next(group for group in durable_waste["muelltermine"] if group["id"] == waste_applied["structuredContent"]["group_ids"][0])
            assert waste_group["name"] == "Owned organic" and waste_group["farbe"] == "#aabbcc" and len(waste_group["importierteTermine"]) == 1
            assert waste_group["importierteTermine"][0]["notiz"] == "Owned note"
            waste_event_id = waste_group["importierteTermine"][0]["id"]
            replay_preview = call("tools/call", {"name": "organizer_waste_import_preview", "arguments": {"path": str(waste_path), "csv": waste_csv}})["structuredContent"]
            replayed = apply_waste(replay_preview, waste_path, waste_csv, waste_choices)
            assert not replayed["isError"], replayed
            assert json.loads(data_file.read_text())["muelltermine"] == durable_waste["muelltermine"]
            waste_path.write_text(waste_path.read_text().replace("04.02.2030", "06.02.2030"), encoding="utf-8")
            stale_waste = apply_waste(replay_preview, waste_path, waste_csv, waste_choices)
            assert stale_waste["isError"] and stale_waste["structuredContent"]["code"] == "conflict", stale_waste
            changed_preview = call("tools/call", {"name": "organizer_waste_import_preview", "arguments": {"path": str(waste_path), "csv": waste_csv}})["structuredContent"]
            changed_waste = apply_waste(changed_preview, waste_path, waste_csv, waste_choices)
            assert not changed_waste["isError"], changed_waste
            changed_group = next(group for group in json.loads(data_file.read_text())["muelltermine"] if group["id"] == waste_group["id"])
            assert len(changed_group["importierteTermine"]) == 1 and changed_group["importierteTermine"][0]["id"] == waste_event_id and changed_group["importierteTermine"][0]["datum"] == "2030-02-06"
            waste_ics_path = Path(temporary.name) / "owned-waste.ics"
            waste_ics_path.write_text(json.loads((ROOT.parent / "contracts/waste-calendar-v1.json").read_text())["ics"], encoding="utf-8")
            ics_preview = call("tools/call", {"name": "organizer_waste_import_preview", "arguments": {"path": str(waste_ics_path)}})
            assert not ics_preview["isError"], ics_preview
            ics_data = ics_preview["structuredContent"]
            assert sum(group["count"] for group in ics_data["groups"]) == 7
            ics_applied = apply_waste(ics_data, waste_ics_path, None, [{"type": group["type"]} for group in ics_data["groups"]])
            assert not ics_applied["isError"] and ics_applied["structuredContent"]["persisted"], ics_applied
            stored_waste = json.loads(data_file.read_text())
            assert stored_waste["termine"] == ordinary_before and sum(len(group.get("importierteTermine", [])) for group in stored_waste["muelltermine"]) == 8
            state["waste_import_verified"] = True
            process.stdin.close()
            assert process.wait(timeout=5) == 0
            selector.close()
            state["passed"] = True
            return
        if os.environ.get("MAGNOLIE_MCP_PROBE_PRINT_ONLY") == "1":
            print_revision = call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]
            check_print_dialog(print_revision)
            for print_tool, print_options in (
                    ("organizer_cards_print", {"section": "appointments", "year": 2026, "month": 11, "ids": ["owned-readonly-event"]}),
                    ("organizer_planner_print", {"year": 2030, "layout": "year"}),
                    ("organizer_planner_print", {"year": 2030, "layout": "month", "month": 2}),
                    ("organizer_health_print", {"table": "vital", "mode": "blank"}),
                    ("organizer_time_print", {"year": 2030, "month": 2, "days": [1, 4]})):
                check_print_dialog(print_revision, print_tool, print_options)
            assert call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"] == print_revision
            process.stdin.close()
            assert process.wait(timeout=5) == 0
            selector.close()
            state["passed"] = True
            return
        note_id = "44444444-4444-4444-8444-444444444444"
        created = call("tools/call", {"name": "organizer_note_create", "arguments": {
            "id": note_id, "title": "Native MCP fixture", "text": "<script>not executable</script>\nOwned fixture"}})
        assert created["isError"] is False and created["structuredContent"]["persisted"] is True, created
        durable = json.loads(data_file.read_text())
        note = next(item for item in durable["notizen"] if item["id"] == note_id)
        assert note["titel"] == "Native MCP fixture" and "<script>" not in note["html"]
        reread = call("tools/call", {"name": "organizer_data_read", "arguments": {"section": "notizen", "id": note_id}})
        assert reread["structuredContent"]["entry"]["text"] == note["text"]
        duplicate = call("tools/call", {"name": "organizer_note_create", "arguments": {
            "id": note_id, "title": "Retry", "text": "Do not duplicate"}})
        assert duplicate["isError"] is True and duplicate["structuredContent"]["code"] == "already_exists"
        assert len([item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id]) == 1
        revision = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id}})
        assert revision["isError"] is False, revision
        updated = call("tools/call", {"name": "organizer_note_update", "arguments": {"id": note_id,
            "expected_revision": revision["structuredContent"]["revision"], "title": "Native revised fixture"}})
        assert updated["isError"] is False and updated["structuredContent"]["persisted"], updated
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["titel"] == "Native revised fixture"
        def png_chunk(kind, body):
            return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff)
        png = b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) + png_chunk(b"IDAT", zlib.compress(b"\0\0\0\0\xff")) + png_chunk(b"IEND", b"")
        attachment_note = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id, "fields": ["id"]}})
        staged = call("tools/call", {"name": "organizer_attachment_upload_begin", "arguments": {
            "note_id": note_id, "expected_revision": attachment_note["structuredContent"]["revision"],
            "name": "owned-native-fixture.png", "kind": "image", "size": len(png), "sha256": hashlib.sha256(png).hexdigest()}})
        assert not staged["isError"], staged
        upload_token = staged["structuredContent"]["token"]
        split = 17
        for offset, chunk in [(0, png[:split]), (split, png[split:])]:
            appended = call("tools/call", {"name": "organizer_attachment_upload_append", "arguments": {
                "token": upload_token, "offset": offset, "data": base64.b64encode(chunk).decode()}})
            assert not appended["isError"], appended
        attached = call("tools/call", {"name": "organizer_attachment_upload_finalize", "arguments": {"token": upload_token}})
        assert not attached["isError"] and attached["structuredContent"]["persisted"], attached
        attachment_id = attached["structuredContent"]["attachment_id"]
        embedded = next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["anhaenge"]
        assert base64.b64decode(next(item for item in embedded if item["id"] == attachment_id)["daten"].split(",", 1)[1]) == png
        attachment_note = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id, "fields": ["id"]}})
        attachment_save_path = Path(temporary.name) / "owned-saved-attachment.png"
        attachment_save_args = {"note_id": note_id, "attachment_id": attachment_id,
            "expected_revision": attachment_note["structuredContent"]["revision"], "path": str(attachment_save_path)}
        attachment_saved = call("tools/call", {"name": "organizer_attachment_save", "arguments": attachment_save_args})
        assert not attachment_saved["isError"] and attachment_saved["structuredContent"]["confirmed"], attachment_saved
        assert attachment_save_path.read_bytes() == png and attachment_saved["structuredContent"]["sha256"] == hashlib.sha256(png).hexdigest()
        attachment_existing = call("tools/call", {"name": "organizer_attachment_save", "arguments": attachment_save_args})
        assert attachment_existing["isError"] and attachment_save_path.read_bytes() == png, attachment_existing
        attachment_overwritten = call("tools/call", {"name": "organizer_attachment_save", "arguments": {**attachment_save_args, "overwrite": True}})
        assert not attachment_overwritten["isError"] and attachment_save_path.read_bytes() == png, attachment_overwritten
        attachment_profile_before = data_file.read_bytes()
        attachment_profile = call("tools/call", {"name": "organizer_attachment_save", "arguments": {**attachment_save_args, "path": str(data_file), "overwrite": True}})
        assert attachment_profile["isError"] and data_file.read_bytes() == attachment_profile_before, attachment_profile
        attachment_link = Path(temporary.name) / "owned-saved-link.png"
        attachment_link.symlink_to(attachment_save_path)
        attachment_link_result = call("tools/call", {"name": "organizer_attachment_save", "arguments": {**attachment_save_args, "path": str(attachment_link), "overwrite": True}})
        assert attachment_link_result["isError"] and attachment_link.is_symlink() and attachment_save_path.read_bytes() == png, attachment_link_result
        attachment_listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        attachment_socket = str(Path(temporary.name) / "owned-attachment.sock")
        attachment_listener.bind(attachment_socket)
        attachment_listener.listen(1)
        attachment_listener.settimeout(5)
        own_viewer = Path(temporary.name) / "owned-attachment-viewer.py"
        own_viewer.write_text("import hashlib, socket, sys\nfrom pathlib import Path\n"
            "with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:\n"
            "    connection.connect(" + repr(attachment_socket) + ")\n"
            "    connection.sendall(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest().encode())\n")
        own_apps = Path(os.environ["XDG_DATA_HOME"]) / "applications"
        own_apps.mkdir(exist_ok=True)
        (own_apps / "owned-attachment-viewer.desktop").write_text(
            '[Desktop Entry]\nType=Application\nName=Owned attachment viewer\n'
            'Exec="' + sys.executable + '" "' + str(own_viewer) + '" %f\nTerminal=false\nMimeType=image/png;\n')
        (Path(os.environ["XDG_CONFIG_HOME"]) / "mimeapps.list").write_text(
            "[Default Applications]\nimage/png=owned-attachment-viewer.desktop;\n")
        previous_desktop = os.environ.get("XDG_CURRENT_DESKTOP")
        os.environ["XDG_CURRENT_DESKTOP"] = "GNOME"
        try:
            attachment_opened = call("tools/call", {"name": "organizer_attachment_open", "arguments": {
                "note_id": note_id, "attachment_id": attachment_id, "expected_revision": attachment_note["structuredContent"]["revision"]}})
            assert not attachment_opened["isError"] and attachment_opened["structuredContent"]["launched"], attachment_opened
            connection, _address = attachment_listener.accept()
            with connection:
                connection.settimeout(3)
                assert connection.recv(128).decode() == hashlib.sha256(png).hexdigest(), "Registered own viewer received different attachment bytes"
        finally:
            attachment_listener.close()
            if previous_desktop is None:
                os.environ.pop("XDG_CURRENT_DESKTOP", None)
            else:
                os.environ["XDG_CURRENT_DESKTOP"] = previous_desktop
        removed_attachment = call("tools/call", {"name": "organizer_attachment_remove", "arguments": {
            "note_id": note_id, "attachment_id": attachment_id, "expected_revision": attachment_note["structuredContent"]["revision"]}})
        assert not removed_attachment["isError"] and removed_attachment["structuredContent"]["persisted"], removed_attachment
        attachment_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {"id": removed_attachment["structuredContent"]["trash_id"]}})
        assert not attachment_restored["isError"] and attachment_restored["structuredContent"]["persisted"], attachment_restored
        assert any(item["id"] == attachment_id for item in next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["anhaenge"])
        task_id = "77777777-7777-4777-8777-777777777777"
        task_created = call("tools/call", {"name": "organizer_task_create", "arguments": {
            "id": task_id, "title": "Native task fixture", "priority": 1, "due_date": "2026-11-10"}})
        assert not task_created["isError"] and task_created["structuredContent"]["persisted"], task_created
        task = next(item for item in json.loads(data_file.read_text())["aufgaben"] if item["id"] == task_id)
        assert task["prio"] == 1 and task["faellig"] == "2026-11-10"
        task_read = call("tools/call", {"name": "organizer_task_read", "arguments": {"id": task_id}})
        task_updated = call("tools/call", {"name": "organizer_task_update", "arguments": {"id": task_id,
            "expected_revision": task_read["structuredContent"]["revision"], "title": "Native revised task"}})
        assert not task_updated["isError"] and task_updated["structuredContent"]["persisted"], task_updated
        assert next(item for item in json.loads(data_file.read_text())["aufgaben"] if item["id"] == task_id)["titel"] == "Native revised task"
        person_created = call("tools/call", {"name": "organizer_person_create", "arguments": {"name": "Owned native person"}})
        assert not person_created["isError"] and person_created["structuredContent"]["persisted"], person_created
        person_id = person_created["structuredContent"]["id"]
        person_read = call("tools/call", {"name": "organizer_person_read", "arguments": {"id": person_id}})
        person_updated = call("tools/call", {"name": "organizer_person_update", "arguments": {
            "id": person_id, "expected_revision": person_read["structuredContent"]["revision"], "name": "Revised native person", "abbreviation": "RN"}})
        assert not person_updated["isError"] and person_updated["structuredContent"]["persisted"], person_updated
        task_read = call("tools/call", {"name": "organizer_task_read", "arguments": {"id": task_id}})
        task_assigned = call("tools/call", {"name": "organizer_task_update", "arguments": {
            "id": task_id, "expected_revision": task_read["structuredContent"]["revision"], "persons": [person_id]}})
        assert not task_assigned["isError"] and task_assigned["structuredContent"]["persisted"], task_assigned
        person_read = call("tools/call", {"name": "organizer_person_read", "arguments": {"id": person_id}})
        person_deleted = call("tools/call", {"name": "organizer_person_delete", "arguments": {
            "id": person_id, "expected_revision": person_read["structuredContent"]["revision"]}})
        assert not person_deleted["isError"] and person_deleted["structuredContent"]["persisted"], person_deleted
        assert task_id in person_deleted["structuredContent"]["unassigned_tasks"]
        assert next(item for item in json.loads(data_file.read_text())["aufgaben"] if item["id"] == task_id)["personen"] == []
        child_id = "88888888-8888-4888-8888-888888888888"
        child_created = call("tools/call", {"name": "organizer_task_create", "arguments": {
            "id": child_id, "title": "Native child fixture", "parent_id": task_id}})
        assert not child_created["isError"] and child_created["structuredContent"]["persisted"], child_created
        task_read = call("tools/call", {"name": "organizer_task_read", "arguments": {"id": task_id}})
        task_deleted = call("tools/call", {"name": "organizer_task_delete", "arguments": {
            "id": task_id, "expected_revision": task_read["structuredContent"]["revision"]}})
        assert not task_deleted["isError"] and task_deleted["structuredContent"]["persisted"], task_deleted
        durable = json.loads(data_file.read_text())["aufgaben"]
        assert not any(item["id"] == task_id for item in durable)
        assert next(item for item in durable if item["id"] == child_id)["elternUid"] == ""
        task_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {
            "id": task_deleted["structuredContent"]["trash_id"]}})
        assert not task_restored["isError"] and task_restored["structuredContent"]["persisted"], task_restored
        series = call("tools/call", {"name": "organizer_task_read", "arguments": {"id": "owned-native-series"}})
        series_done = call("tools/call", {"name": "organizer_task_set_completed", "arguments": {
            "id": "owned-native-series", "expected_revision": series["structuredContent"]["revision"],
            "completed": True, "as_of": "2026-01-02"}})
        assert not series_done["isError"] and series_done["structuredContent"]["persisted"], series_done
        assert series_done["structuredContent"]["recurring"] is True
        durable = json.loads(data_file.read_text())["aufgaben"]
        master = next(item for item in durable if item["id"] == "owned-native-series")
        instance = next(item for item in durable if item["id"] == series_done["structuredContent"]["completed_id"])
        assert master["erledigt"] is False and instance["erledigt"] is True
        rid = next(line for line in instance["icsRoundtrip"] if line.startswith("RECURRENCE-ID"))
        canonical = json.dumps([{"VALUE": "DATE"} if ";VALUE=DATE:" in rid else {}, rid.rsplit(":", 1)[1]], separators=(",", ":"))
        assert instance["uid"] == master["uid"] + "-magnolie-instanz-" + hashlib.sha256(canonical.encode()).hexdigest()[:16]
        assert rid.replace("RECURRENCE-ID", "EXDATE") in master["icsRoundtrip"]
        instance_read = call("tools/call", {"name": "organizer_task_read", "arguments": {"id": instance["id"]}})
        reopened = call("tools/call", {"name": "organizer_task_set_completed", "arguments": {
            "id": instance["id"], "expected_revision": instance_read["structuredContent"]["revision"], "completed": False}})
        assert not reopened["isError"] and reopened["structuredContent"]["persisted"], reopened
        assert next(item for item in json.loads(data_file.read_text())["aufgaben"] if item["id"] == instance["id"])["erledigt"] is False
        appointment_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        appointment_created = call("tools/call", {"name": "organizer_appointment_create", "arguments": {
            "id": appointment_id, "title": "Native appointment fixture", "start_date": "2026-12-10", "start_time": "09:00", "end_time": "10:00",
            "location": "Owned fixture room", "recurrence": {"frequency": "weekly", "interval": 2}, "alarms": [{"offset_minutes": 15}]}})
        assert not appointment_created["isError"] and appointment_created["structuredContent"]["persisted"], appointment_created
        event = next(item for item in json.loads(data_file.read_text())["termine"] if item["id"] == appointment_id)
        assert event["zeit"] == "09:00" and event["wiederholung"]["intervall"] == 2
        appointment = call("tools/call", {"name": "organizer_appointment_read", "arguments": {"id": appointment_id}})
        appointment_updated = call("tools/call", {"name": "organizer_appointment_update", "arguments": {
            "id": appointment_id, "expected_revision": appointment["structuredContent"]["revision"], "start_time": "10:00", "end_time": "11:00"}})
        assert not appointment_updated["isError"] and appointment_updated["structuredContent"]["persisted"], appointment_updated
        assert next(item for item in json.loads(data_file.read_text())["termine"] if item["id"] == appointment_id)["zeit"] == "10:00"
        readonly = call("tools/call", {"name": "organizer_appointment_read", "arguments": {"id": "owned-readonly-event"}})
        readonly_deleted = call("tools/call", {"name": "organizer_appointment_delete", "arguments": {
            "id": "owned-readonly-event", "expected_revision": readonly["structuredContent"]["revision"]}})
        assert readonly_deleted["isError"] and readonly_deleted["structuredContent"]["code"] == "read_only", readonly_deleted
        provider = call("tools/call", {"name": "organizer_appointment_read", "arguments": {"id": "owned-provider-event"}})
        provider_moved = call("tools/call", {"name": "organizer_appointment_update", "arguments": {
            "id": "owned-provider-event", "expected_revision": provider["structuredContent"]["revision"], "calendar_uid": ""}})
        assert not provider_moved["isError"] and provider_moved["structuredContent"]["persisted"], provider_moved
        durable = json.loads(data_file.read_text())
        moved = next(item for item in durable["termine"] if item["id"] == "owned-provider-event")
        assert moved["syncKalenderUid"] == "" and "owned-source" not in moved["syncQuellen"]
        assert moved["providerMetadaten"]["fixture"]["marker"] == "owned-native" and "X-OWNED-FIXTURE:preserve" in moved["icsRoundtrip"]
        assert any(item["uid"] == "owned-provider-event-uid" and item["syncKalenderUid"] == "owned-source" for item in durable["geloescht"]["termine"])
        appointment = call("tools/call", {"name": "organizer_appointment_read", "arguments": {"id": appointment_id}})
        appointment_deleted = call("tools/call", {"name": "organizer_appointment_delete", "arguments": {
            "id": appointment_id, "expected_revision": appointment["structuredContent"]["revision"]}})
        assert not appointment_deleted["isError"] and appointment_deleted["structuredContent"]["persisted"], appointment_deleted
        appointment_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {
            "id": appointment_deleted["structuredContent"]["trash_id"]}})
        assert not appointment_restored["isError"] and appointment_restored["structuredContent"]["persisted"], appointment_restored
        assert any(item["id"] == appointment_id for item in json.loads(data_file.read_text())["termine"])
        contact_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
        contact_created = call("tools/call", {"name": "organizer_contact_create", "arguments": {
            "id": contact_id, "first_name": "Owned", "last_name": "Native contact", "birth_date": "--02-29",
            "emails": [{"value": "owned-native@example.test"}], "phones": [{"value": "+12025550123", "types": ["CELL"]}],
            "addresses": [{"street": "Owned fixture street", "city": "Fixture town", "country": "US"}], "groups": ["Owned fixture group"]}})
        assert not contact_created["isError"] and contact_created["structuredContent"]["persisted"], contact_created
        contact = next(item for item in json.loads(data_file.read_text())["kontakte"] if item["id"] == contact_id)
        assert contact["email"] == "owned-native@example.test" and contact["geburtstag"] == "--02-29"
        anniversary_created = call("tools/call", {"name": "organizer_anniversary_create", "arguments": {
            "name": "Owned native anniversary", "date": "--12-31", "type": "other"}})
        assert not anniversary_created["isError"] and anniversary_created["structuredContent"]["persisted"], anniversary_created
        anniversary_id = anniversary_created["structuredContent"]["id"]
        anniversary_read = call("tools/call", {"name": "organizer_anniversary_read", "arguments": {"id": anniversary_id}})
        anniversary_updated = call("tools/call", {"name": "organizer_anniversary_update", "arguments": {
            "id": anniversary_id, "expected_revision": anniversary_read["structuredContent"]["revision"], "date": "--01-01"}})
        assert not anniversary_updated["isError"] and anniversary_updated["structuredContent"]["persisted"], anniversary_updated
        anniversary_read = call("tools/call", {"name": "organizer_anniversary_read", "arguments": {"id": anniversary_id}})
        anniversary_deleted = call("tools/call", {"name": "organizer_anniversary_delete", "arguments": {
            "id": anniversary_id, "expected_revision": anniversary_read["structuredContent"]["revision"]}})
        assert not anniversary_deleted["isError"] and anniversary_deleted["structuredContent"]["persisted"], anniversary_deleted
        anniversary_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {"id": anniversary_deleted["structuredContent"]["trash_id"]}})
        assert not anniversary_restored["isError"] and anniversary_restored["structuredContent"]["persisted"], anniversary_restored
        vacation_created = call("tools/call", {"name": "organizer_vacation_create", "arguments": {
            "from": "2028-02-29", "through": "2028-03-02", "symbol": "snowman"}})
        assert not vacation_created["isError"] and vacation_created["structuredContent"]["persisted"], vacation_created
        vacation_id = vacation_created["structuredContent"]["id"]
        vacation_read = call("tools/call", {"name": "organizer_vacation_read", "arguments": {"id": vacation_id}})
        vacation_updated = call("tools/call", {"name": "organizer_vacation_update", "arguments": {
            "id": vacation_id, "expected_revision": vacation_read["structuredContent"]["revision"], "through": "2028-03-03", "display": "symbol"}})
        assert not vacation_updated["isError"] and vacation_updated["structuredContent"]["persisted"], vacation_updated
        vacation = next(item for item in json.loads(data_file.read_text())["urlaube"] if item["id"] == vacation_id)
        assert vacation["bis"] == "2028-03-03" and vacation["darstellung"] == "symbol" and vacation["symbol"] == "snowman"
        vacation_read = call("tools/call", {"name": "organizer_vacation_read", "arguments": {"id": vacation_id}})
        vacation_deleted = call("tools/call", {"name": "organizer_vacation_delete", "arguments": {
            "id": vacation_id, "expected_revision": vacation_read["structuredContent"]["revision"]}})
        assert not vacation_deleted["isError"] and vacation_deleted["structuredContent"]["persisted"], vacation_deleted
        assert not any(item["id"] == vacation_id for item in json.loads(data_file.read_text())["urlaube"])
        waste = call("tools/call", {"name": "organizer_waste_create", "arguments": {
            "name": "Owned native collection", "first_date": "2028-02-29", "interval_days": 14}})
        assert not waste["isError"] and waste["structuredContent"]["persisted"], waste
        waste_id = waste["structuredContent"]["id"]
        waste_read = call("tools/call", {"name": "organizer_waste_read", "arguments": {"id": waste_id}})
        waste_updated = call("tools/call", {"name": "organizer_waste_update", "arguments": {
            "id": waste_id, "expected_revision": waste_read["structuredContent"]["revision"], "interval_days": 0, "color": "#aabbcc"}})
        assert not waste_updated["isError"] and waste_updated["structuredContent"]["persisted"], waste_updated
        waste_value = next(item for item in json.loads(data_file.read_text())["muelltermine"] if item["id"] == waste_id)
        assert waste_value["intervallTage"] == 0 and waste_value["farbe"] == "#aabbcc", waste_value
        waste_read = call("tools/call", {"name": "organizer_waste_read", "arguments": {"id": waste_id}})
        waste_deleted = call("tools/call", {"name": "organizer_waste_delete", "arguments": {
            "id": waste_id, "expected_revision": waste_read["structuredContent"]["revision"]}})
        assert not waste_deleted["isError"] and waste_deleted["structuredContent"]["persisted"], waste_deleted
        assert not any(item["id"] == waste_id for item in json.loads(data_file.read_text())["muelltermine"])
        for kind, key, values in (("vital", "vitalwerte", {"pulse": 72, "weight_kg": 70}),
                                  ("blood_glucose", "blutzucker", {"value": 108, "unit": "mg/dL"})):
            health_created = call("tools/call", {"name": f"organizer_{kind}_create", "arguments": {"date": "2028-02-29", "page": 2, **values}})
            assert not health_created["isError"] and health_created["structuredContent"]["persisted"], health_created
            health_id = health_created["structuredContent"]["id"]
            health_read = call("tools/call", {"name": f"organizer_{kind}_read", "arguments": {"id": health_id}})
            health_updated = call("tools/call", {"name": f"organizer_{kind}_update", "arguments": {
                "id": health_id, "expected_revision": health_read["structuredContent"]["revision"],
                **({"pulse": 80} if kind == "vital" else {"unit": "mmol/L"})}})
            assert not health_updated["isError"] and health_updated["structuredContent"]["persisted"], health_updated
            health_value = next(item for item in json.loads(data_file.read_text())["gesundheit"][key] if item["id"] == health_id)
            assert health_value["seite"] == 2 and (health_value["puls"] == 80 if kind == "vital" else health_value["wert"] == 6 and health_value["einheit"] == "mmol/L"), health_value
            health_read = call("tools/call", {"name": f"organizer_{kind}_read", "arguments": {"id": health_id}})
            health_deleted = call("tools/call", {"name": f"organizer_{kind}_delete", "arguments": {
                "id": health_id, "expected_revision": health_read["structuredContent"]["revision"]}})
            assert not health_deleted["isError"] and health_deleted["structuredContent"]["persisted"], health_deleted
            assert not any(item["id"] == health_id for item in json.loads(data_file.read_text())["gesundheit"][key])
        medication = call("tools/call", {"name": "organizer_medication_create", "arguments": {
            "name": "Owned synthetic medication", "weekdays": [1, 3], "weekly_plan": [{"day": 1, "morning": "fixture"}]}})
        assert not medication["isError"] and medication["structuredContent"]["persisted"], medication
        medication_id = medication["structuredContent"]["id"]
        medication_read = call("tools/call", {"name": "organizer_medication_read", "arguments": {"id": medication_id}})
        medication_updated = call("tools/call", {"name": "organizer_medication_update", "arguments": {
            "id": medication_id, "expected_revision": medication_read["structuredContent"]["revision"], "active": False}})
        assert not medication_updated["isError"] and medication_updated["structuredContent"]["persisted"], medication_updated
        medication_value = next(item for item in json.loads(data_file.read_text())["gesundheit"]["medikamente"] if item["id"] == medication_id)
        assert not medication_value["aktiv"] and medication_value["wochenplan"][0]["morgens"] == "fixture", medication_value
        medication_read = call("tools/call", {"name": "organizer_medication_read", "arguments": {"id": medication_id}})
        medication_deleted = call("tools/call", {"name": "organizer_medication_delete", "arguments": {
            "id": medication_id, "expected_revision": medication_read["structuredContent"]["revision"]}})
        assert not medication_deleted["isError"] and medication_deleted["structuredContent"]["persisted"], medication_deleted
        assert not any(item["id"] == medication_id for item in json.loads(data_file.read_text())["gesundheit"]["medikamente"])
        scheme = call("tools/call", {"name": "organizer_insulin_scheme_read"})
        scheme_updated = call("tools/call", {"name": "organizer_insulin_scheme_update", "arguments": {
            "expected_revision": scheme["structuredContent"]["revision"], "changes": {"hinweis": "Owned native scheme fixture"}}})
        assert not scheme_updated["isError"] and scheme_updated["structuredContent"]["persisted"], scheme_updated
        assert json.loads(data_file.read_text())["gesundheit"]["insulinschema"]["hinweis"] == "Owned native scheme fixture"
        time_settings = call("tools/call", {"name": "organizer_time_settings_read"})
        time_settings_updated = call("tools/call", {"name": "organizer_time_settings_update", "arguments": {
            "expected_revision": time_settings["structuredContent"]["revision"], "enabled": True, "report_name": "Owned native report"}})
        assert not time_settings_updated["isError"] and time_settings_updated["structuredContent"]["persisted"], time_settings_updated
        assert json.loads(data_file.read_text())["zeiterfassung"]["enabled"]
        time_created = call("tools/call", {"name": "organizer_time_record_create", "arguments": {
            "start_minute": 30590880, "end_minute": 30590940, "pause_minutes": 15, "zone": "UTC", "type": "Owned native manual time"}})
        assert not time_created["isError"] and time_created["structuredContent"]["persisted"], time_created
        time_id = time_created["structuredContent"]["id"]
        time_read = call("tools/call", {"name": "organizer_time_record_read", "arguments": {"id": time_id}})
        time_updated = call("tools/call", {"name": "organizer_time_record_update", "arguments": {
            "id": time_id, "expected_revision": time_read["structuredContent"]["revision"], "note": "Owned native time revision"}})
        assert not time_updated["isError"] and time_updated["structuredContent"]["persisted"], time_updated
        time_data = json.loads(data_file.read_text())["zeiterfassung"]
        time_value = next(item for item in time_data["entries"] if item["id"] == time_id)
        assert time_value["clock"][time_data["actor"]] == time_read["structuredContent"]["record"]["clock"][time_data["actor"]] + 1 and time_value["pauseMinutes"] == 15 and time_value["note"] == "Owned native time revision", time_value
        time_read = call("tools/call", {"name": "organizer_time_record_read", "arguments": {"id": time_id}})
        time_deleted = call("tools/call", {"name": "organizer_time_record_delete", "arguments": {
            "id": time_id, "expected_revision": time_read["structuredContent"]["revision"]}})
        assert not time_deleted["isError"] and time_deleted["structuredContent"]["persisted"], time_deleted
        assert next(item for item in json.loads(data_file.read_text())["zeiterfassung"]["entries"] if item["id"] == time_id)["deleted"]
        time_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {"id": time_deleted["structuredContent"]["trash_id"]}})
        assert not time_restored["isError"] and time_restored["structuredContent"]["persisted"], time_restored
        time_conflict = call("tools/call", {"name": "organizer_time_conflict_read", "arguments": {"id": "23232323-2323-4323-8323-232323232323"}})
        time_resolved = call("tools/call", {"name": "organizer_time_conflict_resolve", "arguments": {
            "id": "23232323-2323-4323-8323-232323232323", "expected_revision": time_conflict["structuredContent"]["revision"], "choice": 1}})
        assert not time_resolved["isError"] and time_resolved["structuredContent"]["persisted"], time_resolved
        resolved_data = json.loads(data_file.read_text())["zeiterfassung"]
        resolved_time = next(item for item in resolved_data["entries"] if item["id"] == "23232323-2323-4323-8323-232323232323")
        assert resolved_time["note"] == "Owned competing version" and resolved_time["clock"]["33333333-3333-4333-8333-333333333333"] == 1
        assert "23232323-2323-4323-8323-232323232323" not in resolved_data["conflicts"]
        custom_created = call("tools/call", {"name": "organizer_custom_module_create", "arguments": {
            "type": "notes", "page": "left", "title": "Owned native custom block", "lines": "on"}})
        assert not custom_created["isError"] and custom_created["structuredContent"]["persisted"], custom_created
        custom_id = custom_created["structuredContent"]["id"]
        custom_read = call("tools/call", {"name": "organizer_custom_module_read", "arguments": {"id": custom_id}})
        custom_updated = call("tools/call", {"name": "organizer_custom_module_update", "arguments": {
            "id": custom_id, "expected_revision": custom_read["structuredContent"]["revision"], "title": "Updated native custom block", "lines": "off"}})
        assert not custom_updated["isError"] and custom_updated["structuredContent"]["persisted"], custom_updated
        assert next(module for module in json.loads(data_file.read_text())["customOrganizer"]["modules"] if module["id"] == custom_id)["lines"] == "off"
        custom_read = call("tools/call", {"name": "organizer_custom_module_read", "arguments": {"id": custom_id}})
        custom_deleted = call("tools/call", {"name": "organizer_custom_module_delete", "arguments": {
            "id": custom_id, "expected_revision": custom_read["structuredContent"]["revision"]}})
        assert not custom_deleted["isError"] and custom_deleted["structuredContent"]["persisted"], custom_deleted
        assert not any(module["id"] == custom_id for module in json.loads(data_file.read_text())["customOrganizer"]["modules"])
        custom_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {"id": custom_deleted["structuredContent"]["trash_id"]}})
        assert not custom_restored["isError"] and custom_restored["structuredContent"]["persisted"], custom_restored
        custom_item_created = call("tools/call", {"name": "organizer_custom_item_create", "arguments": {
            "module_id": custom_id, "title": "Owned native text item", "html": "<p>Owned text</p><script>bad()</script>"}})
        assert not custom_item_created["isError"] and custom_item_created["structuredContent"]["persisted"], custom_item_created
        custom_item_id = custom_item_created["structuredContent"]["id"]
        custom_item_read = call("tools/call", {"name": "organizer_custom_item_read", "arguments": {"module_id": custom_id, "id": custom_item_id}})
        assert "script" not in custom_item_read["structuredContent"]["item"]["html"]
        custom_item_updated = call("tools/call", {"name": "organizer_custom_item_update", "arguments": {
            "module_id": custom_id, "id": custom_item_id, "expected_revision": custom_item_read["structuredContent"]["revision"], "text": "Revised native custom text"}})
        assert not custom_item_updated["isError"] and custom_item_updated["structuredContent"]["persisted"], custom_item_updated
        custom_module = next(module for module in json.loads(data_file.read_text())["customOrganizer"]["modules"] if module["id"] == custom_id)
        assert next(item for item in custom_module["items"] if item["id"] == custom_item_id)["text"] == "Revised native custom text"
        custom_item_read = call("tools/call", {"name": "organizer_custom_item_read", "arguments": {"module_id": custom_id, "id": custom_item_id}})
        custom_item_deleted = call("tools/call", {"name": "organizer_custom_item_delete", "arguments": {
            "module_id": custom_id, "id": custom_item_id, "expected_revision": custom_item_read["structuredContent"]["revision"]}})
        assert not custom_item_deleted["isError"] and custom_item_deleted["structuredContent"]["persisted"], custom_item_deleted
        custom_item_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {"id": custom_item_deleted["structuredContent"]["trash_id"]}})
        assert not custom_item_restored["isError"] and custom_item_restored["structuredContent"]["persisted"], custom_item_restored
        drawing_created = call("tools/call", {"name": "organizer_custom_module_create", "arguments": {"type": "drawing"}})
        assert not drawing_created["isError"] and drawing_created["structuredContent"]["persisted"], drawing_created
        drawing_id = drawing_created["structuredContent"]["id"]
        drawing_read = call("tools/call", {"name": "organizer_drawing_read", "arguments": {"id": drawing_id, "limit": 7}})
        sheet = {"version": 4, "width": 400, "height": 300, "autoSize": False, "background": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
            "strokes": [{"tool": "pen", "color": "#123456", "width": 2, "points": [[0.1, 0.2, 0.3], [0.8, 0.9, 1]]}]}
        drawing_updated = call("tools/call", {"name": "organizer_drawing_replace", "arguments": {
            "id": drawing_id, "expected_revision": drawing_read["structuredContent"]["revision"], "sheet": sheet}})
        assert not drawing_updated["isError"] and drawing_updated["structuredContent"]["persisted"], drawing_updated
        assert next(module for module in json.loads(data_file.read_text())["customOrganizer"]["modules"] if module["id"] == drawing_id)["drawing"] == sheet
        drawing_read = call("tools/call", {"name": "organizer_drawing_read", "arguments": {"id": drawing_id}})
        assert json.loads(base64.b64decode(drawing_read["structuredContent"]["data"])) == sheet
        bad_background = call("tools/call", {"name": "organizer_drawing_replace", "arguments": {
            "id": drawing_id, "expected_revision": drawing_read["structuredContent"]["revision"],
            "sheet": {**sheet, "background": "data:image/png;base64," + base64.b64encode(png[:33] + b"invalid").decode("ascii")}}})
        assert bad_background["isError"] and bad_background["structuredContent"]["code"] == "invalid_image", bad_background
        large_sheet = {**sheet, "width": 401, "strokes": [{**sheet["strokes"][0], "points": [[0.1, 0.2, 0.3]] * 90000}]}
        drawing_bytes = json.dumps(large_sheet, separators=(",", ":")).encode("utf8")
        assert len(drawing_bytes) > 1024 * 1024, "Native drawing must exceed a single RPC frame"
        drawing_upload = call("tools/call", {"name": "organizer_drawing_upload_begin", "arguments": {
            "id": drawing_id, "expected_revision": drawing_read["structuredContent"]["revision"], "size": len(drawing_bytes), "sha256": hashlib.sha256(drawing_bytes).hexdigest()}})
        assert not drawing_upload["isError"], drawing_upload
        drawing_token = drawing_upload["structuredContent"]["token"]
        for offset in range(0, len(drawing_bytes), 65536):
            appended = call("tools/call", {"name": "organizer_drawing_upload_append", "arguments": {
                "token": drawing_token, "offset": offset, "data": base64.b64encode(drawing_bytes[offset:offset + 65536]).decode("ascii")}})
            assert not appended["isError"], appended
        drawing_finalized = call("tools/call", {"name": "organizer_drawing_upload_finalize", "arguments": {"token": drawing_token}})
        assert not drawing_finalized["isError"] and drawing_finalized["structuredContent"]["persisted"], drawing_finalized
        stored_drawing = next(module for module in json.loads(data_file.read_text())["customOrganizer"]["modules"] if module["id"] == drawing_id)["drawing"]
        assert stored_drawing["width"] == 401 and len(stored_drawing["strokes"][0]["points"]) == 90000
        large_drawing_read = call("tools/call", {"name": "organizer_drawing_read", "arguments": {"id": drawing_id, "limit": 7}})
        drawing_compacted = call("tools/call", {"name": "organizer_drawing_replace", "arguments": {
            "id": drawing_id, "expected_revision": large_drawing_read["structuredContent"]["revision"], "sheet": sheet}})
        assert not drawing_compacted["isError"] and drawing_compacted["structuredContent"]["persisted"], drawing_compacted
        for date in ("2028-04-01", "2028-04-02"):
            day = call("tools/call", {"name": "organizer_day_marker_read", "arguments": {"date": date}})
            assert day["structuredContent"]["marker"] is None, day
            assigned = call("tools/call", {"name": "organizer_day_marker_set", "arguments": {
                "date": date, "expected_revision": day["structuredContent"]["revision"], "shift_id": "owned-cleanup-shift",
                "cycle_marker_ids": ["owned-cleanup-cycle"] if date == "2028-04-01" else []}})
            assert not assigned["isError"] and assigned["structuredContent"]["persisted"], assigned
            assert any(mark["datum"] == date and mark["schichtId"] == "owned-cleanup-shift" for mark in json.loads(data_file.read_text())["tagmarken"])
        for kind, section in (("shift", "schichten"), ("cycle_marker", "zyklusmarker")):
            created = call("tools/call", {"name": f"organizer_{kind}_create", "arguments": {"name": "Owned native definition"}})
            assert not created["isError"] and created["structuredContent"]["persisted"], created
            definition_id = created["structuredContent"]["id"]
            read = call("tools/call", {"name": f"organizer_{kind}_read", "arguments": {"id": definition_id}})
            updated = call("tools/call", {"name": f"organizer_{kind}_update", "arguments": {
                "id": definition_id, "expected_revision": read["structuredContent"]["revision"], "name": "Updated native definition"}})
            assert not updated["isError"] and updated["structuredContent"]["persisted"], updated
            assert next(item for item in json.loads(data_file.read_text())[section] if item["id"] == definition_id)["name"] == "Updated native definition"
            for removed_id in (definition_id, "owned-cleanup-" + ("shift" if kind == "shift" else "cycle")):
                read = call("tools/call", {"name": f"organizer_{kind}_read", "arguments": {"id": removed_id}})
                deleted = call("tools/call", {"name": f"organizer_{kind}_delete", "arguments": {
                    "id": removed_id, "expected_revision": read["structuredContent"]["revision"]}})
                assert not deleted["isError"] and deleted["structuredContent"]["persisted"], deleted
                assert not any(item["id"] == removed_id for item in json.loads(data_file.read_text())[section])
            marks = json.loads(data_file.read_text())["tagmarken"]
            if kind == "shift":
                assert any(mark["datum"] == "2028-04-01" and mark["zyklusIds"] == ["owned-cleanup-cycle"] and not mark["schichtId"] for mark in marks), marks
                assert not any(mark["datum"] == "2028-04-02" for mark in marks), marks
            else:
                assert not any(mark["datum"] == "2028-04-01" for mark in marks), marks
        contact_read = call("tools/call", {"name": "organizer_contact_read", "arguments": {"id": contact_id, "fields": ["id", "vorname", "geburtstag"]}})
        assert contact_read["structuredContent"]["contact"]["geburtstag"] == "--02-29"
        assert "email" not in contact_read["structuredContent"]["contact"]
        contact_updated = call("tools/call", {"name": "organizer_contact_update", "arguments": {
            "id": contact_id, "expected_revision": contact_read["structuredContent"]["revision"], "first_name": "Revised owned"}})
        assert not contact_updated["isError"] and contact_updated["structuredContent"]["persisted"], contact_updated
        appointment = call("tools/call", {"name": "organizer_appointment_read", "arguments": {"id": appointment_id}})
        linked = call("tools/call", {"name": "organizer_appointment_update", "arguments": {
            "id": appointment_id, "expected_revision": appointment["structuredContent"]["revision"], "contact_id": contact_id}})
        assert not linked["isError"] and linked["structuredContent"]["persisted"], linked
        contact_read = call("tools/call", {"name": "organizer_contact_read", "arguments": {"id": contact_id}})
        contact_deleted = call("tools/call", {"name": "organizer_contact_delete", "arguments": {
            "id": contact_id, "expected_revision": contact_read["structuredContent"]["revision"]}})
        assert not contact_deleted["isError"] and contact_deleted["structuredContent"]["persisted"], contact_deleted
        assert contact_deleted["structuredContent"]["recovery_snapshot_confirmed"] is True
        durable = json.loads(data_file.read_text())
        assert not any(item["id"] == contact_id for item in durable["kontakte"])
        assert not any(item.get("kontaktId") == contact_id for item in durable["jahrestage"])
        assert next(item for item in durable["termine"] if item["id"] == appointment_id)["kontaktId"] == ""
        # The existing weekly policy may reuse a verified checkpoint. Confirm
        # its real payload integrity rather than requiring a newly named file.
        checkpoints = product.journal_liste()
        assert any(item["integrity"] == "ok" for item in checkpoints), checkpoints
        contact_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {
            "id": contact_deleted["structuredContent"]["trash_id"]}})
        assert not contact_restored["isError"] and contact_restored["structuredContent"]["persisted"], contact_restored
        assert any(item["id"] == contact_id for item in json.loads(data_file.read_text())["kontakte"])
        group_created = call("tools/call", {"name": "organizer_notebook_group_create", "arguments": {"name": "Owned native notebook group"}})
        assert not group_created["isError"] and group_created["structuredContent"]["persisted"], group_created
        group_info = group_created["structuredContent"]
        group_read = call("tools/call", {"name": "organizer_notebook_group_read", "arguments": {"id": group_info["id"]}})
        group_updated = call("tools/call", {"name": "organizer_notebook_group_update", "arguments": {
            "id": group_info["id"], "expected_revision": group_read["structuredContent"]["revision"], "name": "Revised owned native group", "position": 0}})
        assert not group_updated["isError"] and group_updated["structuredContent"]["persisted"], group_updated
        book_created = call("tools/call", {"name": "organizer_notebook_create", "arguments": {"group_id": group_info["id"], "name": "Owned native notebook"}})
        assert not book_created["isError"] and book_created["structuredContent"]["persisted"], book_created
        book_id = book_created["structuredContent"]["id"]
        structure_note = call("tools/call", {"name": "organizer_note_create", "arguments": {
            "title": "Owned native structure page", "text": "Preserve this page", "notebook_id": book_id}})
        assert not structure_note["isError"] and structure_note["structuredContent"]["persisted"], structure_note
        structure_note_id = structure_note["structuredContent"]["id"]
        book_read = call("tools/call", {"name": "organizer_notebook_read", "arguments": {"id": book_id}})
        book_updated = call("tools/call", {"name": "organizer_notebook_update", "arguments": {
            "id": book_id, "expected_revision": book_read["structuredContent"]["revision"], "name": "Revised owned native notebook", "position": 0}})
        assert not book_updated["isError"] and book_updated["structuredContent"]["persisted"], book_updated
        book_read = call("tools/call", {"name": "organizer_notebook_read", "arguments": {"id": book_id}})
        book_deleted = call("tools/call", {"name": "organizer_notebook_delete", "arguments": {
            "id": book_id, "expected_revision": book_read["structuredContent"]["revision"]}})
        assert not book_deleted["isError"] and book_deleted["structuredContent"]["persisted"], book_deleted
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == structure_note_id)["notizbuchId"] == group_info["notebook_id"]
        book_restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {"id": book_deleted["structuredContent"]["trash_id"]}})
        assert not book_restored["isError"] and book_restored["structuredContent"]["persisted"], book_restored
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == structure_note_id)["notizbuchId"] == book_id
        group_read = call("tools/call", {"name": "organizer_notebook_group_read", "arguments": {"id": group_info["id"]}})
        group_deleted = call("tools/call", {"name": "organizer_notebook_group_delete", "arguments": {
            "id": group_info["id"], "expected_revision": group_read["structuredContent"]["revision"]}})
        assert not group_deleted["isError"] and group_deleted["structuredContent"]["persisted"], group_deleted
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == structure_note_id)["text"] == "Preserve this page"
        # A normal full-note result would exceed the 1 MiB record bound; read
        # its metadata and UTF-8 bytes through the bounded product operations.
        large_text = "🌸é\n" * 100000
        current_note = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id}})
        large_updated = call("tools/call", {"name": "organizer_note_update", "arguments": {
            "id": note_id, "expected_revision": current_note["structuredContent"]["revision"], "text": large_text}})
        assert not large_updated["isError"] and large_updated["structuredContent"]["persisted"], large_updated
        projected = call("tools/call", {"name": "organizer_data_read", "arguments": {
            "section": "notizen", "id": note_id, "fields": ["id", "titel"]}})
        assert projected["structuredContent"]["entry"]["id"] == note_id
        assert "text" not in projected["structuredContent"]["entry"]
        first = call("tools/call", {"name": "organizer_content_read", "arguments": {
            "section": "notizen", "id": note_id, "path": ["text"], "limit": 5}})["structuredContent"]
        encoded = large_text.encode("utf-8")
        assert first["total_bytes"] == len(encoded) and base64.b64decode(first["data"]) == encoded[:5]
        second = call("tools/call", {"name": "organizer_content_read", "arguments": {
            "section": "notizen", "id": note_id, "path": ["text"], "offset": first["next_offset"],
            "limit": 65536, "expected_revision": first["revision"]}})["structuredContent"]
        assert base64.b64decode(second["data"]) == encoded[5:5 + 65536]
        stale = call("tools/call", {"name": "organizer_note_update", "arguments": {"id": note_id,
            "expected_revision": revision["structuredContent"]["revision"], "title": "Do not overwrite"}})
        assert stale["isError"] and stale["structuredContent"]["code"] == "conflict", stale
        current = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id, "fields": ["id", "titel"]}})
        deleted = call("tools/call", {"name": "organizer_note_delete", "arguments": {"id": note_id,
            "expected_revision": current["structuredContent"]["revision"]}})
        assert not deleted["isError"] and deleted["structuredContent"]["persisted"], deleted
        assert not any(item["id"] == note_id for item in json.loads(data_file.read_text())["notizen"])
        restored = call("tools/call", {"name": "organizer_trash_restore", "arguments": {
            "id": deleted["structuredContent"]["trash_id"]}})
        assert not restored["isError"] and restored["structuredContent"]["persisted"], restored
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["titel"] == "Native revised fixture"
        recovery_created = call("tools/call", {"name": "organizer_recovery_snapshot_create"})
        assert not recovery_created["isError"] and recovery_created["structuredContent"]["confirmed"], recovery_created
        recovery_id = recovery_created["structuredContent"]["snapshot"]["id"]
        native_manifest, native_archive = product.journal_snapshot_lesen(recovery_id)
        assert native_manifest["snapshotId"] == recovery_id
        assert native_archive["daten"]["zeiterfassung"]["enabled"]
        assert next(item for item in native_archive["daten"]["notizen"] if item["id"] == note_id)["text"] == large_text
        recovery_list = call("tools/call", {"name": "organizer_recovery_list"})
        assert not recovery_list["isError"], recovery_list
        assert any(item["id"] == recovery_id for item in recovery_list["structuredContent"]["snapshots"])
        assert all("path" not in item for item in recovery_list["structuredContent"]["snapshots"])
        recovery_preview = call("tools/call", {"name": "organizer_recovery_snapshot_preview", "arguments": {"id": recovery_id}})
        assert not recovery_preview["isError"] and recovery_preview["structuredContent"]["confirmed"], recovery_preview
        recovery_missing = call("tools/call", {"name": "organizer_recovery_snapshot_preview", "arguments": {"id": "00000000-0000-0000-0000-000000000000"}})
        assert recovery_missing["isError"] and recovery_missing["structuredContent"]["code"] == "native_operation_failed", recovery_missing
        recovery_revision = recovery_preview["structuredContent"]["revision"]
        recovery_path = Path(native_manifest["path"])
        assert recovery_path.is_relative_to(Path(temporary.name))
        assert recovery_path.parent == Path(product.journal_verzeichnis())
        with (recovery_path / native_manifest["payload"].get("file", "payload.magnolie")).open("ab") as stream:
            stream.write(b"owned recovery tamper")
        recovery_stale_delete = call("tools/call", {"name": "organizer_recovery_snapshots_delete", "arguments": {
            "snapshots": [{"id": recovery_id, "expected_revision": recovery_revision}]}})
        assert recovery_stale_delete["isError"] and recovery_stale_delete["structuredContent"]["code"] == "conflict", recovery_stale_delete
        assert recovery_path.is_dir()
        recovery_inspect = call("tools/call", {"name": "organizer_recovery_snapshot_preview", "arguments": {"id": recovery_id, "verify": False}})
        assert not recovery_inspect["isError"] and not recovery_inspect["structuredContent"]["verified"], recovery_inspect
        recovery_deleted = call("tools/call", {"name": "organizer_recovery_snapshots_delete", "arguments": {
            "snapshots": [{"id": recovery_id, "expected_revision": recovery_inspect["structuredContent"]["revision"]}]}})
        assert not recovery_deleted["isError"] and recovery_deleted["structuredContent"]["deleted_count"] == 1, recovery_deleted
        assert not recovery_path.exists()
        creation_policy = call("tools/call", {"name": "organizer_recovery_creation_policy_read"})
        creation_updated = call("tools/call", {"name": "organizer_recovery_creation_policy_update", "arguments": {
            "expected_revision": creation_policy["structuredContent"]["revision"], "creation_mode": "interval", "interval_minutes": 73}})
        assert not creation_updated["isError"] and creation_updated["structuredContent"]["persisted"], creation_updated
        creation_saved = json.loads(data_file.read_text())["einstellungen"]["allgemein"]
        assert creation_saved["wiederherstellungsmodus"] == "interval" and creation_saved["wiederherstellungsminuten"] == 73
        runtime_policy = call("tools/call", {"name": "organizer_recovery_runtime_policy_read"})
        runtime_updated = call("tools/call", {"name": "organizer_recovery_runtime_policy_update", "arguments": {
            "expected_revision": runtime_policy["structuredContent"]["revision"], "interval": "off", "retention_mode": "days", "maximum": 50, "days": 3650}})
        assert not runtime_updated["isError"] and runtime_updated["structuredContent"]["native_applied"] and runtime_updated["structuredContent"]["persisted"], runtime_updated
        runtime_saved = json.loads(data_file.read_text())["einstellungen"]["allgemein"]
        assert runtime_saved["wiederherstellungsintervall"] == "off" and runtime_saved["wiederherstellungsanzahl"] == 50
        runtime_readback = call("tools/call", {"name": "organizer_recovery_runtime_policy_read"})
        assert runtime_readback["structuredContent"]["policy"]["interval"] == "off" and runtime_readback["structuredContent"]["policy"]["maximum"] == 50
        backup_created = call("tools/call", {"name": "organizer_backup_create"})
        assert not backup_created["isError"] and backup_created["structuredContent"]["confirmed"], backup_created
        backup_path = Path(backup_created["structuredContent"]["path"])
        assert backup_path.is_relative_to(Path(temporary.name)) and backup_path.is_file()
        backup_data = json.loads(backup_path.read_text())
        assert next(item for item in backup_data["notizen"] if item["id"] == note_id)["text"] == large_text
        protected_backup = call("tools/call", {"name": "organizer_backup_create", "arguments": {
            "folder": str(Path(temporary.name) / "owned-external-backup"), "password": "owned-backup-fixture-password"}})
        assert not protected_backup["isError"] and protected_backup["structuredContent"]["confirmed"], protected_backup
        protected_path = Path(protected_backup["structuredContent"]["path"])
        assert protected_path.is_relative_to(Path(temporary.name)) and protected_path.is_file()
        protected_data = product.gesamtarchiv_lesen_text(protected_path.read_text(), "owned-backup-fixture-password")
        assert next(item for item in protected_data["daten"]["notizen"] if item["id"] == note_id)["text"] == large_text
        archive_preview = call("tools/call", {"name": "organizer_archive_preview", "arguments": {
            "path": str(protected_path), "password": "owned-backup-fixture-password"}})
        assert not archive_preview["isError"] and archive_preview["structuredContent"]["verified"] and archive_preview["structuredContent"]["encrypted"], archive_preview
        assert archive_preview["structuredContent"]["counts"], archive_preview
        archive_wrong_password = call("tools/call", {"name": "organizer_archive_preview", "arguments": {"path": str(protected_path), "password": "wrong"}})
        assert archive_wrong_password["isError"] and archive_wrong_password["structuredContent"]["code"] == "archive_verification_failed", archive_wrong_password
        export_path = Path(temporary.name) / "owned-export.magnolie"
        for password in ("", "owned-export-password"):
            exported = call("tools/call", {"name": "organizer_archive_export", "arguments": {
                "path": str(export_path), "password": password, "overwrite": bool(password)}})
            assert not exported["isError"] and exported["structuredContent"]["confirmed"], exported
            assert exported["structuredContent"]["encrypted"] == bool(password)
            exported_data = product.gesamtarchiv_lesen_text(export_path.read_text(), password)
            assert next(item for item in exported_data["daten"]["notizen"] if item["id"] == note_id)["text"] == large_text
        exported_bytes = export_path.read_bytes()
        rejected_export = call("tools/call", {"name": "organizer_archive_export", "arguments": {"path": str(export_path)}})
        assert rejected_export["isError"] and export_path.read_bytes() == exported_bytes, rejected_export
        profile_bytes = data_file.read_bytes()
        rejected_profile = call("tools/call", {"name": "organizer_archive_export", "arguments": {"path": str(data_file), "overwrite": True}})
        assert rejected_profile["isError"] and data_file.read_bytes() == profile_bytes, rejected_profile
        export_link = Path(temporary.name) / "owned-export-link.magnolie"
        export_link.symlink_to(export_path)
        rejected_link = call("tools/call", {"name": "organizer_archive_export", "arguments": {"path": str(export_link), "overwrite": True}})
        assert rejected_link["isError"] and export_link.is_symlink() and export_path.read_bytes() == exported_bytes, rejected_link
        if os.environ.get("MAGNOLIE_MCP_PROBE_RESTORE_REPAIR") == "1":
            restore_point = call("tools/call", {"name": "organizer_recovery_snapshot_create"})
            assert not restore_point["isError"], restore_point
            restore_id = restore_point["structuredContent"]["snapshot"]["id"]
            before_restore = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id, "fields": ["id"]}})
            changed_for_restore = call("tools/call", {"name": "organizer_note_update", "arguments": {
                "id": note_id, "expected_revision": before_restore["structuredContent"]["revision"], "text": "Owned later native state"}})
            assert not changed_for_restore["isError"] and changed_for_restore["structuredContent"]["persisted"], changed_for_restore
            restore_setup = threading.Event()
            restore_result = {}
            restore_originals = {}

            def configure_restore_projection_failure():
                restore_originals["projection"] = window._erinnerungsprojektion_aktualisieren
                restore_originals["reply"] = window.antwort
                def failed_projection():
                    raise OSError("Owned native restore projection failure")
                def reply(callback, *values):
                    if callback == "App.journalWiederhergestellt":
                        value = values[0]
                        restore_result.update({key: value.get(key) for key in ("ok", "committed", "repairPending")})
                    return restore_originals["reply"](callback, *values)
                window._erinnerungsprojektion_aktualisieren = failed_projection
                window.antwort = reply
                restore_setup.set()
                return False

            product.GLib.idle_add(configure_restore_projection_failure)
            assert restore_setup.wait(15), "Native restore fixture was not configured"
            restore_preview = call("tools/call", {"name": "organizer_recovery_snapshot_preview", "arguments": {"id": restore_id}})
            restore_book = call("tools/call", {"name": "organizer_book_revision_read"})
            stale_restore = call("tools/call", {"name": "organizer_recovery_snapshot_restore", "arguments": {
                "id": restore_id, "expected_revision": "0" * 64, "expected_book_revision": restore_book["structuredContent"]["revision"], "areas": ["notes"], "mode": "replace"}})
            assert stale_restore["isError"] and stale_restore["structuredContent"]["code"] == "conflict", stale_restore
            assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["text"] == "Owned later native state"
            restore_book = call("tools/call", {"name": "organizer_book_revision_read"})
            restored_api = call("tools/call", {"name": "organizer_recovery_snapshot_restore", "arguments": {
                "id": restore_id, "expected_revision": restore_preview["structuredContent"]["revision"], "expected_book_revision": restore_book["structuredContent"]["revision"], "areas": ["notes"], "mode": "replace"}})
            assert not restored_api["isError"] and restored_api["structuredContent"]["committed"] and restored_api["structuredContent"]["repair_pending"], restored_api
            assert restore_result == {"ok": True, "committed": True, "repairPending": True}, restore_result
            restore_cleaned = threading.Event()
            def clean_restore_fixture():
                window._erinnerungsprojektion_aktualisieren = restore_originals["projection"]
                window.antwort = restore_originals["reply"]
                restore_cleaned.set()
                return False
            product.GLib.idle_add(clean_restore_fixture)
            assert restore_cleaned.wait(5), "Native restore fixture was not cleaned"
            assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["text"] == large_text
            restored_gui = call("tools/call", {"name": "organizer_content_read", "arguments": {"section": "notizen", "id": note_id, "path": ["text"], "limit": 5}})
            assert not restored_gui["isError"] and restored_gui["structuredContent"]["total_bytes"] == len(large_text.encode("utf8")), "Native GUI did not adopt the committed restore"
            assert base64.b64decode(restored_gui["structuredContent"]["data"]) == large_text.encode("utf8")[:5]
        import_preview = call("tools/call", {"name": "organizer_archive_preview", "arguments": {
            "path": str(export_path), "password": "owned-export-password"}})
        assert not import_preview["isError"], import_preview
        import_revision = import_preview["structuredContent"]["revision"]
        before_import = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id, "fields": ["id"]}})
        changed_import = call("tools/call", {"name": "organizer_note_update", "arguments": {
            "id": note_id, "expected_revision": before_import["structuredContent"]["revision"], "text": "Owned before archive import"}})
        assert not changed_import["isError"], changed_import
        import_book = call("tools/call", {"name": "organizer_book_revision_read"})
        export_path.write_bytes(exported_bytes + b"\n")
        import_args = {"path": str(export_path), "password": "owned-export-password", "expected_revision": import_revision,
            "expected_book_revision": import_book["structuredContent"]["revision"], "mode": "replace"}
        stale_import = call("tools/call", {"name": "organizer_archive_import", "arguments": import_args})
        assert stale_import["isError"] and stale_import["structuredContent"]["code"] == "conflict", stale_import
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["text"] == "Owned before archive import"
        export_path.write_bytes(exported_bytes)
        import_setup = threading.Event()
        import_originals = {}
        def configure_import_projection_failure():
            import_originals["projection"] = window._erinnerungsprojektion_aktualisieren
            def failed_projection():
                raise OSError("Owned archive import projection failure")
            window._erinnerungsprojektion_aktualisieren = failed_projection
            import_setup.set()
            return False
        product.GLib.idle_add(configure_import_projection_failure)
        assert import_setup.wait(5)
        imported_api = call("tools/call", {"name": "organizer_archive_import", "arguments": import_args})
        assert not imported_api["isError"] and imported_api["structuredContent"]["committed"] and imported_api["structuredContent"]["repair_pending"], imported_api
        assert imported_api["structuredContent"]["previous_snapshot_id"], imported_api
        assert next(item for item in json.loads(data_file.read_text())["notizen"] if item["id"] == note_id)["text"] == large_text
        imported_gui = call("tools/call", {"name": "organizer_content_read", "arguments": {"section": "notizen", "id": note_id, "path": ["text"], "limit": 5}})
        assert not imported_gui["isError"] and imported_gui["structuredContent"]["total_bytes"] == len(large_text.encode("utf8")), imported_gui
        import_cleaned = threading.Event()
        def clean_import_fixture():
            window._erinnerungsprojektion_aktualisieren = import_originals["projection"]
            import_cleaned.set()
            return False
        product.GLib.idle_add(clean_import_fixture)
        assert import_cleaned.wait(5)
        for backup_password in ("", "owned-classic-backup-password"):
            classic_path = Path(temporary.name) / "owned-classic-backup.json"
            classic_text = json.dumps(backup_data, ensure_ascii=False)
            if backup_password:
                classic_text = product.verschluesseln(classic_text, backup_password)
            classic_path.write_text(classic_text)
            classic_preview = call("tools/call", {"name": "organizer_backup_preview", "arguments": {
                "path": str(classic_path), "password": backup_password}})
            assert not classic_preview["isError"] and classic_preview["structuredContent"]["verified"], classic_preview
            assert classic_preview["structuredContent"]["encrypted"] == bool(backup_password)
            if backup_password:
                wrong_backup = call("tools/call", {"name": "organizer_backup_preview", "arguments": {"path": str(classic_path), "password": "wrong"}})
                assert wrong_backup["isError"] and wrong_backup["structuredContent"]["code"] == "backup_verification_failed", wrong_backup
            before_classic = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": note_id, "fields": ["id"]}})
            changed_classic = call("tools/call", {"name": "organizer_note_update", "arguments": {
                "id": note_id, "expected_revision": before_classic["structuredContent"]["revision"], "text": "Owned before classic restore"}})
            assert not changed_classic["isError"], changed_classic
            classic_book = call("tools/call", {"name": "organizer_book_revision_read"})
            classic_args = {"path": str(classic_path), "password": backup_password,
                "expected_revision": classic_preview["structuredContent"]["revision"], "expected_book_revision": classic_book["structuredContent"]["revision"], "mode": "replace"}
            classic_path.write_text(classic_text + "\n")
            stale_classic = call("tools/call", {"name": "organizer_backup_restore", "arguments": classic_args})
            assert stale_classic["isError"] and stale_classic["structuredContent"]["code"] == "conflict", stale_classic
            classic_path.write_text(classic_text)
            import_setup.clear(); import_cleaned.clear()
            product.GLib.idle_add(configure_import_projection_failure)
            assert import_setup.wait(5)
            restored_classic = call("tools/call", {"name": "organizer_backup_restore", "arguments": classic_args})
            assert not restored_classic["isError"] and restored_classic["structuredContent"]["committed"] and restored_classic["structuredContent"]["repair_pending"], restored_classic
            assert restored_classic["structuredContent"]["previous_snapshot_id"], restored_classic
            stored_classic = data_file.read_text()
            if backup_password:
                assert product.ist_verschluesselt(stored_classic)
                stored_classic = product.entschluesseln(stored_classic, backup_password)
            assert next(item for item in json.loads(stored_classic)["notizen"] if item["id"] == note_id)["text"] == large_text
            classic_gui = call("tools/call", {"name": "organizer_content_read", "arguments": {"section": "notizen", "id": note_id, "path": ["text"], "limit": 5}})
            assert not classic_gui["isError"] and classic_gui["structuredContent"]["total_bytes"] == len(large_text.encode("utf8")), classic_gui
            product.GLib.idle_add(clean_import_fixture)
            assert import_cleaned.wait(5)
        bin_before = call("tools/call", {"name": "organizer_trash_revision_read"})
        bin_note = call("tools/call", {"name": "organizer_note_create", "arguments": {"title": "Owned trash clear fixture", "text": "Owned"}})
        assert not bin_note["isError"], bin_note
        bin_note_id = bin_note["structuredContent"]["id"]
        bin_note_read = call("tools/call", {"name": "organizer_note_read", "arguments": {"id": bin_note_id, "fields": ["id"]}})
        bin_note_deleted = call("tools/call", {"name": "organizer_note_delete", "arguments": {
            "id": bin_note_id, "expected_revision": bin_note_read["structuredContent"]["revision"]}})
        assert not bin_note_deleted["isError"], bin_note_deleted
        stale_bin = call("tools/call", {"name": "organizer_trash_empty", "arguments": {"expected_revision": bin_before["structuredContent"]["revision"]}})
        assert stale_bin["isError"] and stale_bin["structuredContent"]["code"] == "conflict", stale_bin
        saved_before_empty = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        bin_revision = call("tools/call", {"name": "organizer_trash_revision_read"})
        empty_bin = call("tools/call", {"name": "organizer_trash_empty", "arguments": {"expected_revision": bin_revision["structuredContent"]["revision"]}})
        assert not empty_bin["isError"] and empty_bin["structuredContent"]["persisted"], empty_bin
        assert empty_bin["structuredContent"]["deleted_count"] == bin_revision["structuredContent"]["total"] > 0
        saved_after_empty = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        assert saved_after_empty["papierkorb"] == []
        assert saved_before_empty["tombstones"] == saved_after_empty["tombstones"]
        assert saved_before_empty["notizen"] == saved_after_empty["notizen"]
        own_before = call("tools/call", {"name": "organizer_own_profile_read"})
        own_written = call("tools/call", {"name": "organizer_own_profile_update", "arguments": {
            "expected_revision": own_before["structuredContent"]["revision"], "first_name": "Owned", "last_name": "Profile",
            "emails": [{"value": "owned@example.org"}], "phones": [{"value": "+49123456789", "types": ["cell"]}],
            "addresses": [{"street": "Owned profile street 2", "postal_code": "10115", "city": "Owned town"}],
            "birth_date": "--02-29", "anniversaries": [{"type": "anniversary", "date": "2020-01-02"}]}})
        assert not own_written["isError"] and own_written["structuredContent"]["persisted"], own_written
        own_stale = call("tools/call", {"name": "organizer_own_profile_update", "arguments": {
            "expected_revision": own_before["structuredContent"]["revision"], "company": "stale"}})
        assert own_stale["isError"] and own_stale["structuredContent"]["code"] == "conflict", own_stale
        own_read = call("tools/call", {"name": "organizer_own_profile_read", "arguments": {"fields": ["vorname"]}})
        assert own_read["structuredContent"]["profile"]["data"] == {"vorname": "Owned"}, own_read
        own_updated = call("tools/call", {"name": "organizer_own_profile_update", "arguments": {
            "expected_revision": own_read["structuredContent"]["revision"], "company": "Owned company"}})
        assert not own_updated["isError"] and own_updated["structuredContent"]["persisted"], own_updated
        own_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        own_profile = own_file["eigenesProfil"]
        assert own_profile["kind"] == "own_profile" and own_profile["id"] == own_written["structuredContent"]["id"]
        assert own_profile["data"]["firma"] == "Owned company" and own_profile["data"]["geburtstag"] == "--02-29"
        assert len(own_profile["data"]["profilJahrestage"]) == 2 and "uid" not in own_profile["data"]
        assert own_file["kontakte"] == saved_after_empty["kontakte"] and own_file["jahrestage"] == saved_after_empty["jahrestage"]
        holiday_visits = []
        class HolidayFixture(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_GET(self):
                holiday_visits.append(self.path)
                payload = json.dumps([{"startDate": "2028-01-01", "endDate": "2028-01-01",
                    "name": [{"language": "EN", "text": "Owned HTTP holiday"}], "nationwide": True}]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        holiday_server = HTTPServer(("127.0.0.1", 0), HolidayFixture)
        holiday_thread = threading.Thread(target=holiday_server.serve_forever, daemon=True)
        holiday_thread.start()
        holiday_endpoint = product.FEIERTAG_DIENST
        product.FEIERTAG_DIENST = "http://127.0.0.1:%d" % holiday_server.server_port
        try:
            holidays = call("tools/call", {"name": "organizer_holidays_read"})
            assert holidays["structuredContent"]["settings"]["land"] == "DE", holidays
            holiday_settings = call("tools/call", {"name": "organizer_holidays_settings_update", "arguments": {
                "expected_revision": holidays["structuredContent"]["revision"], "country": "DE", "region": "DE-BY", "all_regions": False, "school_holidays": False}})
            assert not holiday_settings["isError"] and holiday_settings["structuredContent"]["persisted"], holiday_settings
            holidays = call("tools/call", {"name": "organizer_holidays_read"})
            saved_holiday_settings = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))["einstellungen"]["ort"]
            assert holidays["structuredContent"]["settings"]["region"] == "DE-BY" and saved_holiday_settings["region"] == "DE-BY"
            fetched_holidays = call("tools/call", {"name": "organizer_holidays_retrieve", "arguments": {
                "expected_revision": holidays["structuredContent"]["revision"], "years": [2028]}})
            assert not fetched_holidays["isError"] and fetched_holidays["structuredContent"]["persisted"] and fetched_holidays["structuredContent"]["imported_count"] == 1, fetched_holidays
            assert len(holiday_visits) == 1 and holiday_visits[0].startswith("/PublicHolidays?") and "countryIsoCode=DE" in holiday_visits[0] and "subdivisionCode=DE-BY" in holiday_visits[0], holiday_visits
            holiday_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
            assert any(item["name"] == "Owned HTTP holiday" and item["country"] == "DE" for item in holiday_file["feiertage"])
            assert 2028 in holiday_file["einstellungen"]["ort"]["jahre"]
            stale_holidays = call("tools/call", {"name": "organizer_holidays_clear", "arguments": {"expected_revision": holidays["structuredContent"]["revision"]}})
            assert stale_holidays["isError"] and stale_holidays["structuredContent"]["code"] == "conflict", stale_holidays
            fresh_holidays = call("tools/call", {"name": "organizer_holidays_read"})
            cleared_holidays = call("tools/call", {"name": "organizer_holidays_clear", "arguments": {"expected_revision": fresh_holidays["structuredContent"]["revision"]}})
            assert not cleared_holidays["isError"] and cleared_holidays["structuredContent"]["persisted"], cleared_holidays
            holiday_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
            assert holiday_file["feiertage"] == [] and holiday_file["einstellungen"]["ort"]["abgerufen"] == 0
        finally:
            product.FEIERTAG_DIENST = holiday_endpoint
            holiday_server.shutdown(); holiday_server.server_close(); holiday_thread.join(timeout=3)
        vault_ticks = {"count": 0}
        vault_tick_ready = threading.Event()
        def prepare_vault_heartbeat():
            def tick():
                vault_ticks["count"] += 1
                return True
            vault_ticks["source"] = product.GLib.timeout_add(100, tick)
            vault_tick_ready.set()
            return False
        product.GLib.idle_add(prepare_vault_heartbeat)
        assert vault_tick_ready.wait(5)
        vault_started = time.monotonic()
        backup_settings = call("tools/call", {"name": "organizer_backup_settings_read"})
        vault_elapsed = time.monotonic() - vault_started
        assert vault_elapsed < 1 or vault_ticks["count"] >= 2, "GTK heartbeat stalled during native vault status lookup"
        product.GLib.source_remove(vault_ticks["source"])
        assert not backup_settings["isError"] and backup_settings["structuredContent"]["settings"]["password_available"] is False, backup_settings
        capture_private_secret_service()
        backup_settings_updated = call("tools/call", {"name": "organizer_backup_settings_update", "arguments": {
            "expected_revision": backup_settings["structuredContent"]["revision"], "folder": str(Path(temporary.name) / "owned-configured-backups"),
            "enabled": False, "interval": "weekly", "retention": 9}})
        assert not backup_settings_updated["isError"] and backup_settings_updated["structuredContent"]["persisted"], backup_settings_updated
        backup_settings_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))["einstellungen"]["allgemein"]
        assert backup_settings_file["sicherungsordner"].endswith("/owned-configured-backups")
        assert backup_settings_file["cloudSicherung"]["aufbewahrung"] == 9 and backup_settings_file["cloudSicherung"]["intervall"] == "weekly"
        backup_settings_fresh = call("tools/call", {"name": "organizer_backup_settings_read"})
        backup_not_ready = call("tools/call", {"name": "organizer_backup_settings_update", "arguments": {
            "expected_revision": backup_settings_fresh["structuredContent"]["revision"], "enabled": True}})
        assert backup_not_ready["isError"] and backup_not_ready["structuredContent"]["code"] == "backup_not_ready", backup_not_ready
        assert json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))["einstellungen"]["allgemein"]["cloudSicherung"]["aktiv"] is False
        unready_book = call("tools/call", {"name": "organizer_book_revision_read"})
        unready_test = call("tools/call", {"name": "organizer_backup_test", "arguments": {"expected_book_revision": unready_book["structuredContent"]["revision"]}})
        assert unready_test["isError"] and unready_test["structuredContent"]["code"] == "backup_not_ready", unready_test
        # The private Secret Service is unavailable. Exercise native store/result
        # correlation with an owned backend; this is not an OS-keyring success proof.
        class OwnedVault:
            value = None
            fail = True
            def store(self, _account, password):
                if self.fail:
                    raise RuntimeError("owned-private-vault-error")
                self.value = password
                return True
            def lookup(self, _account):
                return self.value
        owned_vault = OwnedVault()
        vault_original = window._cloud_sicherung_secrets
        vault_swapped = threading.Event()
        def configure_owned_vault():
            window._cloud_sicherung_secrets = product.ArchiveSecretStore(backend=owned_vault)
            vault_swapped.set()
            return False
        product.GLib.idle_add(configure_owned_vault)
        assert vault_swapped.wait(5)
        try:
            vault_book = call("tools/call", {"name": "organizer_book_revision_read"})
            vault_args = {"expected_book_revision": vault_book["structuredContent"]["revision"], "password": "owned-protected-test-secret"}
            failed_vault = call("tools/call", {"name": "organizer_backup_password_store", "arguments": vault_args})
            assert failed_vault["isError"] and failed_vault["structuredContent"]["code"] == "secret_store_failed", failed_vault
            assert "owned-private-vault-error" not in json.dumps(failed_vault)
            owned_vault.fail = False
            saved_vault = call("tools/call", {"name": "organizer_backup_password_store", "arguments": vault_args})
            assert not saved_vault["isError"] and saved_vault["structuredContent"]["stored"] and saved_vault["structuredContent"]["password_available"], saved_vault
            assert owned_vault.value == vault_args["password"]
            assert vault_args["password"] not in json.dumps(saved_vault)
            assert vault_args["password"] not in product.entschluesseln(data_file.read_text(), "owned-classic-backup-password")
            verified_book = call("tools/call", {"name": "organizer_book_revision_read"})
            verified_test = call("tools/call", {"name": "organizer_backup_test", "arguments": {"expected_book_revision": verified_book["structuredContent"]["revision"]}})
            assert not verified_test["isError"] and verified_test["structuredContent"]["verified"] and verified_test["structuredContent"]["persisted"], verified_test
            verified_path = Path(verified_test["structuredContent"]["path"])
            assert verified_path.is_relative_to(Path(temporary.name)) and verified_path.is_file()
            verified_archive = product.gesamtarchiv_lesen(str(verified_path), vault_args["password"])
            assert next(item for item in verified_archive["daten"]["notizen"] if item["id"] == note_id)["text"] == large_text
            verified_preferences = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))["einstellungen"]["allgemein"]["cloudSicherung"]
            assert verified_preferences["status"] == "success" and verified_preferences["letzterErfolg"] == verified_test["structuredContent"]["last_success"]
        finally:
            vault_restored = threading.Event()
            def restore_vault_fixture():
                window._cloud_sicherung_secrets = vault_original
                vault_restored.set()
                return False
            product.GLib.idle_add(restore_vault_fixture)
            assert vault_restored.wait(5)
        health_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))["gesundheit"]
        health_settings = call("tools/call", {"name": "organizer_health_settings_read"})
        health_updated = call("tools/call", {"name": "organizer_health_settings_update", "arguments": {
            "expected_revision": health_settings["structuredContent"]["revision"], "enabled": False,
            "units": {"temperature": "fahrenheit", "weight": "lb", "height": "in", "blood_glucose": "mg/dL"},
            "views": {"vital": True, "medications": False, "blood_glucose": True, "history": False},
            "planning": {"vital": {"enabled": True, "start_date": "2028-02-29", "interval_days": 7}}}})
        assert not health_updated["isError"] and health_updated["structuredContent"]["persisted"], health_updated
        health_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        assert health_file["gesundheit"] == health_before
        assert health_file["einstellungen"]["kalender"]["gesundheitEinheiten"]["gewicht"] == "lb"
        assert health_file["einstellungen"]["kalender"]["gesundheitPlanung"]["vital"]["intervallTage"] == 7
        assert health_file["einstellungen"]["kalender"]["gesundheitAn"] is False and health_file["einstellungen"]["allgemein"]["registerkarten"]["gesundheit"] is False
        stale_health = call("tools/call", {"name": "organizer_health_settings_update", "arguments": {
            "expected_revision": health_settings["structuredContent"]["revision"], "enabled": True}})
        assert stale_health["isError"] and stale_health["structuredContent"]["code"] == "conflict", stale_health
        health_fresh = call("tools/call", {"name": "organizer_health_settings_read"})
        assert health_fresh["structuredContent"]["settings"]["units"]["weight"] == "lb"
        no_health_view = call("tools/call", {"name": "organizer_health_settings_update", "arguments": {
            "expected_revision": health_fresh["structuredContent"]["revision"], "views": {"vital": False, "medications": False, "blood_glucose": False, "history": False}}})
        assert no_health_view["isError"] and no_health_view["structuredContent"]["code"] == "invalid_settings", no_health_view
        calendar_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        calendar_keys = ("termine", "jahrestage", "tagmarken", "schichten", "zyklusmarker", "urlaube", "muelltermine")
        calendar_records = {key: calendar_file[key] for key in calendar_keys}
        calendar_settings = call("tools/call", {"name": "organizer_calendar_settings_read"})
        assert calendar_settings["structuredContent"]["settings"]["cycle_options"]["prediction"] is False
        calendar_updated = call("tools/call", {"name": "organizer_calendar_settings_update", "arguments": {
            "expected_revision": calendar_settings["structuredContent"]["revision"], "click_creates_entry": False, "week_numbers": True,
            "planner_week_numbers": True, "show_past_appointments": True, "show_past_anniversaries": True, "show_past_holidays": True,
            "shift_planner": True, "cycle_calendar": True, "vacation_planner": True, "waste_calendar": True,
            "cycle_options": {"lead_days": 4, "difference_days": 9}}})
        assert not calendar_updated["isError"] and calendar_updated["structuredContent"]["persisted"], calendar_updated
        calendar_saved = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        assert {key: calendar_saved[key] for key in calendar_keys} == calendar_records
        calendar_preferences = calendar_saved["einstellungen"]["kalender"]
        assert calendar_preferences["wochenNummern"] and calendar_preferences["planerWochenNummern"] and calendar_preferences["schichtplanerAn"]
        assert calendar_preferences["zyklusErinnerungen"] == {"prognose": False, "abweichung": False, "vorlauf": 4, "abweichungTage": 9}
        stale_calendar = call("tools/call", {"name": "organizer_calendar_settings_update", "arguments": {
            "expected_revision": calendar_settings["structuredContent"]["revision"], "week_numbers": False}})
        assert stale_calendar["isError"] and stale_calendar["structuredContent"]["code"] == "conflict", stale_calendar
        display_file = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        display_record_keys = ("notizen", "aufgaben", "kontakte", "customOrganizer", "gesundheit")
        display_records = {key: display_file[key] for key in display_record_keys}
        display_settings = call("tools/call", {"name": "organizer_display_settings_read"})
        display_updated = call("tools/call", {"name": "organizer_display_settings_update", "arguments": {
            "expected_revision": display_settings["structuredContent"]["revision"], "selection_options_visible": False,
            "focus_frame": True, "date_picker_buttons": True, "attachment_preview_height": 180,
            "typography": {"typeface": "handwriting", "ink_color": "blue", "size": "large", "spellcheck": False, "lined_paper": False, "time_wheel_direction": "up-later"},
            "tabs": {"notes": False, "contacts": False, "health": False}, "custom_tab": {"enabled": True, "name": "Owned Custom"}, "calendar_view": "month"}})
        assert not display_updated["isError"] and display_updated["structuredContent"]["persisted"], display_updated
        display_saved = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        assert {key: display_saved[key] for key in display_record_keys} == display_records
        assert display_saved["einstellungen"]["schrift"]["art"] == "handwriting" and display_saved["einstellungen"]["schrift"]["groesse"] == "large"
        assert display_saved["einstellungen"]["allgemein"]["hilfsrahmen"] and display_saved["einstellungen"]["allgemein"]["notizAnhangHoehe"] == 180
        assert display_saved["einstellungen"]["allgemein"]["customTab"]["name"] == "Owned Custom"
        assert display_saved["einstellungen"]["ansicht"] == "month"
        display_readback = call("tools/call", {"name": "organizer_display_settings_read"})
        assert display_readback["structuredContent"]["settings"]["current_calendar_view"] == "month"
        spell_ready = threading.Event()
        spell_state = {}
        def read_native_spell_flag():
            spell_state["enabled"] = window.ansicht.get_context().get_spell_checking_enabled()
            spell_ready.set()
            return False
        product.GLib.idle_add(read_native_spell_flag)
        assert spell_ready.wait(5) and spell_state["enabled"] is False
        stale_display = call("tools/call", {"name": "organizer_display_settings_update", "arguments": {
            "expected_revision": display_settings["structuredContent"]["revision"], "focus_frame": False}})
        assert stale_display["isError"] and stale_display["structuredContent"]["code"] == "conflict", stale_display
        spelling_profile = data_file.read_bytes()
        spelling = call("tools/call", {"name": "organizer_spellcheck_word", "arguments": {"word": "hello", "language": "en"}})
        assert not spelling["isError"] and spelling["structuredContent"]["correct"] is True, spelling
        dictionary_file = Path(product.eigene_woerter_datei())
        assert dictionary_file.is_relative_to(Path(temporary.name)) and dictionary_file.parent == profile
        dictionary_word = "magnolieownedwordfixturexyz"
        before_word = call("tools/call", {"name": "organizer_spellcheck_word", "arguments": {"word": dictionary_word, "language": "en"}})
        assert not before_word["isError"] and before_word["structuredContent"]["correct"] is False, before_word
        word_book = call("tools/call", {"name": "organizer_book_revision_read"})
        word_added = call("tools/call", {"name": "organizer_dictionary_add_word", "arguments": {
            "word": dictionary_word, "language": "en", "expected_book_revision": word_book["structuredContent"]["revision"]}})
        assert not word_added["isError"] and word_added["structuredContent"]["confirmed"] and word_added["structuredContent"]["added"], word_added
        assert dictionary_word in dictionary_file.read_text().splitlines()
        import enchant
        dictionary_language = next(value for value in product.rechtschreib_sprachen("en") if enchant.dict_exists(value))
        fresh_dictionary = enchant.DictWithPWL(dictionary_language, str(dictionary_file))
        assert fresh_dictionary.check(dictionary_word), "Cold personal-dictionary reader did not observe the added word"
        del fresh_dictionary
        assert data_file.read_bytes() == spelling_profile, "Personal-dictionary operations rewrote book data"
        regional_path = Path(product.regional_datei())
        assert regional_path.is_relative_to(Path(temporary.name))
        regional_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        regional_record_keys = ("termine", "aufgaben", "kontakte", "notizen", "jahrestage", "feiertage",
            "tagmarken", "schichten", "zyklusmarker", "urlaube", "muelltermine", "zeiterfassung", "gesundheit", "customOrganizer")
        regional_records = {key: regional_before[key] for key in regional_record_keys}
        regional_settings = call("tools/call", {"name": "organizer_regional_settings_read"})
        assert not regional_settings["isError"], regional_settings
        regional_updated = call("tools/call", {"name": "organizer_regional_settings_update", "arguments": {
            "expected_revision": regional_settings["structuredContent"]["revision"], "language": "en", "format_locale": "en_GB", "hour_cycle": "h12",
            "first_day_of_week": "sunday", "temperature_unit": "fahrenheit", "time_zone": "Etc/UTC", "home_country": "us"}})
        assert not regional_updated["isError"] and regional_updated["structuredContent"]["native_saved"] and regional_updated["structuredContent"]["persisted"] and regional_updated["structuredContent"]["restart_required"], regional_updated
        regional_native_file = json.loads(regional_path.read_text())
        assert regional_native_file["hourCycle"] == "h12" and regional_native_file["timeZone"] == "Etc/UTC" and regional_native_file["homeCountry"] == "US"
        regional_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        assert regional_book["einstellungen"]["regional"] == regional_native_file
        assert {key: regional_book[key] for key in regional_record_keys} == regional_records
        regional_stale = call("tools/call", {"name": "organizer_regional_settings_update", "arguments": {
            "expected_revision": regional_settings["structuredContent"]["revision"], "hour_cycle": "h23"}})
        assert regional_stale["isError"] and regional_stale["structuredContent"]["code"] == "conflict", regional_stale
        regional_readback = call("tools/call", {"name": "organizer_regional_settings_read"})
        assert regional_readback["structuredContent"]["settings"]["hour_cycle"] == "h12" and regional_readback["structuredContent"]["book_settings"]["time_zone"] == "Etc/UTC"
        tray_fixture = private_tray_host()
        tray_registered = tray_fixture["registered"]
        try:
            tray_before = call("tools/call", {"name": "organizer_tray_settings_read"})
            assert not tray_before["isError"] and tray_before["structuredContent"]["available"], tray_before
            tray_enabled = call("tools/call", {"name": "organizer_tray_settings_update", "arguments": {
                "expected_revision": tray_before["structuredContent"]["revision"], "autostart": True, "show_counter": True, "open_mode": "centered"}})
            assert not tray_enabled["isError"] and tray_enabled["structuredContent"]["native_applied"] and tray_enabled["structuredContent"]["persisted"] and tray_enabled["structuredContent"]["active"] and tray_enabled["structuredContent"]["autostart_registered"], tray_enabled
            assert tray_registered.wait(5), "Native indicator did not register with the private tray host"
            item_service, item_path = tray_fixture["item"]
            item_status = native_bus.call_sync(item_service, item_path, "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "Status")), GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NONE, 5000, None)
            assert item_status.unpack()[0] == "Active", item_status
            tray_entry = Path(product.tray_autostart_datei())
            tray_config = Path(product.tray_datei())
            assert tray_entry.is_relative_to(Path(temporary.name)) and tray_config.is_relative_to(Path(temporary.name))
            assert tray_entry.is_file() and product.tray_autostart_registriert()
            assert json.loads(tray_config.read_text())["autostart"] is True
            tray_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))["einstellungen"]["allgemein"]["tray"]
            assert tray_book["aktiv"] and tray_book["autostart"] and tray_book["startMinimiert"]
            tray_current = call("tools/call", {"name": "organizer_tray_settings_read"})
            tray_disabled = call("tools/call", {"name": "organizer_tray_settings_update", "arguments": {
                "expected_revision": tray_current["structuredContent"]["revision"], "enabled": False}})
            assert not tray_disabled["isError"] and tray_disabled["structuredContent"]["native_applied"] and not tray_disabled["structuredContent"]["active"] and not tray_disabled["structuredContent"]["autostart_registered"], tray_disabled
            assert not tray_entry.exists()
        finally:
            tray_cleaned = threading.Event()
            def clean_private_tray_host():
                try:
                    window._tray_einstellungen_setzen(tray_fixture["original"])
                    native_bus.unregister_object(tray_fixture["registration"])
                    if tray_fixture.get("owned"):
                        native_bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReleaseName",
                            GLib.Variant("(s)", ("org.kde.StatusNotifierWatcher",)), None, Gio.DBusCallFlags.NONE, 5000, None)
                finally:
                    if tray_fixture["previous_desktop"] is None: os.environ.pop("XDG_CURRENT_DESKTOP", None)
                    else: os.environ["XDG_CURRENT_DESKTOP"] = tray_fixture["previous_desktop"]
                    tray_cleaned.set()
                return False
            product.GLib.idle_add(clean_private_tray_host)
            assert tray_cleaned.wait(5)
        privacy_before = call("tools/call", {"name": "organizer_reminder_privacy_read"})
        assert not privacy_before["isError"] and privacy_before["structuredContent"]["native_state"]["projection_verified"], privacy_before
        privacy_record_keys = ("notizen", "kontakte", "termine", "aufgaben", "jahrestage")
        privacy_book_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        privacy_records = {key: privacy_book_before[key] for key in privacy_record_keys}
        privacy_allowed = call("tools/call", {"name": "organizer_reminder_privacy_update", "arguments": {
            "expected_revision": privacy_before["structuredContent"]["revision"], "allow_when_locked": True, "include_confidential": False}})
        assert not privacy_allowed["isError"] and privacy_allowed["structuredContent"]["persisted"], privacy_allowed
        assert privacy_allowed["structuredContent"]["native_state"]["projection_present"] and privacy_allowed["structuredContent"]["native_state"]["projection_verified"], privacy_allowed
        privacy_projection_path = Path(product.erinnerungsdaten_datei())
        assert privacy_projection_path.is_relative_to(Path(temporary.name))
        privacy_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        privacy_projection = json.loads(privacy_projection_path.read_text())
        assert not any(key in privacy_projection for key in ("notizen", "kontakte", "eigenesProfil"))
        assert {key: privacy_book[key] for key in privacy_record_keys} == privacy_records
        assert privacy_book["einstellungen"]["sicherheit"]["hintergrund"] == privacy_book_before["einstellungen"]["sicherheit"]["hintergrund"]
        privacy_current = call("tools/call", {"name": "organizer_reminder_privacy_read"})
        privacy_confidential = call("tools/call", {"name": "organizer_reminder_privacy_update", "arguments": {
            "expected_revision": privacy_current["structuredContent"]["revision"], "include_confidential": True}})
        assert not privacy_confidential["isError"] and privacy_confidential["structuredContent"]["native_state"]["include_confidential"], privacy_confidential
        privacy_backup = Path(str(privacy_projection_path) + ".bak")
        privacy_backup.write_text("Owned obsolete projection copy")
        privacy_tampered = call("tools/call", {"name": "organizer_reminder_privacy_read"})
        assert not privacy_tampered["isError"] and not privacy_tampered["structuredContent"]["native_state"]["projection_verified"], privacy_tampered
        privacy_revoked = call("tools/call", {"name": "organizer_reminder_privacy_update", "arguments": {
            "expected_revision": privacy_tampered["structuredContent"]["revision"], "allow_when_locked": False}})
        assert not privacy_revoked["isError"] and privacy_revoked["structuredContent"]["persisted"], privacy_revoked
        assert privacy_revoked["structuredContent"]["native_state"]["projection_verified"] and not privacy_revoked["structuredContent"]["settings"]["include_confidential"], privacy_revoked
        assert not privacy_projection_path.exists() and not privacy_backup.exists()
        stale_privacy = call("tools/call", {"name": "organizer_reminder_privacy_update", "arguments": {
            "expected_revision": privacy_tampered["structuredContent"]["revision"], "allow_when_locked": True}})
        assert stale_privacy["isError"] and stale_privacy["structuredContent"]["code"] == "conflict", stale_privacy
        contact_preferences_before = call("tools/call", {"name": "organizer_contact_settings_read"})
        assert not contact_preferences_before["isError"], contact_preferences_before
        contact_book_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        contact_records_keys = ("kontakte", "eigenesProfil", "jahrestage", "termine", "aufgaben")
        contact_records_before = {key: contact_book_before[key] for key in contact_records_keys}
        contact_preferences = call("tools/call", {"name": "organizer_contact_settings_update", "arguments": {
            "expected_revision": contact_preferences_before["structuredContent"]["revision"],
            "sender_address": "Owned native sender\nOwned native street 1", "sort_order": "first-name", "search_country": "France",
            "own_profile_visible": False, "photos": False, "groups_visible": False, "communication_icons": False,
            "letter_layout": "compact", "route": True, "map_service": "openstreetmap"}})
        assert not contact_preferences["isError"] and contact_preferences["structuredContent"]["persisted"], contact_preferences
        contact_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        contact_settings = contact_book["einstellungen"]["adressen"]
        assert contact_settings["sortierung"] == "first-name" and contact_settings["landCode"] == "" and contact_settings["briefLayout"] == "compact"
        assert contact_settings["absender"] == "Owned native sender\nOwned native street 1" and contact_settings["routeFestgelegt"] is True
        assert all(contact_settings[key] is False for key in ("eigenesProfilAn", "foto", "personengruppenAn", "sozialeSymbole"))
        assert {key: contact_book[key] for key in contact_records_keys} == contact_records_before
        assert contact_settings["kommunikation"] == contact_book_before["einstellungen"]["adressen"]["kommunikation"]
        stale_contact_preferences = call("tools/call", {"name": "organizer_contact_settings_update", "arguments": {
            "expected_revision": contact_preferences_before["structuredContent"]["revision"], "photos": True}})
        assert stale_contact_preferences["isError"] and stale_contact_preferences["structuredContent"]["code"] == "conflict", stale_contact_preferences
        trash_policy_before = call("tools/call", {"name": "organizer_trash_settings_read"})
        assert not trash_policy_before["isError"], trash_policy_before
        trash_before = contact_book["papierkorb"]
        trash_policy = call("tools/call", {"name": "organizer_trash_settings_update", "arguments": {
            "expected_revision": trash_policy_before["structuredContent"]["revision"], "enabled": False, "retention_days": 0}})
        assert not trash_policy["isError"] and trash_policy["structuredContent"]["persisted"], trash_policy
        trash_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        assert trash_book["einstellungen"]["papierkorb"] == {"an": False, "tage": 0}
        assert trash_book["papierkorb"] == trash_before
        assert {key: trash_book[key] for key in contact_records_keys} == contact_records_before
        stale_trash_policy = call("tools/call", {"name": "organizer_trash_settings_update", "arguments": {
            "expected_revision": trash_policy_before["structuredContent"]["revision"], "enabled": True}})
        assert stale_trash_policy["isError"] and stale_trash_policy["structuredContent"]["code"] == "conflict", stale_trash_policy
        reminder_before = call("tools/call", {"name": "organizer_notification_settings_read"})
        assert not reminder_before["isError"], reminder_before
        reminder_records_keys = ("notizen", "termine", "aufgaben", "kontakte", "gesundheit", "zeiterfassung")
        reminder_book_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        reminder_records = {key: reminder_book_before[key] for key in reminder_records_keys}
        reminder_children = []
        reminder_original_popen, reminder_original_program = subprocess.Popen, sys.argv[0]
        sys.argv[0] = str(ROOT / "bin/magnolie-organizer")
        def tracked_reminder_popen(*args, **kwargs):
            command = args[0] if args else kwargs.get("args")
            child = reminder_original_popen(*args, **kwargs)
            if isinstance(command, (list, tuple)) and "--wecker" in command:
                reminder_children.append(child)
                owned.append(child)
            return child
        subprocess.Popen = tracked_reminder_popen
        try:
            reminder_enabled = call("tools/call", {"name": "organizer_notification_settings_update", "arguments": {
                "expected_revision": reminder_before["structuredContent"]["revision"], "enabled": True,
                "lead_minutes": 30, "wake_from_suspend": False, "anniversaries": {"enabled": False, "lead_days": 3}}})
            assert not reminder_enabled["isError"] and reminder_enabled["structuredContent"]["persisted"], reminder_enabled
            assert reminder_enabled["structuredContent"]["native_state"] == {"backend": "session-worker", "foreground_enabled": True,
                "worker_running": True, "autostart_registered": True}, reminder_enabled
            assert reminder_enabled["structuredContent"]["wake_scheduled"] is None
            assert len(reminder_children) == 1 and reminder_children[0].poll() is None
            reminder_pid = reminder_children[0].pid
            assert Path(product.wecker_marke()).is_relative_to(Path(temporary.name))
            assert int(Path(product.wecker_marke()).read_text()) == reminder_pid and product.wecker_lebt()
            reminder_environment = dict(item.split(b"=", 1) for item in Path("/proc/%d/environ" % reminder_pid).read_bytes().split(b"\0") if b"=" in item)
            assert reminder_environment[b"HOME"] == os.environ["HOME"].encode()
            assert reminder_environment[b"DBUS_SYSTEM_BUS_ADDRESS"] == os.environ["DBUS_SESSION_BUS_ADDRESS"].encode()
            reminder_entry = Path(product.autostart_datei())
            assert reminder_entry.is_relative_to(Path(temporary.name)) and reminder_entry.is_file()
            reminder_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
            assert reminder_book["einstellungen"]["erinnerung"]["vorlauf"] == 30
            assert {key: reminder_book[key] for key in reminder_records_keys} == reminder_records
            stale_reminder = call("tools/call", {"name": "organizer_notification_settings_update", "arguments": {
                "expected_revision": reminder_before["structuredContent"]["revision"], "include_missed": False}})
            assert stale_reminder["isError"] and stale_reminder["structuredContent"]["code"] == "conflict", stale_reminder
            reminder_current = call("tools/call", {"name": "organizer_notification_settings_read"})
            reminder_disabled = call("tools/call", {"name": "organizer_notification_settings_update", "arguments": {
                "expected_revision": reminder_current["structuredContent"]["revision"], "enabled": False}})
            assert not reminder_disabled["isError"] and reminder_disabled["structuredContent"]["persisted"], reminder_disabled
            assert reminder_disabled["structuredContent"]["native_state"] == {"backend": "session-worker", "foreground_enabled": False,
                "worker_running": True, "autostart_registered": False}, reminder_disabled
            assert not reminder_entry.exists()
        finally:
            subprocess.Popen, sys.argv[0] = reminder_original_popen, reminder_original_program
            for child in reminder_children:
                if child.poll() is None:
                    child.terminate()
                    try: child.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=3)
        assert not product.wecker_lebt(), "Owned reminder worker lease was not released"
        if BACKGROUND_PROBE:
            import magnolie_hintergrund as background_product
            assert os.readlink("/proc/self/ns/net") != os.environ["MAGNOLIE_MCP_PROBE_OUTER_NETNS"]
            assert os.environ["DBUS_SYSTEM_BUS_ADDRESS"] == os.environ["DBUS_SESSION_BUS_ADDRESS"]
            for private_path in (background_product.settings_path(), background_product.autostart_path(), background_product.socket_path()):
                assert Path(private_path).is_relative_to(Path(temporary.name))
            background_before = call("tools/call", {"name": "organizer_background_permissions_read"})
            assert not background_before["isError"] and background_before["structuredContent"]["supported"], background_before
            background_record_keys = ("notizen", "termine", "aufgaben", "kontakte", "gesundheit", "zeiterfassung")
            background_book_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
            background_records = {key: background_book_before[key] for key in background_record_keys}
            optional_permissions = ("kde_incoming_files", "sms_phone_notifications", "phone_sms_notifications", "phone_selected_notifications", "phone_call_notifications", "phone_personal_sync_offers")
            background_handle = None
            original_popen = subprocess.Popen
            original_program = sys.argv[0]
            sys.argv[0] = str(ROOT / "bin/magnolie-organizer")
            background_log = Path(temporary.name) / "owned-background-start.log"
            background_log_handle = background_log.open("wb")
            def tracked_background_popen(*args, **kwargs):
                command = args[0] if args else kwargs.get("args")
                is_background = isinstance(command, (list, tuple)) and "--hintergrunddienst" in command
                if is_background:
                    kwargs["stdout"] = background_log_handle
                    kwargs["stderr"] = background_log_handle
                child = original_popen(*args, **kwargs)
                if is_background:
                    owned.append(child)
                return child
            subprocess.Popen = tracked_background_popen
            try:
                background_applied = call("tools/call", {"name": "organizer_background_permissions_update", "arguments": {
                    "expected_revision": background_before["structuredContent"]["revision"], "permissions": {key: False for key in optional_permissions}}})
                assert not background_applied["isError"] and background_applied["structuredContent"]["native_applied"] and background_applied["structuredContent"]["persisted"] and background_applied["structuredContent"]["running"], {"result": background_applied, "state": product.hintergrund_einstellungen_lesen(False), "launcher_log": background_log.read_text(errors="replace")[-4000:]}
                assert background_product.daemon_available()
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as daemon_connection:
                    daemon_connection.settimeout(3)
                    daemon_connection.connect(background_product.socket_path())
                    daemon_pid, daemon_uid, _daemon_gid = struct.unpack("3i", daemon_connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
                assert daemon_uid == os.getuid() and daemon_pid != os.getpid()
                background_handle = os.pidfd_open(daemon_pid)
                daemon_environment = dict(item.split(b"=", 1) for item in Path("/proc/%d/environ" % daemon_pid).read_bytes().split(b"\0") if b"=" in item)
                assert daemon_environment[b"HOME"] == os.environ["HOME"].encode() and daemon_environment[b"DBUS_SYSTEM_BUS_ADDRESS"] == os.environ["DBUS_SESSION_BUS_ADDRESS"].encode()
                assert os.readlink("/proc/%d/ns/net" % daemon_pid) == os.readlink("/proc/self/ns/net")
                native_background_file = Path(background_product.settings_path())
                background_autostart_file = Path(background_product.autostart_path())
                assert native_background_file.is_relative_to(Path(temporary.name)) and background_autostart_file.is_relative_to(Path(temporary.name))
                assert native_background_file.is_file() and background_autostart_file.is_file()
                background_book = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
                book_permissions = background_book["einstellungen"]["sicherheit"]["hintergrund"]["permissions"]
                assert all(book_permissions[key] is False for key in optional_permissions)
                assert all(book_permissions[key] is True for key in ("kde_pairing", "phone_monitor", "phone_pairing_decisions"))
                assert {key: background_book[key] for key in background_record_keys} == background_records
                stale_background = call("tools/call", {"name": "organizer_background_permissions_update", "arguments": {
                    "expected_revision": background_before["structuredContent"]["revision"], "permissions": {"phone_selected_notifications": True}}})
                assert stale_background["isError"] and stale_background["structuredContent"]["code"] == "conflict", stale_background
            finally:
                try:
                    current_background = background_product.read_settings()
                    current_background.update(enabled=False, autostart=False, permissions={key: False for key in background_product.PERMISSIONS})
                    background_cleanup = product.hintergrund_einstellungen_schreiben(current_background)
                finally:
                    subprocess.Popen = original_popen
                    sys.argv[0] = original_program
                    background_log_handle.close()
                    if background_handle is not None:
                        try:
                            with selectors.DefaultSelector() as waiter:
                                waiter.register(background_handle, selectors.EVENT_READ)
                                if not waiter.select(3):
                                    signal.pidfd_send_signal(background_handle, signal.SIGTERM)
                                    if not waiter.select(3):
                                        signal.pidfd_send_signal(background_handle, signal.SIGKILL)
                                        assert waiter.select(3)
                        finally:
                            os.close(background_handle)
                assert background_cleanup.get("ok") and background_product.wait_for_daemon_release(), background_cleanup
                assert not Path(background_product.autostart_path()).exists()
        review_book_before = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        reviewed_contact = review_book_before["kontakte"][0]
        assert reviewed_contact.get("uid"), "Owned native review fixture requires its existing contact UID"
        review_file = Path(temporary.name) / "owned-native-review.vcf"
        review_file.write_text(product.vcf_schreiben([
            {"uid": reviewed_contact["uid"], "vorname": "Owned reviewed", "nachname": reviewed_contact.get("nachname", ""), "notiz": "Owned native reviewed content"},
            {"uid": "owned-native-review-new", "vorname": "Native review", "nachname": "Created", "geburtstag": "--02-29", "geburtstagJahrUnbekannt": True}]))
        review_revision = call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]
        staged_import = call("tools/call", {"name": "organizer_import_review_begin", "arguments": {
            "format": "vcf", "path": str(review_file), "expected_book_revision": review_revision}})
        assert not staged_import["isError"] and staged_import["structuredContent"]["contacts_total"] == 2, staged_import
        staged = staged_import["structuredContent"]
        assert json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password")) == review_book_before
        review_page = call("tools/call", {"name": "organizer_import_review_read", "arguments": {"token": staged["token"]}})
        assert not review_page["isError"] and len(review_page["structuredContent"]["plans"]) == 2, review_page
        selected_import = call("tools/call", {"name": "organizer_import_review_decide", "arguments": {
            "token": staged["token"], "expected_selection_revision": 0, "decisions": [{"index": 0, "action": "replace", "target_id": reviewed_contact["id"]}]}})
        assert not selected_import["isError"] and selected_import["structuredContent"]["unresolved_contacts"] == 0, selected_import
        imported_review = call("tools/call", {"name": "organizer_import_review_apply", "arguments": {
            "token": staged["token"], "expected_selection_revision": selected_import["structuredContent"]["selection_revision"], "expected_book_revision": review_revision}})
        assert not imported_review["isError"] and imported_review["structuredContent"]["persisted"] and imported_review["structuredContent"]["counts"]["contacts"] == 2, imported_review
        review_book_after = json.loads(product.entschluesseln(data_file.read_text(), "owned-classic-backup-password"))
        kept_contact = next(contact for contact in review_book_after["kontakte"] if contact["id"] == reviewed_contact["id"])
        assert kept_contact["uid"] == reviewed_contact["uid"] and kept_contact["vorname"] == "Owned reviewed"
        assert kept_contact.get("syncQuellen") == reviewed_contact.get("syncQuellen")
        new_review_contact = next(contact for contact in review_book_after["kontakte"] if contact["uid"] == "owned-native-review-new")
        assert new_review_contact["sync"] is False and not new_review_contact.get("baumKontakt")
        assert len([anniversary for anniversary in review_book_after["jahrestage"] if anniversary.get("kontaktId") == new_review_contact["id"]]) == 1
        for untouched in ("notizen", "termine", "aufgaben", "gesundheit", "zeiterfassung"):
            assert review_book_after[untouched] == review_book_before[untouched], untouched
        stale_review_apply = call("tools/call", {"name": "organizer_import_review_apply", "arguments": {
            "token": staged["token"], "expected_selection_revision": 1, "expected_book_revision": review_revision}})
        assert stale_review_apply["isError"] and stale_review_apply["structuredContent"]["code"] == "not_found", stale_review_apply
        records_envelope_before = data_file.read_text()
        records_book = json.loads(product.entschluesseln(records_envelope_before, "owned-classic-backup-password"))
        records_revision = call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"]
        exported_formats = []
        for export_format, section in (("ics-termine", "termine"), ("csv-termine", "termine"), ("ics-aufgaben", "aufgaben"),
                ("ics-jahrestage", "jahrestage"), ("vcf-adressen", "kontakte"), ("ldif-adressen", "kontakte")):
            if not records_book[section]:
                continue
            export_path = Path(temporary.name) / ("owned-records-" + export_format)
            records_export = call("tools/call", {"name": "organizer_records_export", "arguments": {
                "expected_book_revision": records_revision, "format": export_format, "path": str(export_path)}})
            assert not records_export["isError"] and records_export["structuredContent"]["confirmed"], records_export
            actual_export = export_path.read_bytes()
            export_proof = records_export["structuredContent"]
            assert export_proof["bytes"] == len(actual_export) and export_proof["sha256"] == hashlib.sha256(actual_export).hexdigest()
            assert export_proof["exported_count"] > 0 and export_proof["raw_omitted_count"] is None
            assert actual_export.startswith(b"\xef\xbb\xbf") == (export_format == "csv-termine")
            import_format = "lotus" if export_format == "csv-termine" else "vcf" if export_format == "vcf-adressen" else "ldif" if export_format == "ldif-adressen" else "ics"
            import_preview = call("tools/call", {"name": "organizer_import_preview", "arguments": {"format": import_format, "path": str(export_path)}})
            assert not import_preview["isError"], import_preview
            import_proof = import_preview["structuredContent"]
            assert import_proof["sha256"] == export_proof["sha256"] and import_proof["bytes"] == len(actual_export)
            assert sum(import_proof["counts"].values()) > 0 and len(json.dumps(import_preview)) < 4096
            same_import_preview = call("tools/call", {"name": "organizer_import_preview", "arguments": {
                "format": import_format, "path": str(export_path), "expected_revision": import_proof["revision"]}})
            assert not same_import_preview["isError"], same_import_preview
            exported_formats.append(export_format)
            repeated_export = call("tools/call", {"name": "organizer_records_export", "arguments": {
                "expected_book_revision": records_revision, "format": export_format, "path": str(export_path)}})
            assert repeated_export["isError"] and repeated_export["structuredContent"]["code"] == "native_operation_failed", repeated_export
            assert export_path.read_bytes() == actual_export
        assert all(format in exported_formats for format in ("ics-termine", "csv-termine", "vcf-adressen", "ldif-adressen")), exported_formats
        protected_export = call("tools/call", {"name": "organizer_records_export", "arguments": {
            "expected_book_revision": records_revision, "format": "ics-termine", "path": str(data_file), "overwrite": True}})
        assert protected_export["isError"] and data_file.read_text() == records_envelope_before, protected_export
        large_import_path = Path(temporary.name) / "owned-large-preview.ics"
        large_import_path.write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + "".join(
            "BEGIN:VEVENT\r\nUID:owned-large-preview-%d@example.invalid\r\nDTSTART:20300102T090000Z\r\nSUMMARY:Owned preview\r\nDESCRIPTION:owned-private-import-description-%s\r\nEND:VEVENT\r\n" % (index, "x" * 4096)
            for index in range(300)) + "END:VCALENDAR\r\n")
        large_import_preview = call("tools/call", {"name": "organizer_import_preview", "arguments": {"format": "ics", "path": str(large_import_path)}})
        assert not large_import_preview["isError"] and large_import_preview["structuredContent"]["bytes"] > 1024 * 1024, large_import_preview
        assert large_import_preview["structuredContent"]["counts"]["appointments"] == 300 and len(json.dumps(large_import_preview)) < 4096
        assert "owned-private-import-description" not in json.dumps(large_import_preview)
        large_import_path.write_text(large_import_path.read_text() + "\n")
        stale_import_preview = call("tools/call", {"name": "organizer_import_preview", "arguments": {
            "format": "ics", "path": str(large_import_path), "expected_revision": large_import_preview["structuredContent"]["revision"]}})
        assert stale_import_preview["isError"] and stale_import_preview["structuredContent"]["code"] == "conflict", stale_import_preview
        assert data_file.read_text() == records_envelope_before
        assert call("tools/call", {"name": "organizer_book_revision_read"})["structuredContent"]["revision"] == records_revision
        for planner_layout in ("year", "month"):
            planner_path = Path(temporary.name) / ("owned-native-planner-" + planner_layout + ".ods")
            planner_args = {"expected_book_revision": records_revision, "year": 2030, "layout": planner_layout,
                "path": str(planner_path), **({"month": 2} if planner_layout == "month" else {})}
            for attempt in range(10):
                planner_result = call("tools/call", {"name": "organizer_planner_export", "arguments": planner_args})
                if not planner_result["isError"]:
                    break
                assert planner_result["structuredContent"]["code"] == "native_busy", planner_result
                time.sleep(0.1)
            assert not planner_result["isError"] and planner_result["structuredContent"]["confirmed"], planner_result
            actual_planner = planner_path.read_bytes()
            assert planner_result["structuredContent"]["bytes"] == len(actual_planner)
            assert planner_result["structuredContent"]["sha256"] == hashlib.sha256(actual_planner).hexdigest()
            with zipfile.ZipFile(planner_path) as archive:
                assert archive.read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
                assert b"office:spreadsheet" in archive.read("content.xml")
            planner_exists = call("tools/call", {"name": "organizer_planner_export", "arguments": planner_args})
            assert planner_exists["isError"] and planner_path.read_bytes() == actual_planner, planner_exists
        for sheet_tool, options in (
                ("organizer_contacts_spreadsheet_export", {"fields": ["vorname", "nachname", "emails"]}),
                ("organizer_health_spreadsheet_export", {"table": "vital", "mode": "blank"}),
                ("organizer_time_spreadsheet_export", {"year": 2030, "month": 2, "days": [1, 4], "report_name": "Owned native report"})):
            sheet_path = Path(temporary.name) / ("owned-native-" + sheet_tool + ".ods")
            spreadsheet = call("tools/call", {"name": sheet_tool, "arguments": {"expected_book_revision": records_revision, "path": str(sheet_path), **options}})
            assert not spreadsheet["isError"] and spreadsheet["structuredContent"]["confirmed"], spreadsheet
            actual_sheet = sheet_path.read_bytes()
            assert spreadsheet["structuredContent"]["bytes"] == len(actual_sheet)
            assert spreadsheet["structuredContent"]["sha256"] == hashlib.sha256(actual_sheet).hexdigest()
            with zipfile.ZipFile(sheet_path) as archive:
                assert archive.read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
                assert b"office:spreadsheet" in archive.read("content.xml")
        document_listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        document_socket = str(Path(temporary.name) / "owned-document.sock")
        document_listener.bind(document_socket); document_listener.listen(1); document_listener.settimeout(5)
        document_viewer = Path(temporary.name) / "owned-document-viewer.py"
        document_viewer.write_text("import hashlib, socket, sys\nfrom pathlib import Path\n"
            "with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:\n"
            "    connection.connect(" + repr(document_socket) + ")\n"
            "    connection.sendall(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest().encode())\n")
        (own_apps / "owned-document-viewer.desktop").write_text(
            '[Desktop Entry]\nType=Application\nName=Owned document viewer\n'
            'Exec="' + sys.executable + '" "' + str(document_viewer) + '" %f\nTerminal=false\nMimeType=application/vnd.oasis.opendocument.spreadsheet;\n')
        (Path(os.environ["XDG_CONFIG_HOME"]) / "mimeapps.list").write_text(
            "[Default Applications]\nimage/png=owned-attachment-viewer.desktop;\napplication/vnd.oasis.opendocument.spreadsheet=owned-document-viewer.desktop;\n")
        old_document_desktop = os.environ.get("XDG_CURRENT_DESKTOP"); os.environ["XDG_CURRENT_DESKTOP"] = "GNOME"
        try:
            opened_document_path = Path(temporary.name) / "owned-opened-planner.ods"
            opened_document = call("tools/call", {"name": "organizer_planner_export", "arguments": {
                "expected_book_revision": records_revision, "year": 2030, "layout": "year", "path": str(opened_document_path), "open_with_registered_app": True}})
            assert not opened_document["isError"] and opened_document["structuredContent"]["confirmed"] and opened_document["structuredContent"]["launcher_accepted"] is True, opened_document
            connection, _address = document_listener.accept()
            with connection:
                connection.settimeout(3)
                assert connection.recv(128).decode() == opened_document["structuredContent"]["sha256"]
        finally:
            document_listener.close()
            if old_document_desktop is None: os.environ.pop("XDG_CURRENT_DESKTOP", None)
            else: os.environ["XDG_CURRENT_DESKTOP"] = old_document_desktop
        letter_path = Path(temporary.name) / "owned-native-letter.fodt"
        native_letter = call("tools/call", {"name": "organizer_letter_export", "arguments": {
            "expected_book_revision": records_revision, "recipient_type": "own_profile", "layout": "din5008-a",
            "sender_address": "Owned sender\nOwn Street 2", "path": str(letter_path)}})
        assert not native_letter["isError"] and native_letter["structuredContent"]["confirmed"] and native_letter["structuredContent"]["format"] == "fodt", native_letter
        letter_bytes = letter_path.read_bytes()
        assert native_letter["structuredContent"]["bytes"] == len(letter_bytes) and native_letter["structuredContent"]["sha256"] == hashlib.sha256(letter_bytes).hexdigest()
        letter_text = "".join(ET.fromstring(letter_bytes).itertext())
        assert "Owned Profile" in letter_text and "Owned profile street 2" in letter_text
        assert data_file.read_text() == records_envelope_before
        password_before = call("tools/call", {"name": "organizer_password_status"})
        # Observe and cancel only the real print dialog of this private Xvfb book.
        # No physical printer is selected and no print job is submitted.
        check_print_dialog(records_revision)
        assert data_file.read_text() == records_envelope_before
        assert not password_before["isError"] and password_before["structuredContent"]["encrypted"] and password_before["structuredContent"]["matches_book"], password_before
        password_state = password_before["structuredContent"]
        original_envelope = data_file.read_text()
        original_plain = product.entschluesseln(original_envelope, "owned-classic-backup-password")
        assert password_state["state_revision"] == hashlib.sha256(original_envelope.encode()).hexdigest()
        stale_password = call("tools/call", {"name": "organizer_password_set", "arguments": {
            "expected_book_revision": password_state["book_revision"], "expected_state_revision": "0" * 64,
            "new_password": "owned-mcp-password"}})
        assert stale_password["isError"] and stale_password["structuredContent"]["code"] == "conflict", stale_password
        assert data_file.read_text() == original_envelope
        password_changed = call("tools/call", {"name": "organizer_password_set", "arguments": {
            "expected_book_revision": password_state["book_revision"], "expected_state_revision": password_state["state_revision"],
            "new_password": "owned-mcp-password"}})
        assert not password_changed["isError"] and password_changed["structuredContent"]["persisted"] and password_changed["structuredContent"]["verified"], password_changed
        assert product.entschluesseln(data_file.read_text(), "owned-mcp-password") == original_plain
        assert "owned-mcp-password" not in json.dumps(password_changed) and "owned-mcp-password" not in original_plain
        changed_state = password_changed["structuredContent"]
        password_removed = call("tools/call", {"name": "organizer_password_remove", "arguments": {
            "expected_book_revision": changed_state["stored_book_revision"], "expected_state_revision": changed_state["state_revision"]}})
        assert not password_removed["isError"] and password_removed["structuredContent"]["verified"] and not password_removed["structuredContent"]["encrypted"], password_removed
        assert data_file.read_text() == original_plain
        removed_state = password_removed["structuredContent"]
        password_reenabled = call("tools/call", {"name": "organizer_password_set", "arguments": {
            "expected_book_revision": removed_state["stored_book_revision"], "expected_state_revision": removed_state["state_revision"],
            "new_password": "owned-classic-backup-password"}})
        assert not password_reenabled["isError"] and password_reenabled["structuredContent"]["verified"] and password_reenabled["structuredContent"]["encrypted"], password_reenabled
        assert product.entschluesseln(data_file.read_text(), "owned-classic-backup-password") == original_plain
        process.stdin.close()
        assert process.wait(timeout=5) == 0
        selector.close()
        state["passed"] = True
    except BaseException as error:
        state["error"] = traceback.format_exc(limit=6)
        print(state["error"], file=sys.stderr, flush=True)
    finally:
        try:
            capture_private_accessibility()
        except BaseException:
            state["passed"] = False
            state["error"] = (state.get("error") or "") + "\nPrivate accessibility capture:\n" + traceback.format_exc(limit=4)
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        def stop_window():
            for dialog in product.Gtk.Window.list_toplevels():
                if isinstance(dialog, product.Gtk.Dialog):
                    dialog.response(product.Gtk.ResponseType.CANCEL)
                    dialog.destroy()
            if phone_fixture is not None and window._telefon is phone_fixture:
                if phone_fixture.stop() and phone_fixture.server is None and not phone_fixture._workers:
                    window._telefon = None
                else:
                    state["passed"] = False; state["error"] = "Owned phone fixture did not stop"
            if kde_fixture is not None and product._KDECONNECT_BACKEND is kde_fixture:
                kde_fixture.stop()
                if not kde_fixture.listening and (kde_fixture._service_thread is None or not kde_fixture._service_thread.is_alive()):
                    product._KDECONNECT_BACKEND = None
                else:
                    state["passed"] = False; state["error"] = "Owned KDE fixture did not stop"
            if product._KDECONNECT_BACKEND is not None or window._telefon is not None or window._baumdienst is not None:
                state["passed"] = False
                state["error"] = "An unrelated transport started inside the isolated book fixture"
            window.ansicht.terminate_web_process()
            window.destroy()
            return False
        product.GLib.idle_add(stop_window)


worker = None
def start_client():
    global worker
    if getattr(window, "_mcp_server", None) is None:
        return True
    state["started"] = True
    worker = threading.Thread(target=client, name="owned-mcp-native-probe")
    worker.start()
    return False


def deadline():
    if TRAY_SOAK_SECONDS:
        TRAY_SOAK_STOP.set()
    state["error"] = "Native MCP probe exceeded %d seconds" % PROBE_TIMEOUT
    for dialog in product.Gtk.Window.list_toplevels():
        if isinstance(dialog, product.Gtk.Dialog):
            dialog.response(product.Gtk.ResponseType.CANCEL)
            dialog.destroy()
    for process in owned:
        if process.poll() is None:
            process.terminate()
    window.destroy()
    return False


previous_tray_signal_handlers = {}
if TRAY_SOAK_SECONDS:
    for tray_signal in (signal.SIGINT, signal.SIGTERM):
        previous_tray_signal_handlers[tray_signal] = signal.getsignal(tray_signal)
        signal.signal(tray_signal, request_tray_soak_stop)
product.GLib.timeout_add(50, start_client)
product.GLib.timeout_add_seconds(PROBE_TIMEOUT, deadline)
try:
    product.Gtk.main()
finally:
    for tray_signal, previous_handler in previous_tray_signal_handlers.items():
        signal.signal(tray_signal, previous_handler)
    if worker is not None:
        worker.join(timeout=5)
    for process in owned:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
    try:
        if TRAY_SOAK_SECONDS and worker is not None and worker.is_alive():
            raise RuntimeError("Tray worker did not stop; retaining its isolated profile")
        stop_private_secret_service()
        if LARGE_BOOK_ROWS and not TRAY_SOAK_SECONDS:
            debug = Path(product.debug_pfad())
            if debug.is_file():
                for line in debug.read_text().splitlines():
                    if "startup." in line or "webview.load-finished" in line:
                        print("LARGE_BOOK_STARTUP " + line, flush=True)
        temporary.cleanup()
        state["cleanup_verified"] = True
    except BaseException:
        temporary._finalizer.detach()  # Do not traverse a tree whose services/mount did not stop.
        state["passed"] = False
        state["error"] = (state.get("error") or "") + "\nPrivate service/temporary cleanup:\n" + traceback.format_exc(limit=4)
    if TRAY_SOAK_EVIDENCE is not None:
        try:
            TRAY_SOAK_EVIDENCE.finish_cleanup({"passed": bool(state["passed"]),
                "cleanup_verified": bool(state.get("cleanup_verified")), "error": state.get("error")})
        except BaseException:
            state["passed"] = False
            state["error"] = (state.get("error") or "") + "\nFinal tray cleanup receipt:\n" + traceback.format_exc(limit=3)
    if SMS_PROBE and state["passed"]:
        try:
            check_sms_native()
        except AssertionError:
            state["passed"] = False
            state["error"] = traceback.format_exc(limit=2)
    print("Native MCP fixture state:", json.dumps(state), flush=True)
assert state["passed"] and state.get("cleanup_verified"), state
if TRAY_SOAK_SECONDS:
    print("Native TRAY SOAK PASS: registered product indicator and real Gtk tray menu hide/restore, synthetic navigation, window resizing, acknowledged data fingerprints and streamed resource samples; isolated source fixture, not full issue #395/month/device acceptance")
elif LARGE_BOOK_STARTUP_ONLY:
    print("Native large-book GTK/WebKit startup and complete book counts PASS:", LARGE_BOOK_ROWS, "records per area")
elif LARGE_BOOK_ANNIVERSARIES_ONLY:
    print("Native large-book GTK/WebKit anniversary navigation and Show more PASS:", LARGE_BOOK_ROWS, "records per area")
elif LARGE_BOOK_SAVE_ONLY:
    print("Native large-book GTK/WebKit single-entry save and disk readback PASS:", LARGE_BOOK_ROWS, "records per area")
elif LARGE_BOOK_ROWS:
    print("Native large-book GTK/WebKit UI, frame observations and single-entry save PASS:", LARGE_BOOK_ROWS, "records per area")
elif os.environ.get("MAGNOLIE_MCP_PROBE_SMS_PREFERENCES_ONLY") == "1":
    print("Native MCP SMS PREFERENCES PASS: GTK/stdio, durable duration readback and stale revision rejection, all other book data unchanged")
elif os.environ.get("MAGNOLIE_MCP_PROBE_CALL_ONLY") == "1":
    print("Native MCP CALL ACTORS PASS: actual GTK/stdio owner jobs and three native handlers, exact decimal revision, actual command-store receipts and captured synthetic phone reports, unchanged book, no listener; no physical phone/conversation claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_NOTES_LEGACY_ONLY") == "1":
    print("Native MCP NOTES LEGACY MODE PASS: actual GTK/stdio legacy mode/direction/custom/time store readback, time-direction SaveACK and actual epoch reset, selected book preference only and no listener; no handset delivery claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_NOTES_SETTINGS_ONLY") == "1":
    print("Native MCP NOTES SETTINGS PASS: actual GTK/stdio shared GUI handlers, consent/preferences/grants store readback, stale revision rejection, unchanged book and no phone listener; no handset delivery claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_DEVICE_STATUS_ONLY") == "1":
    print("Native MCP DEVICE STATUS PASS: actual GTK/stdio query and deferred native dispatch through synthetic pinned WLAN context, default privacy/explicit identifiers/revocation, no GUI/cache/listener or physical-phone claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_ONLY") == "1":
    print("Native MCP NOTE SEND PASS: actual GTK/stdio settings SaveACK, selected real PDF/pdftotext/digest, native async mail/fax jobs with synthetic adapters, unchanged book and disable/retained server, no real send or delivery claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_NOTE_SEND_PDF_ONLY") == "1":
    print("Native NOTE SEND PDF PASS: actual shared selected-note HTML and WebKit PDF, pdftotext selection proof and SHA readback, synthetic captured mail adapter only, no delivery claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_FILTER_ONLY") == "1":
    print("Native MCP CONTACT GROUP FILTER PASS: actual GTK/stdio canonical/translated/multiple/custom/no-group search, empty-group catalog and revision-pinned pagination, unchanged stored book")
elif os.environ.get("MAGNOLIE_MCP_PROBE_GROUP_EXCLUSIONS_ONLY") == "1":
    print("Native MCP CONTACT GROUP EXCLUSIONS PASS: actual GTK/stdio SaveACK/diskreadback, native reminder and privacy projection, retained choices on disable, unchanged contacts/provider data")
elif os.environ.get("MAGNOLIE_MCP_PROBE_CATEGORY_COLORS_ONLY") == "1":
    print("Native MCP CATEGORY COLORS PASS: actual GTK/stdio palette and entity SaveACK/readback, unchanged imported records, year/month ODS colors, ICS categories/accent, observed cancelled planner print dialog")
elif os.environ.get("MAGNOLIE_MCP_PROBE_KDE_ONLY") == "1":
    print("Native MCP KDE CONTROL PASS: actual selected dormant backend/store/certificate pins through GTK/stdio, native limits and async source rejection, unchanged book, no extra listener or paired-handset claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_PHONE_ONLY") == "1":
    print("Native MCP PHONE CONTROL PASS: actual private GTK/stdio identity/permission/Bluetooth-disable/removal handlers, store readback, fingerprint rejection, unchanged book, no listener/replay or paired-handset claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_TREE_ONLY") == "1":
    print("Native MCP TREE PASS: actual private GTK/stdio tree controls, pairing document, Unicode inbox chunks, checkpoint/domain adoption/SaveACK/readback and content-checked consumption; no peer transport claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_DAV_WRITE_ONLY") == "1":
    print("Native MCP DAV WRITE PASS: actual config save/readback and private credential metadata, native revision conflicts, fresh rewrite versions, no book mutation or auth claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_DAV_ACCOUNT_ONLY") == "1":
    print("Native MCP DAV ACCOUNT PASS: actual config/credential-metadata snapshot, explicit unreadable-state handling, no book mutation or connectivity claim")
elif os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_SETTINGS_ONLY") == "1":
    print("Native MCP SYNC RUN PASS: actual private EDS appointment write/readback, product workflow, save acknowledgement and preserved foreign provider data" if os.environ.get("MAGNOLIE_MCP_PROBE_SYNC_RUN") == "1" else
          "Native MCP SYNC SETTINGS PASS: actual private EDS source discovery/validation, preference CAS, durable save/readback, retained offline primary and unlink")
elif os.environ.get("MAGNOLIE_MCP_PROBE_LOCAL_ONLY") == "1":
    print("Native MCP LOCAL PASS: actual Thunderbird SQLite and Evolution ICS readers, staged source/scope CAS, checkpoint/save/readback, birthday, stale-source rejection and replay")
elif os.environ.get("MAGNOLIE_MCP_PROBE_WASTE_SOURCE_ONLY") == "1":
    print("Native MCP WASTE SOURCE PASS: exact CSV heading reconstruction across byte chunks and real ICS preview fields, unchanged book")
elif os.environ.get("MAGNOLIE_MCP_PROBE_WASTE_ONLY") == "1":
    print("Native MCP WASTE PASS: actual CSV/ICS parsing, mapping/source/book revisions, pre-change checkpoints, durable readback, replay and stable UID correction")
elif os.environ.get("MAGNOLIE_MCP_PROBE_PRINT_ONLY") == "1":
    print("Native MCP PRINT PASS: real private GTK system print dialog observed/cancelled, correlated return, unchanged book revision")
else:
    print("Native MCP PASS: GTK/WebKit/worker/stdio/FileReader, durable entities and attachment upload/remove/restore, recovery and bounded large UTF-8 reads")
