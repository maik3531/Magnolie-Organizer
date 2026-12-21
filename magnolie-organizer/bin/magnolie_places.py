"""Bounded Overture Places snapshot for a native worker. No renderer-supplied URLs."""
import hashlib
import http.client
import io
import json
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from functools import wraps
from types import MappingProxyType


_GEONAMES = "download.geonames.org"
_POSTAL_PATH = "/export/zip/DE.zip"
_S3 = "overturemaps-us-west-2.s3.us-west-2.amazonaws.com"
_LANES = 4
_MAX_RANGES = 32
_UUID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"


def _require(condition):
    if not condition:
        raise ValueError("invalid_places_data")


def _postal_table(data):
    """GeoNames CC BY 4.0: decode the whole German table, never extract files."""
    _require(0 < len(data) <= 1024 * 1024)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        _require(len(entries) == 2 and {f.orig_filename for f in entries} == {"readme.txt", "DE.txt"})
        for info in entries:
            limit = 65536 if info.filename == "readme.txt" else 8 * 1024 * 1024
            _require(0 < info.file_size <= limit and not info.flag_bits & 1)
            _require(info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED))
        with archive.open("readme.txt") as stream:
            license_text = stream.read(65537).decode("utf-8-sig")
            _require("https://creativecommons.org/licenses/by/4.0/" in license_text)
        with archive.open("DE.txt") as stream:
            raw = stream.read(8 * 1024 * 1024 + 1)
            _require(len(raw) == archive.getinfo("DE.txt").file_size)
    return _postal_text(raw.decode("utf-8-sig"))


def _postal_text(table):
    _require(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029]|\r(?!\n)", table))
    _require(0 < table.count("\n") + int(not table.endswith("\n")) <= 50000)
    for line in table.splitlines():
        _require(len(line) <= 1024 and line.startswith("DE\t") and line.count("\t") == 11)
    return table


@dataclass(frozen=True)
class Partition:
    identifier: str
    bounds: tuple
    size: int
    groups: int
    rows: int

    def __post_init__(self):
        bounds = self.bounds
        _require(len(bounds) == 4 and all(type(v) in (float, int) for v in bounds))
        _require(-180 <= bounds[0] <= bounds[2] <= 180 and -90 <= bounds[1] <= bounds[3] <= 90)
        _require(type(self.rows) is int and 0 < self.rows <= 50000000)
        _require(type(self.groups) is int and 0 < self.groups <= 2048)
        _require(type(self.size) is int and 12 < self.size <= 8 * 1024**3)


# Overture Maps Foundation, places/place. See pruefungen/ORTSSUCHE.md for
# attribution and offline review. All extents are needed to detect partial coverage.
_RELEASE = "2026-12-16.0"
_PARTS = (
    Partition("00000", (-179.99806213378906, -84.9901123046875, -75.11854553222656, 29.022003173828125), 816457739, 512, 6204229),
    Partition("00001", (-120.65520477294922, 29.022001266479492, -76.2182388305664, 34.99576187133789), 883966638, 512, 6262078),
    Partition("00002", (-179.81707763671875, 34.99576187133789, -87.98231506347656, 81.75200653076172), 886815306, 512, 6226025),
    Partition("00003", (-87.9823226928711, 34.995765686035156, -75.11848449707031, 82.78334045410156), 889989564, 512, 6240354),
    Partition("00004", (-75.1102523803711, -84.92832946777344, 4.328412055969238, -17.786060333251953), 812088746, 512, 6212293),
    Partition("00005", (-75.11849212646484, -17.786060333251953, 4.485272407531738, 40.769073486328125), 801746762, 512, 6172918),
    Partition("00006", (-75.11847686767578, 40.76906967163086, -1.2965199947357178, 83.57147979736328), 827696890, 512, 6152631),
    Partition("00007", (-1.2965195178985596, 40.76954650878906, 4.485524654388428, 60.85527420043945), 783839469, 512, 6160474),
    Partition("00008", (4.485575199127197, -84.72392272949219, 35.86284255981445, 42.680137634277344), 795532135, 512, 6146019),
    Partition("00009", (4.485528469085693, 42.68013381958008, 35.86266326904297, 47.93333053588867), 778989306, 512, 6178470),
    Partition("00010", (4.485527038574219, 47.933326721191406, 35.862060546875, 51.4735221862793), 787205262, 512, 6169267),
    Partition("00011", (4.4855241775512695, 51.47351837158203, 35.862815856933594, 80.50548553466797), 782954274, 512, 6195107),
    Partition("00012", (35.8630485534668, -84.9798812866211, 105.90303802490234, 19.112688064575195), 799520870, 512, 6181232),
    Partition("00013", (105.90303802490234, -84.88636779785156, 179.9976043701172, 19.102840423583984), 787385650, 512, 6155113),
    Partition("00014", (35.86283874511719, 19.112688064575195, 105.81937408447266, 81.84305572509766), 809963904, 512, 6169474),
    Partition("00015", (105.81936645507812, 19.11419677734375, 179.95555114746094, 77.10000610351562), 793874911, 512, 6196722),
)


