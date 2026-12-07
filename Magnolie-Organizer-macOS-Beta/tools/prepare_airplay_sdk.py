#!/usr/bin/env python3
"""Refs #721: pack or stage a complete, checksum-pinned local AirPlay SDK.

This build tool does not manufacture missing libraries, licences or sources.
Only an explicitly supplied HTTPS archive may be downloaded. Nothing is
installed globally, and no receiver, GUI, network service or device is started.
The final application bundle still has to pass its closure and codec checks.
"""
import argparse
import ctypes
import errno
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import posixpath
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import time
import unicodedata
import urllib.parse
import urllib.request

from airplay_bundle import AppleTools, RUNTIME, SDK, checked_tree, is_macho, safe_relative, sha256

BETA = Path(__file__).resolve().parents[1]
MINIMUM = "12.7"
ARCHITECTURES = {"arm64", "x86_64"}
MAXIMUM_ARCHIVE = 8 * 1024 ** 3
MAXIMUM_EXPANDED = 32 * 1024 ** 3
MAXIMUM_MEMBERS = 200_000
MAXIMUM_DOWNLOAD_SECONDS = 600


def target(architecture):
    if architecture not in ARCHITECTURES:
        raise ValueError("Unsupported AirPlay SDK architecture")
    return {"architecture": architecture, "minimumSystemVersion": MINIMUM}


def require_native(architecture):
    if platform.system() != "Darwin" or platform.machine() != architecture:
        raise RuntimeError("Prepare the AirPlay SDK on macOS with the requested native architecture")
    if not shutil.which("xcrun"):
        raise RuntimeError("The native AirPlay SDK check requires xcrun")
    identity = json.loads((BETA / "Resources/BetaIdentity.json").read_text())
    if identity["minimumSystemVersion"] != MINIMUM:
        raise ValueError("AirPlay SDK and application minimum system versions differ")


def new_destination(path):
    path = Path(path).absolute()
    if path.exists() or path.is_symlink():
        raise ValueError("Existing AirPlay SDK output is retained")
    # Resolve only the already existing parent, including macOS's /var alias.
    return path.parent.resolve(strict=True) / path.name


def publish_directory(source, destination):
    """Atomically publish a new directory without replacing a concurrent output."""
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename = library.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        arguments = (os.fsencode(source), os.fsencode(destination), 0x4)  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(library, "renameat2"):
        # Portable tests exercise the same no-replace publication on Linux.
        rename = library.renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                           ctypes.c_char_p, ctypes.c_uint]
        arguments = (-100, os.fsencode(source), -100, os.fsencode(destination), 1)
    else:
        raise RuntimeError("Atomic exclusive SDK directory publication is unavailable")
    rename.restype = ctypes.c_int
    if rename(*arguments) != 0:
        code = ctypes.get_errno()
        if code in {errno.EEXIST, errno.ENOTEMPTY}:
            raise ValueError("Existing AirPlay SDK output is retained")
        raise OSError(code, os.strerror(code))


def checked_digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Provide the independently pinned AirPlay SDK SHA-256")
    return value


