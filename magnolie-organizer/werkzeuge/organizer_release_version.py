#!/usr/bin/env python3
"""Verify the common Organizer version before assembling a regular release."""
import argparse
import json
from pathlib import Path
import plistlib
import re
import xml.etree.ElementTree as ET


VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
PUBLISHED_ORGANIZER_VERSION = "2.0.34"
MACOS_BUILD = re.compile(r"[0-9]+(?:\.[0-9]+){0,2}")
# CFBundleVersion of both published macOS 1.0.1 bundles in v2.0.34.
PUBLISHED_MACOS_BUILD = "2034.1"
ROOT = Path(__file__).resolve().parents[2]


def macos_build_parts(value):
    if not isinstance(value, str) or not MACOS_BUILD.fullmatch(value):
        raise ValueError("macOS CFBundleVersion must be a numeric build number")
    parts = tuple(int(part) for part in value.split("."))
    if parts[0] == 0:
        raise ValueError("macOS CFBundleVersion must start with a positive number")
    return parts + (0,) * (3 - len(parts))


def verify_organizer_release_version(root, expected=None, *, require_macos_upgrade=False, require_new_release=False):
    def value(path, pattern):
        source = (root / path).read_text(encoding="utf-8")
        versions = re.findall(pattern, source, flags=re.MULTILINE)
        if len(versions) != 1:
            raise ValueError(f"{path}: expected exactly one current version")
        return versions[0]

    changelog = (root / "magnolie-organizer/debian/changelog").read_text(encoding="utf-8")
    header = re.match(r"\Amagnolie-organizer \((" + VERSION + r")\) ", changelog)
    if not header:
        raise ValueError("Linux package does not declare a three-part Organizer version")
    version = header[1]
    mac_resources = root / "magnolie-organizer-macos/Resources"
    identity = json.loads((mac_resources / "BetaIdentity.json").read_text(encoding="utf-8"))
    with (mac_resources / "Info.plist").open("rb") as source:
        plist = plistlib.load(source)
    if plist["CFBundleVersion"] != identity["bundleVersion"]:
        raise ValueError("macOS CFBundleVersion differs between BetaIdentity.json and Info.plist")
    macos_build = macos_build_parts(plist["CFBundleVersion"])
    if require_macos_upgrade and macos_build <= macos_build_parts(PUBLISHED_MACOS_BUILD):
        raise ValueError(f"macOS CFBundleVersion must be newer than the published build {PUBLISHED_MACOS_BUILD}")
    versions = {
        "Linux launcher": value("magnolie-organizer/bin/magnolie-organizer",
                                r'^PROGRAMM_FASSUNG = "([^"]+)"$'),
        "Linux interface": value("magnolie-organizer/web/anwendung.js", r'^const FASSUNG = "([^"]+)";$'),
        "Windows package": ET.parse(root / "magnolie-organizer-windows/Directory.Build.props").findtext("./PropertyGroup/Version"),
        "Windows interface": value("magnolie-organizer-windows/app/web/anwendung.js", r'^const FASSUNG = "([^"]+)";$'),
        "macOS display": identity["version"],
        "macOS bundle": identity["bundleShortVersion"],
        "macOS plist display": plist["MagnolieBetaVersion"],
        "macOS plist bundle": plist["CFBundleShortVersionString"],
        "Handbook": json.loads((root / "magnolie-handbuch/web/version.json").read_text(encoding="utf-8"))["version"],
        "Linux handbook package": value("magnolie-handbuch/debian/changelog", rf"\Amagnolie-handbuch \(({VERSION})\) "),
        "Linux handbook launcher": value("magnolie-handbuch/bin/magnolie-handbuch", r'^PROGRAMM_FASSUNG = "([^"]+)"$'),
    }
    if expected is not None:
        versions["Requested Organizer release"] = expected
    disagreements = [f"{name}: {actual!r}" for name, actual in versions.items() if actual != version]
    if disagreements:
        raise ValueError(f"Organizer package version is {version}; " + "; ".join(disagreements))
    if require_new_release and (
        tuple(map(int, version.split("."))) <= tuple(map(int, PUBLISHED_ORGANIZER_VERSION.split(".")))
    ):
        raise ValueError(f"Organizer release version must be newer than the published version {PUBLISHED_ORGANIZER_VERSION}")
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", help="Version of the planned shared release, without a leading v")
    parser.add_argument("--require-macos-upgrade", action="store_true",
                        help="Require a build number newer than the published macOS bundle")
    parser.add_argument("--require-new-release", action="store_true",
                        help="Require a visible version newer than the current public Organizer release")
    args = parser.parse_args()
    try:
        version = verify_organizer_release_version(ROOT, args.expected,
                                                   require_macos_upgrade=args.require_macos_upgrade,
                                                   require_new_release=args.require_new_release)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Organizer release version rejected: {error}\n")
    print(f"Common Organizer version: {version}")


if __name__ == "__main__":
    main()
