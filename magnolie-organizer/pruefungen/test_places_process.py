"""Offline process and IPC tests. HTTP responses use anonymous local sockets only."""
from concurrent.futures import CancelledError
from dataclasses import replace
import hashlib
import http.client
import io
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
try:
    import magnolie_places as places
finally:
    sys.path.pop(0)

KEY = (places._RELEASE, "00010")
PIN = places._PINS[KEY[1]]
SIZE = places._PARTS[10].size
TABLE = b"DE\t12345\tTestort\tLand\tXX\t\t00\tKreis\t12345\t50\t10\t4\n"


def footer():
    length = PIN.footer_bytes - 8
    return bytes(length) + length.to_bytes(4, "little") + b"PAR1"


def fixture_child(mode, fd):
    """Only this test executable substitutes a transport; the product has no test switch."""
    local = socket.socket(fileno=fd)
    if mode == "blocked-write":
        with socket.socket(fileno=0) as sock:
            sock.sendall(b"PL1")
            header = places._read(sock, places._HEADER.size, lambda: None)
            assert places._HEADER.unpack(header)[1] == places._FOOTER
            local.sendall(b"W")
            local.recv(1)
        return
    if mode.startswith("bad-"):
        with socket.socket(fileno=0) as sock:
            sock.sendall(b"PL1")
            header = places._read(sock, places._HEADER.size, lambda: None)
            if mode == "bad-id":
                sock.sendall(bytes(len(header)))
            elif mode == "bad-length":
                sock.sendall(header + places._SIZE.pack(2**32 - 1))
            elif mode == "bad-body":
                sock.sendall(header + places._SIZE.pack(6) + b"[] abc")
            elif mode == "bad-table":
                sock.sendall(header + places._SIZE.pack(3) + b"bad")
            elif mode == "bad-short":
                sock.sendall(header[:3])
                return
            local.recv(1)  # A framing error must be rejected before another read.
        return

    class LocalHTTP(http.client.HTTPConnection):
        def connect(self):
            if mode == "dns":
                local.sendall(b"D")
                local.recv(1)
                raise AssertionError()
            self.sock = local.dup()

    places._PINS = {**places._PINS, KEY[1]: replace(PIN, footer_sha256=hashlib.sha256(footer()).hexdigest())}
    with patch.object(http.client, "HTTPSConnection", LocalHTTP), patch.object(socket, "getaddrinfo", side_effect=AssertionError):
        places._child()


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.allowed = threading.Event()
        self.allowed.set()
        self.processes = []
        self.parent, self.child = socket.socketpair()
        self.parent.settimeout(3)
        self.addCleanup(self.parent.close)
        self.addCleanup(self.child.close)

    def start(self, mode=None, **options):
        original = subprocess.Popen

        def launch(argv, **kwargs):
            self.assertNotEqual(threading.current_thread(), threading.main_thread())
            self.assertEqual(argv, [sys.executable, "-I", "-S", "-B", os.path.realpath(places.__file__)])
            self.assertEqual(kwargs["env"], {})
            self.assertEqual(kwargs["cwd"], "/")
            self.assertTrue(kwargs["close_fds"])
            self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
            if mode:
                fd = self.child.fileno()
                argv = [*argv[:-1], str(Path(__file__).resolve()), "--fixture", mode, str(fd)]
                kwargs["pass_fds"] = (fd,)
            proc = original(argv, **kwargs)
            self.processes.append(proc)
            self.child.close()
            return proc

        stub = patch.object(places.subprocess, "Popen", launch)
        stub.start()
        self.addCleanup(stub.stop)
        worker = places.PlaceProcess(self.allowed.is_set, **options)
        self.addCleanup(lambda: worker.stop().result(2))
        return worker

    def assert_reaped(self, worker):
        worker.stop().result(2)
        self.assertEqual(len(self.processes), 1)
        proc, = self.processes
        self.assertIsNotNone(proc.returncode)
        with self.assertRaises(ChildProcessError):
            os.waitpid(proc.pid, os.WNOHANG)
        with self.assertRaises(InterruptedError):
            worker.catalog()

    def request(self):
        data = bytearray()
        while b"\r\n\r\n" not in data:
            chunk = self.parent.recv(1024)
            self.assertTrue(chunk)
            data.extend(chunk)
            self.assertLess(len(data), 4096)
        return data

    def range_request(self):
        request = self.request()
        self.assertTrue(request.startswith(f"GET {PIN.path} HTTP/1.1\r\n".encode()))
        self.assertIn(b"Range: bytes=4-6\r\n", request)
        self.assertIn(f"If-Match: {PIN.etag}\r\n".encode(), request)
        return (f"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes 4-6/{SIZE}\r\n"
                f"ETag: {PIN.etag}\r\nContent-Length: 3\r\n\r\n").encode()

    def test_real_entry_only_local_catalog_and_invalid_digest(self):
        worker = self.start()
        catalog = worker.catalog().result(3)
        self.assertEqual(catalog["release"], KEY[0])
        self.assertNotIn("path", str(catalog))
        self.assertEqual(len(catalog["parts"]), 16)
        with self.assertRaisesRegex(RuntimeError, "^places_worker_failed$"):
            worker.verify_footer(*KEY, footer()).result(3)
        self.assert_reaped(worker)

    def test_synthetic_round_trip(self):
        worker = self.start("local")
        self.assertEqual(worker.catalog().result(3)["pinnedIds"], sorted(places._PINS))
        table = worker.german_localities()
        self.assertTrue(self.request().startswith(b"GET /export/zip/DE.zip HTTP/1.1\r\n"))
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as archive:
            archive.writestr("readme.txt", "https://creativecommons.org/licenses/by/4.0/")
            archive.writestr("DE.txt", TABLE)
        body = raw.getvalue()
        self.parent.sendall(f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
        self.assertEqual(table.result(2), TABLE.decode())
        self.assertIs(worker.verify_footer(*KEY, footer()).result(3), True)
        future = worker.worker_range(*KEY, 4, 7)
        self.parent.sendall(self.range_request() + b"abc")
        self.assertEqual(future.result(2), {"status": 206, "body": b"abc", "headers": [
            ["Content-Range", f"bytes 4-6/{SIZE}"], ["ETag", PIN.etag], ["Content-Length", "3"]]})
        self.assert_reaped(worker)

    def test_typed_inputs(self):
        worker = self.start("local")
        for args in [("latest", "00010", 4, 7), (KEY[0], "00000", 4, 7), (KEY[0], PIN.path, 4, 7),
                     (*KEY, True, 7), (*KEY, 4, 7.0), (*KEY, 3, 7), (*KEY, 4, SIZE+1),
                     (*KEY, 4, 4*1024**2+5)]:
            with self.assertRaises(ValueError):
                worker.worker_range(*args)
        for data in (bytearray(PIN.footer_bytes), b"bad", "text"):
            with self.assertRaises(ValueError):
                worker.verify_footer(*KEY, data)
        worker.catalog().result(3)
        self.assert_reaped(worker)
        self.assertEqual(self.parent.recv(1), b"")

    def test_no_consent_no_spawn(self):
        self.allowed.clear()
        worker = self.start()
        worker.closed.result(2)
        self.assertFalse(self.processes)

    def test_spawn_failure_is_local_and_sanitized(self):
        entered, release = threading.Event(), threading.Event()

        def fail(sock):
            entered.set()
            release.wait(2)
            raise OSError("private test detail")

        with patch.object(places, "_spawn", fail):
            worker = places.PlaceProcess(self.allowed.is_set)
            self.assertTrue(entered.wait(2))
            future = worker.catalog()
            release.set()
            with self.assertRaisesRegex(RuntimeError, "^places_worker_failed$"):
                future.result(2)
            worker.closed.result(2)

    def test_stop_during_footer_write(self):
        worker = self.start("blocked-write")
        future = worker.verify_footer(*KEY, footer())
        self.assertEqual(self.parent.recv(1), b"W")
        self.assertFalse(future.done())
        self.assertIs(worker.stop(), worker.closed)
        worker.closed.result(1)
        with self.assertRaises(InterruptedError):
            future.result(1)
        self.assert_reaped(worker)

    def test_revocation_while_idle(self):
        worker = self.start()
        worker.catalog().result(3)
        self.allowed.clear()
        worker.closed.result(2)
        self.assert_reaped(worker)

    def test_revocation_before_delivery_discards_complete_reply(self):
        worker = self.start("local")
        parse = places._range_reply

        def revoke(*args):
            result = parse(*args)
            self.allowed.clear()
            return result

        with patch.object(places, "_range_reply", revoke):
            future = worker.worker_range(*KEY, 4, 7)
            self.parent.sendall(self.range_request() + b"abc")
            with self.assertRaises(InterruptedError):
                future.result(2)
        self.assert_reaped(worker)

    def blocked(self, phase, action):
        worker = self.start(phase, timeout=1 if action == "timeout" else 10)
        future = worker.worker_range(*KEY, 4, 7)
        if phase == "dns":
            self.assertEqual(self.parent.recv(1), b"D")
        else:
            headers = self.range_request()
            if phase == "body":
                self.parent.sendall(headers + b"a")
        with self.assertRaises(RuntimeError):
            worker.catalog()
        with self.assertRaises(TimeoutError):
            future.result(0.06)
        started = time.monotonic()
        if action == "stop":
            worker.stop()
        elif action == "revoke":
            self.allowed.clear()
        elif action == "cancel":
            self.assertTrue(future.cancel())
        worker.closed.result(2)
        self.assertLess(time.monotonic() - started, 1.5 if action == "timeout" else 1)
        exception = {"timeout": TimeoutError, "cancel": CancelledError}.get(action, InterruptedError)
        with self.assertRaises(exception):
            future.result(1)
        self.assert_reaped(worker)
        self.assertEqual(self.parent.recv(1), b"")

    def test_stop_in_dns(self):
        self.blocked("dns", "stop")

    def test_revoke_in_headers(self):
        self.blocked("headers", "revoke")

    def test_stop_in_body(self):
        self.blocked("body", "stop")

    def test_cancel_in_body(self):
        self.blocked("body", "cancel")

    def test_timeout_in_headers(self):
        self.blocked("headers", "timeout")

    def malformed(self, mode):
        worker = self.start(mode)
        future = worker.german_localities() if mode == "bad-table" else worker.worker_range(*KEY, 4, 7)
        with self.assertRaisesRegex(RuntimeError, "^places_worker_failed$"):
            future.result(3)
        self.assert_reaped(worker)

    def test_oversize(self):
        self.malformed("bad-length")

    def test_wrong_sequence(self):
        self.malformed("bad-id")

    def test_incomplete(self):
        self.malformed("bad-short")

    def test_invalid_headers(self):
        self.malformed("bad-body")

    def test_invalid_table(self):
        self.malformed("bad-table")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--fixture":
        fixture_child(sys.argv[2], int(sys.argv[3]))
    else:
        unittest.main()
