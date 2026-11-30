"""Issue #873: real loopback OpenSSH/SFTP, with synthetic storage replies.

These checks do not mount FUSE, open Nemo, or use an Android phone. Multiplex
checks are skipped only when the execution host denies AF_UNIX sockets. All
other protocol, host-pin, deadline and stream checks remain native.
"""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import magnolie_kde_capacity as capacity
from kde_capacity_fixture import (
    CapacitySftpFixture, MultiplexUnavailable, SftpStatus, SpaceReply, StatvfsReply,
)


NATIVE = bool(shutil.which("ssh") and importlib.util.find_spec("paramiko"))


@unittest.skipUnless(NATIVE, "Native fixture needs OpenSSH and test-only Paramiko")
class CapacityNativeTests(unittest.TestCase):
    def description(self, fixture, path="/", paths=("/storage/primary", "/storage/sd")):
        return SimpleNamespace(path=path, storage_paths=paths,
            storage_names=(), port=fixture.port, user=fixture.username)

    def probe_direct(self, fixture, description=None, *, current=lambda: True, timeout=2):
        process = subprocess.Popen(fixture.ssh_command(multiplex=False),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        try:
            stream = capacity._ProcessStream(process, current, time.monotonic() + timeout)
            return capacity.probe_stream_capacity(stream, stream,
                description or self.description(fixture), current)
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1)
            process.stdout.close()

    def test_real_pinned_stream_preserves_distinct_paths_and_exact_bytes(self):
        with CapacitySftpFixture(fragment_size=2, replies={
            "/storage/primary": StatvfsReply(bsize=8192, frsize=512,
                blocks=800, bfree=200, bavail=100),
            "/storage/sd": StatvfsReply(frsize=1024, blocks=2000, bfree=0, bavail=0),
        }) as fixture:
            result = self.probe_direct(fixture)
            self.assertEqual(result["state"], "unknown")
            self.assertEqual(result["reason"], "virtual_root")
            self.assertEqual([p["total_bytes"] for p in result["paths"]], ["409600", "2048000"])
            self.assertEqual(result["paths"][0]["used_bytes"], "307200")
            self.assertEqual(result["paths"][1]["available_bytes"], "0")
            self.assertEqual([r["path"] for r in fixture.requests],
                             ["/storage/primary", "/storage/sd"])
            self.assertEqual(fixture.authentication_successes, 1)
            self.assertFalse(fixture.errors)

    def test_real_mina_reply_is_partial_and_virtual_root_is_never_requested(self):
        for mode in ("supported", "supported2"):
            with self.subTest(mode=mode), CapacitySftpFixture(mode=mode, replies={
                "/storage/primary": SpaceReply(total=987654321, unused=123456789),
                "/storage/sd": SftpStatus(8),
            }) as fixture:
                result = self.probe_direct(fixture)
                self.assertEqual(result["paths"][0]["state"], "partial")
                self.assertEqual(result["paths"][0]["total_bytes"], "987654321")
                self.assertIsNone(result["paths"][0]["available_bytes"])
                self.assertEqual(result["paths"][1]["reason"], "extension_unsupported")
                self.assertNotIn("/", [r["path"] for r in fixture.requests])
                self.assertFalse(fixture.errors)

    def test_real_server_without_extension_is_not_asked_for_fabricated_capacity(self):
        with CapacitySftpFixture(mode="none") as fixture:
            result = self.probe_direct(fixture)
            self.assertTrue(all(p["reason"] == "extension_unsupported" for p in result["paths"]))
            self.assertFalse(fixture.requests)
            self.assertEqual(fixture.authentication_successes, 1)

    def test_wrong_pinned_key_returns_unknown_before_any_authentication(self):
        import paramiko
        with CapacitySftpFixture() as fixture:
            wrong_key = paramiko.RSAKey.generate(2048)
            fixture.known_hosts_path.write_text(
                f"[{fixture.host}]:{fixture.port} {wrong_key.get_name()} {wrong_key.get_base64()}\n",
                encoding="ascii")
            result = self.probe_direct(fixture)
            self.assertEqual(result["state"], "unknown")
            self.assertTrue(all(p["total_bytes"] is None for p in result["paths"]))
            self.assertEqual(fixture.authentication_successes, 0)
            self.assertFalse(fixture.requests)

    def test_silent_remote_server_reaches_product_deadline(self):
        with CapacitySftpFixture(stall=True) as fixture:
            started = time.monotonic()
            result = self.probe_direct(fixture, timeout=1.0)
            self.assertEqual(result["reason"], "timeout")
            self.assertLess(time.monotonic() - started, 2.5)
            self.assertTrue(fixture.requests)
            self.assertTrue(all(p["total_bytes"] is None for p in result["paths"]))

    def test_source_change_invalidates_reply_from_real_channel(self):
        with CapacitySftpFixture() as fixture:
            result = self.probe_direct(fixture, current=lambda: not fixture.requests)
            self.assertEqual(result["reason"], "source_changed")
            self.assertTrue(all(p["total_bytes"] is None for p in result["paths"]))

    def test_product_mux_reuses_single_login_and_never_reauthenticates_missing_master(self):
        with CapacitySftpFixture() as fixture:
            try:
                fixture.start_master()
            except MultiplexUnavailable as error:
                self.skipTest(str(error))
            description = self.description(fixture)
            for _ in range(2):
                result = capacity.probe_multiplexed_capacity(
                    shutil.which("ssh"), str(fixture.control_path), fixture.host,
                    description, lambda: True, timeout=2)
                self.assertTrue(all(p["state"] == "known" for p in result["paths"]))
            self.assertEqual(fixture.authentication_successes, 1)
            self.assertEqual(fixture.connection_count, 1)
            fixture.close_master()
            result = capacity.probe_multiplexed_capacity(
                shutil.which("ssh"), str(fixture.control_path), fixture.host,
                description, lambda: True, timeout=2)
            self.assertEqual(result["state"], "unknown")
            self.assertEqual(fixture.authentication_successes, 1)
            self.assertEqual(fixture.connection_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
