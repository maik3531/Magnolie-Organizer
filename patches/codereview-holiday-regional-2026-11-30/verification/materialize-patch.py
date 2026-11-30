#!/usr/bin/env python3
"""Refs #860: reconstruct the exact review patch from bounded, ordered parts.

The combined patch is a local working file. This command does not apply it,
change product sources, contact a remote service, or bypass a storage limit.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile


MAX_PART_BYTES = 4 * 1024 * 1024


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest key: " + key)
        result[key] = value
    return result


def regular_bytes(path, expected_size):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != expected_size:
        raise ValueError("Expected an exact-size regular file: " + path.name)
    raw = path.read_bytes()
    if len(raw) != expected_size:
        raise ValueError("File size changed while reading: " + path.name)
    return raw


def materialize(manifest_path, output):
    info = manifest_path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 1024 * 1024:
        raise ValueError("Expected a bounded regular manifest file")
    manifest = json.loads(regular_bytes(manifest_path, info.st_size), object_pairs_hook=unique_object)
    name, digest = manifest["patch"], manifest["patchSHA256"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*[.]patch", name):
        raise ValueError("Patch name must be a plain .patch filename")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid complete patch SHA-256")
    parts = manifest["patchParts"]
    if not isinstance(parts, list) or not 1 <= len(parts) <= 99:
        raise ValueError("Expected 1 to 99 ordered patch parts")
    stem = name[:-len(".patch")]
    expected_names = [f"{stem}.part-{number:02d}.patch" for number in range(1, len(parts) + 1)]
    source = manifest_path.parent
    if {path.name for path in source.glob(stem + ".part-*.patch")} != set(expected_names):
        raise ValueError("Missing or unlisted patch part")
    buffers = []
    for expected_name, part in zip(expected_names, parts):
        if not isinstance(part, dict) or set(part) != {"path", "sha256", "bytes"} or part["path"] != expected_name:
            raise ValueError("Part paths must be consecutive plain filenames in manifest order")
        size, part_hash = part["bytes"], part["sha256"]
        if type(size) is not int or not 0 < size <= MAX_PART_BYTES:
            raise ValueError("Part exceeds its positive 4 MiB bound: " + expected_name)
        if not isinstance(part_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", part_hash):
            raise ValueError("Invalid part SHA-256: " + expected_name)
        raw = regular_bytes(source / expected_name, size)
        if hashlib.sha256(raw).hexdigest() != part_hash:
            raise ValueError("Part SHA-256 mismatch: " + expected_name)
        if not raw.startswith(b"diff --git ") or not raw.endswith(b"\n"):
            raise ValueError("Part must start at a complete diff --git file boundary")
        buffers.append(raw)
    combined = b"".join(buffers)
    if hashlib.sha256(combined).hexdigest() != digest:
        raise ValueError("Complete patch SHA-256 mismatch")
    expected_headers = []
    for row in manifest["files"]:
        path = row["path"]
        if not isinstance(path, str) or not path or "\\" in path or ":" in path or any(ord(c) < 32 for c in path):
            raise ValueError("Invalid product path in manifest")
        relative = PurePosixPath(path)
        if not relative.parts or relative.is_absolute() or str(relative) != path or ".." in relative.parts:
            raise ValueError("Product path escapes the checkout")
        expected_headers.append(f"diff --git a/{path} b/{path}\n".encode("utf-8"))
    actual_headers = re.findall(br"^diff --git [^\n]*\n", combined, re.MULTILINE)
    if not expected_headers or len(set(expected_headers)) != len(expected_headers) or actual_headers != expected_headers:
        raise ValueError("Patch file boundaries do not match the ordered product manifest")
    if output.name != name:
        raise ValueError("Output must use the manifest's complete patch filename")
    existed = output.exists() or output.is_symlink()
    if existed:
        if regular_bytes(output, len(combined)) != combined:
            raise ValueError("Existing output differs; refusing to replace it")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=".materialize-patch-", dir=output.parent)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(combined)
            os.replace(temporary, output)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return {"ok": True, "patch": name, "patchSHA256": digest, "bytes": len(combined),
            "patchParts": parts, "productFiles": len(expected_headers),
            "existingIdenticalOutput": existed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(materialize(args.manifest, args.output), indent=2))


if __name__ == "__main__":
    main()