def copy_archive(source, destination, expected):
    """Take an immutable private snapshot before inspecting an input archive."""
    checked_digest(expected)
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as incoming, Path(destination).open("xb") as outgoing:
        info = os.fstat(incoming.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAXIMUM_ARCHIVE:
            raise ValueError("Invalid AirPlay SDK archive")
        digest, total = hashlib.sha256(), 0
        while block := incoming.read(1024 * 1024):
            total += len(block)
            if total > MAXIMUM_ARCHIVE:
                raise ValueError("AirPlay SDK archive exceeds its size bound")
            digest.update(block)
            outgoing.write(block)
        if total != info.st_size or digest.hexdigest() != expected:
            raise ValueError("AirPlay SDK archive checksum mismatch")


def checked_url(value):
    try:
        parsed = urllib.parse.urlsplit(value)
        valid = (parsed.scheme == "https" and parsed.hostname and
                 parsed.port in (None, 443) and parsed.username is None and
                 parsed.password is None and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid or any(ord(character) < 33 for character in value):
        raise ValueError("AirPlay SDK download requires HTTPS without URL credentials")
    return value


class HTTPSRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        checked_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def download_archive(url, destination, expected):
    checked_digest(expected)
    checked_url(url)
    started = time.monotonic()
    digest, total = hashlib.sha256(), 0
    try:
        opener = urllib.request.build_opener(HTTPSRedirects())
        with opener.open(url, timeout=30) as incoming, Path(destination).open("xb") as outgoing:
            checked_url(incoming.geturl())
            length = incoming.headers.get("Content-Length")
            if length is not None and not 0 < int(length) <= MAXIMUM_ARCHIVE:
                raise ValueError("Invalid download length")
            while block := incoming.read(1024 * 1024):
                total += len(block)
                if total > MAXIMUM_ARCHIVE or time.monotonic() - started > MAXIMUM_DOWNLOAD_SECONDS:
                    raise ValueError("Download bound exceeded")
                digest.update(block)
                outgoing.write(block)
        if not total or digest.hexdigest() != expected:
            raise ValueError("Archive checksum mismatch")
    except Exception:
        # Download errors can contain signed redirect URLs; keep those out of logs.
        raise RuntimeError("AirPlay SDK download or pinned archive verification failed") from None


def member_name(value):
    if (not isinstance(value, str) or not value or value.startswith("/") or
            "\\" in value or any(ord(character) < 32 for character in value) or
            any(part in ("", ".", "..") for part in value.split("/"))):
        raise ValueError("Unsafe AirPlay SDK archive path")
    return value


def extract_archive(archive, destination):
    """Extract ordinary files and internal framework symlinks, never through links."""
    root = Path(destination).resolve(strict=True)
    members, names, aliases, expanded = [], {}, {}, 0
    with tarfile.open(archive, "r:xz") as incoming:
        for member in incoming:
            if len(members) >= MAXIMUM_MEMBERS:
                raise ValueError("Too many AirPlay SDK archive members")
            name = member_name(member.name.rstrip("/") if member.isdir() else member.name)
            if name in names:
                raise ValueError("Duplicate or case-aliased AirPlay SDK archive path")
            for entry in [PurePosixPath(name), *PurePosixPath(name).parents]:
                literal = str(entry)
                if literal == ".":
                    continue
                alias = unicodedata.normalize("NFC", literal).casefold()
                if alias in aliases and aliases[alias] != literal:
                    raise ValueError("Duplicate or case-aliased AirPlay SDK archive path")
                aliases[alias] = literal
            if member.type not in {tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE, tarfile.SYMTYPE}:
                raise ValueError("Special or hard-linked AirPlay SDK member refused")
            if member.sparse is not None or member.size < 0 or (not member.isfile() and member.size != 0):
                raise ValueError("Invalid AirPlay SDK archive member")
            expanded += member.size
            if expanded > MAXIMUM_EXPANDED:
                raise ValueError("AirPlay SDK archive expansion exceeds its size bound")
            if member.issym():
                link = member.linkname
                if (not link or link.startswith("/") or "\\" in link or
                        any(ord(character) < 32 for character in link)):
                    raise ValueError("Unsafe AirPlay SDK archive symlink")
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
                if resolved == ".." or resolved.startswith("../"):
                    raise ValueError("AirPlay SDK archive symlink escapes its root")
            names[name] = member
            members.append((name, member))
        # No member may be written through an archive file or symlink, even when
        # that symlink would eventually resolve inside the destination.
        for name, _ in members:
            for parent in PurePosixPath(name).parents:
                if str(parent) in names and not names[str(parent)].isdir():
                    raise ValueError("AirPlay SDK archive member has a non-directory parent")
        for name, member in members:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if member.isdir():
                path.mkdir(exist_ok=True)
            elif member.isfile():
                with incoming.extractfile(member) as source, path.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                path.chmod(0o755 if member.mode & 0o111 else 0o644)
        for name, member in members:
            if member.issym():
                (root / name).symlink_to(member.linkname)
        for name, member in members:
            if member.issym():
                try:
                    resolved = (root / name).resolve(strict=True)
                except (OSError, RuntimeError) as error:
                    raise ValueError("Broken or cyclic AirPlay SDK archive symlink") from error
                if not resolved.is_relative_to(root):
                    raise ValueError("AirPlay SDK archive symlink escapes its root")
        # The private transfer driver uses umask 077. copytree preserves directory
        # modes in the distributed framework, which must be readable by the
        # eventual application's account. Keep the outer SDK staging root private.
        for path in root.rglob("*"):
            if not path.is_symlink() and path.is_dir():
                path.chmod(0o755)


def validate_sdk(path, architecture, *, require_target=True, apple=None):
    expected = target(architecture)
    sdk = SDK(path)
    if sdk.path.joinpath("sdk.json").is_symlink():
        raise ValueError("AirPlay SDK manifest must be a regular file")
    declared = sdk.manifest.get("target")
    if (require_target or declared is not None) and declared != expected:
        raise ValueError("AirPlay SDK archive target does not match this package")
    for name, relative in RUNTIME.items():
        relative = relative.removeprefix("Frameworks/")
        runtime = safe_relative(sdk.path, relative, directory=name != "pluginScanner")
        if name == "pluginScanner" and (not os.access(runtime, os.X_OK) or not is_macho(runtime)):
            raise ValueError("AirPlay SDK plugin scanner is not an executable Mach-O image")
    modules = {
        "GStreamer.framework/Versions/Current/lib/pkgconfig":
            ("gstreamer-1.0", "gstreamer-sdp-1.0", "gstreamer-video-1.0", "gstreamer-app-1.0", "glib-2.0"),
        "openssl/lib/pkgconfig": ("openssl",),
        "libplist/lib/pkgconfig": ("libplist-2.0",),
    }
    for directory, required in modules.items():
        for name in required:
            safe_relative(sdk.path, directory + "/" + name + ".pc")
    apple = apple or AppleTools(architecture, MINIMUM)
    for component in sdk.components.values():
        binaries = [file for file in checked_tree(sdk.path / component["root"]) if is_macho(file)]
        if not binaries:
            raise ValueError("AirPlay SDK component has no dynamic runtime image: " + component["name"])
        for binary in binaries:
            apple.inspect(binary)
    sdk.unchanged()
    return sdk


def declared_paths(sdk):
    paths = {Path("sdk.json")}
    for component in sdk.components.values():
        root = sdk.path / component["root"]
        paths.add(root.relative_to(sdk.path))
        paths.update(path.relative_to(sdk.path) for path in root.rglob("*"))
        for entry in component["sourceArchives"] + component["licenseFiles"]:
            relative = Path(entry["path"])
            if any((sdk.path / part).is_symlink() for part in [relative, *relative.parents]):
                raise ValueError("AirPlay SDK source and licence paths must not use symlinks")
            paths.add(relative)
    for path in list(paths):
        paths.update(parent for parent in path.parents if parent != Path("."))
    return sorted(paths, key=lambda value: value.as_posix())


def stage(archive, expected, output, architecture, *, url=None, apple=None):
    checked_digest(expected)
    destination = new_destination(output)
    if (archive is None) == (url is None):
        raise ValueError("Supply exactly one local archive or HTTPS URL")
    with tempfile.TemporaryDirectory(prefix="airplay-sdk-stage-", dir=destination.parent) as work:
        work = Path(work)
        snapshot, extracted = work / "input.tar.xz", work / "sdk"
        if url is not None:
            download_archive(url, snapshot, expected)
        else:
            copy_archive(archive, snapshot, expected)
        extracted.mkdir(mode=0o700)
        extract_archive(snapshot, extracted)
        sdk = validate_sdk(extracted, architecture, apple=apple)
        declared = set(declared_paths(sdk))
        if any(path.relative_to(extracted) not in declared for path in extracted.rglob("*")):
            raise ValueError("AirPlay SDK archive contains undeclared files")
        record = {
            "schemaVersion": 1, **target(architecture), "archiveSHA256": expected,
            "sdkManifestSHA256": sha256(extracted / "sdk.json"),
            "nativeBinaryInspectionPassed": True, "nativeDeviceValidated": False,
        }
        with (extracted / "sdk-stage.json").open("x", encoding="utf-8") as proof:
            json.dump(record, proof, indent=2, sort_keys=True)
            proof.write("\n")
        publish_directory(extracted, destination)
    return record


def pack(path, output, architecture, *, apple=None):
    destination = new_destination(output)
    sdk = validate_sdk(path, architecture, require_target=False, apple=apple)
    if destination.is_relative_to(sdk.path):
        raise ValueError("Place the SDK archive outside the input SDK")
    manifest = dict(sdk.manifest, target=target(architecture))
    mappings = dict(manifest.get("loadPrefixMappings", {}))
    for component in sdk.components.values():
        absolute = str((sdk.path / component["root"]).resolve())
        if absolute in mappings and mappings[absolute] != component["root"]:
            raise ValueError("Conflicting original SDK prefix mapping")
        mappings[absolute] = component["root"]
    manifest["loadPrefixMappings"] = mappings
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    paths = declared_paths(sdk)
    if len(paths) > MAXIMUM_MEMBERS:
        raise ValueError("Too many AirPlay SDK archive members")
    aliases, expanded = {}, len(manifest_bytes)
    for relative in paths:
        name = member_name(relative.as_posix())
        alias = unicodedata.normalize("NFC", name).casefold()
        if alias in aliases and aliases[alias] != name:
            raise ValueError("Duplicate or case-aliased AirPlay SDK archive path")
        aliases[alias] = name
        file = sdk.path / relative
        if relative != Path("sdk.json") and file.is_file() and not file.is_symlink():
            expanded += file.stat().st_size
    if expanded > MAXIMUM_EXPANDED:
        raise ValueError("AirPlay SDK archive expansion exceeds its size bound")
    with tempfile.TemporaryDirectory(prefix="airplay-sdk-pack-", dir=destination.parent) as work:
        archive = Path(work) / "sdk.tar.xz"
        with tarfile.open(archive, "w:xz", format=tarfile.PAX_FORMAT) as outgoing:
            for relative in paths:
                source = sdk.path / relative
                original = source.lstat()
                info = tarfile.TarInfo(relative.as_posix())
                info.mode = original.st_mode
                if source.is_symlink():
                    info.type = tarfile.SYMTYPE
                elif source.is_dir():
                    info.type = tarfile.DIRTYPE
                elif source.is_file():
                    info.type = tarfile.REGTYPE
                    info.size = original.st_size
                else:
                    raise ValueError("Special AirPlay SDK input refused")
                info.uid = info.gid = info.mtime = 0
                info.uname = info.gname = ""
                info.pax_headers = {}
                info.mode = 0o755 if source.is_dir() or info.mode & 0o111 else 0o644
                if relative == Path("sdk.json"):
                    info.size = len(manifest_bytes)
                    outgoing.addfile(info, io.BytesIO(manifest_bytes))
                elif info.issym():
                    resolved = source.resolve(strict=True)
                    if not resolved.is_relative_to(sdk.path):
                        raise ValueError("AirPlay SDK symlink escapes its root")
                    info.linkname = os.path.relpath(resolved, source.parent)
                    outgoing.addfile(info)
                elif info.isfile():
                    with source.open("rb") as incoming:
                        outgoing.addfile(info, incoming)
                elif info.isdir():
                    outgoing.addfile(info)
                else:
                    raise ValueError("Special AirPlay SDK input refused")
        sdk.unchanged()
        if not 0 < archive.stat().st_size <= MAXIMUM_ARCHIVE:
            raise ValueError("AirPlay SDK archive exceeds its size bound")
        record = {
            "schemaVersion": 1, **target(architecture), "archiveSHA256": sha256(archive),
            "sdkManifestSHA256": hashlib.sha256(manifest_bytes).hexdigest(),
            "nativeBinaryInspectionPassed": True, "nativeDeviceValidated": False,
        }
        # An exclusive hard link preserves an output created by another process.
        os.link(archive, destination)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    packing = commands.add_parser("pack", help="Archive an already complete, native SDK and its declared sources")
    packing.add_argument("--sdk", type=Path, required=True)
    staging = commands.add_parser("stage", help="Verify and stage an independently checksum-pinned SDK archive")
    inputs = staging.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--archive", type=Path)
    inputs.add_argument("--url")
    staging.add_argument("--sha256", required=True)
    for command in (packing, staging):
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--architecture", choices=sorted(ARCHITECTURES), required=True)
    arguments = parser.parse_args(argv)
    require_native(arguments.architecture)
    if arguments.command == "pack":
        result = pack(arguments.sdk, arguments.output, arguments.architecture)
    else:
        result = stage(arguments.archive, arguments.sha256, arguments.output,
                       arguments.architecture, url=arguments.url)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, tarfile.TarError, KeyError) as error:
        print("AirPlay SDK preparation blocked: " + str(error), file=sys.stderr)
        sys.exit(1)
