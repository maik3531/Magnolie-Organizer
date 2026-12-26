"""Native Linux Places capabilities. Only the trusted window owns these objects."""
from concurrent.futures import Future, ThreadPoolExecutor
import threading
import time

from magnolie_place_preferences import PlacePreferences, PlaceSettingsChanged
from magnolie_places import PlaceProcess, _PARTS, _PINS, _group
from magnolie_timezone import place_search_location


def _check(ok):
    if not ok:
        raise InterruptedError("places_inactive")


def _free(ok):
    if not ok:
        raise RuntimeError("places_busy")


class _Reply(Future):
    """Cancellation requests never run Future callbacks on the GTK thread."""

    def __init__(self, current, abort):
        super().__init__()
        self.set_running_or_notify_cancel()
        self.current = current
        self.abort = abort


def _finish(reply, operation, release):
    error = None
    try:
        value = operation()
    except InterruptedError:
        error = InterruptedError("places_inactive")
    except PlaceSettingsChanged:
        error = PlaceSettingsChanged("places_revision_changed")
    except TimeoutError:
        error = TimeoutError("places_timeout")
    except Exception:
        error = RuntimeError("places_failed")
    release()
    if error is None and not reply.current():
        error = InterruptedError("places_inactive")
    if error is None:
        reply.set_result(value)
    else:
        reply.set_exception(error)


class PlaceHost:
    """One per window. Lifecycle and request admission belong to the GTK thread."""

    def __init__(self, *, dispatch, confirm, network, connectivity=None):
        self._dispatch = dispatch
        self._confirm = confirm
        self._network = network
        self._connectivity = connectivity
        self._gate = threading.RLock()
        self._session = self._pending = self._revoking = self._data = None
        self._process = self._dialog = None
        self._closed = False
        self._preferences = PlacePreferences(confirm_enable=self._ask)
        self._settings = ThreadPoolExecutor(1, thread_name_prefix="places-settings")
        self._transport = ThreadPoolExecutor(1, thread_name_prefix="places-data")

    def unlock(self):
        _check(not self._closed)
        self.lock()
        session = self._session = PlaceSession(self)
        try:
            session._monitor = self._network(session._status)
        except Exception:
            self.lock()
            raise
        return session

    def lock(self):
        with self._gate:
            old, self._session = self._session, None
            if old:
                old.stop()
                old._online = False
        if old and old._monitor:
            old._monitor.stop()

    def close(self):
        self._closed = True
        self.lock()
        # Already accepted revocations must finish even after window destruction.
        self._settings.shutdown(wait=False)
        self._transport.shutdown(wait=False)

    def _ask(self, state):
        # Called by PlacePreferences.enable, outside its directory lock.
        with self._gate:
            reply = self._pending
            _check(reply and reply.current())
            _free(self._dialog is None)
            self._dialog = reply
        done = threading.Event()
        deadline = time.monotonic() + 60
        answer = None

        def valid():
            return reply.current() and time.monotonic() < deadline

        def finish(value):
            nonlocal answer
            answer = value
            with self._gate:
                self._dialog = None
            done.set()

        def answered(future):
            try:
                value = future.result()
            except Exception:
                value = None
            finish(value)

        def show():
            try:
                value = self._confirm(state, valid) if valid() else None
                if isinstance(value, Future):
                    value.add_done_callback(answered)
                else:
                    finish(value)
            except Exception:
                finish(None)
            return False

        try:
            self._dispatch(show)
        except Exception:
            with self._gate:
                self._dialog = None
            raise
        while not done.wait(.04):
            _check(valid())
        _check(valid())
        if answer is False:
            raise _Declined()
        return answer is True


class _Declined(Exception):
    pass


class PlaceSession:
    """Opaque native capability for one unlocked session; never deserialize it."""

    def __init__(self, host):
        self._host = host
        self._invalid = threading.Event()
        self._monitor = self._state = self._pref = self._job = None
        self._online = False
        self._first = False

    @property
    def online(self):
        return self._online and self._host._session is self and not self._invalid.is_set()

    def invalidate(self):
        """Stop on a writer failure before GTK can disconnect the monitor."""
        self._invalid.set()
        self.stop()

    def _status(self, online):
        host = self._host
        with host._gate:
            if host._session is not self or self._invalid.is_set():
                return
            self._online = online is True
            if not self._online:
                self.stop()
        if host._connectivity:
            host._connectivity(self, self._online)

    def read(self):
        return self._submit("read")

    def enable(self, revision):
        if revision is not None and (type(revision) is not str or len(revision) != 96):
            raise ValueError("invalid_places_revision")
        return self._submit("enable", revision)

    def set_radius(self, revision, radius_km):
        if (type(revision) is not str or len(revision) != 96 or
                type(radius_km) is not int or not 1 <= radius_km <= 100):
            raise ValueError("invalid_places_settings")
        return self._submit("radius", revision, radius_km)

    def revoke(self):
        return self._submit("revoke")

    def _submit(self, kind, revision=None, radius=None):
        host = self._host
        store = host._preferences
        revoke = kind == "revoke"
        cancelled = threading.Event()

        def current():
            return (host._session is self and self._pref is reply and
                    not self._invalid.is_set() and not cancelled.is_set())

        def release():
            with host._gate:
                if revoke:
                    host._revoking = None
                else:
                    host._pending = None

        def execute():
            if revoke:
                state = store.revoke()
            else:
                _check(current())
                if kind == "read":
                    state = store.read_checked()
                else:
                    state = self._state
                    if state is None or not (
                            (kind == "enable" and self._first and revision is None) or
                            (type(revision) is str and revision and revision == state.revision)):
                        raise PlaceSettingsChanged()
                    if kind == "radius":
                        state = store.set_radius(revision, radius, valid=current)
                    else:
                        if not state.revision:
                            state = store.prepare(missing_only=True)
                            with host._gate:
                                _check(current())
                                self._state = state
                        try:
                            state = store.enable(state.revision, valid=current)
                        except _Declined:
                            return None
            with host._gate:
                _check(current())
                self._state = state
                self._first = not state.revision
            if not state.revision:
                return None
            return {"enabled": state.enabled, "radiusKm": state.radius_km, "revision": state.revision}

        with host._gate:
            _check(host._session is self and not self._invalid.is_set())
            if revoke and host._revoking:
                _free(host._revoking is self._pref)
                return host._revoking
            _free(revoke or not (host._pending or host._revoking))
            self.stop()
            reply = self._pref = _Reply(current, (lambda: None) if revoke else cancelled.set)
            if revoke:
                store.block()
                host._revoking = reply
            else:
                host._pending = reply
            if kind in ("read", "revoke"):
                self._state = None
            host._settings.submit(_finish, reply, execute, release)
            return reply

    def stop(self):
        """Immediately invalidate current operations and queued GTK deliveries."""
        with self._host._gate:
            job, self._job = self._job, None
            if job:
                job.stop()

    def _begin(self):
        host = self._host
        _check(self.online and self._state and self._state.enabled)
        _free(not (host._pending or host._revoking or host._data or host._process))
        self._job = _Job(self, self._state.revision)
        return self._job

    def search(self):
        """Return a private transport handle, never a renderer-selectable process."""
        with self._host._gate:
            job = self._begin()
            proc = job.process = self._host._process = PlaceProcess(job.active)
            proc.closed.add_done_callback(job.reaped)
            return PlaceSearch(job)

    def locate(self):
        with self._host._gate:
            job = self._begin()
            return job.run(job.location)