@dataclass(frozen=True)
class _Pin:
    path: str
    etag: str
    footer_bytes: int
    footer_sha256: str


# Full paths deliberately bind the pins to the reviewed release and part ID.
_PINS = MappingProxyType({
    "00007": _Pin("/release/2026-12-16.0/theme=places/type=place/part-00007-407a46bb-4d0a-57c5-970e-619c3fcea706-c000.zstd.parquet",
                  '"89fbc5ca3ea9ff3860abe6fcfdfe98d9-12"', 3187002,
                  "1bf178a55030b7d554c0673c867e1b48bd05384a9675c15a706531ec8f69d2bd"),
    "00009": _Pin("/release/2026-12-16.0/theme=places/type=place/part-00009-4649b283-a531-5c97-b62a-64b9267b39ce-c000.zstd.parquet",
                  '"a0e59795c3c02726763a01e541df41f8-12"', 3193119,
                  "1ac2a990eac2039e5f68ae8e364b5481e77ccd9d672af8887332fdde63a7b9e8"),
    "00010": _Pin("/release/2026-12-16.0/theme=places/type=place/part-00010-2259a880-cea5-5571-a523-4e2b0b183fad-c000.zstd.parquet",
                  '"6aa84302b34257b60ef64e4507102c4a-12"', 3165487,
                  "3bfadd8b81d3bf20cc044e3958c61682bf56f068088ab985feb428c4668f9355"),
    "00011": _Pin("/release/2026-12-16.0/theme=places/type=place/part-00011-dec8bc1f-3359-516a-a862-e4a1efc5c206-c000.zstd.parquet",
                  '"a417d51fc014fa249f786a5c3fde2d56-12"', 3166503,
                  "f967163a57dc75ef34a017085d3cd9d9eb97f60cee3663635ddb76e1bfe3ec45"),
})


def _serial_command(method):
    """Direct callers must obey the same one-job limit as the IPC supervisor."""
    @wraps(method)
    def call(self, *args, **kwargs):
        if not self._command.acquire(blocking=False):
            raise RuntimeError("places_busy")
        try:
            return method(self, *args, **kwargs)
        finally:
            self._command.release()
    return call


