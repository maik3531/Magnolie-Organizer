"""#1411: exercise the existing v1 boundaries without a phone or user profile.

These checks do not assume that the file manager uses this protocol.
Run directly with Python 3 and the Organizer's cryptography dependency.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
import unittest
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import magnolie_phone_ack
from magnolie_file_accept_message import parse_acceptance
from magnolie_file_acceptance import NativeAcceptedTransfer
from magnolie_file_offer import create_offer
from magnolie_file_receive import NativeFileReceiveOperation
from magnolie_file_saved_message import parse_saved
from magnolie_file_transfer import (CHUNK_BYTES, FileManifest, ManifestFile,
                                    NativeTransferBinding, TransferError)
from magnolie_telefon import PhoneService, is_reserved_file_message
from magnolie_transfer_job_catalog import NativeJobCatalogIdentity, ProtectedTransferJobCatalog


class FileEvidence(unittest.TestCase):
    now = 1_800_000_000_000

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.target = root / "destination"
        parent = root / "private"
        self.target.mkdir(mode=0o700)
        parent.mkdir(mode=0o700)
        self.live = NativeTransferBinding("desktop_fixture_01", "phone_fixture_01",
                                          "d"*64, "e"*64, "f"*64, "0"*64)
        self.data = b"Z" * CHUNK_BYTES + b"1411"
        self.member = ManifestFile("c"*32, "synthetic.bin", len(self.data), sha256(self.data).hexdigest())
        self.manifest = FileManifest("a"*32, "b"*32, self.live.sender_id, self.live.receiver_id,
                                     (self.member,), len(self.data))
        self.offer = create_offer(self.manifest, now=self.now)
        cipher = AESGCM(AESGCM.generate_key(bit_length=256))

        def seal(plain, domain):
            nonce = os.urandom(12)
            return nonce + cipher.encrypt(nonce, plain, domain.encode())

        def unseal(blob, domain):
            return cipher.decrypt(blob[:12], blob[12:], domain.encode())

        identity = NativeJobCatalogIdentity(self.live.receiver_id, self.live.receiver_identity_sha256)
        catalog = ProtectedTransferJobCatalog(parent=parent, identity=identity, seal=seal,
                                               unseal=unseal, create=True)
        self.addCleanup(catalog.close)
        current = lambda: self.live
        selection = NativeAcceptedTransfer.capture(self.manifest, self.live,
                        {self.member.id: self.member.path}, self.target, current)
        self.op = NativeFileReceiveOperation.accept(catalog, selection, current, seal,
                                                    unseal, lambda _, action: action())
        self.addCleanup(self.op.close)

    def accept(self):
        return self.op.acceptance_message(self.offer, now=self.now + 1)

    def save(self):
        self.accept()
        self.op.receive_chunk(self.member.id, 0, self.data[:CHUNK_BYTES])
        self.op.receive_chunk(self.member.id, 1, self.data[CHUNK_BYTES:])
        self.op.publish_completed()
        self.op.commit_saved_receipts()
        return self.op.saved_receipt_message(now=self.now + 2)

    def test_linux_routes_offer_rejection_separately_from_file_replies(self):
        # Exercise the actual router with an isolated channel, no media settings
        # attempt, no persistent outbox message and no listeners or paired users.
        phone = PhoneService.__new__(PhoneService)
        channel = object()
        peer = dict(device_id=self.live.receiver_id, static_public="fixture")
        phone.lock = RLock()
        phone.store = Mock()
        phone.store.outbox_message.return_value = None
        phone.store.outbox_policy.return_value = None
        phone.contact_requests, phone.developer_requests = {}, {}
        phone.time_control_requests, phone.mcp_status_requests = {}, {}
        route = Mock()
        route.receive_media_ack.return_value = False
        binding = SimpleNamespace(generation=1)
        phone._native_file_connections = {channel: route}
        phone._file_channel_bindings = {channel: binding}
        phone._current_native_file_binding = Mock(return_value=binding)
        ack = dict(type="ack", message_id=self.offer["message_id"],
                   status="rejected", error="unsupported")
        phone._payload(peer, channel, ack)
        route.receive_media_ack.assert_called_once_with(ack)
        route.receive.assert_not_called()
        phone.store.acknowledge.assert_called_once_with(peer["device_id"], ack["message_id"], None)
        accepted = self.accept()
        phone._payload(peer, channel, accepted)
        route.receive.assert_called_once_with(accepted)
        phone._current_native_file_binding.return_value = None
        with self.assertRaisesRegex(ValueError, "file_desktop_native_route_unavailable"):
            phone._payload(peer, channel, accepted)
        route.receive.assert_called_once_with(accepted)

    def test_generic_reply_cannot_replace_either_file_message(self):
        for status, error in (("rejected", "unsupported"), ("rejected", "not_granted"),
                              ("accepted", "none"), ("duplicate", "none")):
            with self.subTest(status=status, error=error):
                ack = dict(type="ack", message_id=self.offer["message_id"], status=status, error=error)
                magnolie_phone_ack.validate(ack)
                self.assertFalse(is_reserved_file_message(ack))
                with self.assertRaises(TransferError):
                    parse_acceptance(ack, now=self.now)
                with self.assertRaises(TransferError):
                    parse_saved(ack, self.manifest, now=self.now)

    def test_acceptance_precedes_any_bytes(self):
        message = self.accept()
        self.assertTrue(is_reserved_file_message(message))
        accepted = parse_acceptance(message, now=self.now + 1)
        self.assertEqual(accepted.offer_id, self.offer["message_id"])
        self.assertEqual(accepted.destination_token, self.live.destination_token)
        self.assertEqual(self.op.progress().verified_bytes, 0)
        self.assertFalse((self.target / self.member.path).exists())
        with self.assertRaises(TransferError):
            parse_saved(message, self.manifest, now=self.now + 1)

    def test_offer_deadline_is_exclusive(self):
        deadline = self.offer["expires_ms"]
        message = self.op.acceptance_message(self.offer, now=deadline - 1)
        self.assertEqual(message["expires_ms"], deadline)
        with self.assertRaises(TransferError):
            self.op.acceptance_message(self.offer, now=deadline)
        with self.assertRaises(TransferError):
            parse_acceptance(message, now=deadline)

    def test_cancelled_operation_does_not_confirm(self):
        self.op.close()
        with self.assertRaises(TransferError):
            self.accept()
        with self.assertRaises(TransferError):
            self.op.saved_receipt_message(now=self.now + 2)

    def test_withdrawn_binding_blocks_acceptance(self):
        self.live = None
        with self.assertRaises(TransferError):
            self.accept()

    def test_changed_binding_blocks_chunk(self):
        self.accept()
        self.live = replace(self.live, permission_epoch="1"*64)
        with self.assertRaises(TransferError):
            self.op.receive_chunk(self.member.id, 0, self.data[:CHUNK_BYTES])
        self.assertFalse((self.target / self.member.path).exists())

    def test_changed_destination_blocks_confirmation_even_after_save(self):
        self.save()
        self.live = replace(self.live, destination_token="2"*64)
        with self.assertRaises(TransferError):
            self.op.saved_receipt_message(now=self.now + 3)
        self.assertEqual((self.target / self.member.path).read_bytes(), self.data)

    def test_bytes_and_visible_file_are_not_yet_a_receipt(self):
        self.accept()
        for index in range(2):
            self.op.receive_chunk(self.member.id, index, self.data[index*CHUNK_BYTES:(index+1)*CHUNK_BYTES])
            with self.assertRaises(TransferError):
                self.op.saved_receipt_message(now=self.now + 2)
        self.op.publish_completed()
        self.assertEqual((self.target / self.member.path).read_bytes(), self.data)
        with self.assertRaises(TransferError):
            self.op.saved_receipt_message(now=self.now + 2)
        self.op.commit_saved_receipts()
        result = self.op.saved_receipt_message(now=self.now + 2)
        receipt, = parse_saved(result, self.manifest, now=self.now + 2).receipts
        self.assertEqual((receipt.file_id, receipt.size, receipt.sha256),
                         (self.member.id, len(self.data), sha256(self.data).hexdigest()))

    def test_invalid_or_expired_receipt_is_not_success(self):
        good = self.save()
        with self.assertRaises(TransferError):
            parse_saved(good, self.manifest, now=good["expires_ms"])
        for field, value in (("size", 1), ("sha256", "0"*64), ("file_id", "9"*32),
                             ("receipt_sha256", "")):
            with self.subTest(field=field):
                bad = deepcopy(good)
                bad["body"]["receipts"][0][field] = value
                with self.assertRaises(TransferError):
                    parse_saved(bad, self.manifest, now=self.now + 2)
        good["body"]["receipts"].clear()
        with self.assertRaises(TransferError):
            parse_saved(good, self.manifest, now=self.now + 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
