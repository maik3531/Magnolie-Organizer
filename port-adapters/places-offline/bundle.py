"""Reproduce the two offline Linux Places scripts from the reviewed lock."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
LOCK = HERE / "sources.lock.json"
LICENSES = "codec-LICENSES.txt"
MARKER = b"__MAGNOLIE_FIXED_PLACES_WORKER__"
DATA = b"data:text/javascript;base64,"
WORKER = "places-worker.js"
BOOT = "places-bootstrap.js"
MIB = 1024 ** 2
LOCAL = {"place-client.mjs", "place-worker.mjs", "place-decoder.mjs", "place-reader.js",
         "german-locality.js", "place-provider.js", "places-offline/bootstrap.mjs", "places-offline/worker.mjs"}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, limit):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        check(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "invalid input size/type")
        data = f.read(info.st_size + 1)
        check(len(data) == info.st_size, "input changed")
        return data


def archive(cache, record):
    algorithm, encoded = record["integrity"].split("-", 1)
    digest = base64.b64decode(encoded, validate=True).hex()
    check(algorithm == "sha512" and len(digest) == 128, "invalid archive pin")
    data = read(cache / "content-v2" / algorithm / digest[:2] / digest[2:4] / digest[4:], 4 * MIB)
    check(hashlib.sha512(data).hexdigest() == digest, "archive digest mismatch")
    files = {}
    seen = set()
    left = 16 * MIB
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for item in tar:
            path = Path(item.name)
            check(path.parts[:1] == ("package",) and ".." not in path.parts and
                  item.name == path.as_posix() and path not in seen and len(seen) < 2000, "archive path")
            seen.add(path)
            if item.isdir():
                continue
            check(item.isfile() and 0 <= item.size <= left, "archive member")
            left -= item.size
            key = path.relative_to("package").as_posix()
            if key in record["files"] or key == "package.json":
                with tar.extractfile(item) as src:
                    files[key] = src.read()
    meta = json.loads(files.pop("package.json"))
    check({key: sha(data) for key, data in files.items()} == record["files"], "source list/hash mismatch")
    return meta, files


def sources(lock, cache):
    check(lock["format"] == 1 and set(lock["local"]) == LOCAL and
          set(lock["packages"]) == {"hyparquet", "fzstd"}, "unexpected lock")
    result = {}
    for path, digest in lock["local"].items():
        data = read(HERE.parent / path, MIB)
        check(sha(data) == digest, "local source changed: " + path)
        result[path] = data
    notices = []
    for name in ("hyparquet", "fzstd"):
        record = lock["packages"][name]
        meta, files = archive(cache, record)
        check(meta["name"] == name and meta["version"] == record["version"] and
              record["license"] == meta["license"] == "MIT", "unexpected package")
        notices.append(f'{name} {record["version"]}\n'.encode() + files.pop("LICENSE"))
        for path, data in files.items():
            check(re.fullmatch(r"src/[a-z]+\.js", path) if name == "hyparquet" else
                  path == "esm/index.mjs", "unexpected source")
            result[f"places-offline/vendor/{name}/{path}"] = data
    licenses = b"\n\n".join(notices)
    check(sha(licenses) == lock["licenses"] and licenses == read(HERE / LICENSES, 16384), "license mismatch")
    return result, licenses


def build(root, bun, lock, inputs):
    # No package.json, npm, installed modules, user config, dotenv or preload.
    bun = Path(bun).resolve(strict=True)
    with bun.open("rb") as f:
        check(hashlib.file_digest(f, "sha256").hexdigest() == lock["bun"]["sha256"], "unexpected Bun binary")
    env = {"HOME": str(root), "TMPDIR": str(root), "PATH": "/usr/bin:/bin", "TZ": "UTC",
           "BUN_CONFIG_NO_INSTALL": "1", "BUN_DISABLE_TRANSPILER_CACHE": "1",
           "BUN_CONFIG_NO_AUTO_INSTALL": "1", "DO_NOT_TRACK": "1"}
    version = subprocess.check_output([bun, "--version"], env=env, cwd=root, timeout=5)
    check(version.strip().decode() == lock["bun"]["version"], "unexpected Bun version")
    for path, data in inputs.items():
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(data)
    subprocess.run([bun, "build", "places-offline/worker.mjs", "places-offline/bootstrap.mjs",
                    "--target=browser", "--format=iife", "--outdir=out", "--entry-naming=places-[name].js",
                    "--metafile=graph.json"], cwd=root, env=env, check=True, timeout=15)


def artifacts(root, inputs, licenses):
    graph = json.loads(read(root / "graph.json", MIB))
    check(set(graph["inputs"]) == set(inputs), "unexpected module graph")
    check(all(i["kind"] == "import-statement" and i["path"] in inputs and
              i["original"].startswith(("./", "../"))
              for src in graph["inputs"].values() for i in src["imports"]), "non-local or dynamic import")
    client = {"place-client.mjs", "places-offline/bootstrap.mjs"}
    expected = {"./" + WORKER: ("places-offline/worker.mjs", set(inputs) - client),
                "./" + BOOT: ("places-offline/bootstrap.mjs", client | {"place-worker.mjs"})}
    check(set(graph["outputs"]) == set(expected), "unexpected entry points")
    for path, (entry, paths) in expected.items():
        out = graph["outputs"][path]
        check(not out["imports"] and out["entryPoint"] == entry and set(out["inputs"]) == paths,
              "unexpected entry dependencies")
    out = root / "out"
    check({f.name for f in out.iterdir()} == {BOOT, WORKER}, "unexpected bundle outputs")
    worker = read(out / WORKER, MIB)
    template = read(out / BOOT, MIB)
    for script in (worker, template):
        check(not re.search(rb"\b(?:importScripts|fetch|eval|Function|import|require)\s*\(|"
                            rb"\b(?:XMLHttpRequest|WebSocket|EventSource)\b|sourceMappingURL", script),
              "unexpected code loading or transport")
    check(template.count(MARKER) == 1, "invalid worker placeholder")
    return {WORKER: worker, BOOT: template.replace(MARKER, DATA + base64.b64encode(worker)), LICENSES: licenses}


def verify(files, lock):
    check({name: sha(data) for name, data in files.items()} == lock["outputs"], "bundle digest mismatch")
    check(files[BOOT].count(DATA + base64.b64encode(files[WORKER])) == 1, "worker mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".npm/_cacache")
    parser.add_argument("--bun", default=shutil.which("bun"))
    parser.add_argument("--verify-only", action="store_true", help="check existing files without Bun")
    args = parser.parse_args()
    lock = json.loads(read(LOCK, 65536))
    inputs, licenses = sources(lock, args.cache)
    output = args.output.resolve()
    if args.verify_only:
        check({p.name for p in output.iterdir()} == {WORKER, BOOT, LICENSES}, "unexpected artifact set")
        files = {name: read(output / name, 2 * MIB) for name in (WORKER, BOOT, LICENSES)}
        verify(files, lock)
    else:
        check(args.bun and not args.output.is_symlink() and not output.exists() and
              not output.is_relative_to(HERE.parent.parent), "need Bun and a fresh external output directory")
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            root = Path(tmp)
            build(root, args.bun, lock, inputs)
            files = artifacts(root, inputs, licenses)
            verify(files, lock)
            publish = root / "verified"
            publish.mkdir(mode=0o700)
            for name, data in files.items():
                (publish / name).write_bytes(data)
            publish.rename(output)
    for name, data in files.items():
        print(sha(data), name)


if __name__ == "__main__":
    main()
