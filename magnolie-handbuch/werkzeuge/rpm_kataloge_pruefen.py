#!/usr/bin/env python3
"""Refs #923/#1191: compare a built handbook RPM to its matching SRPM.

Use only trusted build inputs: the PO-to-JS generator from Source0 is executed
by the common catalog checker. Neither RPM is installed or modified.
"""
import argparse
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

NAME = "magnolie-handbuch"
WEB = "usr/share/magnolie-handbuch/web"
LOCALE = "usr/share/locale"
BOOT = ("index.html", "i18n.js", "i18n-start.js")
CHECKER = Path(__file__).with_name("paket_kataloge.js")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rpm_info(package):
    fields = subprocess.check_output(
        ["rpm", "-qp", "--qf", "%{NAME}\\n%{VERSION}\\n%{RELEASE}\\n%{ARCH}\\n%{SOURCERPM}\\n",
         str(Path(package).resolve())], text=True).splitlines()
    require(len(fields) == 5 and fields[0] == NAME, "unexpected RPM identity")
    require(all(re.fullmatch(r"[A-Za-z0-9._+~^-]+", value) for value in fields[1:4]),
            "invalid RPM identity")
    return fields


def matching_source(binary, source):
    require(binary[:3] == source[:3], "RPM/SRPM name, version or release mismatch")
    require(binary[3] == "noarch", "expected handbook noarch binary RPM")
    nvr = "-".join(source[:3])
    require(binary[4] == nvr + ".src.rpm" and source[4] == "(none)",
            "RPM does not reference this source RPM identity")
    return f"{NAME}-{source[1]}"


def canonical(name):
    if name.startswith("./"):
        name = name[2:]
    require(name and not name.startswith("/") and "\\" not in name
            and all(part not in ("", ".", "..") for part in name.split("/")),
            f"unsafe archive member: {name!r}")
    return name


def exact_read(stream, size):
    data = stream.read(size)
    require(len(data) == size, "truncated RPM cpio payload")
    return data


def cpio_entries(stream):
    """Read newc payload without extracting arbitrary paths or links."""
    stream.seek(0, os.SEEK_END)
    end = stream.tell()
    stream.seek(0)
    seen = set()
    while True:
        header = exact_read(stream, 110)
        require(header[:6] in (b"070701", b"070702"), "unsupported RPM cpio format")
        fields = [int(header[i:i + 8], 16) for i in range(6, 110, 8)]
        mode, links, size, namesize = fields[1], fields[4], fields[6], fields[11]
        require(1 < namesize <= 65536, "invalid RPM cpio member name size")
        raw = exact_read(stream, namesize)
        require(raw.endswith(b"\0") and b"\0" not in raw[:-1], "invalid RPM cpio member name")
        name = os.fsdecode(raw[:-1])
        exact_read(stream, (-(110 + namesize)) % 4)
        start = stream.tell()
        next_header = start + size + (-size % 4)
        require(next_header <= end, "truncated RPM cpio payload")
        if name == "TRAILER!!!":
            require(size == 0 and not any(stream.read()), "invalid RPM cpio trailer")
            return
        if name in (".", "./"):
            require(stat.S_ISDIR(mode), "invalid RPM root entry")
        else:
            name = canonical(name)
            require(name not in seen, f"duplicate RPM member: {name}")
            seen.add(name)
            yield name, mode, links, size
        stream.seek(next_header)


def extract_rpm(package, output, select):
    # rpm2cpio is shared by the existing RPM profiles. Use a disk-backed
    # temporary stream, check its exit status before accepting any payload.
    with tempfile.TemporaryFile() as payload:
        subprocess.run(["rpm2cpio", str(Path(package).resolve())], stdout=payload, check=True)
        for name, mode, links, size in cpio_entries(payload):
            kind = select(name)
            if kind is None:
                continue
            if kind == "dir":
                require(stat.S_ISDIR(mode), f"non-directory RPM member: {name}")
                continue
            require(stat.S_ISREG(mode) and links == 1, f"non-regular RPM catalog/input: {name}")
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as destination:
                remaining = size
                while remaining:
                    data = exact_read(payload, min(remaining, 1024 * 1024))
                    destination.write(data)
                    remaining -= len(data)


