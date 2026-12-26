"""Linux-only, device-local Places permission. No book, renderer or network input."""
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
import re
import stat
import threading
import time

from magnolie_setup_state import config_directory


_NAME = "places.json"
_RADII = (1, 5, 10, 25, 50, 100)
_DIR = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC


@dataclass(frozen=True)
class PlaceSettings:
    enabled: bool = False
    radius_km: int = 10
    revision: str = ""


class PlaceSettingsChanged(RuntimeError):
    """Discard the old decision and request a fresh native review."""


def _require(ok):
    if not ok:
        raise PermissionError("unsafe_place_preferences")


def _revision(enabled, radius, nonce):
    # Fresh even for an unchanged decision. Detect accidental corruption of
    # otherwise valid fields; this checksum cannot authenticate the OS user.
    payload = f"places:1:{int(enabled)}:{radius}:{nonce}".encode("ascii")
    return nonce + hashlib.sha256(payload).hexdigest()


def _encode(state):
    return (json.dumps({"version": 1, "enabled": state.enabled, "radiusKm": state.radius_km,
                        "revision": state.revision}, separators=(",", ":")) + "\n").encode("ascii")


def _decode(raw):
    try:
        obj = json.loads(raw.decode("ascii"))
        state = PlaceSettings(obj["enabled"], obj["radiusKm"], obj["revision"])
        _require(type(state.enabled) is bool and type(state.radius_km) is int and state.radius_km in _RADII)
        _require(type(state.revision) is str and re.fullmatch("[0-9a-f]{96}", state.revision))
        _require(state.revision == _revision(state.enabled, state.radius_km, state.revision[:32]))
        # Exact bytes also reject duplicate keys, extra fields and other versions.
        _require(_encode(state) == raw)
        return state
    except (ValueError, KeyError, TypeError, RecursionError):
        raise PermissionError("invalid_place_preferences") from None


@contextmanager
def _directory(path, create=False):
    # Open every component from the root, never through a symlink. Allow
    # root-owned sticky ancestors such as /tmp for private runtime fixtures.
    parts = path.split("/")
    _require(parts[0] == "" and 2 < len(parts) <= 64 and
             all(p not in ("", ".", "..") for p in parts[1:]))
    fd = os.open("/", _DIR)
    try:
        for i, name in enumerate(parts[1:], 1):
            if create and i >= len(parts) - 2:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                else:
                    os.fsync(fd)
            child = os.open(name, _DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            _require(info.st_uid in (0, os.geteuid()) and
                     (not info.st_mode & 0o022 or (info.st_uid == 0 and info.st_mode & stat.S_ISVTX)))
        _require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700)
        yield fd
    finally:
        os.close(fd)


def _identity(info):
    _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and
             stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1 and 0 < info.st_size <= 512)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _named(fd, name=_NAME):
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return _identity(info)