class PlaceSnapshot:
    """One search. active() is also checked from the group's transport threads."""

    def __init__(self, active):
        self._active = active
        self._deadline = time.monotonic() + 60
        self._remaining = 64 * 1024 * 1024
        self._requests = 256
        self._parts = {}
        self._command = threading.Lock()
        self._lock = threading.RLock()
        self._s3_clients = [None] * _LANES
        self._closed = False

    def _disconnect(self):
        with self._lock:
            for lane, client in enumerate(self._s3_clients):
                if client is not None:
                    self._s3_clients[lane] = None
                    client.close()

    def close(self):
        with self._lock:
            self._closed = True
            self._disconnect()

    def _time_left(self):
        # The helper's active predicate polls a single shared supervisor fd.
        with self._lock:
            left = self._deadline - time.monotonic()
            if self._closed or left <= 0 or not self._active():
                self.close()
                raise InterruptedError("places_cancelled")
            return min(8, left)

    def _reserve(self, count, size):
        # The serial command owner reserves the entire job before any I/O.
        _require(count <= self._requests and size <= self._remaining)
        self._requests -= count
        self._remaining -= size

    def _refresh_timeout(self, client, transport):
        client.timeout = self._time_left()
        if transport is not None and transport.fileno() >= 0:
            transport.settimeout(client.timeout)

    def _get(self, host, path, limit, interval=None, *, version=None):
        if host == _S3:
            identifier = next((key for key, pin in _PINS.items()
                               if pin.path == path and pin.etag == version), None)
            _require(identifier in self._parts and interval and limit == interval[1] - interval[0] and
                     4 <= interval[0] < interval[1] <= interval[2] == self._parts[identifier].size)
        else:
            self._disconnect()
            _require(host == _GEONAMES and path == _POSTAL_PATH and interval is None and version is None)
            identifier = None
        self._reserve(1, limit)
        return self._fetch(identifier, limit, interval, 0)

    def _fetch(self, identifier, limit, interval, lane):
        """One reserved GET. No caller-supplied host, path or version."""
        headers = {"Accept-Encoding": "identity", "User-Agent": "Magnolie-Organizer/2.0"}
        if interval:
            pin = _PINS[identifier]
            host, path, version = _S3, pin.path, pin.etag
            start, end, size = interval
            headers["Range"] = f"bytes={start}-{end-1}"
            headers["If-Match"] = version
        else:
            _require(identifier is None)
            host, path = _GEONAMES, _POSTAL_PATH
        # A checked-out connection is discarded on any failure. Never retry
        # a stale keep-alive socket: one budget debit buys exactly one GET.
        with self._lock:
            self._time_left()
            client = None
            if interval:
                client, self._s3_clients[lane] = self._s3_clients[lane], None
        try:
            if client is None:
                client = http.client.HTTPSConnection(host, timeout=self._time_left())
            self._refresh_timeout(client, client.sock)
            client.request("GET", path, headers=headers)
            # getresponse() detaches the socket for Connection: close.
            transport = client.sock
            self._refresh_timeout(client, transport)
            with client.getresponse() as response:
                _require(response.status == (206 if interval else 200))
                pairs = list(response.headers.raw_items())
                _require(len(pairs) <= 64 and sum(len(k) + len(v) + 4 for k, v in pairs) <= 8192)
                _require(not response.headers.get_all("Content-Encoding"))
                lengths = response.headers.get_all("Content-Length", [])
                if interval:
                    _require(not response.headers.defects)
                    _validate_range_headers(pairs, version, start, end, size, tuple)
                elif lengths:
                    _require(len(lengths) == 1 and lengths[0].isdigit() and int(lengths[0]) <= limit)
                data = bytearray()
                while True:
                    self._refresh_timeout(client, transport)
                    chunk = response.read1(min(65536, limit + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    _require(len(data) <= limit)
                _require(not lengths or len(data) == int(lengths[0]))
                reusable = (interval and client.sock is not None and response.version == 11
                            and not response.will_close and response.isclosed() and response.length == 0
                            and [v.lower() for v in response.headers.get_all("Connection", [])]
                            in ([], ["keep-alive"]))
            self._time_left()
            if interval:
                packet = {"status": response.status, "headers": pairs, "body": bytes(data)}
                if reusable:
                    with self._lock:
                        self._time_left()
                        self._s3_clients[lane], client = client, None
                return packet
            return bytes(data)
        finally:
            if client is not None:
                client.close()

    @_serial_command
    def german_localities(self):
        """Only for an explicit online request; no postcode or address in the URL."""
        self._time_left()
        table = _postal_table(self._get(_GEONAMES, _POSTAL_PATH, 1024 * 1024))
        self._time_left()
        return table

    @_serial_command
    def load(self):
        """Bind this search to the shipped reference without any catalog requests."""
        self._time_left()
        self._disconnect()
        _require(not self._parts)
        parts = {p.identifier: p for p in _PARTS}
        _require(0 < len(parts) == len(_PARTS) <= 64 and _PINS and _PINS.keys() <= parts.keys())
        _require(all(p.identifier == f"{i:05d}" for i, p in enumerate(_PARTS)))
        for key, pin in _PINS.items():
            prefix = f"/release/{_RELEASE}/theme=places/type=place/part-{key}-"
            _require(re.fullmatch(re.escape(prefix) + _UUID + r"-c000\.zstd\.parquet", pin.path))
            _require(isinstance(pin.etag, str) and re.fullmatch(r'"[0-9a-f]{32}(?:-[1-9][0-9]{0,5})?"', pin.etag))
            _require(type(pin.footer_bytes) is int and 8 < pin.footer_bytes <= min(parts[key].size - 4, 4 * 1024**2))
            _require(re.fullmatch(r"[0-9a-f]{64}", pin.footer_sha256))
        self._time_left()
        self._parts = MappingProxyType(parts)
        return _PARTS

    @_serial_command
    def catalog(self):
        """Metadata only. No path, URL, credentials or user details cross the worker boundary."""
        self._time_left()
        _require(self._parts)
        parts = self._parts.values()
        return {"release": _RELEASE, "fileCount": len(parts), "pinnedIds": sorted(_PINS),
                "rowCount": sum(p.rows for p in parts),
                "parts": [{"id": p.identifier, "bbox": p.bounds, "size": p.size,
                           "rows": p.rows, "groups": p.groups} for p in parts]}

    def _pin(self, release, identifier):
        self._time_left()
        _require(self._parts and type(release) is str and release == _RELEASE and type(identifier) is str)
        if identifier not in _PINS:
            raise ValueError("unsupported_places_region")
        return _PINS[identifier]

    @_serial_command
    def verify_footer(self, release, identifier, footer):
        """Host callback before metadata decoding; includes the eight-byte trailer."""
        try:
            pin = self._pin(release, identifier)
            _require(type(footer) is bytes and len(footer) == pin.footer_bytes)
            _require(footer[-8:] == (pin.footer_bytes - 8).to_bytes(4, "little") + b"PAR1")
            _require(hashlib.sha256(footer).hexdigest() == pin.footer_sha256)
            self._time_left()
            return True
        except Exception:
            self._disconnect()
            raise

    @_serial_command
    def worker_range(self, release, identifier, start, end):
        """Only native, reviewed object versions are eligible for range reads."""
        try:
            pin = self._pin(release, identifier)
            part = self._parts[identifier]
            _require(type(start) is int and type(end) is int and 4 <= start < end <= part.size)
            _require(end - start <= 4 * 1024 * 1024)
            return self._get(_S3, pin.path, end - start, (start, end, part.size), version=pin.etag)
        except Exception:
            self._disconnect()
            raise

    @_serial_command
    def worker_ranges(self, release, identifier, ranges):
        """Read 1..32 disjoint [start, end) spans of one pin in caller order.

        Up to 2 MiB per span and 8 MiB total. Charge the whole group before
        dispatch, even if a transport failure terminates the search early.
        """
        try:
            self._pin(release, identifier)
            size = self._parts[identifier].size
            spans, total = _group(release, identifier, ranges)
            self._reserve(len(spans), total)
            results = [None] * len(spans)
            pending = iter(enumerate(spans))
            errors = []

            def run(lane):
                try:
                    while True:
                        with self._lock:
                            self._time_left()
                            task = next(pending, None)
                        if task is None:
                            return
                        i, (start, end) = task
                        results[i] = self._fetch(identifier, end - start, (start, end, size), lane)
                except Exception as error:
                    with self._lock:
                        errors.append(error)
                        self.close()

            count = min(_LANES, len(spans))
            if count == 1:
                run(0)
            else:
                with ThreadPoolExecutor(max_workers=count) as pool:
                    futures = [pool.submit(run, lane) for lane in range(count)]
                    for future in futures:
                        future.result()
            if errors:
                raise errors[0]
            self._time_left()
            _require(all(results))
            return results
        except Exception:
            self._disconnect()
            raise


# Private AF_UNIX stream. Echo the header and any group descriptors, then
# one length-prefixed payload per result. No pickle, command strings or URLs.
_CATALOG, _TABLE, _RANGE, _FOOTER, _GROUP = range(1, 6)
_HEADER = struct.Struct(f"!HB{len(_RELEASE)}s5sQQ")
_SPAN = struct.Struct("!QQ")
_SIZE = struct.Struct("!I")
_MIB = 1024 * 1024
_POLL = 0.04
_HELPER = os.path.realpath(__file__)


def _request(op, release, identifier, start, end):
    _require(type(release) is str and release == _RELEASE and type(identifier) is str)
    _require(type(start) is int and type(end) is int)
    if op in (_CATALOG, _TABLE):
        _require(identifier == "-----" and start == end == 0)
    else:
        _require(len(identifier) == 5 and identifier in _PINS)
        if op == _RANGE:
            _require(4 <= start < end <= _PARTS[int(identifier)].size and end - start <= 4 * _MIB)
        elif op == _GROUP:
            # Header fields carry descriptor count and total requested bytes.
            _require(1 <= start <= _MAX_RANGES and start <= end <= 8 * _MIB)
        else:
            _require(op == _FOOTER and start == 0 and end == _PINS[identifier].footer_bytes)


def _group(release, identifier, ranges):
    _require(type(ranges) in (list, tuple) and 1 <= len(ranges) <= _MAX_RANGES)
    spans = []
    total = 0
    for pair in ranges:
        _require(len(spans) < _MAX_RANGES and type(pair) in (list, tuple) and len(pair) == 2)
        start, end = pair
        _request(_RANGE, release, identifier, start, end)
        _require(end - start <= 2 * _MIB)
        total += end - start
        spans.append((start, end))
    _request(_GROUP, release, identifier, len(spans), total)
    ordered = sorted(spans)
    _require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])))
    return spans, total


