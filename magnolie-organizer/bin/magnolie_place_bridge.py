"""GTK main-context side of the private, sequential Places protocol."""
import base64
import json
import re
import secrets

from magnolie_place_host import PlaceHost, _data_ranges
from magnolie_places import _PARTS, _PINS, _RELEASE, _validate_range_headers


_CHUNK = 192 * 1024
_FIELDS = {
    "read": (), "enable": ("revision",), "setRadius": ("revision", "radiusKm"),
    "revoke": (), "locate": (), "start": (), "table": ("job",),
    "range": ("job", "release", "id", "start", "end"),
    "ranges": ("job", "release", "id", "ranges"),
    "footer": ("job", "release", "id"), "stop": ("job",),
    "abort": ("target",), "ack": ("job", "index", "receipt"),
}


def _require(condition):
    if not condition:
        raise ValueError("invalid_places_message")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


class _Ranges:
    """Only trailer -> exact metadata -> native verification unlocks a file."""

    def __init__(self, handle):
        self.handle = handle
        self.key = secrets.token_hex(16)
        self.verified = set()
        self.part = self.trailer = self.metadata = None
        self.table = False
        self.requests, self.bytes = 256, 64 * 1024**2

    def _charge(self, spans):
        total = sum(b - a for a, b in spans)
        _require(len(spans) <= self.requests and total <= self.bytes)
        self.requests -= len(spans)
        self.bytes -= total

    def request(self, msg):
        _require(self.handle.current() and msg["job"] == self.key)
        if msg["op"] == "table":
            _require(not self.table and self.part is None and not self.verified)
            self.table = True
            return self.handle.german_localities(utf8=True)
        key = msg["id"]
        _require(type(key) is str and key in _PINS and msg["release"] == _RELEASE)
        size = _PARTS[int(key)].size
        boundary = size - _PINS[key].footer_bytes
        if msg["op"] == "ranges":
            _require(self.part is None and key in self.verified)
            spans = _data_ranges(_RELEASE, key, msg["ranges"])
            self._charge(spans)
            return self.handle.worker_ranges(_RELEASE, key, spans)
        if msg["op"] == "footer":
            _require(key == self.part and self.metadata is not None)
            return self.handle.verify_parts(_RELEASE, key, self.metadata, self.trailer)
        start, end = msg["start"], msg["end"]
        _require(type(start) is int and type(end) is int and
                 4 <= start < end <= size and end - start <= 4 * 1024**2)
        if self.part is not None:
            _require(key == self.part and self.metadata is None and
                     start == boundary and end == size - 8)
        elif key in self.verified:
            _require(end <= boundary)
        else:
            _require(start == size - 8 and end == size)
        self._charge([(start, end)])
        return self.handle.worker_range(_RELEASE, key, start, end)

    def accept(self, msg, result):
        key = msg["id"]
        if msg["op"] == "ranges":
            _require(key in self.verified and type(result) is list and len(result) == len(msg["ranges"]))
            for (a, b), packet in zip(msg["ranges"], result):
                _require(packet["status"] == 206 and type(packet["body"]) is bytes and len(packet["body"]) == b - a)
                _validate_range_headers(packet["headers"], _PINS[key].etag, a, b, _PARTS[int(key)].size, list)
            return
        if msg["op"] == "footer":
            _require(result is True and self.part == key)
            self.verified.add(key)
            self.part = self.metadata = self.trailer = None
            return
        body = result["body"]
        _require(result["status"] == 206 and type(body) is bytes and len(body) == msg["end"] - msg["start"])
        if key in self.verified:
            return
        if self.part is None:
            _require(body == (_PINS[key].footer_bytes - 8).to_bytes(4, "little") + b"PAR1")
            self.part, self.trailer = key, body
        else:
            self.metadata = body


