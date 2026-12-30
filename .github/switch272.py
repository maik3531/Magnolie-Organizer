"""Windows #272 input diagnostics. Only the original full SHA-256 pins admit XPIs."""
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import zipfile
import zlib

if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.platform == 'win32'
        and os.environ.get('GITHUB_ACTIONS') == 'true' and os.environ.get('CHECKED_RUNNER') == 'github-hosted'):
    raise SystemExit(1)


def report(role, raw):
    digest = hashlib.sha256(raw).hexdigest()
    content = hashlib.sha256()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        content.update(len(entries).to_bytes(8, 'big'))
        metadata = []
        for entry in entries:
            name = entry.orig_filename.encode('utf-8')
            data = z.read(entry)
            assert len(data) == entry.file_size
            for field in (name, data):
                content.update(len(field).to_bytes(8, 'big'))
                content.update(field)
            # Exclude CRC, sizes and offsets: content and compressor changes
            # should not masquerade as changes to the creator or attributes.
            metadata.append([entry.orig_filename, entry.date_time, entry.create_system,
                             entry.create_version, entry.extract_version, entry.reserved,
                             entry.flag_bits, entry.compress_type, entry.volume,
                             entry.internal_attr, entry.external_attr,
                             entry.extra.hex(), entry.comment.hex()])
        encoded = json.dumps([z.comment.hex(), metadata], ensure_ascii=True,
                             separators=(',', ':')).encode('ascii')
        assert z.testzip() is None
    print(f'INPUT272 role={role} sha256={digest} content={content.hexdigest()} '
          f'meta={hashlib.sha256(encoded).hexdigest()} bytes={len(raw)} '
          f'python={sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} '
          f'zlib={zlib.ZLIB_VERSION}/{zlib.ZLIB_RUNTIME_VERSION}', flush=True)
    return digest


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(data)


def source(path):
    return subprocess.check_output(['git', 'show', 'HEAD:magnolie-organizer-windows/' + path],
                                   stderr=subprocess.DEVNULL, timeout=15)


