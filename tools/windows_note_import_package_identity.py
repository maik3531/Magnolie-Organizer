"""Read-only identity binding for the installed Windows #917 package check.

This verifies the existing release candidate, its packaged files and the
installer's per-user registration. It neither installs nor changes anything.
It is a prerequisite, not a native GUI, Authenticode or release approval.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile


class PackageIdentityError(ValueError):
    """The selected candidate or installed payload cannot be bound exactly."""


class PackageIdentityBlocked(PackageIdentityError):
    """The native installation check is unavailable in this environment."""


_HASH = re.compile(r"[0-9a-f]{64}\Z")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
_MARKER = b"MagnolieOrganizer.Windows.v1"
_OWNED = {".magnolie-core.manifest", ".magnolie-installer",
          "Magnolie Organizer deinstallieren.exe"}
_REQUIRED = ("Magnolie Organizer.exe", "Magnolie Organizer.dll", "web/anwendung.js")
CAPABILITY = "magnolie.note-import-package-check.capability.v1"
_CAPABILITY_MARKERS = (CAPABILITY.encode("utf-16le"),
                       "--note-import-package-check".encode("utf-16le"),
                       b"NoteImportPackageCheck")


def _require(condition, message):
    if not condition:
        raise PackageIdentityError(message)


def _unlinked(path: Path) -> Path:
    """Inspect ancestors without resolving away a symlink or Windows junction."""
    path = Path(os.path.abspath(path))
    for entry in (path, *path.parents):
        info = entry.lstat()
        _require(not stat.S_ISLNK(info.st_mode) and not
                 (getattr(info, "st_file_attributes", 0) & 0x400),
                 f"Linked/reparse path is not a package input: {entry}")
    return path


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def file_sha256(path: Path) -> str:
    """Hash stable regular bytes; never follow an observed reparse point."""
    try:
        path = _unlinked(Path(path))
        before = path.stat()
        _require(stat.S_ISREG(before.st_mode), f"Not a regular package file: {path}")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            _require(_stamp(before) == _stamp(os.fstat(stream.fileno())),
                     f"Package file changed before hashing: {path}")
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            _require(_stamp(before) == _stamp(os.fstat(stream.fileno())),
                     f"Package file changed while hashing: {path}")
        _require(_stamp(before) == _stamp(_unlinked(path).stat()),
                 f"Package file was replaced while hashing: {path}")
        return digest.hexdigest()
    except OSError as error:
        raise PackageIdentityError(f"Cannot read package input {path}: {error}") from error


def _json(path: Path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            _require(key not in result, f"Duplicate JSON key in {path.name}: {key}")
            result[key] = value
        return result

    try:
        _unlinked(path)
        _require(path.stat().st_size <= 1024 * 1024, f"Oversized identity record: {path.name}")
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise PackageIdentityError(f"Invalid identity record {path.name}: {error}") from error


def _zip_name(info: zipfile.ZipInfo) -> str:
    original = info.orig_filename
    name = original[:-1] if info.is_dir() else original
    parts = name.split("/")
    _require(name and original == info.filename and not name.startswith("/") and
             "\\" not in name and all(part not in ("", ".", "..") for part in parts),
             f"Noncanonical ZIP path: {original!r}")
    for part in parts:
        _require(not any(ord(char) < 32 or char in '<>:"|?*' for char in part) and
                 part[-1] not in " ." and not re.fullmatch(
                     r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", part.split(".", 1)[0], re.I),
                 f"Invalid Windows ZIP path: {original!r}")
    kind = stat.S_IFMT(info.external_attr >> 16)
    _require(kind in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG) and
             not info.external_attr & 0x400,
             f"Linked or special ZIP member: {original!r}")
    _require(not info.flag_bits & 1, f"Encrypted ZIP member: {original!r}")
    return name


def _payload_hashes(archive_path: Path) -> dict[str, str]:
    hashes = {}
    names = {}
    files = set()
    directories = set()
    try:
        with zipfile.ZipFile(_unlinked(archive_path)) as archive:
            for info in archive.infolist():
                name = _zip_name(info)
                folded = name.casefold()
                _require(folded not in names, f"Duplicate/case-colliding ZIP path: {name}")
                names[folded] = name
                (directories if info.is_dir() else files).add(folded)
                if not info.is_dir():
                    with archive.open(info) as stream:
                        digest = hashlib.sha256()
                        for block in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(block)
                        hashes[name] = digest.hexdigest()
            for name in names:
                _require(not any(str(parent) in files for parent in PurePosixPath(name).parents
                                 if str(parent) != "."), f"ZIP file/directory collision: {name}")
            _require(not files.intersection(directories), "ZIP file/directory collision")
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise PackageIdentityError(f"Cannot read payload ZIP: {error}") from error
    _require(all(name in hashes for name in _REQUIRED), "Required installed program files absent from ZIP")
    return hashes


def read_registration(install_root: Path, version: str) -> dict:
    """Read the NSIS per-user registration in its 32-bit registry view."""
    if os.name != "nt":
        raise PackageIdentityBlocked("Installed Windows registration requires native Windows")
    import winreg

    root = os.path.normcase(os.path.abspath(install_root))
    app_key = r"Software\Magnolie Organizer"
    uninstall_key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Magnolie Organizer"
    access = winreg.KEY_READ | winreg.KEY_WOW64_32KEY
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, app_key, 0, access) as key:
            app_location, app_type = winreg.QueryValueEx(key, "InstallLocation")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, uninstall_key, 0, access) as key:
            location, location_type = winreg.QueryValueEx(key, "InstallLocation")
            found_version, version_type = winreg.QueryValueEx(key, "DisplayVersion")
        _require(all(kind == winreg.REG_SZ for kind in (app_type, location_type, version_type)),
                 "Unexpected installation registry value type")
        _require(all(isinstance(value, str) and os.path.isabs(value) and
                     os.path.normcase(os.path.abspath(value)) == root
                     for value in (app_location, location)), "Installed registry path differs from selected executable")
        _require(found_version == version, "Installed registry version differs from candidate")
    except OSError as error:
        raise PackageIdentityError(f"Cannot read NSIS installation registration: {error}") from error
    return {"hive": "HKEY_CURRENT_USER", "view": "32", "installLocation": str(install_root),
            "displayVersion": found_version}


def _manifest(path: Path, expected_files: set[str]) -> str:
    digest = file_sha256(path)
    try:
        text = path.read_text(encoding="utf-16")
    except (OSError, UnicodeError) as error:
        raise PackageIdentityError(f"Cannot read installed ownership manifest: {path.name}") from error
    actual_files = set()
    actual_directories = set()
    for line in text.splitlines():
        _require(len(line) > 2 and line[:2] in ("F|", "D|"), "Malformed installed ownership manifest")
        name = line[2:].replace("\\", "/")
        info = zipfile.ZipInfo(name + ("/" if line.startswith("D|") else ""))
        _zip_name(info)
        target = actual_files if line.startswith("F|") else actual_directories
        _require(name not in target, "Duplicate installed ownership entry")
        target.add(name)
    expected_directories = {str(parent) for name in expected_files
                            for parent in PurePosixPath(name).parents if str(parent) != "."}
    _require(actual_files == expected_files and actual_directories == expected_directories,
             f"Installed ownership manifest differs from candidate: {path.name}")
    _require(file_sha256(path) == digest, f"Installed ownership manifest changed: {path.name}")
    return digest


def _native_capability(assembly: Path, expected_hash: str) -> None:
    """Reject older packages before their unknown option could start a user book.

    The two used .NET user strings and the metadata type name must be in the
    already bound assembly itself, not in a sidecar supplied by the test. This
    protects against accidental old/mixed candidates. It is not authentication
    against a deliberately forged candidate whose hash was explicitly trusted.
    """
    try:
        data = _unlinked(assembly).read_bytes()
    except OSError as error:
        raise PackageIdentityError(f"Cannot inspect native check capability: {error}") from error
    _require(hashlib.sha256(data).hexdigest() == expected_hash,
             "Installed assembly changed before capability inspection")
    _require(all(marker in data for marker in _CAPABILITY_MARKERS),
             "Installed package lacks the native note-import check capability; do not start its executable")


def verify_package(candidate_record: Path, expected_candidate_sha256: str, installed_exe: Path) -> dict:
    """Bind every installed core file to one explicitly pinned release candidate.

    The build's four artifact hashes are checked before and after comparison.
    PDB files are excluded by NSIS. The optional handbook is checked completely
    when installed. Unknown user files are not changed or claimed as payload.
    Tests can mock read_registration; this public API has no native-check bypass.
    """
    try:
        _require(isinstance(expected_candidate_sha256, str) and _HASH.fullmatch(expected_candidate_sha256),
                 "An explicit lowercase candidate SHA-256 is required")
        candidate_record = _unlinked(Path(candidate_record))
        installed_exe = _unlinked(Path(installed_exe))
        _require(installed_exe.name == _REQUIRED[0], "Select the canonical installed executable")
        _require(file_sha256(candidate_record) == expected_candidate_sha256, "Candidate record SHA-256 mismatch")
        candidate = _json(candidate_record)
        _require(isinstance(candidate, dict) and set(candidate) == {"schema", "version", "artifacts"} and
                 candidate["schema"] == "magnolie-windows-candidate-v1" and
                 isinstance(candidate["version"], str) and _VERSION.fullmatch(candidate["version"]),
                 "Invalid Windows candidate provenance")
        version = candidate["version"]
        prefix = f"Magnolie-Organizer-Windows-{version}-"
        suffixes = ("Source.zip", "x64.zip", "Setup-x64.exe", "Setup-x64.exe.build.json")
        artifacts = candidate["artifacts"]
        _require(isinstance(artifacts, dict) and set(artifacts) == {prefix + suffix for suffix in suffixes},
                 "Candidate must bind all four canonical artifacts")
        directory = candidate_record.parent
        for name, digest in artifacts.items():
            _require(isinstance(digest, str) and _HASH.fullmatch(digest) and
                     file_sha256(directory / name) == digest, f"Candidate artifact SHA-256 mismatch: {name}")
        installer_name = prefix + "Setup-x64.exe"
        build = _json(directory / (installer_name + ".build.json"))
        _require(isinstance(build, dict) and set(build) == {"schema", "artifact", "bytes", "sha256"} and
                 build["schema"] == "magnolie-installer-build-v1" and build["artifact"] == installer_name and
                 type(build["bytes"]) is int and build["bytes"] > 0 and
                 build["bytes"] == (directory / installer_name).stat().st_size and
                 build["sha256"] == artifacts[installer_name], "Installer build record differs from candidate")

        root = installed_exe.parent
        marker = root / ".magnolie-installer"
        marker_hash = file_sha256(marker)
        _require(marker.read_bytes() == _MARKER, "Current installer marker absent or invalid")
        registration = read_registration(root, version)
        payload = _payload_hashes(directory / (prefix + "x64.zip"))
        core = {name: digest for name, digest in payload.items()
                if not name.lower().endswith(".pdb") and not name.startswith("handbuch/")}
        handbook = {name: digest for name, digest in payload.items()
                    if name.startswith("handbuch/") and not name.lower().endswith(".pdb")}
        handbook_root = root / "handbuch"
        if os.path.lexists(handbook_root):
            _require(_unlinked(handbook_root).is_dir(), "Installed handbook is not a regular directory")
        installed_handbook = os.path.lexists(handbook_root) or os.path.lexists(root / ".magnolie-handbook.manifest")
        checked = core | (handbook if installed_handbook else {})
        ownership_hash = _manifest(root / ".magnolie-core.manifest", set(core) | _OWNED)
        handbook_hash = None
        if installed_handbook:
            _require(handbook, "Unexpected installed handbook outside this candidate")
            handbook_hash = _manifest(root / ".magnolie-handbook.manifest",
                                      set(handbook) | {".magnolie-handbook.manifest"})
        # A committed installation has an uninstaller. Its trust/signature is
        # deliberately outside this scoped note-import check.
        uninstaller_hash = file_sha256(root / "Magnolie Organizer deinstallieren.exe")
        for name, expected in checked.items():
            _require(file_sha256(root / name) == expected, f"Installed payload differs from candidate: {name}")
        _native_capability(root / _REQUIRED[1], checked[_REQUIRED[1]])
        for name, expected in artifacts.items():
            _require(file_sha256(directory / name) == expected, f"Candidate changed during inspection: {name}")
        _require(file_sha256(candidate_record) == expected_candidate_sha256,
                 "Candidate record changed during inspection")
        for name, expected in checked.items():
            _require(file_sha256(root / name) == expected, f"Installed payload changed during inspection: {name}")
        _require(file_sha256(marker) == marker_hash and
                 file_sha256(root / ".magnolie-core.manifest") == ownership_hash and
                 file_sha256(root / "Magnolie Organizer deinstallieren.exe") == uninstaller_hash and
                 (handbook_hash is None or file_sha256(root / ".magnolie-handbook.manifest") == handbook_hash) and
                 read_registration(root, version) == registration, "Installation identity changed during inspection")
        return {"candidateSha256": expected_candidate_sha256, "version": version,
                "installerSha256": artifacts[installer_name],
                "sourceArchiveSha256": artifacts[prefix + "Source.zip"],
                "payloadZipSha256": artifacts[prefix + "x64.zip"],
                "executablePath": str(installed_exe),
                "executableSha256": checked[_REQUIRED[0]], "assemblySha256": checked[_REQUIRED[1]],
                "webSha256": checked[_REQUIRED[2]], "payloadFiles": dict(sorted(checked.items())),
                "nativeCheckCapability": CAPABILITY,
                "installation": {**registration, "markerSha256": marker_hash,
                                 "coreManifestSha256": ownership_hash, "handbookInstalled": installed_handbook,
                                 "handbookManifestSha256": handbook_hash, "uninstallerSha256": uninstaller_hash},
                "nativeAcceptance": False, "authenticodeAssessed": False}
    except OSError as error:
        raise PackageIdentityError(f"Cannot inspect selected package: {error}") from error
