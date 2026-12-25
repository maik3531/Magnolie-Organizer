"""Full ExactBook entrypoint checks, independent expected byte strings."""
import hashlib
import statistics
import time
from unittest.mock import patch
from test_archive_exact_book import archive
from archive_exact_book import read_exact_book
from archive_payload import read_archive_payload


def reject(fn, kind, message):
    try:
        fn()
    except kind as exc:
        assert message in str(exc), (message, str(exc))
    else:
        raise AssertionError('unexpected acceptance')


def check(raw, canonical, schema=3):
    result = read_exact_book(raw)
    assert result.data == canonical
    assert result.sha256 == hashlib.sha256(canonical).hexdigest()
    assert result.schema == schema


# Input UTF-8 is much smaller than the canonical escaped representation.
body = '😀' * 65537
raw_data = b'{"a":"' + body.encode() + b'"}'
canonical = b'{"a":"' + br'\uD83D\uDE00' * len(body) + b'"}'
raw = archive(raw_data, canonical)
assert len(raw) < len(canonical)
with patch('archive_exact_book.MAXIMUM_BYTES', len(canonical)):
    check(raw, canonical)
with patch('archive_exact_book.MAXIMUM_BYTES', len(canonical) - 1):
    reject(lambda: read_exact_book(raw), ValueError, 'canonical size exceeded')
print('PASS canonical byte limit exact/+1, long supplementary string')
with patch('archive_exact_book.MAXIMUM_BYTES', len(raw) - 1):
    reject(lambda: read_exact_book(raw), ValueError, 'Invalid exact book size')
print('PASS raw input byte limit +1')
reject(lambda: read_exact_book(raw.replace(body[:1].encode(), b'Z', 1)), ValueError, 'SHA-256 mismatch')
print('PASS tampering after full Unicode canonicalization')
# A token whose key is masked in the source but plain in canonical form.
token_data = br'{"future":[{"\u0061ccess-Token":"synthetic"}]}'
token_canonical = b'{"future":[{"access-Token":"synthetic"}]}'
reject(lambda: read_exact_book(archive(token_data, token_canonical)), RuntimeError, 'Integrationstokens')
print('PASS token rejection with a correct canonical hash')
reject(lambda: read_exact_book(archive(br'{"a":1,"\u0061":2}')), ValueError, 'Duplicate archive property')
print('PASS escaped duplicate property rejection')
reject(lambda: read_archive_payload(raw), ValueError, 'separate validator')
print('PASS hash-domain isolation')

# Timings include UTF-8 decoding, json.loads, validation, canonical bytes, hash,
# and token walk, but not the helper process, native import or storage.
workloads = {
    'ascii': (b'{"a":"' + b'A' * 1000000 + b'"}', b'{"a":"' + b'A' * 1000000 + b'"}'),
    'unicode': (raw_data, canonical),
    'tasks': (b'{"tasks":[' + b','.join([b'{"title":"M\xc3\xa4rz <& \xf0\x9f\x98\x80","n":1E+02,"done":false}'] * 10000) + b']}',
              b'{"tasks":[' + b','.join([br'{"done":false,"n":1E+02,"title":"M\u00E4rz \u003C\u0026 \uD83D\uDE00"}'] * 10000) + b']}'),
}
for name, (source, expected) in workloads.items():
    raw = archive(source, expected)
    times = []
    for _ in range(3):
        start = time.perf_counter()
        result = read_exact_book(raw)
        times.append(time.perf_counter() - start)
        assert result.data == expected and result.sha256 == hashlib.sha256(expected).hexdigest()
    print(f'{name} input={len(raw)} canonical={len(expected)} sha256={result.sha256} times={",".join(f"{t:.6f}" for t in times)} median={statistics.median(times):.6f}')