def _read(sock, size, check):
    data = bytearray(size)
    rest = memoryview(data)
    while rest:
        check()
        try:
            count = sock.recv_into(rest)
        except socket.timeout:
            continue
        _require(count)
        rest = rest[count:]
    return bytes(data)


def _send(sock, data, check):
    rest = memoryview(data)
    while rest:
        check()
        try:
            count = sock.send(rest)
        except socket.timeout:
            continue
        _require(count)
        rest = rest[count:]


def _catalog_bytes(snapshot):
    return json.dumps(snapshot.catalog(), separators=(",", ":"), allow_nan=False).encode("ascii")


def _validate_range_headers(pairs, etag, start, end, size, pair_type):
    # Validate raw pairs (including duplicates) before reuse and again on the host.
    _require(type(pairs) is list and len(pairs) <= 64)
    headers = {}
    total = 0
    for pair in pairs:
        _require(type(pair) is pair_type and len(pair) == 2)
        name, value = pair
        _require(type(name) is str and type(value) is str and
                 re.fullmatch("[a-zA-Z0-9-]+", name) and re.fullmatch("[ -~]*", value))
        total += len(name) + len(value) + 4
        headers.setdefault(name.lower(), []).append(value)
    _require(total <= 8192 and "transfer-encoding" not in headers and "content-encoding" not in headers)
    _require(headers.get("etag") == [etag])
    _require(headers.get("content-length") == [str(end - start)])
    _require(headers.get("content-range") == [f"bytes {start}-{end-1}/{size}"])


