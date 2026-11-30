#!/usr/bin/env python3
"""Independent native SSH/SFTP fixture checks; no product API is assumed."""
import importlib.util
import shutil
import struct
import subprocess
import unittest

from kde_capacity_fixture import (
    CapacitySftpFixture, MultiplexUnavailable, SftpStatus, SpaceReply, StatvfsReply,
    SPACE_AVAILABLE, STATVFS, capacity_request, init_packet,
)


def packets(data):
    result = []
    offset = 0
    while offset < len(data):
        if len(data) - offset < 4:
            raise AssertionError("Incomplete fixture packet length")
        size, = struct.unpack_from(">I", data, offset)
        offset += 4
        if size > len(data) - offset:
            raise AssertionError("Incomplete fixture packet")
        result.append(data[offset:offset + size])
        offset += size
    return result


NATIVE = bool(shutil.which("ssh") and importlib.util.find_spec("paramiko"))


@unittest.skipUnless(NATIVE, "Native fixture needs OpenSSH and test-only Paramiko")
class CapacityFixtureNativeTests(unittest.TestCase):
    def exchange(self, fixture, *requests):
        result = subprocess.run(fixture.ssh_command(multiplex=fixture._master is not None),
            input=init_packet() + b"".join(requests), capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertFalse(fixture.errors)
        return packets(result.stdout)

    def test_pinned_master_serves_distinct_paths_and_reuses_authentication(self):
        with CapacitySftpFixture(replies={
            "/storage/primary": StatvfsReply(bsize=4096, frsize=512,
                blocks=80, bfree=20, bavail=10, fsid=17),
            "/storage/sd": StatvfsReply(bsize=8192, frsize=1024,
                blocks=160, bfree=30, bavail=0, fsid=29),
        }) as fixture:
            try:
                fixture.start_master()
            except MultiplexUnavailable as error:
                self.skipTest(str(error))
            first = self.exchange(fixture, capacity_request(7, STATVFS, "/storage/primary"))
            second = self.exchange(fixture, capacity_request(8, STATVFS, "/storage/sd"))
            self.assertEqual(first[0][:5], b"\x02\x00\x00\x00\x03")
            self.assertEqual(struct.unpack(">BI11Q", first[1])[:7],
                             (201, 7, 4096, 512, 80, 20, 10))
            self.assertEqual(struct.unpack(">BI11Q", second[1])[:7],
                             (201, 8, 8192, 1024, 160, 30, 0))
            self.assertEqual([entry["path"] for entry in fixture.requests],
                             ["/storage/primary", "/storage/sd"])
            self.assertEqual(fixture.authentication_successes, 1)
            self.assertEqual(fixture.password_authentications, 0)
            self.assertEqual(fixture.connection_count, 1)
            self.assertEqual(fixture.subsystem_count, 2)
            temporary_root = fixture.root
        self.assertFalse(temporary_root.exists())

    def test_mina_compatible_space_available_preserves_unknown_user_fields(self):
        with CapacitySftpFixture(mode="space-available", replies={
            "/primary": SpaceReply(total=987654321, unused=123456789)
        }, fragment_size=1) as fixture:
            response = self.exchange(fixture,
                capacity_request(9, SPACE_AVAILABLE, "/primary"))
            self.assertIn(b"supported2", response[0])
            self.assertEqual(struct.unpack(">BI4QI", response[1]),
                             (201, 9, 987654321, 123456789, 0, 0, 0))

    def test_missing_extension_and_virtual_root_return_unsupported(self):
        with CapacitySftpFixture(mode="none") as fixture:
            response = self.exchange(fixture, capacity_request(10, STATVFS, "/"))
            self.assertEqual(response[0], b"\x02\x00\x00\x00\x03")
            self.assertEqual(struct.unpack(">BII", response[1][:9]), (101, 10, 8))

    def test_remote_denial_is_an_error_not_a_capacity(self):
        with CapacitySftpFixture(replies={"/denied": SftpStatus(3, "Denied fixture root")}) as fixture:
            response = self.exchange(fixture, capacity_request(11, STATVFS, "/denied"))
            self.assertEqual(struct.unpack(">BII", response[1][:9]), (101, 11, 3))

    def test_wrong_host_key_cannot_authenticate(self):
        import paramiko
        with CapacitySftpFixture() as fixture:
            wrong_key = paramiko.RSAKey.generate(2048)
            fixture.known_hosts_path.write_text(
                f"[{fixture.host}]:{fixture.port} {wrong_key.get_name()} {wrong_key.get_base64()}\n",
                encoding="ascii")
            result = subprocess.run(fixture.ssh_command(multiplex=False),
                input=init_packet(), capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(fixture.authentication_successes, 0)
            self.assertEqual(fixture.subsystem_count, 0)
            self.assertFalse(fixture.requests)


if __name__ == "__main__":
    unittest.main(verbosity=2)
