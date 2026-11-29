"""Bounded evidence helpers for the isolated Linux tray probe, not product code.

Renderer fingerprints require a quiescent book at the call boundary. They read
all JSON fields but transfer at most one bounded array slice or metadata value
at a time; they do not retain a second complete normalized book in Python.
"""

import hashlib
import json
import os
from pathlib import Path
import stat


_READ_BYTES = 128 * 1024
_MAX_JSON_BYTES = 1024 * 1024
_MAX_FIELDS = 1024


def _identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
            value.st_ctime_ns)


def file_fingerprint(path):
    """Hash a regular file without following links or accepting a moving file."""
    path = Path(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Fingerprint input is not a regular file: " + str(path))
        digest = hashlib.sha256()
        size = 0
        while True:
            block = os.read(descriptor, _READ_BYTES)
            if not block:
                break
            digest.update(block)
            size += len(block)
        after = os.fstat(descriptor)
        named = path.stat(follow_symlinks=False)
        if (not stat.S_ISREG(named.st_mode) or _identity(before) != _identity(after)
                or _identity(before) != _identity(named) or size != before.st_size):
            raise RuntimeError("Fingerprint input changed while reading: " + str(path))
        return {"bytes": size, "sha256": digest.hexdigest()}
    finally:
        os.close(descriptor)


def _source_paths(root, probe_path):
    paths = []
    for name in ("bin", "web"):
        directory = root / name
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Source directory is missing or a link: " + str(directory))
        for parent, directories, files in os.walk(directory, followlinks=False):
            directories[:] = sorted(value for value in directories if value != "__pycache__")
            if any((Path(parent) / value).is_symlink() for value in directories):
                raise ValueError("Source tree contains a linked directory")
            paths.extend(Path(parent) / name for name in files
                         if not name.endswith((".pyc", ".pyo")))
    paths.extend((probe_path, probe_path.with_name("tray_soak_support.py")))
    for path in paths:
        if not path.is_relative_to(root):
            raise ValueError("Probe/helper must be inside the product source root")
    return sorted(set(paths), key=lambda path: path.relative_to(root).as_posix())


def source_fingerprint(root, probe_path):
    """Bind bin/web and the two runtime probe files, independently of Git state."""
    root = Path(root).absolute()
    probe_path = Path(probe_path).absolute()
    paths = _source_paths(root, probe_path)
    identities = {path: _identity(path.stat(follow_symlinks=False)) for path in paths}
    files = [{"path": path.relative_to(root).as_posix(), **file_fingerprint(path)}
             for path in paths]
    if paths != _source_paths(root, probe_path) or any(
            _identity(path.stat(follow_symlinks=False)) != identities[path] for path in paths):
        raise RuntimeError("Product source changed while building its fingerprint")
    payload = json.dumps(files, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return {"sha256": hashlib.sha256(payload).hexdigest(), "files": files,
            "scope": "product bin and web trees; probe and tray_soak_support.py; no bytecode caches"}


def renderer_fingerprint(javascript, check=lambda: None, chunk_rows=256):
    """Return every array count plus a complete bounded JSON-content digest.

    JSON property order within a record is intentionally retained. Array order,
    metadata and all top-level keys participate in the digest. The hash is
    independent of chunk size. A changed shape during the scan is rejected;
    this is not an atomic snapshot in the presence of concurrent edits.
    """
    if type(chunk_rows) is not int or not 1 <= chunk_rows <= 1024:
        raise ValueError("Renderer fingerprint chunk_rows must be between 1 and 1024")
    descriptor_script = """(() => {
      const book = OrganizerTest.daten();
      if (!book || typeof book !== 'object' || Array.isArray(book))
        throw new Error('Renderer book is unavailable');
      const keys = Object.keys(book).sort();
      if (keys.length > %d) throw new Error('Too many renderer book fields');
      return JSON.stringify(keys.map(key => [key,
        Array.isArray(book[key]) ? book[key].length : null]));
    })()""" % _MAX_FIELDS

    def describe():
        check()
        value = javascript(descriptor_script)
        if (not isinstance(value, list) or len(value) > _MAX_FIELDS
                or any(not isinstance(item, list) or len(item) != 2
                       or not isinstance(item[0], str)
                       or (item[1] is not None and (type(item[1]) is not int or item[1] < 0))
                       for item in value)):
            raise ValueError("Invalid renderer book descriptor")
        names = [item[0] for item in value]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate renderer book fields")
        return value

    original = describe()
    digest = hashlib.sha256(b"magnolie-tray-renderer-json-v1\0")
    counts = {}

    def frame(value):
        digest.update(str(len(value)).encode("ascii") + b":" + value + b"\0")

    def serialized(key, length, start=None, end=None):
        key_json = json.dumps(key, ensure_ascii=True)
        if length is None:
            selection = "book[%s]" % key_json
            shape = "Array.isArray(book[%s])" % key_json
        else:
            selection = "book[%s].slice(%d, %d)" % (key_json, start, end)
            shape = "!Array.isArray(book[%s]) || book[%s].length !== %d" % (key_json, key_json, length)
        script = """(() => {
          const book = OrganizerTest.daten();
          if (!Object.prototype.hasOwnProperty.call(book, %s) || %s)
            throw new Error('Renderer book shape changed while fingerprinting');
          const text = JSON.stringify(%s);
          if (typeof text !== 'string' || text.length > %d)
            throw new Error('Renderer fingerprint chunk exceeds its JSON limit');
          return JSON.stringify(text);
        })()""" % (key_json, shape, selection, _MAX_JSON_BYTES)
        check()
        text = javascript(script)
        if not isinstance(text, str):
            raise ValueError("Renderer fingerprint did not return serialized JSON")
        encoded = text.encode("utf-8")
        if len(encoded) > _MAX_JSON_BYTES or b"\0" in encoded:
            raise ValueError("Renderer fingerprint chunk exceeds its UTF-8 limit")
        return encoded

    for key, length in original:
        frame(json.dumps([key, "array" if length is not None else "value", length],
                         ensure_ascii=True, separators=(",", ":")).encode("ascii"))
        if length is None:
            frame(serialized(key, None))
            continue
        counts[key] = length
        digest.update(b"[")
        for start in range(0, length, chunk_rows):
            value = serialized(key, length, start, min(start + chunk_rows, length))
            if not value.startswith(b"[") or not value.endswith(b"]"):
                raise ValueError("Renderer array chunk is not a JSON array")
            if start:
                digest.update(b",")
            digest.update(value[1:-1])
        digest.update(b"]\0")
    if describe() != original:
        raise RuntimeError("Renderer book shape changed while fingerprinting")
    check()
    return {"sha256": digest.hexdigest(), "counts": counts, "chunk_rows": chunk_rows}
