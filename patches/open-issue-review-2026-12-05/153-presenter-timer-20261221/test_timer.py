"""Run on an isolated real GLib default main context (C ABI test adapter).
No GTK display, product IPC or physical device needed for these timer tests.
"""
import ctypes as C
import time
import threading
import unittest
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
for path in (HERE.parent / "153-presenter-overlay-20261221",
             HERE.parent / "153-presenter-model-20261221",
             HERE.parents[2] / "magnolie-organizer" / "bin"):
    sys.path.append(str(path))
from presenter_overlay import RendererSession
from magnolie_kde_presenter import PresenterTarget
from presenter_timer import PresenterTimer


class GLibAdapter:
    def __init__(self):
        self.lib = C.CDLL('libglib-2.0.so.0')
        self.cb_type = C.CFUNCTYPE(C.c_int, C.c_void_p)
        self.lib.g_timeout_add.argtypes = [C.c_uint, self.cb_type, C.c_void_p]
        self.lib.g_timeout_add.restype = C.c_uint
        self.lib.g_source_remove.argtypes = [C.c_uint]
        self.lib.g_source_remove.restype = C.c_int
        self.lib.g_main_context_iteration.argtypes = [C.c_void_p, C.c_int]
        self.lib.g_main_context_iteration.restype = C.c_int
        self.lib.g_main_context_find_source_by_id.argtypes = [C.c_void_p, C.c_uint]
        self.lib.g_main_context_find_source_by_id.restype = C.c_void_p
        self.callbacks = []  # keep C callbacks alive through dispatch
        self.last = None

    def timeout_add(self, interval, callback, record):
        cb = self.cb_type(lambda _: int(callback(record)))
        self.callbacks.append(cb)
        self.last = self.lib.g_timeout_add(interval, cb, None)
        return self.last

    def source_remove(self, source):
        return bool(self.lib.g_source_remove(source))

    def exists(self, source):
        return bool(self.lib.g_main_context_find_source_by_id(None, source))

    def pump(self, predicate, timeout=1.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.lib.g_main_context_iteration(None, 0)
            if predicate():
                return True
            time.sleep(.002)
        return False


class Session:
    def __init__(self, owner):
        self.owner = owner
        self.closed = False
        self.calls = 0
        self.closes = 0
        self.allowed = True
        self.fail = False
        self.thread = None

    def tick(self, owner):
        assert owner is self.owner and not self.closed
        self.calls += 1
        self.thread = threading.get_ident()
        if self.fail:
            raise RuntimeError('synthetic renderer failure')
        return self.allowed

    def close(self, owner):
        assert owner is self.owner
        if not self.closed:
            self.closes += 1
            self.closed = True


class TimerTests(unittest.TestCase):
    def setUp(self):
        self.g = GLibAdapter()
        self.t = PresenterTimer(self.g, 10)
        self.owner = object()
        self.s = Session(self.owner)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        if self.t._active is not None:
            self.t.stop(*self.t._active[:2])

    def start(self):
        self.t.start(self.owner, self.s)
        return self.g.last

    def test_automatic_gui_thread_ticks(self):
        source = self.start()
        self.assertTrue(self.g.pump(lambda: self.s.calls >= 2))
        self.assertEqual(self.s.thread, threading.get_ident())
        self.assertTrue(self.g.exists(source))

    def test_permission_loss_without_new_packet(self):
        source = self.start()
        self.assertTrue(self.g.pump(lambda: self.s.calls == 1))
        self.s.allowed = False
        self.assertTrue(self.g.pump(lambda: self.s.closed))
        self.assertFalse(self.g.exists(source))
        self.assertEqual(self.s.closes, 1)

    def test_stop_synchronous_and_foreign_stop_ignored(self):
        source = self.start()
        self.assertFalse(self.t.stop(object(), self.s))
        self.assertTrue(self.g.exists(source))
        self.assertTrue(self.t.stop(self.owner, self.s))
        self.assertTrue(self.s.closed)
        self.assertFalse(self.g.exists(source))
        self.assertFalse(self.t.stop(self.owner, self.s))

    def test_old_callback_does_not_close_replacement_even_same_owner(self):
        self.start()
        old = self.t._active
        self.t.stop(self.owner, self.s)
        fresh = Session(self.owner)
        self.t.start(self.owner, fresh)
        self.assertFalse(self.t._tick(old))
        self.assertFalse(self.t.stop(self.owner, self.s))
        self.assertFalse(fresh.closed)
        self.assertTrue(self.g.pump(lambda: fresh.calls >= 1))

    def test_tick_exception_removes_source(self):
        source = self.start()
        self.s.fail = True
        self.assertTrue(self.g.pump(lambda: self.s.closed))
        self.assertFalse(self.g.exists(source))
        self.assertEqual(self.s.closes, 1)

    def test_duplicate_start_does_not_replace(self):
        source = self.start()
        with self.assertRaises(RuntimeError):
            self.t.start(self.owner, Session(self.owner))
        self.assertTrue(self.g.exists(source))
        self.assertFalse(self.s.closed)

    def test_wrong_owner_and_closed_session_rejected(self):
        with self.assertRaises(ValueError):
            self.t.start(object(), self.s)
        self.s.close(self.owner)
        with self.assertRaises(ValueError):
            self.start()
        self.assertIsNone(self.g.last)

    def test_foreign_thread_cannot_stop(self):
        source = self.start()
        errors = []
        def stop():
            try:
                self.t.stop(self.owner, self.s)
            except RuntimeError as err:
                errors.append(str(err))
        worker = threading.Thread(target=stop)
        worker.start(); worker.join()
        self.assertEqual(errors, ['presenter_gui_thread_required'])
        self.assertTrue(self.g.exists(source))
        self.assertFalse(self.s.closed)

    def test_registration_failure_closes(self):
        self.g.timeout_add = lambda *args: 0
        with self.assertRaises(RuntimeError):
            self.start()
        self.assertTrue(self.s.closed)
        self.assertIsNone(self.t._active)

    def test_remove_failure_still_closes_and_old_callback_invalid(self):
        source = self.start()
        old = self.t._active
        remove = self.g.source_remove
        def fail(_):
            raise RuntimeError('synthetic removal failure')
        self.g.source_remove = fail
        with self.assertRaises(RuntimeError):
            self.t.stop(self.owner, self.s)
        self.assertTrue(self.s.closed)
        self.assertFalse(self.t._tick(old))
        self.assertTrue(self.g.pump(lambda: not self.g.exists(source)))
        self.g.source_remove = remove


class Overlay:
    def __init__(self):
        self.visible = False
        self.closed = False
    def available(self):
        return not self.closed
    def show(self, x, y):
        self.visible = True
        return True
    def hide(self):
        self.visible = False
    def close(self):
        self.visible = False
        self.closed = True


class RendererContractTests(unittest.TestCase):
    def setUp(self):
        self.g = GLibAdapter()
        self.timer = PresenterTimer(self.g, 10)
        self.owner = object()
        self.permission = True
        self.model = PresenterTarget()
        permitted = lambda: self.permission
        self.model.arm(self.owner, permitted, 1.0)
        self.overlay = Overlay()
        self.session = RendererSession(self.owner, self.model, permitted,
                                       lambda: (0, 0, 640, 480), self.overlay)
        self.timer.start(self.owner, self.session)
        self.addCleanup(self.timer.stop, self.owner, self.session)

    def test_idle_deadline_hides_and_next_packet_restores(self):
        self.assertTrue(self.model.accept(self.owner, {'dx': .1, 'dy': 0}))
        self.assertTrue(self.g.pump(lambda: self.overlay.visible))
        self.assertTrue(self.g.pump(lambda: not self.overlay.visible))
        self.assertFalse(self.session.closed)
        self.assertTrue(self.g.exists(self.g.last))
        self.assertTrue(self.model.accept(self.owner, {'dx': 0, 'dy': .1}))
        self.assertTrue(self.g.pump(lambda: self.overlay.visible))

    def test_revocation_disarms_and_late_packet_cannot_show(self):
        self.assertTrue(self.model.accept(self.owner, {'dx': .1, 'dy': 0}))
        self.assertTrue(self.g.pump(lambda: self.overlay.visible))
        self.permission = False
        self.assertTrue(self.g.pump(lambda: self.session.closed))
        self.assertFalse(self.overlay.visible)
        self.assertFalse(self.g.exists(self.g.last))
        self.permission = True
        self.assertFalse(self.model.accept(self.owner, {'dx': .1, 'dy': 0}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