def main():
    root = Path(os.environ['RUNNER_TEMP']) / 'switch272'
    archive = root / 'previous.zip'
    prior = root / 'old'
    current = root / 'new'
    cache = root / 'cache'
    cache.mkdir()
    assert archive.is_file() and archive.stat().st_size == 257357696
    expected = 'c0fdfdefeec08a478c579ec71a561f71222bf524965c681739cda1f76bc591a1'
    core = {'application.ini': '1a1200eab1805083f3670916b477e8b83dfaf9dbea745dd9f9b8569a9ddbc771',
            'thunderbird.exe': '392e580efd13820742c112826d51a2f4464e4b90fd4b8087ffbffe64bc9867ae',
            'runtime.json': '9aaa5bb85a9a937fe7d8333ea8e525b07bad9bb6e652a08cc4aa6c50a368a9ab'}
    old_sync = '93bc8f83ee621b7e32c1f4d81331ab4d307a3fe85990cd28d276d6a100d63dcc'
    new_sync = '30b105be05a43be3e456a9495c09e953c2aae4fa18dbb5cc406771ba947aefb4'
    eas = 'c8e25045e959506c152dd76985d46c5c5c163f5cce9b4eaac8058af0bddcfb42'
    parts = ['manifest.json', 'background.js', 'api.js', 'schema.json']
    runtime = 'account-runtime/'
    providers = ['magnolie-extensions/' + key + '@jobisoft.de.xpi' for key in ('tbsync', 'eas4tbsync')]

    with archive.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == expected
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            for name in [runtime + n for n in [*core, *providers]] + ['thunderbird/' + n for n in parts]:
                entry, = [e for e in z.infolist() if e.filename.casefold() == name.casefold()]
                assert entry.orig_filename == name and not stat.S_ISLNK(entry.external_attr >> 16)
                assert 0 < entry.file_size <= 8 * 1024**2
                data = z.read(entry)
                save(prior / name, data)
                if name in [runtime + n for n in core]:
                    assert hashlib.sha256(data).hexdigest() == core[name[len(runtime):]]
                    save(current / name, data)
    for name in parts:
        save(current / 'thunderbird' / name, source('app/thunderbird/' + name))
    for name in ('tbsync-managed.mjs', 'eas-managed.mjs', 'magnolie-login.mjs', 'magnolie-login.html'):
        path = 'app/account-bridge/' + name
        save(root / path, source(path))
    tool = 'werkzeuge/account_runtime.py'
    data = source(tool)
    assert hashlib.sha256(data).hexdigest() == 'bde4633543bf53a7797cd155a8ad7a931f35c3436ec0f83673924ed882cfcb64'
    save(root / 'werkzeuge/previous.py', data)
    previous = runpy.run_path(str(root / 'werkzeuge/previous.py'))
    assert data.count(b'                info.compress_type = zipfile.ZIP_DEFLATED\n') == 1
    data = data.replace(b'                info.compress_type = zipfile.ZIP_DEFLATED\n', b'                # Preserve the Unix ZIP creator of the 2.0.34 Direct XPIs on Windows too.\n                info.create_system = 3\n                info.compress_type = zipfile.ZIP_DEFLATED\n')
    assert hashlib.sha256(data).hexdigest() == '39aeb9c6a34d9a957b7fcc7d67d610d090da3949ceb0dd229f5cbe85999d04c5'
    print('BUILDER272 39aeb9c6a34d9a957b7fcc7d67d610d090da3949ceb0dd229f5cbe85999d04c5', flush=True)
    save(root / tool, data)
    builder = runpy.run_path(str(root / tool))
    assert json.loads((current / runtime / 'runtime.json').read_bytes()) == builder['COMPONENTS']
    (current / runtime / 'magnolie-extensions').mkdir()
    builder['_check_application'](current / runtime)
    builder['prepare_extensions'](current / runtime, cache)
    checks = []
    for label, base, sync in (('old', prior, old_sync), ('new', current, new_sync)):
        for role, name, digest in zip(('tbsync', 'eas'), providers, (sync, eas), strict=True):
            blob = base / runtime / name
            actual = report(label + '-' + role, blob.read_bytes())
            checks.append((actual, digest))
    assert len(checks) == 4
    for actual, digest in checks:
        assert actual == digest
    original = root / 'original'
    original.mkdir()
    previous['_stage_extensions'](original, cache)
    for role, name, reference, count in zip(('tbsync', 'eas'), providers, ('243a88ce97aa2dc9c53f42b29ead9158ca5dc9eadcdd57f9315c3eb2da9381cf', 'bb34cc23321efde8dcc53ad7a62dd4c5a63575d81829b947e5654aaa87ab3a1d'), (126, 124), strict=True):
        baseline = (original / Path(name).name).read_bytes()
        fixed = (current / runtime / name).read_bytes()
        assert report('before-' + role, baseline) == reference
        assert len(baseline) == len(fixed)
        with zipfile.ZipFile(io.BytesIO(baseline)) as z:
            at = z.start_dir
            assert len(z.infolist()) == count
            indices = []
            for entry in z.infolist():
                assert baseline[at:at+4] == b'PK\x01\x02' and entry.create_system == 0
                indices.append(at+5)
                at += 46 + sum(int.from_bytes(baseline[at+k:at+k+2], 'little') for k in (28, 30, 32))
            assert baseline[at:at+4] == b'PK\x05\x06'
        assert [i for i, (a, b) in enumerate(zip(baseline, fixed)) if a != b] == indices
        assert all(fixed[i] == 3 for i in indices)
        print(f'CREATOR272 {role} {count} isolated', flush=True)
    print('INPUT272 Direct 2.0.34 and projected provider hashes verified')


try:
    main()
except Exception:
    raise SystemExit(1) from None
