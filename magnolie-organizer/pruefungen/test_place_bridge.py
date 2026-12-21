"""Synthetic window, GTK loop and HTTP peer. No toolkit, profile or network."""
import base64
import io
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
BIN = HERE.parent / "bin"
sys.path[:0] = [str(BIN), str(HERE)]
try:
    import magnolie_place_bridge as bridge
    import magnolie_places as places
    import test_places_process as fixture
finally:
    del sys.path[:2]


class Loop:
    def __init__(self):
        self.ready = queue.Queue()
        self.timers = {}

    def idle_add(self, fn, *args):
        self.ready.put((fn, args))

    def timeout_add(self, ms, fn, *args):
        key = object()
        self.timers[key] = ms, fn, args
        return key

    def source_remove(self, key):
        self.timers.pop(key)

    def tick(self):
        fn, args = self.ready.get(timeout=3)
        assert not fn(*args)

    def fire(self, ms):
        key, = [k for k, v in self.timers.items() if v[0] == ms]
        _, fn, args = self.timers.pop(key)
        assert not fn(*args)


class Dialog:
    def __init__(self, **options):
        self.options = options
        self.handlers = {}
        self.visible = False

    def connect(self, event, fn):
        self.handlers[event] = fn

    def format_secondary_text(self, text):
        self.text = text

    def add_button(self, label, value):
        pass

    def set_default_response(self, value):
        self.default = value

    def show_all(self):
        self.visible = True

    def destroy(self):
        self.visible = False
        self.handlers["destroy"](self)

    def answer(self, ok):
        self.handlers["response"](self, int(ok))


def window_source():
    # Compile only the actual methods under test, never import or launch GTK.
    source = (BIN / "magnolie-organizer").read_text()
    methods = ["_ortssuche_bereit", "_ortssuche_stop", "_ortssuche_start", "_ortssuche_frage",
               "_ortssuche_ladefehler", "_bei_laden", "_organizer_vertraut", "sende_js",
               "antwort", "bei_nachricht", "_oeffnen_oder_sperren", "_entsperren", "_beenden_endgueltig"]
    body = source[source.index("_ORTSSUCHE_PAKETIERT ="):source.index("class Fenster(_FENSTER_BASIS)")]
    body += "\nclass Fenster:\n"
    for name in methods:
        start = source.index(f"    def {name}(", source.index("class Fenster(_FENSTER_BASIS)"))
        body += source[start:source.index("\n    def ", start)] + "\n"
    return compile(body, "<synthetic Fenster>", "exec")


WINDOW = window_source()


class BridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, XDG_CONFIG_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.loop = Loop()
        self.responses = []
        self.online = True
        self.monitors = {}
        monitor = SimpleNamespace(
            get_network_available=lambda: self.online, get_connectivity=lambda: 1,
            connect=lambda name, fn: self.monitors.update({name: fn}) or name,
            disconnect=lambda name: self.monitors.pop(name))
        self.scope = dict(
            json=json, time=time, os=os, threading=threading, GLib=self.loop, _=str, KENNWORT_KENNUNG="locked",
            Gio=SimpleNamespace(NetworkMonitor=SimpleNamespace(get_default=lambda: monitor),
                                NetworkConnectivity=SimpleNamespace(FULL=1)),
            Gtk=SimpleNamespace(MessageDialog=Dialog, MessageType=SimpleNamespace(QUESTION=1),
                                ButtonsType=SimpleNamespace(NONE=0), ResponseType=SimpleNamespace(OK=1, CANCEL=0)),
            WebKit2=SimpleNamespace(LoadEvent=SimpleNamespace(STARTED=1, COMMITTED=2)),
            _organizer_gui_bereitschaft=lambda *_: None, debug_notiz=lambda *a, **k: None,
            _kalender_reparatur_zwischenstand=lambda: str(self.root / "missing"),
            kennwort_transaktion_reparieren=lambda: None, lade_daten=lambda: ({}, True, False),
            js_zeichenkette=lambda value: json.dumps(json.dumps(value, ensure_ascii=False)))
        exec(WINDOW, self.scope)
        self.window = w = self.scope["Fenster"]()
        w._organizer_geladen = True
        w._organizer_uri = "app://local"
        w._gesperrt = True
        w._wirklich_beenden = False
        w._speicher_text_verwerfen = w._clockenstein_stop = lambda: None
        type(w)._kontakt_werte_ersetzen = type(w)._start_buch_initialisieren = lambda *_: None
        type(w)._notes_original_native_setup_defer_profile = lambda *_: True
        w.ansicht = SimpleNamespace(get_uri=lambda: "app://local", evaluate_javascript=self.evaluate)
        self.addCleanup(self.close)
        self.seq = 0

    def close(self):
        obj = getattr(self.window, "_ortssuche_bridge", None)
        if obj:
            self.window._ortssuche_stop(ende=True)
            obj.host._settings.shutdown(wait=True)
            obj.host._transport.shutdown(wait=True)
            process = obj.host._process
            if process:
                process.closed.result(3)

    def evaluate(self, script, *_):
        prefix = "window.MagnoliePlacesReply(JSON.parse("
        self.assertTrue(script.startswith(prefix) and script.endswith("));"))
        self.responses.append(json.loads(json.loads(script[len(prefix):-3])))

    def take(self):
        while not self.responses:
            self.loop.tick()
        return self.responses.pop(0)

    def open(self):
        self.scope["_ORTSSUCHE_PAKETIERT"] = True
        self.window._oeffnen_oder_sperren()
        ready = self.take()
        self.assertEqual(ready["event"], "ready")
        self.assertTrue(ready["online"])
        self.token, self.seq = ready["token"], 0
        self.obj = self.window._ortssuche_bridge

    def send(self, op, **args):
        self.seq += 1
        self.webkit(dict(cmd="places", token=self.token, seq=self.seq, op=op, **args))

    def webkit(self, message):
        raw = json.dumps(message, separators=(",", ":"))
        value = SimpleNamespace(is_array=lambda: False, to_string=lambda: raw)
        self.window.bei_nachricht(None, SimpleNamespace(get_js_value=lambda: value))

    def ask(self):
        self.send("read")
        self.assertIsNone(self.take()["value"])
        self.send("enable", revision=None)
        self.loop.tick()
        dialog = self.window._ortssuche_dialog
        self.assertTrue(dialog.visible)
        self.assertEqual(dialog.default, 0)
        return dialog

    def grant(self):
        self.open()
        dialog = self.ask()
        dialog.answer(True)
        state = self.take()["value"]
        self.assertTrue(state["enabled"])
        self.assertFalse(dialog.visible)
        return state

    def test_product_off_even_after_unlocked_start(self):
        self.assertIs(self.scope["_ORTSSUCHE_PAKETIERT"], False)
        self.window._oeffnen_oder_sperren()
        self.window.bei_nachricht('{"cmd":"places","op":"enable","enabled":true}')
        self.assertFalse(hasattr(self.window, "_ortssuche_bridge"))
        self.assertFalse(self.monitors or self.responses or list(self.root.iterdir()))
        self.assertTrue(self.loop.ready.empty())

    def test_only_current_unlocked_continuation_can_open(self):
        self.scope.update(_ORTSSUCHE_PAKETIERT=True, sperre_lesen=lambda: {},
                          sperre_pruefen=lambda _: (True, 0), daten_datei=lambda: str(self.root / "fake"),
                          daten_entschluesseln=lambda *a, **k: ("{}", None, None, None),
                          baum_ablagen_vorbereiten=lambda *a: {"dateien": {}})
        pending = []
        w = self.window
        w._daten_sperre = threading.Lock()
        w._baum_sperre = threading.Lock()
        type(w)._baum_migration_uebernehmen = lambda *_: None
        type(w)._kalender_reparatur_anbieten = lambda _, data, cont: pending.append(cont) or True
        type(w)._entsperrtes_buch_initialisieren = lambda *_: None
        (self.root / "fake").write_text('{"fassung":2}')
        w._entsperren("synthetic")
        self.assertFalse(self.monitors)
        w._bei_laden(w.ansicht, 1)
        w._bei_laden(w.ansicht, 2)
        pending.pop()({})
        self.assertFalse(self.monitors)
        w._entsperren("synthetic")
        pending.pop()({})
        self.assertEqual(self.take()["event"], "ready")
        self.assertFalse((self.root / "magnolie-organizer").exists())

    def test_password_refresh_only_in_current_unlocked_book(self):
        self.open()
        w = self.window
        type(w)._notes_original_native_setup_defer_profile = lambda *_: False
        for command in ("kennwort_setzen", "kennwort_entfernen"):
            for ok in (False, True):
                old = self.obj.token
                def password(*args, **kwargs):
                    self.assertIsNone(self.obj.token)
                    w.antwort("App.kennwortStand", {"ok": ok})
                setattr(w, "_" + command, password)
                scripts = []
                w.ansicht.evaluate_javascript = lambda script, *_: scripts.append(script)
                w.bei_nachricht(json.dumps({"cmd": command}))
                self.loop.tick()
                self.assertTrue(scripts[0].startswith("App.kennwortStand("))
                self.assertTrue(self.obj.token and self.obj.token != old)
                w.ansicht.evaluate_javascript = self.evaluate
                self.assertEqual(self.take()["token"], self.obj.token)
        w._kennwort_setzen = lambda *a, **k: w._ortssuche_stop()
        w.bei_nachricht('{"cmd":"kennwort_setzen"}')
        self.assertIsNone(self.obj.token)
        w._gesperrt = True
        w._kennwort_entfernen = lambda *a, **k: None
        w.bei_nachricht('{"cmd":"kennwort_entfernen"}')
        self.assertIsNone(self.obj.token)

    def test_abort_queued_confirmation(self):
        self.open()
        dialog = self.ask()
        self.send("abort", target=self.seq)
        dialog.answer(True)
        self.assertEqual(self.take()["seq"], self.seq)
        self.obj.host._settings.submit(lambda: None).result(2)
        self.assertFalse(self.obj.host._preferences.read().enabled)
        while not self.loop.ready.empty():
            self.loop.tick()
        self.assertFalse(self.responses)

    def test_revocation_overtakes_open_dialog(self):
        self.open()
        dialog = self.ask()
        self.send("revoke")
        self.loop.fire(150)
        self.assertFalse(dialog.visible)
        dialog.answer(True)
        off = self.take()
        self.assertEqual(off["seq"], self.seq)
        self.assertFalse(off["value"]["enabled"])

    def test_close_while_ordinary_saves_still_pending(self):
        self.open()
        dialog = self.ask()
        self.window._speicher_laeuft = True
        self.assertTrue(self.window._beenden_endgueltig())
        self.assertFalse(dialog.visible or self.monitors)
        self.obj.host._settings.shutdown(wait=True)
        self.assertFalse(self.obj.host._preferences.read().enabled)
        while not self.loop.ready.empty():
            self.loop.tick()
        self.assertFalse(self.responses)

    def test_bound_commands_and_native_dialog(self):
        self.open()
        self.assertFalse(list(self.root.iterdir()))
        msg = dict(cmd="places", op="read", token=self.token, seq=1)
        for invalid in [dict(token="0"*48), dict(seq=True), dict(seq=2), dict(url="bad"),
                        dict(op="execute"), dict(op="enable", revision=None, enabled=True),
                        dict(op="setRadius", revision="a"*96, radiusKm=True)]:
            self.window.bei_nachricht(json.dumps({**msg, **invalid}))
        self.window.bei_nachricht(json.dumps(msg)[:-1] + ',"seq":1}')
        self.window.bei_nachricht(json.dumps(msg) + " " * 1024)
        self.assertEqual(self.obj.seq, 0)
        self.ask().answer(False)
        self.assertIsNone(self.take()["value"])
        self.send("enable", revision=None)
        self.loop.tick()
        self.window._ortssuche_dialog.answer(True)
        value = self.take()["value"]
        self.send("setRadius", revision=value["revision"], radiusKm=50)
        self.assertEqual(self.take()["value"]["radiusKm"], 50)
        self.send("revoke")
        self.assertFalse(self.take()["value"]["enabled"])
        self.send("start")
        self.assertFalse(self.take()["ok"])

    def test_reload_and_stale_dialog(self):
        self.open()
        old = self.ask()
        self.window._bei_laden(self.window.ansicht, 1)
        self.assertFalse(old.visible)
        old.answer(True)
        self.assertFalse(self.monitors)
        self.obj.host._settings.submit(lambda: None).result(2)
        self.assertFalse(self.obj.host._preferences.read().enabled)
        self.loop.tick()
        self.assertFalse(self.responses)

    def test_drop_during_final_dispatch_and_profile_fence(self):
        self.open()
        old = self.token
        self.send("read")
        self.loop.tick()  # Future finished, JS dispatch is queued.
        self.window.bei_nachricht('{"cmd":"journal_wiederherstellen"}')
        self.loop.tick()
        self.assertFalse(self.responses or self.monitors)
        self.open()
        self.assertNotEqual(self.token, old)
        self.window.bei_nachricht(json.dumps(dict(cmd="places", op="read", token=old, seq=1)))
        self.assertEqual(self.obj.seq, 0)
        self.send("read")
        self.loop.tick()
        self.window._gesperrt = True
        self.loop.tick()
        self.assertFalse(self.responses)

    def test_trust_and_writer_failure(self):
        self.open()
        self.window._organizer_geladen = False
        self.window.bei_nachricht(json.dumps(dict(cmd="places", op="read", token=self.token, seq=1)))
        self.assertEqual(self.obj.seq, 0)
        self.window._organizer_geladen = True
        dialog = self.ask()
        self.window._ladefehler = "synthetic"
        self.window._ortssuche_ladefehler()
        dialog.answer(True)
        self.obj.host._settings.submit(lambda: None).result(2)
        self.assertFalse(self.obj.host._preferences.read().enabled)
        while not self.loop.ready.empty():
            self.loop.tick()
        self.assertFalse(self.responses or self.monitors)

    def local_process(self, mode="local"):
        self.grant()
        self.local, self.peer = socket.socketpair()
        self.addCleanup(self.local.close)
        self.addCleanup(self.peer.close)
        self.local.settimeout(3)

        def launch(sock):
            fd = self.peer.fileno()
            return subprocess.Popen([sys.executable, "-ISB", str(HERE / "test_places_process.py"),
                                    "--fixture", mode, str(fd)], stdin=sock, pass_fds=(fd,),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd="/", env={})

        with patch.object(places, "_spawn", launch):
            self.send("start")
            catalog = self.take()
        self.job = catalog["job"]
        self.assertEqual(catalog["value"]["release"], fixture.KEY[0])

    def respond(self, body, start=None, peer=None):
        peer = peer or self.local
        request = b""
        while b"\r\n\r\n" not in request:
            part = peer.recv(1024)
            self.assertTrue(part and len(request) < 4096)
            request += part
        if start is None:
            self.assertIn(b"GET /export/zip/DE.zip ", request)
            headers = "HTTP/1.1 200 OK\r\n"
        else:
            interval = f"{start}-{start+len(body)-1}"
            self.assertIn(f"Range: bytes={interval}".encode(), request)
            headers = (f"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes {interval}/{fixture.SIZE}\r\n"
                       f"ETag: {fixture.PIN.etag}\r\n")
        peer.sendall((headers + f"Content-Length: {len(body)}\r\n\r\n").encode() + body)

    def ack(self, packet, **changes):
        msg = {k: packet[k] for k in ("job", "token", "seq", "index", "receipt")}
        self.webkit(dict(cmd="places", op="ack", **{**msg, **changes}))

    def chunks(self, body, headers=None):
        received = bytearray()
        index = 0
        while True:
            packet = self.take()
            if headers:
                if index == 0:
                    self.assertEqual(packet["headers"], headers)
                else:
                    self.assertNotIn("headers", packet)
            self.assertEqual(packet["index"], index)
            self.assertEqual(packet["length"], len(body))
            part = base64.b64decode(packet["data"], validate=True)
            self.assertLessEqual(len(part), 192 * 1024)
            received.extend(part)
            self.ack(packet, receipt="bad")
            self.ack(packet, index=True)
            self.assertTrue(self.loop.ready.empty())
            self.ack(packet)
            self.ack(packet)  # replay
            index += 1
            if packet["last"]:
                break
        self.assertEqual(received, body)
        return index

    def packet(self, start, body):
        self.send("range", job=self.job, release=fixture.KEY[0], id=fixture.KEY[1],
                  start=start, end=start + len(body))
        self.respond(body, start)

    def test_table_two_footer_ranges_native_digest_and_data(self):
        self.local_process()
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as archive:
            archive.writestr("readme.txt", "https://creativecommons.org/licenses/by/4.0/")
            archive.writestr("DE.txt", fixture.TABLE)
        self.send("table", job=self.job)
        self.respond(raw.getvalue())
        self.chunks(fixture.TABLE)
        self.finish_ranges()

    def test_ranges_without_localities(self):
        self.local_process()
        self.finish_ranges()

    def finish_ranges(self):
        footer = fixture.footer()
        self.packet(fixture.SIZE - 8, footer[-8:])
        self.chunks(footer[-8:])
        self.packet(fixture.SIZE - len(footer), footer[:-8])
        self.assertEqual(self.chunks(footer[:-8]), 17)
        self.send("footer", job=self.job, release=fixture.KEY[0], id=fixture.KEY[1])
        self.assertIs(self.take()["value"], True)
        self.packet(4, b"abc")
        self.chunks(b"abc")
        self.send("stop", job=self.job)
        self.assertTrue(self.take()["ok"])
        self.assertIsNone(self.obj.host._process)

    def test_verified_group_crosses_chunk_boundary(self):
        self.local_process("batch")
        control = self.local

        def connection():
            msg, fds, _, _ = socket.recv_fds(control, 1, 1)
            self.assertEqual(msg, b"S")
            fd, = fds
            peer = socket.socket(fileno=fd)
            self.addCleanup(peer.close)
            peer.settimeout(3)
            return peer

        footer = fixture.footer()
        args = dict(job=self.job, release=fixture.KEY[0], id=fixture.KEY[1])
        self.send("range", **args, start=fixture.SIZE - 8, end=fixture.SIZE)
        self.local = connection()
        self.respond(footer[-8:], fixture.SIZE - 8)
        self.chunks(footer[-8:])
        self.packet(fixture.SIZE - len(footer), footer[:-8])
        self.chunks(footer[:-8])
        self.send("footer", **args)
        self.assertIs(self.take()["value"], True)
        spans = [[4, 100004], [200004, 300004]]
        self.send("ranges", **args, ranges=spans)
        peers = [self.local, connection()]
        if b"bytes=4-" not in peers[0].recv(4096, socket.MSG_PEEK):
            peers.reverse()
        self.respond(b"b" * 100000, spans[1][0], peers[1])
        self.respond(b"a" * 100000, spans[0][0], peers[0])
        headers = [[["Content-Range", f"bytes {a}-{b-1}/{fixture.SIZE}"],
                    ["Content-Length", str(b-a)]] for a, b in spans]
        self.assertEqual(self.chunks(b"a" * 100000 + b"b" * 100000, headers), 2)
        self.assertEqual(self.obj.job.requests, 252)
        self.assertEqual(self.obj.job.bytes, 64 * 1024**2 - len(footer) - 200000)
        self.send("ranges", **args, ranges=[[4, 7], [fixture.SIZE - len(footer), fixture.SIZE - 8]])
        self.assertFalse(self.take()["ok"])
        self.assertIsNone(self.obj.job)

    def test_group_before_verification(self):
        self.local_process()
        self.send("ranges", job=self.job, release=fixture.KEY[0], id=fixture.KEY[1], ranges=[[4, 7], [7, 9]])
        self.assertFalse(self.take()["ok"])
        self.assertIsNone(self.obj.job)

    def test_invalid_groups_never_dispatched(self):
        job = bridge._Ranges(SimpleNamespace(current=lambda: True, worker_ranges=self.fail))
        job.verified.add(fixture.KEY[1])
        for spans in ([[4, 5]], [[4, 7], [6, 8]], [[10, 11], [4, 5]], [[4, 7], [True, 9]],
                      [[4, 7], [8, 9 + 2 * 1024**2]], [[i, i + 1] for i in range(4, 9)]):
            with self.assertRaises(ValueError):
                job.request(dict(op="ranges", job=job.key, release=fixture.KEY[0], id=fixture.KEY[1], ranges=spans))
        self.assertEqual(job.requests, 256)

    def test_no_data_before_digest_or_wrong_job(self):
        self.local_process()
        self.window.bei_nachricht(json.dumps(dict(cmd="places", op="stop", job="0"*32,
                                                seq=self.seq+1, token=self.token)))
        self.assertTrue(self.obj.job.handle.current())
        self.send("range", job=self.job, release=fixture.KEY[0], id=fixture.KEY[1], start=4, end=7)
        self.assertFalse(self.take()["ok"])
        self.assertIsNone(self.obj.job)

    def test_ack_timeout_drops_bytes(self):
        self.local_process()
        self.packet(fixture.SIZE - 8, fixture.footer()[-8:])
        packet = self.take()
        self.loop.fire(5000)
        self.ack(packet)
        self.assertEqual(self.take()["code"], "TIMEOUT")
        self.assertIsNone(self.obj.stream)
        self.assertIsNone(self.obj.job)

    def test_bad_footer_never_unlocks_data(self):
        self.local_process()
        footer = fixture.footer()
        self.packet(fixture.SIZE - 8, footer[-8:])
        self.chunks(footer[-8:])
        wrong = b"x" + footer[1:-8]
        self.packet(fixture.SIZE - len(footer), wrong)
        self.chunks(wrong)
        self.window.bei_nachricht(json.dumps(dict(cmd="places", token=self.token, seq=self.seq+1,
                                                op="footer", job=self.job, id=fixture.KEY[1],
                                                release=fixture.KEY[0], footer="forbidden")))
        self.assertEqual(self.obj.seq, self.seq)
        self.send("footer", job=self.job, release=fixture.KEY[0], id=fixture.KEY[1])
        self.assertFalse(self.take()["ok"])
        self.assertIsNone(self.obj.job)

    def test_revoke_between_chunks(self):
        self.local_process()
        footer = fixture.footer()
        self.packet(fixture.SIZE - 8, footer[-8:])
        self.chunks(footer[-8:])
        self.packet(fixture.SIZE - len(footer), footer[:-8])
        first = self.take()
        self.ack(first)
        self.send("revoke")
        self.ack(first)
        self.assertFalse(self.take()["value"]["enabled"])
        self.assertIsNone(self.obj.stream)
        self.assertIsNone(self.obj.job)

    def test_single_live_job_and_overall_deadline(self):
        self.local_process()
        self.window.bei_nachricht(json.dumps(dict(cmd="places", op="start", seq=self.seq+1, token=self.token)))
        self.assertEqual(self.obj.seq, self.seq)
        self.loop.fire(60000)
        self.assertIsNone(self.obj.job)

    def test_offline_before_js_dispatch_discards_chunk(self):
        self.local_process()
        self.packet(fixture.SIZE - 8, fixture.footer()[-8:])
        self.loop.tick()
        self.online = False
        monitor = self.obj.session._monitor._monitor
        self.monitors["network-changed"](monitor)
        self.assertEqual(self.take()["code"], "OFFLINE")
        self.assertFalse(self.take()["online"])
        self.assertIsNone(self.obj.stream)


if __name__ == "__main__":
    unittest.main()
