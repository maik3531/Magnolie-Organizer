"""Mint 27 contract, with a synthetic service on a disposable session bus."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_private_calendar(tmp_path):
    pytest.importorskip("gi")
    if not shutil.which("dbus-run-session"):
        pytest.skip("dbus-run-session required")
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path),
           "XDG_RUNTIME_DIR": str(tmp_path), "GSETTINGS_BACKEND": "memory",
           "PATH": os.environ["PATH"], "TZ": "Europe/Berlin", "CLOCK_TEST_DIR": str(tmp_path)}
    subprocess.run(["dbus-run-session", "--", sys.executable, "-B", __file__, "--private"],
                   env=env, cwd=ROOT, timeout=15, check=True)


def private_probe():
    assert os.environ["CLOCK_TEST_DIR"] == os.environ["XDG_CONFIG_HOME"] == os.environ["HOME"]
    import runpy
    from datetime import datetime
    from types import SimpleNamespace
    from unittest.mock import patch
    from gi.repository import Gio, GLib

    app = runpy.run_path(str(ROOT / "bin/magnolie-organizer"), run_name="mint_calendar_probe")
    status = app["clockenstein_status"]
    select = app["clockenstein_auswahl"]
    assert not select()
    with patch.object(Gio.SettingsSchemaSource, "get_default", return_value=None):
        assert status() == {"backend": "", "running": False}
    schema = SimpleNamespace(get_path=lambda: "/org/cinnamon/", has_key=lambda key: True,
                             get_key=lambda key: SimpleNamespace(get_value_type=lambda: GLib.VariantType.new("s")))
    source = SimpleNamespace(lookup=lambda name, recursive: schema)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    name = "org.x.clockenstein.Calendar.Service"
    path = "/org/x/clockenstein/Calendar/Service"
    info = Gio.DBusNodeInfo.new_for_xml(f"""<node><interface name="{name}">
        <method name="GetEvents"><arg type="x" direction="in"/><arg type="x" direction="in"/>
        <arg type="a(sssbxxx)" direction="out"/></method><signal name="Changed"/>
        </interface></node>""")
    start = int(datetime(2026, 3, 29).timestamp())
    end = int(datetime(2026, 3, 30).timestamp())
    assert end - start == 23 * 3600
    rows = [(uid, "#337755", "Example", True, start, end, 0)
            for uid in ("a:cal:uid:1", "b:cal:uid:1")]
    rows.append(("a:cal:uid:1", "", "Example", False, end, end + 1800, 0))
    calls = []

    def handle(connection, sender, object_path, interface, method, params, invocation):
        calls.append((method, params.unpack()))
        invocation.return_value(GLib.Variant("(a(sssbxxx))", (rows,)))

    bus.register_object(path, info.interfaces[0], handle, None, None)
    bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                  "RequestName", GLib.Variant("(su)", (name, 0)), None, Gio.DBusCallFlags.NONE, 1000)
    with patch.object(Gio.SettingsSchemaSource, "get_default", return_value=source), \
            patch.object(Gio.Settings, "new_full", return_value=SimpleNamespace(get_string=lambda key: "eds")):
        assert status() == {"backend": "eds", "running": True}
    assert not calls and not select()
    assert select(True) and select()
    # Even with Clockenstein selected in both applications, registry and DAV
    # identities remain independent and never acquire Clockenstein as a target.
    discover = app["Fenster"]._eds_status_arbeit
    source_eds = SimpleNamespace(get_uid=lambda: "goa-calendar", get_display_name=lambda: "Example",
                                 get_enabled=lambda: True)
    registry = SimpleNamespace(list_sources=lambda extension: [source_eds])
    dav = {"kalender": [{"name": "Example", "uid": "dav-calendar"}], "adressbuecher": []}
    empty = {"kalender": [], "adressbuecher": []}
    settings = SimpleNamespace(get_string=lambda key: "clockenstein")
    results = []
    with patch.dict(discover.__globals__, {
            "eds_laden": lambda: True, "eds_registry": lambda: registry,
            "_EDS": {"buch_ok": False, "EDataServer": SimpleNamespace(SOURCE_EXTENSION_CALENDAR="calendar")},
            "nextcloud_status": lambda: dav, "akonadi_quellen_status": lambda: empty}), \
            patch.object(Gio.SettingsSchemaSource, "get_default", return_value=source), \
            patch.object(Gio.Settings, "new_full", return_value=settings):
        discover(SimpleNamespace(antwort=lambda name, value: results.append(value)))
    assert results[0]["clockenstein"] == {"backend": "clockenstein", "running": True}
    assert [(q["quelle"], q["uid"]) for q in results[0]["alleKalender"]] == [
        ("eds", "goa-calendar"), ("nextcloud", "dav-calendar")]
    assert not calls
    loop = GLib.MainLoop()
    responses = []

    def reply(function, payload):
        responses.append(payload["events"])
        if len(responses) == 1:
            rows.clear()
            bus.emit_signal(None, path, name, "Changed", None)
        elif len(responses) == 2:
            bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "ReleaseName", GLib.Variant("(s)", (name,)), None, Gio.DBusCallFlags.NONE, 1000)
        elif len(responses) == 3:
            bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "RequestName", GLib.Variant("(su)", (name, 0)), None, Gio.DBusCallFlags.NONE, 1000)
        else:
            loop.quit()

    window = SimpleNamespace(_gesperrt=False, antwort=reply)
    window._clockenstein = app["ClockensteinAnzeige"](window, "test", start, end + 3600)
    GLib.timeout_add_seconds(5, loop.quit)
    loop.run()
    view = window._clockenstein
    assert calls == [("GetEvents", (start, end + 3600))] * 3
    events, empty, lost, restored = responses
    assert empty == restored == [] and lost is None and select()
    view.refresh(bus, ":1.9999")
    assert view.pending is None
    view.refresh()
    old = view.pending
    view.vanished(bus, name)
    assert old.is_cancelled() and responses.pop() is None
    view.appeared(bus, name, bus.get_unique_name())
    current = view.pending
    view.finished(bus, None, old)
    assert current and view.pending is current and len(responses) == 4
    assert [event["sourceUid"] for event in events] == ["a:cal:uid:1", "b:cal:uid:1", "a:cal:uid:1"]
    assert events[0]["firstDay"] == "2026-03-29" and events[0]["untilDay"] == "2026-03-30"
    assert "firstDay" not in events[2] and events[2]["start"] == end
    assert not select(False) and not select()
    view.vanished(bus, name)
    view.appeared(bus, name, bus.get_unique_name())
    assert current.is_cancelled() and not view.pending and not view.watch
    count = len(responses)
    view.finished(bus, None, current)
    view.appeared(bus, name, bus.get_unique_name())
    assert len(responses) == count and not view.pending and not select()


def test_calendar_projection(tmp_path):
    js = shutil.which("node") or shutil.which("cjs")
    if not js:
        pytest.skip("JavaScript runtime required")
    source = (ROOT / "web/anwendung.js").read_text()
    projection = source[source.index("  let clockensteinAktiv"):source.index("  function zeichneKalender()")]
    test = tmp_path / "calendar.js"
    test.write_text(projection + """
    const check = value => { if (!value) throw new Error("calendar assertion"); };
    const calls = [], Bruecke = { sende: msg => calls.push(msg) }, gesperrt = false;
    const crypto = { randomUUID: () => "test" }, organizerZeitzone = () => "UTC";
    const isoHeute = d => d.toISOString().slice(0, 10);
    const aktuelleGesundheitsZeit = d => d.toISOString().slice(11, 16);
    const vergangenAusgeblendet = () => false, sortiereTermineNachZeit = () => 0;
    const start = new Date(2026, 2, 1);
    clockensteinLaden(start, 42);
    check(!calls.length);
    clockensteinAktiv = true;
    clockensteinLaden(start, 42);
    clockensteinLaden(start, 42);
    check(calls.length === 1 && calls[0].token === "test");
    const local = Object.freeze([{ titel: "Example", syncKalenderUid: "eds" }]);
    const day = { title: "Example", firstDay: "2026-03-29", untilDay: "2026-03-30" };
    const end = Date.parse("2026-03-30T00:00:00Z") / 1000;
    clockensteinListe = [{ ...day, sourceUid: "a:1" }, { ...day, sourceUid: "b:1" },
      { title: "Example", sourceUid: "a:1", start: end - 1800, end }].map(clockensteinTermin);
    const view = sichtbareKalenderTermine("2026-03-29", local);
    check(view.length === 4 && local.length === 1 && !view[0][clockensteinQuelle]);
    check(view.slice(1).every(t => t[clockensteinQuelle] && !t.id && !t.syncKalenderUid));
    check(sichtbareKalenderTermine("2026-03-30", local).length === 1);
    clockensteinStop();
    check(!clockensteinToken && !clockensteinListe.length && !calls[1].token);
    """ + source[source.index("  function clockensteinAuswahl("):source.index("  function fuelleEdsAuswahl(")] + """
    const app = {
    """ + source[source.index("    clockensteinWahl({"):source.index("    edsStatus(nutzlast)")] + """
    };
    let box, id = 0;
    crypto.randomUUID = () => String(++id);
    const el = () => ({append() {}}), _ = s => s, $ = () => box;
    const zustand = {sektion: "settings"};
    const document = {createTextNode: String, createElement: () => box = {
      addEventListener(name, fn) { this.change = fn; }
    }};
    const render = () => clockensteinAuswahl(el(), {backend: "eds", running: false});
    render();
    check(box.checked && calls.length === 2);
    box.checked = false;
    box.change();
    render();
    check(box.disabled && !box.checked && calls.length === 3);
    app.clockensteinWahl(calls[2]);
    render();
    clockensteinLaden(start, 42);
    check(!box.disabled && !box.checked && calls.length === 3);
    box.checked = true;
    box.change();
    app.clockensteinWahl(calls[3]);
    app.clockensteinWahl(calls[2]);
    clockensteinLaden(start, 42);
    check(box.checked && !box.disabled && calls.length === 5 && calls[4].cmd === "clockenstein");
    app.clockenstein({token: calls[4].token, events: [day]});
    app.clockenstein({token: "test", events: null});
    check(clockensteinListe.length === 1);
    app.clockenstein({token: calls[4].token, events: null});
    check(!clockensteinListe.length);
    """)
    subprocess.run([js, str(test)], check=True, timeout=8,
                   env={"HOME": str(tmp_path), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"})


if __name__ == "__main__" and sys.argv[1:] == ["--private"]:
    private_probe()
