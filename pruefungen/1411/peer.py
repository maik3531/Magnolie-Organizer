"""Synthetic Linux peer using the checked-out Organizer's file envelopes."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import uuid

sys.path.insert(0, str(Path("magnolie-organizer/bin").resolve()))
from magnolie_file_offer import validate_offer, create_offer
from magnolie_file_accept_message import parse_acceptance
from magnolie_file_chunk_message import parse_request, RESULT
from magnolie_file_saved_message import parse_saved

def emit(message):
    print(json.dumps(message, separators=(",", ":")), flush=True)

with tempfile.TemporaryDirectory() as work:
    source = Path(work) / "synthetic.bin"
    source.write_bytes(bytes(range(256))*256 + bytes(range(4)))
    seed = json.loads(input())
    now = seed["created_ms"]
    manifest = validate_offer(seed, "sender_fixture_01", "receiver_fixture_01", now=now)
    member, = manifest.files
    assert hashlib.sha256(source.read_bytes()).hexdigest() == member.sha256
    offer = create_offer(manifest, now=now)
    emit(offer)
    choice = parse_acceptance(json.loads(input()), now=now)
    assert choice.offer_id == offer["message_id"]
    keys = ("transfer_id", "manifest_sha256", "acceptance_sha256", "permission_epoch", "destination_token")
    with source.open("rb") as stream:
        for index in range(2):
            request = json.loads(input())
            body = parse_request(request, now=now)
            assert body["file_id"] == member.id and body["chunk_index"] == index
            assert all(body[k] == getattr(choice, k) for k in keys)
            data = stream.read(65536)
            body.update(request_id=request["message_id"], data_base64=base64.b64encode(data).decode(),
                        data_sha256=hashlib.sha256(data).hexdigest())
            emit(dict(type="message", v=1, message_id=str(uuid.uuid4()), kind=RESULT, created_ms=now,
                      expires_ms=request["expires_ms"], body=body))
        assert not stream.read(1)
    saved = parse_saved(json.loads(input()), manifest, now=now)
    assert all(getattr(saved, k) == getattr(choice, k) for k in keys)
    assert saved.receipts[0].size == 65540 and saved.receipts[0].sha256 == member.sha256
    print("SAVED 65540", flush=True)
