"""Verify the handbook source package in one forward pass, without extraction."""
import hashlib
import json
import lzma
from pathlib import Path
import sys
import tarfile


CHUNK = 128 * 1024
PROTECTED = {"web/kaffee-qr.mga", "web/maik-walter.mga"}


class SourceMember(tarfile.TarInfo):
    def _proc_member(self, tar):
        # tarfile reads extended headers in full before yielding a member.
        if self.size < 0 or (self.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                             and self.size > CHUNK):
            raise ValueError("invalid source archive metadata size")
        return super()._proc_member(tar)


class XZReader:
    """Keep the XZ footer and tar padding verifiable despite tarfile read-ahead."""

    def __init__(self, source):
        self.source = source
        self.decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=256 << 20)
        self.position = self.last_nonzero = 0

    def read(self, size):
        while not self.decoder.eof:
            data = b""
            if self.decoder.needs_input:
                data = self.source.read(CHUNK)
                if not data:
                    raise ValueError("truncated XZ stream")
            block = self.decoder.decompress(data, max_length=min(size, CHUNK))
            if block:
                end = len(block.rstrip(b"\0"))
                if end:
                    self.last_nonzero = self.position + end
                self.position += len(block)
                return block
        return b""

    def finish(self, tar_end):
        # tarfile stops at the first zero header (and can stop on bad headers).
        while self.read(CHUNK):
            pass
        if self.decoder.unused_data or self.source.read(1):
            raise ValueError("unexpected data after XZ stream")
        if self.decoder.check == lzma.CHECK_NONE or not lzma.is_check_supported(self.decoder.check):
            raise ValueError("missing XZ integrity check")
        if (self.last_nonzero > tar_end or self.position < tar_end + 1024
                or self.position % tarfile.BLOCKSIZE):
            raise ValueError("invalid tar end or trailing data")


def digest(stream):
    sha = hashlib.sha256()
    for block in iter(lambda: stream.read(CHUNK), b""):
        sha.update(block)
    return sha.digest()


def regular_files(tar, required):
    """Accept one source tree, with a unique, unambiguous name for each file."""
    suffixes = tuple("/" + item for item in required)
    seen = set()
    files = set()
    directories = set()
    prefix = None
    for member in tar:
        name = member.name
        top, _, relative = name.partition("/")
        if prefix is None:
            prefix = top
        if (top != prefix or "\\" in name or (not relative and not member.isdir())
                or any(part in ("", ".", "..") for part in name.split("/"))):
            raise ValueError(f"ambiguous source archive path: {name!r}")
        if name in seen:
            raise ValueError(f"duplicate source archive path: {name!r}")
        seen.add(name)
        if name.endswith(("/web/kaffee-qr.png", "/web/maik-walter.jpg")):
            raise ValueError("source archive contains plaintext personal assets")
        if name.rsplit("/", 1)[-1] == "Magnolie-Handbuch-PRUEFSUMMEN.sha256":
            raise ValueError("source archive contains the external release checksum file")
        if relative not in required and relative.endswith(suffixes):
            raise ValueError(f"ambiguous source archive path: {name!r}")
        parent = relative.rpartition("/")[0]
        while parent:
            if parent in files:
                raise ValueError(f"ambiguous source archive path: {name!r}")
            directories.add(parent)
            parent = parent.rpartition("/")[0]
        if member.isdir() and not member.size and relative not in required:
            continue
        if relative in directories:
            raise ValueError(f"ambiguous source archive path: {name!r}")
        if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.sparse is not None:
            raise ValueError(f"source archive requires regular file: {name!r}")
        files.add(relative)
        yield relative, member


def verify(archive, root, runtime, checked):
    checked = set(checked) | PROTECTED | {"pruefungen/source_archive.py"}
    required = checked.union(runtime)
    found = set()
    with open(archive, "rb") as source:
        reader = XZReader(source)
        with tarfile.open(fileobj=reader, mode="r|", bufsize=CHUNK, tarinfo=SourceMember) as tar:
            for relative, member in regular_files(tar, required):
                if relative not in required:
                    continue
                found.add(relative)
                local = root / relative
                # Offline dependencies are staged during release, absent in a clean checkout.
                if relative in checked or local.is_file():
                    with local.open("rb") as expected, tar.extractfile(member) as actual:
                        if member.size != local.stat().st_size or digest(actual) != digest(expected):
                            raise ValueError(f"source archive contains stale PDF/check/catalog source {relative}")
            reader.finish(tar.offset)

    for relative in runtime:
        if relative not in found:
            raise ValueError(f"source archive lacks offline PDF rebuild input {relative}")
    if not PROTECTED <= found:
        raise ValueError("source archive is missing protected asset containers")
    if checked - found:
        relative = min(checked - found)
        raise ValueError(f"source archive lacks current check, catalog or PDF source {relative}")


if __name__ == "__main__":
    try:
        verify(sys.argv[1], Path(__file__).resolve().parents[1], **json.loads(sys.argv[2]))
    except (OSError, ValueError, tarfile.TarError, lzma.LZMAError) as error:
        sys.exit(f"source archive: {error}")
