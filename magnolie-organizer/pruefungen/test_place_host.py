"""Offline tests of the native Places host, using synthetic GTK and D-Bus peers."""
from concurrent.futures import Future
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

BIN = Path(__file__).resolve().parents[1] / "bin"
sys.path.insert(0, str(BIN))
try:
    import magnolie_place_host as native
    import magnolie_places as places
    import magnolie_timezone as zones
finally:
    sys.path.pop(0)


class Cancellable(threading.Event):
    cancel = threading.Event.set
    is_cancelled = threading.Event.is_set


class Bus:
    def __init__(self):
        self.started = threading.Event()
        self.stopped = threading.Event()
        self.blocked = False
        self.age = 0
        self.calls = []
        self.failure = None
        self.stops = []

    def call_sync(self, service, path, interface, method, args, reply, flags, timeout, cancel):
        assert threading.current_thread() is not threading.main_thread()
        self.calls.append(method)
        if method == "Stop":
            self.stops.append((path, flags, timeout, cancel))
            assert cancel is None
            self.stopped.set()
        if method == self.failure:
            raise OSError("private system error")
        if method == "Stop":
            return
        assert isinstance(cancel, Cancellable)
        if method == "Get":
            self.started.set()
            if self.blocked:
                assert cancel.wait(2)
                raise InterruptedError()
        result = {"GetClient": "/org/freedesktop/GeoClue2/Client/1",
                  "Get": "/org/freedesktop/GeoClue2/Location/1",
                  "GetAll": {"Latitude": 51, "Longitude": 14,
                             "Timestamp": (int(time.time()) - self.age, 0)}}.get(method)
        return SimpleNamespace(unpack=lambda: (result,))


class Monitor:
    def __init__(self):
        self.callbacks = {}
        self.online = False

    def connect(self, name, fn):
        self.callbacks[name] = fn
        return name

    def disconnect(self, name):
        del self.callbacks[name]

    def get_network_available(self):
        return self.online

    def get_connectivity(self):
        return "FULL"

    def send(self, value):
        self.online = value
        for fn in list(self.callbacks.values()):
            fn(self)


class HostTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.stub(patch.dict(os.environ, HOME=directory.name, XDG_CONFIG_HOME=directory.name))
        self.bus = Bus()
        self.monitor = Monitor()
        gio = SimpleNamespace(NetworkConnectivity=SimpleNamespace(FULL="FULL"),
                              Cancellable=Cancellable, BusType=SimpleNamespace(SYSTEM=1),
                              DBusCallFlags=SimpleNamespace(NONE=0, NO_AUTO_START=1),
                              bus_get_sync=lambda kind, cancel: self.bus)
        glib = SimpleNamespace(Variant=lambda t, v: v, VariantType=SimpleNamespace(new=str))
        self.stub(patch.dict(sys.modules, {"gi.repository": SimpleNamespace(Gio=gio, GLib=glib)}))
        # Exercise only the actual passive monitor class, never initialize GTK.
        source = (BIN / "magnolie-organizer").read_text()
        scope = {"Gio": gio}
        exec(source[source.index("class OrtssucheNetz:"):source.index("class Fenster(_FENSTER_BASIS)")], scope)
        self.events = queue.Queue()
        self.answers = []
        self.answer = True
        self.host = native.PlaceHost(dispatch=self.events.put, confirm=self.confirm,
                                     network=lambda cb: scope["OrtssucheNetz"](cb, self.monitor))
        self.addCleanup(self.shutdown)
        self.s = self.host.unlock()

    def stub(self, stub):
        stub.start()
        self.addCleanup(stub.stop)

    def shutdown(self):
        self.host.close()
        self.host._settings.shutdown(wait=True)
        self.host._transport.shutdown(wait=True)
        process = self.host._process
        if process:
            process.closed.result(2)

    def confirm(self, state, current):
        self.assertIs(threading.current_thread(), threading.main_thread())
        self.assertTrue(current())
        self.answers.append(state)
        return self.answer

    def grant(self):
        self.assertIsNone(self.s.read().result(2))
        future = self.s.enable(None)
        self.assertFalse(self.events.get(timeout=2)())
        state = future.result(2)
        self.assertTrue(state["enabled"])
        self.assertEqual(len(self.answers), 1)
        return state

    def test_offline_activation_cold_start_and_radius(self):
        self.assertFalse(self.s.online)
        self.assertFalse(list(self.root.iterdir()))
        state = self.grant()
        self.assertEqual(set(state), {"enabled", "radiusKm", "revision"})
        with self.assertRaises(InterruptedError):
            self.s.search()
        with self.assertRaises(InterruptedError):
            self.s.locate()
        changed = self.s.set_radius(state["revision"], 25).result(2)
        self.assertEqual(changed["radiusKm"], 25)
        self.assertNotEqual(state["revision"], changed["revision"])
        with self.assertRaises(native.PlaceSettingsChanged):
            self.s.set_radius(state["revision"], 5).result(2)
        with self.assertRaises(ValueError):
            self.s.set_radius(changed["revision"], True)
        with self.assertRaises(RuntimeError):
            self.s.set_radius(changed["revision"], 7).result(2)
        self.host.lock()
        self.assertFalse(self.monitor.callbacks)
        with self.assertRaises(InterruptedError):
            self.s.read()
        second = self.host.unlock()
        self.assertEqual(second.read().result(2), changed)
        self.monitor.send(True)
        self.assertFalse(self.bus.calls)
        self.assertEqual(len(self.answers), 1)
        self.assertTrue(self.events.empty())

    def test_denial_and_explicit_retry(self):
        self.s.read().result(2)
        self.answer = False
        denied = self.s.enable(None)
        self.events.get(timeout=2)()
        self.assertIsNone(denied.result(2))
        self.answer = True
        retry = self.s.enable(None)
        self.events.get(timeout=2)()
        self.assertTrue(retry.result(2)["enabled"])
        self.assertEqual(len(self.answers), 2)

    def test_abort_before_gtk_and_worker_completion(self):
        self.s.read().result(2)
        future = self.s.enable(None)
        show = self.events.get(timeout=2)
        thread = queue.Queue()
        future.add_done_callback(lambda _: thread.put(threading.current_thread()))
        future.abort()
        with self.assertRaises(InterruptedError):
            future.result(2)
        self.assertIsNot(thread.get(timeout=2), threading.current_thread())
        show()
        self.assertFalse(self.answers)
        self.assertFalse(self.s.read().result(2)["enabled"])

    def test_revoke_overtakes_open_confirmation(self):
        self.s.read().result(2)
        grant = self.s.enable(None)
        show = self.events.get(timeout=2)
        with self.assertRaises(RuntimeError):
            self.s.read()
        revoke = self.s.revoke()
        show()
        with self.assertRaises(InterruptedError):
            grant.result(2)
        self.assertFalse(revoke.result(2)["enabled"])
        self.assertFalse(self.answers)
        self.assertFalse(native.PlacePreferences().read().enabled)

    def test_lock_inside_native_confirmation(self):
        self.s.read().result(2)
        self.host._confirm = lambda state, current: self.host.lock() or True
        reply = self.s.enable(None)
        self.events.get(timeout=2)()
        with self.assertRaises(InterruptedError):
            reply.result(2)
        self.assertFalse(native.PlacePreferences().read().enabled)

    def test_abort_after_confirmation_before_replace(self):
        state = native.PlacePreferences().prepare()
        self.s.read().result(2)
        sync = os.fsync
        entered, release = threading.Event(), threading.Event()

        def slow(fd):
            sync(fd)
            entered.set()
            release.wait(2)

        with patch("os.fsync", slow):
            reply = self.s.enable(state.revision)
            self.events.get(timeout=2)()
            self.assertTrue(entered.wait(2))
            reply.abort()
            release.set()
            with self.assertRaises(InterruptedError):
                reply.result(2)
        self.assertEqual(native.PlacePreferences().read(), state)

    def test_close_cannot_cancel_accepted_revoke(self):
        self.grant()
        entered, release = threading.Event(), threading.Event()
        revoke = self.host._preferences.revoke

        def slow():
            entered.set()
            release.wait(2)
            return revoke()

        with patch.object(self.host._preferences, "revoke", slow):
            reply = self.s.revoke()
            self.assertTrue(entered.wait(2))
            self.assertIs(reply, self.s.revoke())
            reply.abort()
            self.host.close()
            release.set()
            with self.assertRaises(InterruptedError):
                reply.result(2)
        self.assertFalse(reply.current())
        self.assertFalse(native.PlacePreferences().read().enabled)

    def test_old_monitor_and_delayed_delivery_after_new_unlock(self):
        self.grant()
        self.monitor.send(True)
        previous = next(iter(self.monitor.callbacks.values()))
        fix = self.s.locate()
        fix.result(2)
        other = self.host.unlock()
        self.assertFalse(fix.current())
        self.assertTrue(other.online)
        self.monitor.online = False
        previous(self.monitor)
        self.assertTrue(other.online)
        with self.assertRaises(InterruptedError):
            self.s.revoke()

    def test_stale_first_use_and_bad_file(self):
        self.s.read().result(2)
        native.PlacePreferences().revoke()
        with self.assertRaises(native.PlaceSettingsChanged):
            self.s.enable(None).result(2)
        self.assertTrue(self.events.empty())
        (self.root / "magnolie-organizer" / "places.json").write_bytes(b"bad")
        with self.assertRaises(RuntimeError):
            self.s.read().result(2)

    def test_bound_local_catalog_and_invalidated_delivery(self):
        self.grant()
        self.monitor.send(True)
        handle = self.s.search()
        with self.assertRaises(RuntimeError):
            self.s.search()
        with self.assertRaises(RuntimeError):
            self.s.locate()
        reply = handle.catalog()
        self.assertEqual(reply.result(3)["release"], places._RELEASE)
        self.assertTrue(reply.current())
        self.monitor.send(False)
        self.assertFalse(reply.current())
        handle.stop().result(2)
        self.monitor.send(True)
        with self.assertRaises(InterruptedError):
            handle.catalog()
        self.assertIsNone(self.host._process)
        self.assertFalse(self.bus.calls)

    def test_external_revision_before_transport(self):
        self.grant()
        self.monitor.send(True)
        native.PlacePreferences().revoke()
        with patch.object(places, "_spawn") as spawn:
            handle = self.s.search()
            with self.assertRaises(InterruptedError):
                handle.catalog().result(2)
            handle.stop().result(2)
            spawn.assert_not_called()

    def test_blocked_transport_revoke_and_reap(self):
        self.grant()
        self.monitor.send(True)
        local, peer = socket.socketpair()
        fixture = Path(__file__).with_name("test_places_process.py").resolve()
        processes = []

        def launch(sock):
            fd = peer.fileno()
            proc = subprocess.Popen([sys.executable, "-ISB", str(fixture), "--fixture", "dns", str(fd)],
                                    pass_fds=(fd,), stdin=sock, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env={}, cwd="/")
            processes.append(proc)
            return proc

        with local, peer, patch.object(places, "_spawn", launch):
            local.settimeout(3)
            handle = self.s.search()
            old = handle.catalog()
            old.result(3)
            pending = handle.worker_range(places._RELEASE, "00010", 4, 7)
            old.abort()
            self.assertFalse(old.current())
            self.assertTrue(handle.current())
            self.assertEqual(local.recv(1), b"D")
            with self.assertRaises(RuntimeError):
                handle.german_localities()
            off = self.s.revoke()
            self.assertFalse(handle.current())
            with self.assertRaises(InterruptedError):
                pending.result(1)
            handle.stop().result(1)
            self.assertFalse(off.result(2)["enabled"])
            self.assertIsNotNone(processes[0].returncode)
            with self.assertRaises(InterruptedError):
                handle.verify_footer(places._RELEASE, "00010", b"")

    def test_group_requires_verified_file_and_disjoint_data(self):
        self.grant()
        self.monitor.send(True)
        key = places._RELEASE, "00010"
        spans = [(4, 7), (8, 10)]
        boundary = places._PARTS[10].size - places._PINS[key[1]].footer_bytes
        with patch.object(native, "PlaceProcess") as factory:
            process = factory.return_value
            process.closed = Future()
            process.verify_footer.return_value.result.return_value = True
            process.worker_ranges.return_value.result.return_value = [b"a", b"b"]
            handle = self.s.search()
            with self.assertRaises(InterruptedError):
                handle.worker_ranges(*key, spans).result(2)
            process.worker_ranges.assert_not_called()
            process.closed.set_result(None)
            process.closed = Future()
            handle = self.s.search()
            self.assertIs(handle.verify_parts(*key, b"meta", b"tail").result(2), True)
            process.verify_footer.assert_called_once_with(*key, b"metatail")
            for bad in (spans[::-1], spans[:1], [(4, 7), (6, 8)], [(4, 7), (boundary, boundary + 1)],
                        [(4 + i, 5 + i) for i in range(5)]):
                with self.assertRaises(ValueError):
                    handle.worker_ranges(*key, bad)
            self.assertEqual(handle.worker_ranges(*key, spans).result(2), [b"a", b"b"])
            process.worker_ranges.assert_called_once_with(*key, spans)
            with self.assertRaises(InterruptedError):
                handle.worker_ranges(key[0], "00011", spans).result(2)
            process.worker_ranges.assert_called_once()
            process.closed.set_result(None)

    def test_fix_age_and_coordinate_boundaries(self):
        point = {"latitude": 0, "longitude": 0, "captured_ms": 880000}
        with patch.object(zones, "geoclue_location", return_value=point):
            self.assertEqual(zones.place_search_location(now_ms=1000000), {"lat": 0, "lon": 0})
            for stamp in (879999, 1000001, 0, True, 900000.0, None):
                point["captured_ms"] = stamp
                with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "stale_place_location"):
                    zones.place_search_location(now_ms=1000000)
            point["captured_ms"] = 1000000
            for lat, lon in ((True, 0), (91, 0), (0, -181), (float("nan"), 0), (0, float("inf"))):
                point.update(latitude=lat, longitude=lon)
                with self.assertRaises(ValueError):
                    zones.place_search_location(now_ms=1000000)

    def test_system_errors_do_not_retry_or_fall_back(self):
        self.grant()
        self.monitor.send(True)
        with patch.object(zones, "from_ip") as ip, patch.object(zones, "phone_request") as phone, \
                patch.object(zones, "from_coordinates") as lookup:
            for method in ("GetClient", "Start", "GetAll"):
                self.bus.calls.clear()
                self.bus.stops.clear()
                self.bus.failure = method
                with self.subTest(method=method), self.assertRaisesRegex(RuntimeError, "^places_failed$"):
                    self.s.locate().result(2)
                self.assertEqual(self.bus.calls.count("GetClient"), 1)
                self.assertEqual(self.bus.calls.count(method), 1)
                self.assertEqual(self.bus.stops, [] if method == "GetClient" else
                                 [("/org/freedesktop/GeoClue2/Client/1", 1, 300, None)])
            ip.assert_not_called()
            phone.assert_not_called()
            lookup.assert_not_called()

    def test_explicit_fix_only(self):
        self.grant()
        self.monitor.send(True)
        self.assertFalse(self.bus.calls)
        fix = self.s.locate()
        self.assertEqual(fix.result(2), {"lat": 51, "lon": 14})
        self.assertEqual(self.bus.calls.count("Start"), 1)
        self.assertTrue(self.bus.stopped.is_set())
        self.bus.age = 180
        with self.assertRaises(RuntimeError):
            self.s.locate().result(2)
        self.assertFalse(fix.current())

    def blocked_location(self, interrupt):
        self.grant()
        self.monitor.send(True)
        reply = self.s.locate()
        self.assertTrue(self.bus.started.wait(2))
        with self.assertRaises(RuntimeError):
            self.s.locate()
        interrupt(reply)
        with self.assertRaises(InterruptedError):
            reply.result(1)
        self.assertTrue(self.bus.stopped.is_set())
        self.assertEqual(self.bus.stops, [("/org/freedesktop/GeoClue2/Client/1", 1, 300, None)])
        self.assertFalse(reply.current())
        self.monitor.send(True)
        self.assertEqual(self.bus.calls.count("Start"), 1)

    def test_offline_cancels_fix(self):
        self.bus.blocked = True
        self.blocked_location(lambda _: self.monitor.send(False))

    def test_close_cancels_fix(self):
        self.bus.blocked = True
        self.blocked_location(lambda _: self.host.close())

    def test_external_revoke_cancels_fix(self):
        self.bus.blocked = True
        self.blocked_location(lambda _: native.PlacePreferences().revoke())

    def test_abort_fix(self):
        self.bus.blocked = True
        self.blocked_location(lambda reply: reply.abort())

    def test_lock_cancels_fix_even_when_stop_fails(self):
        self.bus.blocked = True
        self.bus.failure = "Stop"
        self.blocked_location(lambda _: self.host.lock())


if __name__ == "__main__":
    unittest.main()