class _Job:
    def __init__(self, session, revision):
        self.session = session
        self.host = session._host
        self.revision = revision
        self.process = self.cancel = None
        self.stopped = threading.Event()
        self._ticket = None

    def current(self):
        state = self.session._state
        return (not self.stopped.is_set() and self.session._job is self and
                self.session.online and state is not None and state.revision == self.revision)

    def active(self):
        return self.current() and self.host._preferences.active(self.revision) and self.current()

    def stop(self):
        with self.host._gate:
            self.stopped.set()
            if self.cancel is not None:
                self.cancel.cancel()
            if self.process:
                return self.process.stop()

    def reaped(self, _):
        with self.host._gate:
            self.stopped.set()
            self.host._process = None

    def run(self, action):
        ticket = object()

        def current():
            return self._ticket is ticket and self.current()

        def abort():
            with self.host._gate:
                if self._ticket is ticket:
                    self.stop()

        def execute():
            try:
                _check(self.active())
                result = action()
                _check(self.active())
                return result
            except Exception:
                self.stop()
                raise

        def release():
            with self.host._gate:
                self.host._data = None

        with self.host._gate:
            _check(self.current())
            _free(not self.host._data)
            self._ticket = ticket
            reply = self.host._data = _Reply(current, abort)
            self.host._transport.submit(_finish, reply, execute, release)
            return reply

    def location(self):
        from gi.repository import Gio
        with self.host._gate:
            _check(self.current())
            self.cancel = Gio.Cancellable()
        done = threading.Event()
        deadline = time.monotonic() + 3

        def watch():
            while not done.wait(.04):
                if time.monotonic() >= deadline or not self.active():
                    self.stop()
                    return

        watcher = threading.Thread(target=watch, name="places-location")
        watcher.start()
        try:
            _check(self.active())
            result = place_search_location(cancellable=self.cancel)
            _check(time.monotonic() < deadline)
            return result
        finally:
            done.set()
            watcher.join()
            with self.host._gate:
                self.cancel = None


def _data_ranges(release, identifier, ranges):
    if type(ranges) not in (list, tuple) or not 2 <= len(ranges) <= 4:
        raise ValueError("invalid_places_group")
    spans, _ = _group(release, identifier, ranges)
    boundary = _PARTS[int(identifier)].size - _PINS[identifier].footer_bytes
    if spans != sorted(spans) or spans[-1][1] > boundary:
        raise ValueError("invalid_places_group")
    return spans


class PlaceSearch:
    def __init__(self, job):
        self._job = job
        self._verified = set()

    def current(self):
        """Check again on GTK before accepting the final JS worker result."""
        return self._job.current()

    def catalog(self):
        return self._job.run(lambda: self._job.process.catalog().result())

    def german_localities(self, *, utf8=False):
        def read():
            text = self._job.process.german_localities().result()
            return text.encode("utf-8") if utf8 else text
        return self._job.run(read)

    def worker_range(self, release, identifier, start, end):
        return self._job.run(lambda: self._job.process.worker_range(release, identifier, start, end).result())

    def worker_ranges(self, release, identifier, ranges):
        spans = _data_ranges(release, identifier, ranges)

        def read():
            _check(identifier in self._verified)
            return self._job.process.worker_ranges(release, identifier, spans).result()
        return self._job.run(read)

    def _verify(self, release, identifier, footer):
        result = self._job.process.verify_footer(release, identifier, footer).result()
        if result is True:
            self._verified.add(identifier)
        return result

    def verify_footer(self, release, identifier, footer):
        return self._job.run(lambda: self._verify(release, identifier, footer))

    def verify_parts(self, release, identifier, metadata, trailer):
        # Join the two native range results off GTK. No renderer-supplied bytes.
        return self._job.run(lambda: self._verify(release, identifier, metadata + trailer))

    def stop(self):
        return self._job.stop()
