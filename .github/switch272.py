"""Prepare only the files needed for an isolated, non-launching #272 staging check."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import zipfile

if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.platform == 'win32'
        and os.environ.get('GITHUB_ACTIONS') == 'true' and os.environ.get('CHECKED_RUNNER') == 'github-hosted'):
    raise SystemExit('Expected disposable Windows CI runner.')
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


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(data)


def source(path):
    return subprocess.check_output(['git', 'show', 'HEAD:magnolie-organizer-windows/' + path], timeout=15)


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
save(root / tool, data)
builder = runpy.run_path(str(root / tool))
assert json.loads((current / runtime / 'runtime.json').read_bytes()) == builder['COMPONENTS']
(current / runtime / 'magnolie-extensions').mkdir()
builder['_check_application'](current / runtime)
builder['prepare_extensions'](current / runtime, cache)
for base, sync in ((prior, old_sync), (current, new_sync)):
    for name, digest in zip(providers, (sync, eas), strict=True):
        blob = base / runtime / name
        assert hashlib.sha256(blob.read_bytes()).hexdigest() == digest, name
        with zipfile.ZipFile(blob) as z:
            assert z.testzip() is None
print('INPUT272 Direct 2.0.34 and projected provider hashes verified')