def _load(fd):
    identity = _named(fd)
    if identity is None:
        return PlaceSettings(), None
    source = os.open(_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
    with os.fdopen(source, "rb") as stream:
        _require(_identity(os.fstat(source)) == identity)
        raw = stream.read(513)
        _require(len(raw) == identity[2] and _identity(os.fstat(source)) == identity == _named(fd))
        return _decode(raw), identity


class PlacePreferences:
    """Trusted native host only. Run disk operations outside the UI thread."""

    def __init__(self, *, confirm_enable=None):
        self._path = config_directory()
        self._confirm = confirm_enable
        self._blocked = threading.Event()

    def _current(self, fd):
        with _directory(self._path) as current:
            _require(os.path.samestat(os.fstat(fd), os.fstat(current)))

    def _discard(self, fd, identity):
        # Last resort when a durable opt-out cannot be published, or when
        # an opt-in failed after rename. Never delete an unrecognized entry.
        self._current(fd)
        if identity and _named(fd) == identity:
            os.unlink(_NAME, dir_fd=fd)
            os.fsync(fd)

    @contextmanager
    def _locked(self, *, write=False, create=False):
        with _directory(self._path, create) as fd:
            # Lock the stable directory inode, not the file replaced on commit.
            deadline = time.monotonic() + 2
            while True:
                try:
                    fcntl.flock(fd, (fcntl.LOCK_EX if write else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if not write or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
            self._current(fd)
            yield fd

    def read(self):
        """Observation never creates files. Empty revision means no writable decision."""
        try:
            return self.read_checked()
        except OSError:
            return PlaceSettings()

    def read_checked(self):
        """Only an absent directory or record may produce the first-use state."""
        _require(not self._blocked.is_set())
        try:
            with self._locked() as fd:
                state, _ = _load(fd)
                self._current(fd)
        except FileNotFoundError:
            try:
                with _directory(self._path):
                    raise PermissionError("places_directory_changed")
            except FileNotFoundError:
                state = PlaceSettings()
        _require(not self._blocked.is_set())
        return state

    def active(self, revision):
        """Bind one running search to the exact native revision that started it."""
        if self._blocked.is_set() or type(revision) is not str:
            return False
        current = self.read()
        return current.enabled and current.revision == revision and not self._blocked.is_set()

    def _write(self, fd, previous, enabled, radius, current=None):
        state = PlaceSettings(enabled, radius, _revision(enabled, radius, os.urandom(16).hex()))
        temporary = ".places-" + os.urandom(16).hex()
        target = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=fd)
        published = False
        try:
            with os.fdopen(target, "wb") as stream:
                stream.write(_encode(state))
                stream.flush()
                os.fsync(target)
                identity = _identity(os.fstat(target))
                self._current(fd)
                _require(_named(fd, temporary) == identity and _named(fd) == previous)
                _require(not enabled or not self._blocked.is_set())
                if current is not None and not current():
                    raise InterruptedError("places_cancelled")
                os.replace(temporary, _NAME, src_dir_fd=fd, dst_dir_fd=fd)
                published = True
                try:
                    os.fsync(fd)
                    self._current(fd)
                    _require(_load(fd) == (state, _identity(os.fstat(target))))
                except OSError:
                    if enabled:
                        self.block()
                        self._discard(fd, _identity(os.fstat(target)))
                    raise
            return state
        finally:
            if not published:
                try:
                    os.unlink(temporary, dir_fd=fd)
                except FileNotFoundError:
                    pass

    def prepare(self, *, missing_only=False):
        """Initialize a missing record only when explicitly editing local settings."""
        with self._locked(write=True, create=True) as fd:
            state, identity = _load(fd)
            _require(not self._blocked.is_set())
            if missing_only and identity:
                raise PlaceSettingsChanged("places_revision_changed")
            return state if identity else self._write(fd, None, False, 10)

    @staticmethod
    def _expect(state, revision):
        if type(revision) is not str or not revision or state.revision != revision:
            raise PlaceSettingsChanged("places_revision_changed")

    def enable(self, revision, *, valid=None):
        before = self.read()
        self._expect(before, revision)
        # Never hold the file lock during a native decision. A revocation
        # while the prompt is open must win even if it was already disabled.
        _require(not before.enabled and callable(self._confirm) and self._confirm(before) is True)
        with self._locked(write=True) as fd:
            current, identity = _load(fd)
            self._expect(current, revision)
            return self._write(fd, identity, True, current.radius_km, valid)

    def set_radius(self, revision, radius_km, *, valid=None):
        if type(radius_km) is not int or radius_km not in _RADII:
            raise ValueError("invalid_places_radius")
        with self._locked(write=True) as fd:
            current, identity = _load(fd)
            self._expect(current, revision)
            return self._write(fd, identity, current.enabled, radius_km, valid)

    def block(self):
        """Immediate in-memory interlock before scheduling revoke() off the UI thread."""
        self._blocked.set()

    def revoke(self):
        self.block()
        with self._locked(write=True, create=True) as fd:
            current, identity = _load(fd)
            try:
                disabled = self._write(fd, identity, False, current.radius_km)
            except OSError:
                self._discard(fd, identity)
                raise
            self._blocked.clear()
            return disabled
