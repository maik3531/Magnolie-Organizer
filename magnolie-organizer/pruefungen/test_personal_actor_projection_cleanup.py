"""Bound the temporary allocation used to erase native transport buffers."""
import base64
import hashlib

import pytest
from magnolie_personal_actor_projection import (
    CHUNK_BYTES, NativeBookProjection, NativeHistoricalPrepareProjection,
)


class AuditedBuffer(bytearray):
    """Observe writes and verify zeroing happens before the actual clear."""
    def __init__(self):
        super().__init__()
        self.maximum_wipe = 0
        self.clears = 0

    def __setitem__(self, key, value):
        assert isinstance(key, slice) and not any(value)
        self.maximum_wipe = max(self.maximum_wipe, len(value))
        super().__setitem__(key, value)

    def clear(self):
        assert not any(self), 'Transport bytes must be overwritten before clear'
        self.clears += 1
        super().clear()


def make_receiver(historical, book, candidate):
    saved = {'book_source': 'a' * 64, 'sequence': 1, 'sha256': 'b' * 64}
    source = 'c' * 64
    state = {'owner': True, 'source': source, 'saved': saved, 'clock': 0}
    callbacks = dict(current_owner=lambda: state['owner'], current_source=lambda: state['source'],
                     current_saved_book=lambda: state['saved'], clock=lambda: state['clock'])
    digest = lambda raw: hashlib.sha256(raw).hexdigest()
    if historical:
        value = NativeHistoricalPrepareProjection(saved, digest(book), len(book), digest(candidate),
            len(candidate), source, **callbacks)
        value._before._buffer = AuditedBuffer()
        value._candidate = AuditedBuffer()
        buffers = (value._before._buffer, value._candidate)
    else:
        value = NativeBookProjection(saved, digest(book), len(book), source, **callbacks)
        value._buffer = AuditedBuffer()
        buffers = (value._buffer,)
    return value, state, buffers


def upload(value, historical, channel, raw):
    for offset in range(0, len(raw), CHUNK_BYTES):
        encoded = base64.b64encode(raw[offset:offset + CHUNK_BYTES]).decode('ascii')
        if historical:
            count = value.append(value.token, channel, offset, encoded)
        else:
            count = value.append(value.token, offset, encoded)
        assert count == min(len(raw), offset + CHUNK_BYTES)


def assert_wiped(value, historical, buffers):
    assert value.closed
    if historical:
        assert value._before.closed and value.received_bytes == {'book': 0, 'candidate': 0}
    else:
        assert value.received_bytes == 0
    for buffer in buffers:
        assert not buffer and buffer.clears >= 1
        assert buffer.maximum_wipe <= CHUNK_BYTES


@pytest.mark.parametrize('historical', [False, True])
@pytest.mark.parametrize('size', [0, 1, CHUNK_BYTES - 1, CHUNK_BYTES, CHUNK_BYTES + 1, 2 * CHUNK_BYTES + 7])
def test_close_overwrites_every_byte_in_bounded_blocks(historical, size):
    book, candidate = b'x' * max(2, size), b'y' * max(2, size)
    value, _, buffers = make_receiver(historical, book, candidate)
    upload(value, historical, 'book', book[:size])
    if historical:
        upload(value, historical, 'candidate', candidate[:size])
    value.close()
    assert_wiped(value, historical, buffers)
    value.close()
    assert_wiped(value, historical, buffers)
    with pytest.raises(PermissionError):
        value.finish(value.token)


@pytest.mark.parametrize('historical', [False, True])
@pytest.mark.parametrize('fault', ['owner', 'source', 'writer', 'deadline', 'bad-offset', 'incomplete'])
def test_failure_erases_partial_inputs_without_changing_guard(historical, fault):
    book = b'x' * (2 * CHUNK_BYTES + 7)
    candidate = b'y' * (2 * CHUNK_BYTES + 7)
    value, state, buffers = make_receiver(historical, book, candidate)
    upload(value, historical, 'book', book[:-1])
    if historical:
        upload(value, historical, 'candidate', candidate[:-1])
    # A foreign token must still leave the legitimate buffers untouched.
    counts = value.received_bytes
    with pytest.raises(PermissionError):
        value.finish('f' * 64)
    assert not value.closed and value.received_bytes == counts
    assert all(buffer.clears == 0 for buffer in buffers)
    if fault == 'owner': state['owner'] = False
    if fault == 'source': state['source'] = 'd' * 64
    if fault == 'writer': state['saved'] = dict(state['saved'], sequence=2)
    if fault == 'deadline': state['clock'] = 30
    with pytest.raises(ValueError if fault in ('bad-offset', 'incomplete') else PermissionError):
        if fault == 'bad-offset':
            if historical:
                value.append(value.token, 'candidate', 0, 'eA==')
            else:
                value.append(value.token, 0, 'eA==')
        else:
            value.finish(value.token)
    assert_wiped(value, historical, buffers)


@pytest.mark.parametrize('historical', [False, True])
def test_successful_finish_preserves_exact_returned_bytes_and_erases_buffers(historical):
    book = b'{"text":"' + b'x' * (2 * CHUNK_BYTES + 7) + b'"}'
    candidate = b'{"text":"' + b'y' * (2 * CHUNK_BYTES + 11) + b'"}'
    value, _, buffers = make_receiver(historical, book, candidate)
    upload(value, historical, 'book', book)
    if historical:
        upload(value, historical, 'candidate', candidate)
        snapshot, result = value.finish(value.token)
        assert result.encode('utf-8') == candidate
    else:
        snapshot = value.finish(value.token)
    assert snapshot.text.encode('utf-8') == book
    assert_wiped(value, historical, buffers)