def _range_reply(data, identifier, start, end):
    length = end - start
    pairs = json.loads(data[:-length].decode("ascii"))
    _validate_range_headers(pairs, _PINS[identifier].etag, start, end, _PARTS[int(identifier)].size, list)
    return {"status": 206, "headers": pairs, "body": data[-length:]}


def _send_range(sock, packet, start, end):
    _require(packet["status"] == 206 and len(packet["body"]) == end - start)
    pairs = json.dumps(packet["headers"], separators=(",", ":")).encode("ascii")
    _require(len(pairs) <= 16384)
    sock.sendall(_SIZE.pack(len(pairs) + end - start) + pairs)
    sock.sendall(packet["body"])


def _read_range(sock, identifier, start, end, check):
    length, = _SIZE.unpack(_read(sock, _SIZE.size, check))
    _require(end - start < length <= end - start + 16384)
    return _range_reply(_read(sock, length, check), identifier, start, end)


def _serve(sock):
    import select

    # The supervisor checks the live consent/online predicate and owns the
    # opposite endpoint. Stop locally as well if that endpoint goes away.
    peer = select.poll()
    peer.register(sock, select.POLLRDHUP)
    with closing(PlaceSnapshot(lambda: not peer.poll(0))) as snapshot:
        _serve_commands(sock, snapshot)


