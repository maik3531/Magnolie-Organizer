"""Prepare or verify a private Linux source overlay. Never build or enable Places."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bundle
from bundle import BOOT, LICENSES, MIB, WORKER, check, read, sha

ROOT = HERE.parents[1]
LINUX = ROOT / "magnolie-organizer"
INDEX = "web/index.html"
HOST = "bin/magnolie-organizer"
NOTICE = "web/places-NOTICE.txt"


def directory(path):
    check(path.is_absolute() and path.resolve(strict=True) == path and path.is_dir(),
          "expected canonical absolute directory without links")


def verified_inputs(path, cache):
    names = {BOOT, WORKER, LICENSES}
    check(set(os.listdir(path)) == names, "unexpected artifact set")
    lock = json.loads(read(bundle.LOCK, 65536))
    _, licenses = bundle.sources(lock, cache)
    files = {name: read(path / name, 2 * MIB) for name in names}
    bundle.verify(files, lock)
    check(files[LICENSES] == licenses, "codec license mismatch")
    return files[BOOT], licenses


def replace_once(data, anchor, replacement):
    check(data.count(anchor) == 1, "missing or ambiguous Linux source anchor")
    return data.replace(anchor, replacement)


def overlay(boot, licenses):
    index = read(LINUX / INDEX, MIB)
    notice = read(LINUX / NOTICE, 65536)
    check(sha(index) == "b765286130c183b9530d669468b749962a7270face4d95403aa79898cd403f9d" and
          sha(notice) == "d08d1afe6e6626506a0cbd7c107d89d44c9a111364318372fdd652db4921e036",
          "review Linux index, CSP and attribution before updating pins")
    for name in (BOOT, WORKER, LICENSES):
        check(not os.path.lexists(LINUX / "web" / name), "unexpected Places asset in normal sources")
    tag = b'<script src="anwendung.js"></script>'
    index = replace_once(index, tag, b'<script src="places-bootstrap.js"></script>\n' + tag)
    host = read(LINUX / HOST, 8 * MIB)
    check([line for line in host.splitlines() if line.startswith(b"_ORTSSUCHE_PAKETIERT")] ==
          [b"_ORTSSUCHE_PAKETIERT = False"] and BOOT.encode() not in host, "unexpected launcher")
    # Keep the shared HTTP list unchanged. Only the exact WebKit URI gets this entry.
    anchor = b"    elif uri.path in _ORGANIZER_RESSOURCEN:"
    host = replace_once(host, anchor, b'''    elif adresse == "magnolie-organizer://app/places-bootstrap.js":
        datei, mime = "places-bootstrap.js", "application/javascript"
''' + anchor)
    # Check the bytes actually delivered, not a path that will be opened again.
    anchor = b"                mime = ressource[1]\n"
    host = replace_once(host, anchor, b'''                if (anfrage.get_uri() == "magnolie-organizer://app/places-bootstrap.js" and
                        hashlib.sha256(daten).hexdigest() != "''' + sha(boot).encode() + b'''"):
                    raise ValueError("Invalid Places bootstrap")
''' + anchor)
    compile(host, HOST, "exec")
    return {HOST: host, INDEX: index, NOTICE: notice, "web/" + BOOT: boot, "web/" + LICENSES: licenses}


def verify_stage(path, expected):
    directory(path)
    check(set(os.listdir(path)) == {"bin", "web"}, "unexpected stage root")
    for sub in ("bin", "web"):
        folder = path / sub
        directory(folder)
        names = {Path(key).name for key in expected if Path(key).parent == Path(sub)}
        check(set(os.listdir(folder)) == names, "unexpected stage contents")
    for name, data in expected.items():
        file = path / name
        info = file.lstat()
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
              stat.S_IMODE(info.st_mode) == (0o755 if name == HOST else 0o644) and
              read(file, len(data)) == data, "invalid staged file: " + name)


def stage(path, artifacts, cache, verify_only):
    directory(path.parent)
    directory(artifacts)
    check(path.name not in ("", "..") and not path.is_relative_to(ROOT) and
          not path.is_relative_to(artifacts) and not artifacts.is_relative_to(path) and
          not path.is_relative_to(cache.resolve()), "need separate external stage")
    expected = overlay(*verified_inputs(artifacts, cache))
    if verify_only:
        verify_stage(path, expected)
    else:
        path.mkdir(mode=0o700)
        try:
            for sub in ("bin", "web"):
                (path / sub).mkdir()
            for name, data in expected.items():
                with (path / name).open("xb") as file:
                    file.write(data)
                    os.fchmod(file.fileno(), 0o755 if name == HOST else 0o644)
            verify_stage(path, expected)
        except BaseException:
            shutil.rmtree(path)
            raise
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--private-linux-source-check", required=True, action="store_true")
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".npm/_cacache")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    try:
        files = stage(args.stage, args.artifacts, args.cache, args.verify_only)
    except (OSError, ValueError, SyntaxError) as error:
        parser.error(str(error))
    for name in sorted(files):
        print(sha(files[name]), name)


if __name__ == "__main__":
    main()
