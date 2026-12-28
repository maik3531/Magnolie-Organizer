"""Images in a video album: verify every staged member before publishing any."""
from base64 import b64decode
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from test_file_receive import fixture, description, assert_no_publication
from test_media_relocation_record import GIF_HEADER, GIF_FRAME, ANIMATED
from magnolie_file_acceptance import NativeAcceptedTransfer
from magnolie_file_media_history import NativeMediaHistory, SourceMediaEntry
from magnolie_file_receive import NativeFileReceiveOperation
from magnolie_file_transfer import CHUNK_BYTES, TransferError


def original_video():
    data = b64decode(Path(__file__).with_name("fixture-original-media.mp4.base64").read_bytes())
    assert sha256(data).hexdigest() == "283bb926b4f67da64d30c352aaaea6937976b98a3fdbc68b0ecc0ac764407f82"
    return data


def staged(f, payloads, resumed, *, corrupt_last=False):
    base = description(payloads[0])
    files = tuple(replace(description(data).files[0], id=f"{i+1:032x}", path=f"Photos/{i}.mp4")
                  for i, data in enumerate(payloads))
    manifest = replace(base, files=files, total_bytes=sum(map(len, payloads)))
    accepted = NativeAcceptedTransfer.capture(manifest, f.binding, {item.id: item.path for item in files},
        f.destination, lambda: f.current)
    history = NativeMediaHistory(accepted.fingerprint, manifest.fingerprint, "a"*64, str(uuid4()), "b"*64,
        "video", True, ((str(uuid4()), len(files)),),
        tuple(SourceMediaEntry(item.id, sha256(item.id.encode()).hexdigest(), "video") for item in files))
    op = NativeFileReceiveOperation.accept(f.catalog, accepted, lambda: f.current,
        f.cipher.seal, f.cipher.open, lambda _, action: action(), media_history=history)
    f.operations.append(op)
    for item, data in zip(files, payloads):
        if corrupt_last and item == files[-1]:
            data = data[:-1] + bytes([data[-1] ^ 1])
        for index in range(item.chunks):
            op.receive_chunk(item.id, index, data[index*CHUNK_BYTES:(index+1)*CHUNK_BYTES])
    if resumed:
        op.close()
        job, = f.catalog.jobs()
        op = f.resume(job)
    assert op._index.media_history == history
    assert op.progress().checkpoint_verified_bytes == manifest.total_bytes
    return op


def unpublished_state(f, op):
    publisher = op._publisher
    cache = f.destination / (".magnolie-publication-" + op.job.owner)
    assert cache.name == publisher._cache_name
    assert list(f.destination.iterdir()) == [cache]
    assert not (f.destination / "Photos").exists()
    assert not cache.is_symlink() and cache.is_dir()
    metadata = cache.lstat()
    key = (metadata.st_dev, metadata.st_ino)
    assert key == publisher._cache_key
    assert not list(cache.iterdir())
    assert publisher._cache_entries() == set()
    assert not publisher._attempted and not publisher._published
    assert op._published is None
    assert op._journal._entries() == {"owner.enc"}
    return cache.name, key, op._journal._known["owner.enc"]


@pytest.mark.parametrize("resumed", [False, True])
@pytest.mark.parametrize("data", [
    ANIMATED, GIF_HEADER + GIF_FRAME + b";", b"GIF87a" + GIF_HEADER[6:] + GIF_FRAME + b";",
    b"\x89PNG\r\n\x1a\n" + b"x"*CHUNK_BYTES, b"\xff\xd8\xff\xe0JFIF",
    b"RIFF\x1a\0\0\0WEBPVP8X",
], ids=["animated", "still", "87a", "png-multichunk", "jpeg", "webp"])
def test_video_rejects_image_signatures(fixture, resumed, data):
    op = staged(fixture, [data], resumed)
    before = unpublished_state(fixture, op)
    with pytest.raises(TransferError, match="^file_receive_video_image_mismatch$"):
        op.publish_completed()
    assert not op._failed and not op._publisher._attempted
    assert unpublished_state(fixture, op) == before
    assert op._index.saved_receipts() == ()
    assert op.progress().checkpoint_verified_bytes == len(data)


@pytest.mark.parametrize("resumed", [False, True])
@pytest.mark.parametrize("case", ["first", "last", "corrupt", "revoked"])
def test_video_batch_checks_every_member(fixture, monkeypatch, resumed, case):
    clip = original_video()
    data = [clip, ANIMATED] if case == "last" else [ANIMATED, clip]
    op = staged(fixture, data, resumed, corrupt_last=case == "corrupt")
    before = unpublished_state(fixture, op)
    first, last = op.job.accepted.manifest.files
    read = op._stage.read_chunk
    eof = []
    def observe(file_id, offset, size):
        part = read(file_id, offset, size)
        if not part:
            eof.append(file_id)
            if case == "revoked" and file_id == last.id:
                fixture.current = None
        return part
    code = {"corrupt": "transfer_final_integrity_mismatch",
            "revoked": "transfer_job_index_binding_revoked"}.get(case, "file_receive_video_image_mismatch")
    with monkeypatch.context() as patch:
        patch.setattr(op._stage, "read_chunk", observe)
        with pytest.raises(TransferError, match="^" + code + "$"):
            op.publish_completed()
    assert eof == [first.id, last.id]
    assert unpublished_state(fixture, op) == before
    fixture.current = fixture.binding
    if case in ("corrupt", "revoked"):
        assert_no_publication(fixture, op)
    else:
        assert not op._failed and op._index.saved_receipts() == ()


@pytest.mark.parametrize("resumed", [False, True])
def test_video_original_preserved(fixture, resumed):
    clip = original_video()
    op = staged(fixture, [clip], resumed)
    result, = op.publish_completed()
    assert (fixture.destination / "Photos/0.mp4").read_bytes() == clip
    assert op.publish_completed() == (result,)
    assert op._index.saved_receipts() == ()
    saved, = op.commit_saved_receipts()
    assert saved.sha256 == sha256(clip).hexdigest() and saved.is_saved_receipt
