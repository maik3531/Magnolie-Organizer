#!/usr/bin/env python3
"""Isolated package policy probe; NOT a test of the Organizer UI or real API.

Run with /usr/bin/python3 (PyGObject), dbus-run-session and xdg-dbus-proxy.
All service calls and data belong to a disposable private session bus.
"""
import contextlib
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

from gi.repository import Gio, GLib

NAME = "org.x.clockenstein.Calendar.Service"
OTHER = "org.x.clockenstein.Calendar.Unrelated"
PATH = "/org/example/CalendarFixture"
IFACE = "org.example.CalendarFixture"
DBUS = "org.freedesktop.DBus"
EVENTS = ["synthetic:2027-01-02", "synthetic:2027-01-09"]
PERMISSION = "--talk-name=" + NAME


def connect(address):
    return Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
        Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)


def bus_call(conn, name, method, args, signature):
    return conn.call_sync(DBUS, "/org/freedesktop/DBus", DBUS, method,
                          GLib.Variant(signature, args), None,
                          Gio.DBusCallFlags.NO_AUTO_START, 3000, None).unpack()[0]


def has_owner(conn, name=NAME):
    return bus_call(conn, name, "NameHasOwner", (name,), "(s)")


def request_name(conn, name):
    assert bus_call(conn, name, "RequestName", (name, 4), "(su)") == 1


def fixture_call(conn, method):
    return conn.call_sync(NAME, PATH, IFACE, method, None, None,
                          Gio.DBusCallFlags.NO_AUTO_START, 3000, None).unpack()[0]


def service():
    conn = connect(os.environ["DBUS_SESSION_BUS_ADDRESS"])
    count = 0
    info = Gio.DBusNodeInfo.new_for_xml(
        f'<node><interface name="{IFACE}">'
        '<method name="ReadEvents"><arg type="as" direction="out"/></method>'
        '<method name="ReadCount"><arg type="u" direction="out"/></method>'
        '</interface></node>')

    def invoke(_conn, _sender, _path, _iface, method, _args, invocation):
        nonlocal count
        if method == "ReadEvents":
            count += 1
            reply = GLib.Variant("(as)", (EVENTS,))
        else:
            reply = GLib.Variant("(u)", (count,))
        invocation.return_value(reply)

    assert conn.register_object(PATH, info.interfaces[0], invoke, None, None)
    request_name(conn, NAME)
    print("ready", flush=True)
    GLib.MainLoop().run()


@contextlib.contextmanager
def process(args, **kwargs):
    child = subprocess.Popen(args, **kwargs)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


@contextlib.contextmanager
def running_service():
    with process([sys.executable, __file__, "--service"],
                 stdout=subprocess.PIPE, text=True) as child:
        assert select.select([child.stdout], [], [], 5)[0], "service startup timeout"
        assert child.stdout.readline().strip() == "ready"
        yield


@contextlib.contextmanager
def proxy(address, permissions, socket_path):
    # Flatpak's session-bus name rules map to these xdg-dbus-proxy rules.
    rules = [v.replace("-name=", "=", 1) for v in permissions
             if v.startswith(("--talk-name=", "--own-name=", "--see-name="))]
    # --fd provides an explicit one-byte readiness notification.
    read_fd, write_fd = os.pipe()
    try:
        with process(["xdg-dbus-proxy", f"--fd={write_fd}", address,
                      str(socket_path), "--filter", *rules], pass_fds=(write_fd,)):
            os.close(write_fd)
            write_fd = None
            assert select.select([read_fd], [], [], 5)[0], "proxy startup timeout"
            assert os.read(read_fd, 1), "proxy failed to start"
            conn = connect(f"unix:path={socket_path}")
            try:
                yield conn
            finally:
                conn.close_sync(None)
    finally:
        os.close(read_fd)
        if write_fd is not None:
            os.close(write_fd)


def wait_owner(conn, expected):
    until = time.monotonic() + 5
    while has_owner(conn) != expected:
        assert time.monotonic() < until, "name owner transition timeout"
        time.sleep(0.02)


def probe():
    manifest = Path(__file__).resolve().parents[1] / "flatpak" / (
        "io.gitlab.maik3531.MagnolieOrganizer.json")
    permissions = json.loads(manifest.read_text(encoding="utf-8"))["finish-args"]
    assert PERMISSION in permissions, "Clockenstein name missing in manifest"
    address = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    host = connect(address)
    request_name(host, OTHER)
    with tempfile.TemporaryDirectory(prefix="magnolie-dbus-") as work:
        with proxy(address, [v for v in permissions if v != PERMISSION],
                   Path(work) / "old") as old, proxy(
                       address, permissions, Path(work) / "new") as new:
            assert not has_owner(new), "Absent service must stay absent"
            with running_service():
                wait_owner(new, True)
                assert has_owner(host) and not has_owner(old)
                assert not has_owner(new, OTHER), "Unrelated name became visible"
                # Discovery is not an event request.
                assert fixture_call(host, "ReadCount") == 0
                print("PASS: missing/visible name, old filter, unrelated name, no read")
                # Explicit test-client request (not actual Organizer selection).
                assert fixture_call(new, "ReadEvents") == EVENTS
                assert fixture_call(host, "ReadCount") == 1
                print("PASS: explicit synthetic event retrieval")
            wait_owner(new, False)
            assert not has_owner(host)
            print("PASS: service loss")
            with running_service():
                wait_owner(new, True)
                assert fixture_call(host, "ReadCount") == 0
                # A deselected test client only checks availability; actual
                # application opt-out/persistence must be tested separately.
                assert has_owner(new) and fixture_call(host, "ReadCount") == 0
                print("PASS: return, availability-only probe without retrieval")
    host.close_sync(None)


if __name__ == "__main__":
    if sys.argv[1:] and os.environ.get("MAGNOLIE_TEST_PRIVATE_BUS") != "1":
        raise SystemExit("Internal modes require the private test bus")
    if sys.argv[1:] == ["--service"]:
        service()
    elif sys.argv[1:] == ["--isolated"]:
        probe()
    elif not sys.argv[1:]:
        env = dict(os.environ, MAGNOLIE_TEST_PRIVATE_BUS="1")
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        subprocess.run(["dbus-run-session", "--", sys.executable, __file__,
                        "--isolated"], env=env, check=True, timeout=60)
    else:
        raise SystemExit("Unexpected arguments")
