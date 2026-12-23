#!/usr/bin/env python3
"""Refs #64: compare only bytes outside the documented release substitution.
No source contents, OAuth block values, or authentication materials are printed.
Diagnostic only: not a trust gate, signature verification, or native provider test.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("pin", HERE / "64-google-xpi-session-pin-20261223.py")
pin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pin)
BEGIN = b"/* BEGIN OAUTH */"
END = b"/* END OAUTH */"

def outside_block(data):
    if data.count(BEGIN) != 1 or data.count(END) != 1:
        raise ValueError("missing or ambiguous build boundary")
    start = data.index(BEGIN) + len(BEGIN)
    end = data.index(END)
    if start >= end:
        raise ValueError("invalid build boundary")
    return data[:start], data[end:]

def compare(source, packaged):
    prefix, suffix = outside_block(source)
    pkg_prefix, pkg_suffix = outside_block(packaged)
    return prefix == pkg_prefix and suffix == pkg_suffix

def self_test():
    base = b"prefix" + BEGIN + b"fixture-a" + END + b"suffix"
    other = b"prefix" + BEGIN + b"fixture-b" + END + b"suffix"
    assert compare(base, other)
    assert compare(base, base)
    assert not compare(base, b"x" + other)
    assert not compare(base, other + b"x")
    assert not compare(base, other.replace(b"suffix", b"changed"))
    for broken in (b"no markers", BEGIN + END + BEGIN,
                   END + b"reversed" + BEGIN, BEGIN + b"x" + END + END):
        try:
            compare(base, broken)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid boundaries accepted")
    print("9 synthetic boundary checks passed")

def inspect(xpi_path, source_path):
    with xpi_path.open("rb") as f:
        archive = f.read(pin.MAX_ARCHIVE + 1)
    result = pin.verify_method_evidence(archive)
    with source_path.open("rb") as f:
        source = f.read(1024 * 1024 + 1)
    if len(source) > 1024 * 1024 or pin.git_blob(source) != pin.SESSION_BLOB:
        raise ValueError("upstream source pin mismatch")
    with zipfile.ZipFile(xpi_path) as z:
        packaged = z.read(pin.SESSION_PATH)
    if pin.git_blob(packaged) != pin.OBSERVED_XPI_SESSION_BLOB:
        raise ValueError("packaged session pin mismatch")
    equivalent = compare(source, packaged)
    print(json.dumps({"archive_sha256": result["sha256"],
                      "upstream_blob": pin.git_blob(source),
                      "packaged_blob": pin.git_blob(packaged),
                      "outside_declared_build_block_equal": equivalent,
                      "full_module_equal": source == packaged,
                      "signature_verified": False,
                      "native_host_tested": False}, sort_keys=True))
    if not equivalent:
        raise ValueError("difference outside documented build boundary")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--xpi", type=Path)
    p.add_argument("--source", type=Path)
    args = p.parse_args()
    if args.self_test:
        self_test()
    if args.xpi and args.source:
        inspect(args.xpi, args.source)
    elif not args.self_test:
        p.error("provide both files or --self-test")
