"""Pure KDE presenter overlay state; no OS input or transport side effects."""
import math
import threading
import time

from magnolie_kde_input import presenter_body


class PresenterTarget:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._owner = None
        self._permitted = lambda: False
        self._aspect = 1.0
        self._point = None
        self._deadline = None

    def arm(self, owner, permitted, aspect):
        if owner is None or not callable(permitted) or type(aspect) not in (int, float) or not 0 < aspect <= 100 or not math.isfinite(aspect):
            raise ValueError('invalid_presenter_target')
        with self._lock:
            self._clear_owner()
            self._owner, self._permitted, self._aspect = owner, permitted, aspect
            if not self._ready():
                raise ValueError('presenter_target_not_ready')

    def _hide(self):
        self._point = self._deadline = None

    def _clear_owner(self):
        self._hide()
        self._owner = None
        self._permitted = lambda: False

    def _ready(self):
        try:
            if self._owner is not None and self._permitted() is True:
                return True
        except Exception:
            pass
        self._clear_owner()
        return False

    def _expire(self, now):
        if self._deadline is not None and now >= self._deadline:
            self._hide()

    def disarm(self, owner):
        with self._lock:
            if owner is not self._owner:
                return False
            self._clear_owner()
            return True

    def accept(self, owner, body):
        with self._lock:
            if owner is None or owner is not self._owner or not self._ready():
                return False
            now = self._clock()
            self._expire(now)
            try:
                parsed = presenter_body(body)
            except (ValueError, OverflowError):
                self._hide()
                return False
            if parsed.get('stop') is True:
                self._hide()
                return True
            x, y = self._point or (0.5, 0.5)
            self._point = (min(1.0, max(0.0, x + parsed['dx'])),
                           min(1.0, max(0.0, y + parsed['dy'] * self._aspect)))
            self._deadline = now + 0.5
            return True

    def position(self, owner):
        """Renderer must poll this on its GUI thread, including when idle."""
        with self._lock:
            if owner is None or owner is not self._owner or not self._ready():
                return None
            self._expire(self._clock())
            return self._point