def _serve_commands(sock, snapshot):
    snapshot.load()
    sock.sendall(b"PL1")
    once = set()
    # One catalog, one verification per pin, plus the shared HTTP budget
    # (including the optional table download).
    max_commands = 1 + len(_PINS) + snapshot._requests
    for seq in range(1, max_commands + 1):
        header = _read(sock, _HEADER.size, snapshot._time_left)
        number, op, release, identifier, start, end = _HEADER.unpack(header)
        release, identifier = release.decode("ascii"), identifier.decode("ascii")
        _require(number == seq)
        _request(op, release, identifier, start, end)
        if op not in (_RANGE, _GROUP):
            _require((op, identifier) not in once)
            once.add((op, identifier))
        if op == _CATALOG:
            data = _catalog_bytes(snapshot)
        elif op == _TABLE:
            data = snapshot.german_localities().encode("utf-8")
        elif op == _RANGE:
            packet = snapshot.worker_range(release, identifier, start, end)
            sock.sendall(header)
            _send_range(sock, packet, start, end)
            del packet
            continue
        elif op == _GROUP:
            descriptors = _read(sock, start * _SPAN.size, snapshot._time_left)
            spans = list(_SPAN.iter_unpack(descriptors))
            _require(sum(b - a for a, b in spans) == end)
            packets = snapshot.worker_ranges(release, identifier, spans)
            _require(len(packets) == len(spans))
            sock.sendall(header + descriptors)
            for (a, b), packet in zip(spans, packets):
                snapshot._time_left()
                _send_range(sock, packet, a, b)
            del packets, packet
            continue
        else:
            footer = _read(sock, end, snapshot._time_left)
            _require(snapshot.verify_footer(release, identifier, footer) is True)
            data = b"\x01"
        sock.sendall(header + _SIZE.pack(len(data)))
        sock.sendall(data)
        del data


def _child():
    import ctypes
    import resource
    import signal

    # Linux ties PDEATHSIG to the spawning thread. Verify the peer after
    # installing it, including the race where the parent has already exited.
    with socket.socket(fileno=0) as sock:
        _require(sock.family == socket.AF_UNIX and sock.type == socket.SOCK_STREAM)
        libc = ctypes.CDLL(None)
        _require(libc.prctl(1, signal.SIGKILL, 0, 0, 0) == 0)
        peer, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        _require(peer == os.getppid() and uid == os.getuid())
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGALRM})
        signal.alarm(60)
        for kind, cap in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0),
                          (resource.RLIMIT_AS, 256 * _MIB), (resource.RLIMIT_CPU, 10),
                          (resource.RLIMIT_NOFILE, 32)):
            _, hard = resource.getrlimit(kind)
            limit = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
            resource.setrlimit(kind, (limit, limit))
        # Only in the isolated helper, before starting any threads. glibc
        # otherwise reserves up to 64 MiB of address space per extra arena.
        if hasattr(libc, "gnu_get_libc_version"):
            _require(libc.mallopt(-8, 1) == 1)  # M_ARENA_MAX
        threading.stack_size(2 * _MIB)
        _serve(sock)


def _spawn(sock):
    return subprocess.Popen([sys.executable, "-I", "-S", "-B", _HELPER],
                            stdin=sock, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            close_fds=True, start_new_session=True, cwd="/", env={})


