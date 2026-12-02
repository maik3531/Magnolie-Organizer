#!/usr/bin/python3
"""Run both #896 controls with a private bus and headless GTK3/Gio test peers.

From the patched repository root:
    /usr/bin/python3 path/to/pruefe-gtk-und-bus.py magnolie-organizer

Requires dbus-run-session, PyGObject, GTK 3 and the patched Linux source tree.
Use --bus-config FILE only for an explicit private dbus-daemon test configuration.
No display, live Plasma instance, phone, or installed Organizer is needed.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

DBUS = "org.freedesktop.DBus"
PROPERTIES = DBUS + ".Properties"
ITEM = "org.kde.StatusNotifierItem"
ITEM_PATH = "/org/ayatana/NotificationItem/magnolie_organizer"
PANEL = "org.kde.plasmashell"
WATCHER = "org.kde.StatusNotifierWatcher"
FLAGS = Gio.DBusCallFlags.NONE
DELAY_MS = 1200
ACTIVE = "book-0-0-0-1-0.svg"
NEUTRAL = "magnolie-organizer"
INTROSPECTION = f"""<node>
  <interface name="{PROPERTIES}"><method name="GetAll">
    <arg type="s" direction="in"/><arg type="a{{sv}}" direction="out"/>
  </method></interface>
  <interface name="{WATCHER}">
    <property type="as" name="RegisteredStatusNotifierItems" access="read"/>
  </interface>
