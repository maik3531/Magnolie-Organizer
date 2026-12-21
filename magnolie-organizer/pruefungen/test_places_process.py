"""Offline process and IPC tests. HTTP responses use anonymous local sockets only."""
from concurrent.futures import CancelledError
from dataclasses import replace
import hashlib
import http.client
import io
import os
from pathlib import Path
import re
import resource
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
            if mode.startswith("bad-group-"):
                spans = places._read(sock, 2 * places._SPAN.size, lambda: None)
                if mode == "bad-group-echo":
                    sock.sendall(header + spans[::-1])
                else:
                    sock.sendall(header + spans)
                    packet = {"status": 206, "body": b"abc", "headers": [
                        ("Content-Length", "3"), ("Content-Range", f"bytes 4-6/{SIZE}"), ("ETag", PIN.etag)]}
                    places._send_range(sock, packet, 4, 7)
                    # Replay the first valid range instead of the second.
                    places._send_range(sock, packet, 4, 7)
            elif mode == "bad-id":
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
            if mode == "batch":
                # Construct real HTTPS clients (including their SSL contexts),
                # then replace only connect with a separate local stream per client.
                self.sock, peer = socket.socketpair()
                self.sock.settimeout(self.timeout)
                with peer:
                    socket.send_fds(local, [b"S"], [peer.fileno()])
                return
            if mode == "dns":
                local.sendall(b"D")
                local.recv(1)
                raise AssertionError()
            self.sock = local.dup()

    places._PINS = {**places._PINS, KEY[1]: replace(PIN, footer_sha256=hashlib.sha256(footer()).hexdigest())}
    transport = (patch.object(http.client.HTTPSConnection, "connect", LocalHTTP.connect) if mode == "batch"
                 else patch.object(http.client, "HTTPSConnection", LocalHTTP))
    with transport, patch.object(socket, "getaddrinfo", side_effect=AssertionError):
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

    def request(self, peer=None):
        data = bytearray()
        while b"\r\n\r\n" not in data:
            chunk = (peer or self.parent).recv(1024)
            self.assertTrue(chunk)
            data.extend(chunk)
            self.assertLess(len(data), 4096)
        return data

    def batch_peer(self):
        data, fds, _, _ = socket.recv_fds(self.parent, 1, 1)
        self.assertEqual(data, b"S")
        fd, = fds
        peer = socket.socket(fileno=fd)
        self.addCleanup(peer.close)
        peer.settimeout(3)
        return peer

    def batch_request(self, peer):
        raw = self.request(peer)
        self.assertTrue(raw.startswith(f"GET {PIN.path} HTTP/1.1\r\n".encode()))
        self.assertIn(f"If-Match: {PIN.etag}\r\n".encode(), raw)
        self.assertIn(f"Host: {places._S3}\r\n".encode(), raw)
        a, b = re.search(rb"Range: bytes=(\d+)-(\d+)\r\n", raw).groups()
        return int(a), int(b) + 1

    def batch_reply(self, peer, span, etag=PIN.etag):
        start, end = span
        headers = (f"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes {start}-{end-1}/{SIZE}\r\n"
                   f"ETag: {etag}\r\nContent-Length: {end-start}\r\n\r\n").encode()
        body = bytes([start % 251]) * (end - start)
        if etag != PIN.etag:
            # The helper can close as soon as it sees the invalid ETag.
            peer.sendall(headers + body)
        else:
            peer.sendall(headers)
            peer.sendall(body)

    def test_group_parallel_limit_order_reuse_and_address_space(self):
        worker = self.start("batch")
        length = 2 * 1024**2
        spans = [(4 + i * length, 4 + (i + 1) * length) for i in (3, 0, 2, 1)]
        mutable = [list(span) for span in spans]
        future = worker.worker_ranges(*KEY, mutable)
        mutable.clear()
        # All four GETs must arrive before even the first response.
        peers = [self.batch_peer() for _ in spans]
        by_span = {self.batch_request(peer): peer for peer in peers}
        self.assertEqual(set(by_span), set(spans))
        pid = self.processes[0].pid
        soft, hard = resource.prlimit(pid, resource.RLIMIT_AS)
        self.assertTrue(0 < soft <= hard <= 256 * 1024**2)
        with self.assertRaises(RuntimeError):
            worker.worker_range(*KEY, 4, 7)
        for span in reversed(spans):
            self.batch_reply(by_span[span], span)
        packets = future.result(4)
        self.assertEqual(len(packets), 4)
        for packet, (start, end) in zip(packets, spans):
            self.assertEqual(packet["body"], bytes([start % 251]) * (end - start))
        status = Path(f"/proc/{pid}/status").read_text()
        peak = int(re.search(r"VmPeak:\s+(\d+) kB", status).group(1))
        self.assertLessEqual(peak * 1024, soft)
        print(f"Places helper peak with four 2 MiB ranges: {peak} KiB")
        # A fifth range must wait for one of the same four sockets.
        spans = [(4 + 3 * i, 7 + 3 * i) for i in range(5)]
        future = worker.worker_ranges(*KEY, spans)
        by_span = {self.batch_request(peer): peer for peer in peers}
        self.assertEqual(set(by_span), set(spans[:4]))
        peer = by_span[spans[0]]
        self.batch_reply(peer, spans[0])
        self.assertEqual(self.batch_request(peer), spans[4])
        self.batch_reply(peer, spans[4])
        for span in spans[1:4]:
            self.batch_reply(by_span[span], span)
        self.assertEqual([p["body"] for p in future.result(2)], [bytes([a]) * 3 for a, _ in spans])
        self.assert_reaped(worker)
        self.assertEqual(self.parent.recv(1), b"")
        for peer in peers:
            self.assertEqual(peer.recv(1), b"")

    def test_group_reuses_single_connection_without_retry_on_disconnect(self):
        worker = self.start("batch")
        future = worker.worker_range(*KEY, 4, 7)
        peer = self.batch_peer()
        self.assertEqual(self.batch_request(peer), (4, 7))
        self.batch_reply(peer, (4, 7))
        self.assertEqual(future.result(2)["body"], b"\x04" * 3)
        group = worker.worker_ranges(*KEY, [(7, 10)])
        self.assertEqual(self.batch_request(peer), (7, 10))
        peer.close()
        with self.assertRaisesRegex(RuntimeError, "^places_worker_failed$"):
            group.result(3)
        self.assert_reaped(worker)
        self.assertEqual(self.parent.recv(1), b"")

    def test_group_failure_discards_other_ranges(self):
        worker = self.start("batch")
        future = worker.worker_ranges(*KEY, [(4, 7), (7, 10)])
        peers = [self.batch_peer(), self.batch_peer()]
        by_span = {self.batch_request(peer): peer for peer in peers}
        self.batch_reply(by_span[4, 7], (4, 7))
        self.batch_reply(by_span[7, 10], (7, 10), '"other"')
        with self.assertRaisesRegex(RuntimeError, "^places_worker_failed$"):
            future.result(3)
        self.assert_reaped(worker)

    def malformed_group(self, mode):
        worker = self.start(mode)
        with self.assertRaisesRegex(RuntimeError, "^places_worker_failed$"):
            worker.worker_ranges(*KEY, [(4, 7), (7, 10)]).result(3)
        self.assert_reaped(worker)

    def test_group_verifies_descriptor_echo(self):
        self.malformed_group("bad-group-echo")

    def test_group_verifies_every_reply(self):
        self.malformed_group("bad-group-replay")

    def blocked_group(self, action):
        worker = self.start("batch", timeout=2 if action == "timeout" else 10)
        future = worker.worker_ranges(*KEY, [(4, 7), (7, 10)])
        peers = [self.batch_peer(), self.batch_peer()]
        for peer in peers:
            self.batch_request(peer)
        if action == "stop":
            worker.stop()
        elif action == "revoke":
            self.allowed.clear()
        elif action == "cancel":
            self.assertTrue(future.cancel())
        worker.closed.result(3)
        exception = {"timeout": TimeoutError, "cancel": CancelledError}.get(action, InterruptedError)
        with self.assertRaises(exception):
            future.result(1)
        self.assert_reaped(worker)
        for peer in peers:
            self.assertEqual(peer.recv(1), b"")

    def test_group_stop(self):
        self.blocked_group("stop")

    def test_group_revoked(self):
        self.blocked_group("revoke")

    def test_group_cancelled(self):
        self.blocked_group("cancel")

    def test_group_timeout(self):
        self.blocked_group("timeout")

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
        n = 2 * 1024**2
        oversized = [(4 + i*n, 4 + (i+1)*n) for i in range(4)] + [(4 + 4*n, 5 + 4*n)]
        for ranges in (oversized, [(4, 5 + n)], [(4, 6), (5, 7)], [(True, 7)], []):
            with self.assertRaises(ValueError):
                worker.worker_ranges(*KEY, ranges)
        with self.assertRaises(ValueError):
            worker.worker_ranges(KEY[0], "00000", [(4, 7)])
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