def source_inputs(archive, root, destination):
    """Read only necessary regular files from Source0, not generated catalogs."""
    # Streaming read: Source0 can be large and repeatedly seeking in xz
    # would decompress the archive for each language.
    fixed = {"po/LINGUAS", "po/english/protected.po", "werkzeuge/po_zu_js.py",
             *(f"web/{x}" for x in BOOT)}
    members = {}
    copied = set()
    with tarfile.open(archive, "r|xz") as source:
        for member in source:
            name = canonical(member.name.rstrip("/"))
            require(name == root or name.startswith(root + "/"), "unexpected Source0 root")
            require(name not in members, f"duplicate Source0 member: {name}")
            members[name] = member.isdir()
            relative = name[len(root) + 1:]
            if relative not in fixed and not re.fullmatch(r"po/[A-Za-z][A-Za-z0-9_@-]*\.po", relative):
                continue
            require(member.isfile(), f"missing/non-regular Source0 input: {relative}")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as content, target.open("xb") as output:
                shutil.copyfileobj(content, output)
            copied.add(relative)
    require(fixed <= copied, f"missing Source0 inputs: {sorted(fixed - copied)}")
    languages = (destination / "po/LINGUAS").read_text(encoding="utf-8").split()
    require(len(languages) == 19 and len(set(languages)) == 19 and
            all(x != "en" and re.fullmatch(r"[A-Za-z][A-Za-z0-9_@-]*", x) for x in languages),
            "Source0 must contain 19 unique non-English languages")
    needed = fixed | {f"po/{x}.po" for x in languages}
    require(needed <= copied, f"missing Source0 inputs: {sorted(needed - copied)}")
    for relative in needed:
        for parent in PurePosixPath(root + "/" + relative).parents:
            require(members.get(str(parent), True), f"non-directory Source0 ancestor: {parent}")
    return languages


def expected_catalogs(languages):
    return ({f"{WEB}/i18n/{x}.js" for x in ["en", *languages]},
            {f"{LOCALE}/{x}/LC_MESSAGES/{NAME}.mo" for x in languages})


def binary_selector(languages):
    js, mo = expected_catalogs(languages)
    files = js | mo | {f"{WEB}/{x}" for x in BOOT}
    dirs = {str(parent) for name in files for parent in PurePosixPath(name).parents} - {"."}

    def select(name):
        if name in files:
            return "file"
        if name in dirs:
            return "dir"
        if name.startswith(WEB + "/i18n/") or (name.startswith(LOCALE + "/") and name.endswith(".mo")):
            raise ValueError(f"additional RPM catalog member: {name}")
        return None
    return select


def verify(binary, source):
    root = matching_source(rpm_info(binary), rpm_info(source))
    require(CHECKER.is_file(), "shared #1191 catalog checker missing")
    with tempfile.TemporaryDirectory(prefix="magnolie-rpm-catalogs-") as temporary:
        temp = Path(temporary)
        source0 = root + ".tar.xz"
        extract_rpm(source, temp, lambda name: "file" if name == source0 else None)
        require((temp / source0).is_file(), "SRPM does not contain expected Source0")
        languages = source_inputs(temp / source0, root, temp / "source")
        extract_rpm(binary, temp / "binary", binary_selector(languages))
        subprocess.run(["node", str(CHECKER), str(temp / "source"), str(temp / "binary/usr")],
                       check=True)
    print("RPM/SRPM CATALOGS PASSED (19 MO; 20 JS; exact payload inventory)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rpm")
    parser.add_argument("srpm")
    args = parser.parse_args()
    try:
        verify(args.rpm, args.srpm)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        print(f"RPM/SRPM catalog check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
