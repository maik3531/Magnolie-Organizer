"""Issue #873: independent SFTP vectors exercise the product capacity parser."""
import io
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import magnolie_kde_capacity as capacity
from kde_capacity_fixture import (
    SftpStatus, SpaceReply, StatvfsReply, SPACE_AVAILABLE, STATVFS,
    capacity_request, frame, init_packet, version_packet, wire_string,
)


def report(path="/storage/primary", paths=()):
    return SimpleNamespace(path=path, storage_paths=tuple(paths),
                           storage_names=(), port=1739, user="fixture")


class CapacityProtocolTests(unittest.TestCase):
    def probe(self, payload, *, description=None, current=lambda: True):
        output = io.BytesIO()
        result = capacity.probe_stream_capacity(
            io.BytesIO(payload), output, description or report(), current)
        return result, output.getvalue()

    def assert_unknown(self, result, reason):
        self.assertEqual(result["state"], "unknown")
        self.assertEqual(result["reason"], reason)
        for key in ("total_bytes", "free_bytes", "available_bytes", "used_bytes"):
            self.assertIsNone(result[key])

    def test_fragment_size_and_reserved_blocks_are_distinct(self):
        result, sent = self.probe(version_packet("statvfs") +
            StatvfsReply(bsize=8192, frsize=512, blocks=80, bfree=20, bavail=10).packet(1))
        self.assertEqual(result["state"], "known")
        self.assertEqual([result[k] for k in
            ("total_bytes", "free_bytes", "available_bytes", "used_bytes")],
            ["40960", "10240", "5120", "30720"])
        self.assertEqual(result["storage_kind"], "unknown")
        self.assertEqual(sent, init_packet() + capacity_request(1, STATVFS, "/storage/primary"))

    def test_full_statvfs_filesystem_has_known_zero_free(self):
        result, _ = self.probe(version_packet("statvfs") +
            StatvfsReply(frsize=1, blocks=100, bfree=0, bavail=0).packet(1))
        self.assertEqual(result["state"], "known")
        self.assertEqual(result["free_bytes"], "0")
        self.assertEqual(result["available_bytes"], "0")
        self.assertEqual(result["used_bytes"], "100")

    def test_real_1000_gib_response_is_not_rejected_by_number(self):
        blocks = 1000 * 1024 * 1024
        result, _ = self.probe(version_packet("statvfs") +
            StatvfsReply(frsize=1024, blocks=blocks, bfree=blocks, bavail=blocks).packet(1))
        self.assertEqual(result["state"], "known")
        self.assertEqual(result["total_bytes"], "1073741824000")

    def test_values_above_javascript_integer_precision_remain_exact(self):
        result, _ = self.probe(version_packet("statvfs") +
            StatvfsReply(frsize=1, blocks=(1 << 53) + 17, bfree=17, bavail=16).packet(1))
        self.assertEqual(result["total_bytes"], "9007199254741009")
        self.assertEqual(result["used_bytes"], "9007199254740992")

    def test_missing_or_incompatible_extension_sends_no_capacity_request(self):
        for mode in ("none", "statvfs-v1"):
            with self.subTest(mode=mode):
                result, sent = self.probe(version_packet(mode))
                self.assert_unknown(result, "extension_unsupported")
                self.assertEqual(sent, init_packet())

    def test_virtual_root_without_advertised_paths_is_not_probed(self):
        result, sent = self.probe(b"", description=report("/"))
        self.assert_unknown(result, "virtual_root")
        self.assertEqual(result["paths"], [])
        self.assertEqual(sent, b"")

    def test_two_advertised_paths_are_not_summed_or_called_phone_total(self):
        first = StatvfsReply(frsize=1, blocks=100, bfree=20, bavail=10)
        second = StatvfsReply(frsize=1, blocks=200, bfree=30, bavail=0)
        result, sent = self.probe(version_packet("statvfs") + first.packet(1) + second.packet(2),
            description=report("/", ("/primary", "/sd")))
        self.assert_unknown(result, "virtual_root")
        self.assertEqual([p["total_bytes"] for p in result["paths"]], ["100", "200"])
        self.assertEqual(sent, init_packet() + capacity_request(1, STATVFS, "/primary")
                         + capacity_request(2, STATVFS, "/sd"))

    def test_duplicate_offered_path_is_measured_once(self):
        result, sent = self.probe(version_packet("statvfs") + StatvfsReply().packet(1),
            description=report("/", ("/primary", "/primary")))
        self.assertEqual(len(result["paths"]), 1)
        self.assertEqual(sent, init_packet() + capacity_request(1, STATVFS, "/primary"))

    def test_siblings_parents_and_virtual_roots_are_never_substituted(self):
        offered = ("/mount/child", "/mountain", "/mount/../other", "/")
        result, sent = self.probe(version_packet("statvfs") + StatvfsReply().packet(1),
            description=report("/mount", offered))
        self.assertEqual(sent, init_packet() + capacity_request(1, STATVFS, "/mount/child"))
        self.assertEqual([p["state"] for p in result["paths"]],
                         ["known", "unknown", "unknown", "unknown"])
        self.assertIsNone(result["total_bytes"])

    def test_remote_error_is_path_specific_and_discards_untrusted_message(self):
        result, _ = self.probe(version_packet("statvfs") +
            SftpStatus(3, "secret/error/path\n").packet(1) + StatvfsReply().packet(2),
            description=report("/", ("/denied", "/primary")))
        self.assertEqual(result["paths"][0]["reason"], "permission_denied")
        self.assertEqual(result["paths"][1]["state"], "known")
        self.assertNotIn("secret", str(result))

    def test_unsupported_statvfs_can_use_advertised_space_available(self):
        result, sent = self.probe(version_packet("both") + SftpStatus().packet(1) +
                                  SpaceReply(total=1000, unused=200).packet(2))
        self.assertEqual(result["source"], SPACE_AVAILABLE)
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["used_bytes"], "800")
        self.assertEqual(sent, init_packet() + capacity_request(1, STATVFS, "/storage/primary")
                         + capacity_request(2, SPACE_AVAILABLE, "/storage/primary"))

    def test_mina_unknown_fields_do_not_mean_zero_available(self):
        for mode in ("supported", "supported2", "space-available"):
            with self.subTest(mode=mode):
                result, _ = self.probe(version_packet(mode) +
                                      SpaceReply(total=1000, unused=200).packet(1))
                self.assertEqual(result["state"], "partial")
                self.assertEqual(result["total_bytes"], "1000")
                self.assertEqual(result["free_bytes"], "200")
                self.assertIsNone(result["available_bytes"])
                self.assertEqual(result["used_bytes"], "800")

    def test_all_zero_space_available_fields_are_unknown(self):
        result, _ = self.probe(version_packet("space-available") +
                              SpaceReply(total=0, unused=0).packet(1))
        self.assert_unknown(result, "no_capacity_values")

    def test_space_available_zero_free_does_not_claim_full(self):
        result, _ = self.probe(version_packet("space-available") +
                              SpaceReply(total=1000, unused=0).packet(1))
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["total_bytes"], "1000")
        self.assertIsNone(result["free_bytes"])
        self.assertIsNone(result["used_bytes"])

    def test_bad_statvfs_arithmetic_is_not_displayable(self):
        invalid = [StatvfsReply(frsize=0), StatvfsReply(blocks=0),
            StatvfsReply(blocks=100, bfree=101, bavail=1),
            StatvfsReply(blocks=100, bfree=10, bavail=11),
            StatvfsReply(frsize=2, blocks=1 << 63, bfree=0, bavail=0)]
        for reply in invalid:
            with self.subTest(reply=reply):
                result, _ = self.probe(version_packet("statvfs") + reply.packet(1))
                self.assert_unknown(result, "invalid_values")

    def test_bad_space_available_arithmetic_is_not_displayable(self):
        for reply in (SpaceReply(total=100, unused=101),
                      SpaceReply(user_total=10, user_unused=11)):
            with self.subTest(reply=reply):
                result, _ = self.probe(version_packet("space-available") + reply.packet(1))
                self.assert_unknown(result, "invalid_values")

    def test_wrong_request_id_response_type_length_and_status_are_rejected(self):
        valid = StatvfsReply().packet(1)
        invalid = [StatvfsReply().packet(99), valid[:-1],
            frame(valid[4:] + b"unexpected"), struct.pack(">I", 65537),
            frame(b"\xc9\x00\x00"), frame(b"\x69" + valid[5:]), SftpStatus(0).packet(1)]
        for reply in invalid:
            with self.subTest(reply=reply[:10]):
                result, _ = self.probe(version_packet("statvfs") + reply)
                self.assert_unknown(result, "invalid_response")

    def test_bad_version_and_mina_count_cannot_authorize_a_request(self):
        invalid = [frame(b"\x02" + struct.pack(">I", 6)),
            frame(b"\x02\x00\x00\x00\x03" + wire_string("supported2")
                  + wire_string(bytes(24) + struct.pack(">I", 0xffffffff)))]
        for hello in invalid:
            with self.subTest(hello=hello[:10]):
                result, sent = self.probe(hello)
                self.assert_unknown(result, "invalid_response")
                self.assertEqual(sent, init_packet())

    def test_source_change_discards_values_already_read(self):
        hello = version_packet("statvfs")
        reply = StatvfsReply().packet(1)
        valid = [True]

        class ChangedReader(io.BytesIO):
            def read(self, size):
                result = super().read(size)
                if self.tell() >= len(hello) + len(reply):
                    valid[0] = False
                return result

        result = capacity.probe_stream_capacity(ChangedReader(hello + reply),
            io.BytesIO(), report(), lambda: valid[0])
        self.assert_unknown(result, "source_changed")
        self.assertTrue(all(p["total_bytes"] is None for p in result["paths"]))

    def test_short_reads_and_writes_still_form_one_exact_request(self):
        class ShortReader(io.BytesIO):
            def read(self, size):
                return super().read(min(size, 1))

        class ShortWriter(io.BytesIO):
            def write(self, data):
                return super().write(data[:3])

        writer = ShortWriter()
        result = capacity.probe_stream_capacity(
            ShortReader(version_packet("statvfs") + StatvfsReply().packet(1)),
            writer, report(), lambda: True)
        self.assertEqual(result["state"], "known")
        self.assertEqual(writer.getvalue(), init_packet()
                         + capacity_request(1, STATVFS, "/storage/primary"))

    def test_absent_mount_source_does_not_even_start_negotiation(self):
        result, sent = self.probe(b"", current=lambda: False)
        self.assert_unknown(result, "source_changed")
        self.assertEqual(sent, b"")


if __name__ == "__main__":
    unittest.main(verbosity=2)