class PlaceBridge:
    """One per window. emit(payload, guard) must call guard at actual JS dispatch."""

    def __init__(self, *, loop, network, confirm, trusted, emit):
        self.loop, self.trusted, self.emit = loop, trusted, emit
        self.host = PlaceHost(dispatch=loop.idle_add, confirm=confirm, network=network,
                              connectivity=self._network)
        self.token = self.session = self.job = self.request = self.reply = None
        self.error = None
        self.stream = self.timer = self.deadline = None
        self.seq = self.status = 0
        self.announced = False

    def open(self):
        self.lock()
        _require(self.trusted())
        self.session = self.host.unlock()
        self.token = secrets.token_hex(24)
        self.seq = self.status = 0
        self._status()

    def lock(self):
        self.token = None
        self.announced = False
        self._drop()
        self.session = None
        self.host.lock()

    def close(self):
        self.lock()
        self.host.close()

    def _live(self, token):
        return token is not None and token == self.token and self.trusted()

    def _status(self):
        token, number = self.token, self.status
        event = "connectivity" if self.announced else "ready"

        def deliver():
            if not self._live(token) or number != self.status:
                return False
            self.announced = True
            return True

        self.emit({"token": token, "seq": 0, "event": event, "status": number,
                   "online": self.session.online}, deliver)

    def _network(self, session, online):
        if session is not self.session or not self._live(self.token):
            return
        if not online and (self.job or (self.request and self.request["op"] == "locate")):
            self._fail("OFFLINE")
        self.status += 1
        self._status()

    def _drop(self):
        if self.deadline is not None:
            self.loop.source_remove(self.deadline)
            self.deadline = None
        if self.timer is not None:
            self.loop.source_remove(self.timer)
        self.timer = self.stream = self.request = self.error = None
        if self.reply is not None:
            abort = getattr(self.reply, "abort", None)
            if abort:
                abort()
            self.reply = None
        if self.job:
            job, self.job = self.job, None
            return job.handle.stop()

    def _timeout(self, job):
        if self.job is job:
            self.deadline = None
            self._fail("TIMEOUT")
        return False

    def _fail(self, code):
        token, msg = self.token, self.request
        self._drop()
        if msg:
            self.error = msg

            def deliver():
                if not self._live(token) or self.error is not msg:
                    return False
                self.error = None
                return True

            self.emit({"token": token, "seq": msg["seq"], "ok": False, "code": code},
                      deliver)

    def receive(self, raw):
        # Re-parse the bounded envelope to reject repeated names, including cmd.
        if (not self.announced or not self._live(self.token) or type(raw) is not str or
                len(raw) > 1024 or not raw.isascii()):
            return
        try:
            msg = json.loads(raw, object_pairs_hook=_unique)
            _require(type(msg) is dict and msg.get("cmd") == "places" and
                     msg["token"] == self.token and type(msg["seq"]) is int)
            op = msg["op"]
            _require(type(op) is str and op in _FIELDS and
                     set(msg) == {"cmd", "token", "seq", "op", *_FIELDS[op]})
            if op == "ack":
                self._ack(msg)
                return
            _require(msg["seq"] == self.seq + 1 and msg["seq"] <= 2**31 - 1)
            _require(self.error is None or op == "revoke")
            if "job" in msg:
                _require(self.job and msg["job"] == self.job.key)
            if op == "abort":
                _require(self.request and self.request["op"] not in ("abort", "revoke", "stop") and
                         type(msg["target"]) is int and msg["target"] == self.seq)
            elif op == "revoke":
                _require(not self.request or self.request["op"] != "revoke")
            elif op != "stop":
                _require(not self.request and (not self.job or "job" in msg))
            if "revision" in msg:
                rev = msg["revision"]
                _require((op == "enable" and rev is None) or
                         (type(rev) is str and re.fullmatch("[0-9a-f]{96}", rev)))
            if op == "setRadius":
                _require(type(msg["radiusKm"]) is int and msg["radiusKm"] in (1, 5, 10, 25, 50, 100))
        except (ValueError, KeyError, TypeError, RecursionError):
            return
        self.seq = msg["seq"]
        try:
            if op in ("abort", "revoke", "stop"):
                stopped = self._drop()
            self.request = msg
            if op == "abort":
                self._send({"value": True})
                return
            if op == "stop":
                future = stopped
            elif op == "start":
                self.job = _Ranges(self.session.search())
                self.deadline = self.loop.timeout_add(60000, self._timeout, self.job)
                future = self.job.handle.catalog()
            elif op in ("range", "ranges", "footer", "table"):
                future = self.job.request(msg)
            elif op == "enable":
                future = self.session.enable(msg["revision"])
            elif op == "setRadius":
                future = self.session.set_radius(msg["revision"], msg["radiusKm"])
            else:
                future = {"read": self.session.read, "revoke": self.session.revoke,
                          "locate": self.session.locate}[op]()
            self.reply = future
            future.add_done_callback(lambda f: self.loop.idle_add(self._complete, msg, f))
        except Exception:
            self._fail("UNAVAILABLE")

    def _current(self):
        return ((not self.job or self.job.handle.current()) and
                (self.reply is None or self.request["op"] == "stop" or self.reply.current()))

    def _complete(self, msg, future):
        if msg is not self.request or not self._live(msg["token"]):
            return False
        try:
            value = future.result()  # done callback only
            _require(self._current())
            op = msg["op"]
            if op in ("range", "ranges", "footer"):
                self.job.accept(msg, value)
            if op in ("range", "ranges", "table"):
                headers = None
                if op == "table":
                    bodies = [value]
                else:
                    packets = value if op == "ranges" else [value]
                    headers = [[pair for pair in packet["headers"]
                                if pair[0].lower() in ("content-length", "content-range")] for packet in packets]
                    if op == "range":
                        headers = headers[0]
                    bodies = [packet["body"] for packet in packets]
                length = sum(map(len, bodies))
                _require(all(type(body) is bytes for body in bodies) and 0 < length <= 8 * 1024**2)
                self.stream = {"data": bodies, "length": length, "headers": headers, "index": 0}
                self._chunk()
            else:
                self._send({"value": value})
        except Exception:
            self._fail("UNAVAILABLE")
        return False

    def _send(self, payload):
        msg, stream = self.request, self.stream
        payload.update(token=self.token, seq=msg["seq"], ok=True)
        if self.job:
            payload["job"] = self.job.key

        def deliver():
            if msg is not self.request or not self._live(msg["token"]):
                return False
            if not self._current():
                self._fail("UNAVAILABLE")
                return False
            if stream:
                self.timer = self.loop.timeout_add(5000, self._expired, msg, payload["receipt"])
            else:
                self.reply = self.request = None
            return True

        self.emit(payload, deliver)

    def _chunk(self):
        stream = self.stream
        index = stream["index"]
        # A chunk may straddle packets. Never join the whole group on GTK.
        offset = index * _CHUNK
        pieces = []
        for body in stream["data"]:
            if offset < len(body) and offset + _CHUNK > 0:
                pieces.append(memoryview(body)[max(0, offset):offset + _CHUNK])
            offset -= len(body)
        part = b"".join(pieces)
        stream["receipt"] = secrets.token_hex(16)
        payload = {"index": index, "receipt": stream["receipt"], "length": stream["length"],
                   "last": (index + 1) * _CHUNK >= stream["length"],
                   "data": base64.b64encode(part).decode("ascii")}
        if not index and stream["headers"] is not None:
            payload.update(status=206, headers=stream["headers"])
        self._send(payload)

    def _expired(self, msg, receipt):
        if msg is self.request and self.stream and self.stream["receipt"] == receipt:
            self.timer = None
            self._fail("TIMEOUT")
        return False

    def _ack(self, msg):
        stream = self.stream
        _require(stream and self.timer is not None and msg["seq"] == self.seq and
                 msg["job"] == self.job.key and type(msg["index"]) is int and
                 msg["index"] == stream["index"] and msg["receipt"] == stream["receipt"])
        self.loop.source_remove(self.timer)
        self.timer = None
        stream["index"] += 1
        if not self._current():
            self._fail("UNAVAILABLE")
        elif stream["index"] * _CHUNK >= stream["length"]:
            self.stream = self.reply = self.request = None
        else:
            self._chunk()
