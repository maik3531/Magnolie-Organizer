"""GUI-thread timer for a single RendererSession; no IPC or capability registration.

Pass gi.repository.GLib in a GTK application. Start/stop must run on the GUI
thread, including lock, disconnect, and shutdown handlers. The owner is the
same in-process identity used by RendererSession, not a peer-supplied string.
"""
import logging
import threading


class PresenterTimer:
    def __init__(self, glib, interval_ms=25):
        if type(interval_ms) is not int or not 1 <= interval_ms <= 100:
            raise ValueError('presenter_timer_interval_invalid')
        self._glib = glib
        self._interval = interval_ms
        self._thread = threading.get_ident()
        self._active = None

    def _require_thread(self):
        if threading.get_ident() != self._thread:
            raise RuntimeError('presenter_gui_thread_required')

    def start(self, owner, session):
        self._require_thread()
        if owner is None or session.owner is not owner or session.closed:
            raise ValueError('presenter_session_invalid')
        if self._active is not None:
            raise RuntimeError('presenter_session_already_active')
        # A distinct record, even if a caller reuses the same owner object.
        record = [owner, session, None]
        self._active = record
        try:
            source = self._glib.timeout_add(self._interval, self._tick, record)
            if type(source) is not int or source <= 0:
                raise RuntimeError('presenter_timer_unavailable')
            record[2] = source
        except BaseException:
            self._active = None
            session.close(owner)
            raise

    def _tick(self, record):
        self._require_thread()
        if self._active is not record:
            return False
        owner, session, _ = record
        try:
            keep = session.tick(owner) is True
        except Exception:
            keep = False
        if self._active is not record:
            return False
        if not keep:
            # Returning False removes this currently dispatched GLib source.
            self._active = None
            try:
                session.close(owner)
            except Exception:
                logging.getLogger(__name__).exception('presenter cleanup failed')
            return False
        return True

    def stop(self, owner, session):
        self._require_thread()
        record = self._active
        if record is None or record[0] is not owner or record[1] is not session:
            return False
        self._active = None  # invalidate before callbacks or cleanup
        try:
            if record[2] is not None:
                self._glib.source_remove(record[2])
        finally:
            record[1].close(owner)
        return True