</node>"""


def own(bus, name):
    result = bus.call_sync(DBUS, "/org/freedesktop/DBus", DBUS, "RequestName",
                           GLib.Variant("(su)", (name, 0)), None, FLAGS, 3000, None)
    assert result.unpack() == (1,), (name, result.unpack())


def owner(source, work, mode):
    sys.path.insert(0, str(source / "bin"))
    import magnolie_tray_trace as trace

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
    own(bus, name)
    own(bus, WATCHER)
    interfaces = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
    bus.register_object("/StatusNotifierWatcher", interfaces.lookup_interface(WATCHER), None,
                        lambda *args: GLib.Variant("as", [name + ITEM_PATH]), None)
    icon = NEUTRAL

    def get_all(conn, sender, path, interface, member, parameters, invocation):
        assert parameters.unpack() == (ITEM,)
        result = GLib.Variant("(a{sv})", ({"IconName": GLib.Variant("s", icon)},))

        def reply():
            invocation.return_value(result)
            return False

        if mode == "async":
            GLib.timeout_add(DELAY_MS, reply)
        else:
            reply()

    bus.register_object(ITEM_PATH, interfaces.lookup_interface(PROPERTIES), get_all, None, None)

    def change(next_icon):
        nonlocal icon
        icon = next_icon
        with trace.span("fixture.service"):
            bus.emit_signal(None, ITEM_PATH, ITEM, "NewIcon", None)
            bus.flush_sync(None)
            if mode == "blocked":
                time.sleep(DELAY_MS / 1000)
        return False

    steps = iter([("go", ACTIVE), ("got-active", NEUTRAL), ("got-neutral", None)])
    current = next(steps)

    def check_step():
        nonlocal current
        flag, next_icon = current
        if (work / flag).exists():
            if next_icon is None:
                GLib.timeout_add(350, Gtk.main_quit)
                return False
            GLib.idle_add(trace.idle_callback("fixture", lambda: change(next_icon)))
            current = next(steps)
        return True

    GLib.timeout_add(100, check_step)
    trace.start_heartbeat(GLib)
    (work / "owner").touch()
    Gtk.main()


def panel(work):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    own(bus, PANEL)
    loop = GLib.MainLoop()
    icons = []

    def changed(conn, sender, path, interface, member, parameters):
        def received(conn, response):
            icon = conn.call_finish(response).unpack()[0]["IconName"]
            icons.append(icon)
            if icons == [ACTIVE]:
                (work / "got-active").touch()
            elif icons == [ACTIVE, NEUTRAL]:
                (work / "got-neutral").touch()
                loop.quit()

        conn.call(sender, path, PROPERTIES, "GetAll", GLib.Variant("(s)", (ITEM,)),
                  None, FLAGS, 9000, None, received)

    bus.signal_subscribe(None, ITEM, "NewIcon", ITEM_PATH, None,
                         Gio.DBusSignalFlags.NONE, changed)
    bus.flush_sync(None)
    (work / "panel").touch()
    GLib.timeout_add(20000, loop.quit)
    loop.run()
    assert icons == [ACTIVE, NEUTRAL], icons


def read_records(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def check_results(mode, gtk, bus):
    def named(rows, name):
        return [row for row in rows if row["event"] == name]

    calls = named(bus, "sni.getall.call")
    replies = named(bus, "sni.getall.reply")
    starts = named(gtk, "fixture.service.begin")
    ends = named(gtk, "fixture.service.end")
    beats = named(gtk, "gtk.heartbeat")
    assert all(len(rows) == 2 for rows in (calls, replies, starts, ends))
    assert [r["kde"] for r in replies] == ["connected", "neutral"]
    assert len(named(bus, "sni.new_icon")) == 2
    assert bus[-1]["event"] == "sni.stop" and not bus[-1]["pending"]
    for call, reply, start, end in zip(calls, replies, starts, ends):
        assert call["serial"] == reply["serial"] and start["id"] == end["id"]
        assert reply["elapsed_ms"] > DELAY_MS / 2
        overlapping = [beat for beat in beats if beat["mono_ns"] >= call["mono_ns"]
                       and beat["mono_ns"] - beat["gap_ms"] * 1e6 <= reply["mono_ns"]]
        max_late = max(beat["late_ms"] for beat in overlapping)
        if mode == "blocked":
            assert start["mono_ns"] <= call["mono_ns"] < end["mono_ns"] <= reply["mono_ns"]
            assert end["elapsed_ms"] >= DELAY_MS * .9 and max_late > DELAY_MS / 2
        else:
            assert end["elapsed_ms"] < DELAY_MS / 2 and max_late < DELAY_MS / 2
        print(f"{mode:7} {reply['kde']:9}  GetAll {reply['elapsed_ms']:.1f} ms, "
              f"span {end['elapsed_ms']:.1f} ms, heartbeat late by up to {max_late:.1f} ms",
              flush=True)


def wait_ready(ready, children):
    deadline = time.monotonic() + 10
    while not ready():
        if any(child.poll() is not None for child in children):
            raise RuntimeError("Test peer exited before becoming ready")
        if time.monotonic() >= deadline:
            raise TimeoutError("Test peer did not become ready within 10 s")
        time.sleep(.05)


def run_case(source, mode):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        children = []
        try:
            for role in ("owner", "panel"):
                command = [sys.executable, __file__, str(source), "--role", role,
                           "--mode", mode, "--work", tmp]
                env = dict(os.environ, MAGNOLIE_TRAY_TRACE=str(work / "gtk.jsonl"))
                children.append(subprocess.Popen(command, env=env))
            wait_ready(lambda: all((work / name).exists() for name in ("owner", "panel")), children)
            log = work / "bus.jsonl"
            observer = source / "pruefungen/tray_statusnotifier_trace.py"
            with log.open("w") as stream:
                monitor = subprocess.Popen([sys.executable, str(observer), "--seconds", "30"],
                                           stdout=stream)
                children.append(monitor)
                wait_ready(lambda: '"sni.ready"' in log.read_text(), children)
                (work / "go").touch()
                for child in children[:2]:
                    if child.wait(timeout=22):
                        raise RuntimeError("GTK or panel test peer failed")
                monitor.send_signal(signal.SIGINT)
                if monitor.wait(timeout=5):
                    raise RuntimeError("StatusNotifier observer failed")
            check_results(mode, read_records(work / "gtk.jsonl"), read_records(log))
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.wait()


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("source", type=Path, help="Patched magnolie-organizer directory")
    options.add_argument("--bus-config", type=Path, help="Optional private daemon configuration")
    options.add_argument("--role", choices=("session", "owner", "panel"), help=argparse.SUPPRESS)
    options.add_argument("--work", type=Path, help=argparse.SUPPRESS)
    options.add_argument("--mode", choices=("blocked", "async"), help=argparse.SUPPRESS)
    args = options.parse_args()
    source = args.source.resolve()
    if args.role == "owner":
        owner(source, args.work, args.mode)
    elif args.role == "panel":
        panel(args.work)
    elif args.role == "session":
        for mode in ("blocked", "async"):
            run_case(source, mode)
    else:
        command = ["dbus-run-session"]
        if args.bus_config:
            command.append("--config-file=" + str(args.bus_config.resolve()))
        command.extend(["--", sys.executable, __file__, str(source), "--role", "session"])
        subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