class PlaceProcess:
    """One search, one supervisor thread, one isolated helper. Never wait on the UI thread."""

    def __init__(self, active, *, timeout=60):
        _require(callable(active) and type(timeout) in (float, int) and 0 < timeout <= 60)
        self._active = active
        self._deadline = time.monotonic() + timeout
        self._condition = threading.Condition()
        self._stopping = False
        self._job = None
        self._closed = Future()
        self._closed.set_running_or_notify_cancel()
        threading.Thread(target=self._run, name="magnolie-places", daemon=True).start()

    @property
    def closed(self):
        """Observe shutdown even when consent expires between requests."""
        return self._closed

    def catalog(self):
        return self._submit(_CATALOG)

    def german_localities(self):
        return self._submit(_TABLE)

    def worker_range(self, release, identifier, start, end):
        return self._submit(_RANGE, release, identifier, start, end)

    def worker_ranges(self, release, identifier, ranges):
        """Return one Future for all disjoint [start, end) pairs, in caller order."""
        spans, total = _group(release, identifier, ranges)
        payload = b"".join(_SPAN.pack(*span) for span in spans)
        return self._submit(_GROUP, release, identifier, len(spans), total, payload)

    def verify_footer(self, release, identifier, footer):
        _require(type(footer) is bytes)
        return self._submit(_FOOTER, release, identifier, 0, len(footer), footer)

    def _submit(self, op, release=_RELEASE, identifier="-----", start=0, end=0, payload=b""):
        _request(op, release, identifier, start, end)
        with self._condition:
            if self._stopping:
                raise InterruptedError("places_closed")
            if self._job is not None:
                raise RuntimeError("places_busy")
            future = Future()
            self._job = (future, op, identifier, start, end, payload)
            self._condition.notify()
            return future

    def stop(self):
        """Idempotent. The returned Future completes only after wait()."""
        with self._condition:
            self._stopping = True
            self._condition.notify()
        return self._closed

    def _check(self):
        if time.monotonic() >= self._deadline:
            raise TimeoutError("places_timeout")
        if self._stopping or self._active() is not True:
            raise InterruptedError("places_cancelled")
        with self._condition:
            if self._stopping or (self._job and self._job[0].cancelled()):
                raise InterruptedError("places_cancelled")

    def _exchange(self, sock, seq, job):
        _, op, identifier, start, end, payload = job
        header = _HEADER.pack(seq, op, _RELEASE.encode("ascii"), identifier.encode("ascii"), start, end)
        _send(sock, header, self._check)
        _send(sock, payload, self._check)
        _require(_read(sock, _HEADER.size, self._check) == header)
        if op == _RANGE:
            return _read_range(sock, identifier, start, end, self._check)
        if op == _GROUP:
            _require(_read(sock, len(payload), self._check) == payload)
            return [_read_range(sock, identifier, a, b, self._check) for a, b in _SPAN.iter_unpack(payload)]
        length, = _SIZE.unpack(_read(sock, _SIZE.size, self._check))
        if op == _CATALOG:
            reference = PlaceSnapshot(lambda: True)
            reference.load()
            expected = _catalog_bytes(reference)
            _require(length == len(expected) and _read(sock, length, self._check) == expected)
            return reference.catalog()
        if op == _TABLE:
            _require(0 < length <= 8 * _MIB)
            return _postal_text(_read(sock, length, self._check).decode("utf-8"))
        _require(length == 1 and _read(sock, 1, self._check) == b"\x01")
        return True

    def _run(self):
        process = None
        error = RuntimeError("places_worker_failed")
        try:
            self._check()
            parent, child = socket.socketpair()
            with parent, child:
                process = _spawn(child)
                child.close()
                parent.settimeout(_POLL)
                _require(_read(parent, 3, self._check) == b"PL1")
                seq = 0
                while True:
                    self._check()
                    _require(process.poll() is None)
                    with self._condition:
                        if self._job is None:
                            self._condition.wait(_POLL)
                            continue
                        job = self._job
                    seq += 1
                    result = self._exchange(parent, seq, job)
                    self._check()
                    with self._condition:
                        if self._stopping:
                            raise InterruptedError("places_cancelled")
                        self._job = None
                        if not job[0].set_running_or_notify_cancel():
                            self._stopping = True
                            raise InterruptedError("places_cancelled")
                    job[0].set_result(result)
                    del job, result
        except TimeoutError:
            error = TimeoutError("places_timeout")
        except InterruptedError:
            error = InterruptedError("places_cancelled")
        except Exception:
            pass  # Never forward transport messages, paths or tracebacks.
        finally:
            with self._condition:
                self._stopping = True
                pending, self._job = self._job, None
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.wait()
            self._closed.set_result(None)
            if pending and pending[0].set_running_or_notify_cancel():
                pending[0].set_exception(error)


if __name__ == "__main__":
    try:
        _child()
    except Exception:
        sys.exit(1)
