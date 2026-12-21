#!/usr/bin/env python3
"""Prueft Flatpak-Manifest und gebautes Einzeldateibuendel."""

import configparser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import re
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
APP_ID = "io.gitlab.maik3531.MagnolieOrganizer"
VERSION = re.search(r"\(([^)]+)\)", (ROOT / "debian/changelog").read_text().splitlines()[0])[1]
def check_appstream(data):
    release = ET.fromstring(data).find("releases/release")
    assert release is not None and release.get("version") == VERSION, "AppStream exposes a stale version in software managers"

check_appstream((ROOT / "magnolie-organizer.appdata.xml").read_bytes())
manifest = json.loads((ROOT / "flatpak" / f"{APP_ID}.json").read_text(encoding="utf-8"))

assert manifest["app-id"] == APP_ID
assert manifest["runtime"] == "org.gnome.Platform"
assert manifest["runtime-version"] == "49"
assert manifest["sdk"] == "org.gnome.Sdk"
assert manifest["command"] == "magnolie-organizer"
permissions = set(manifest["finish-args"])
for required in ("--share=network", "--socket=wayland", "--socket=fallback-x11",
                 "--socket=pulseaudio", "--talk-name=org.freedesktop.secrets"):
    assert required in permissions
CLOCKENSTEIN = "org.x.clockenstein.Calendar.Service"
assert f"--talk-name={CLOCKENSTEIN}" in permissions
assert f"--system-talk-name={CLOCKENSTEIN}" not in permissions
assert not {"--socket=session-bus", "--socket=system-bus"} & permissions
for value in permissions:
    option, _, name = value.partition("=")
    if option in ("--talk-name", "--own-name", "--see-name",
                  "--system-talk-name", "--system-own-name", "--system-see-name"):
        assert not (name == "*" or (name.endswith(".*") and
                    CLOCKENSTEIN.startswith(name[:-1]))), value
        assert not (name == CLOCKENSTEIN and option != "--talk-name"), value
assert not any(value.startswith("--filesystem=home") or value == "--device=dri"
               for value in permissions)
assert "0" * 64 not in json.dumps(manifest)
builder = (ROOT / "werkzeuge/flatpak_bauen.sh").read_text(encoding="utf-8")
assert 'if contributor_hash or raw_features is not None:' in builder
assert '/app/share/magnolie-organizer/build-config.json' in builder
commands = "\n".join(manifest["modules"][-1]["build-commands"])
assert "web/kaffee-qr.mga" not in commands  # the complete reviewed web tree is copied
assert "cp -a web/. /app/share/magnolie-organizer/web/" in commands
assert "bin/magnolie_asset.py" in commands
assert commands.splitlines().count("install -m 0644 bin/magnolie_places.py /app/bin/") == 1
assert commands.splitlines().count("install -m 0644 bin/magnolie_place_preferences.py /app/bin/") == 1
assert commands.splitlines().count("install -m 0644 bin/magnolie_place_host.py /app/bin/") == 1
assert commands.splitlines().count("install -m 0644 bin/magnolie_place_bridge.py /app/bin/") == 1
assert "PROTECTED-ASSETS-LICENSE.txt /app/share/doc/magnolie-organizer/" in commands
assert not (ROOT / "web" / "kaffee-qr.png").exists()
assert (ROOT / "web" / "kaffee-qr.mga").read_bytes().startswith(b"MGA1")

dependencies = json.loads(
    (ROOT / "flatpak/python3-dependencies.json").read_text(encoding="utf-8"))
dependency_text = json.dumps(dependencies)
for package in ("cryptography", "pyOpenSSL", "zeroconf", "ifaddr", "pyenchant", "qrcode"):
    assert package.lower() in dependency_text.lower()
for source in dependencies["modules"]:
    for item in source.get("sources", []):
        assert item.get("sha256"), item
        assert item.get("url", "").startswith("https://files.pythonhosted.org/")

def bundle_commit(bundle):
    bundle = Path(bundle).resolve()
    assert bundle.is_file() and bundle.stat().st_size > 0
    with tempfile.TemporaryDirectory(prefix="magnolie-flatpak-test-") as work:
        repo = Path(work) / "repo"
        ostree = ["flatpak", "run", "--user", f"--filesystem={work}",
                  "--command=ostree", "org.flatpak.Builder"]
        subprocess.run([*ostree, "init", f"--repo={repo}", "--mode=archive"], check=True)
        subprocess.run(["flatpak", "build-import-bundle", str(repo), str(bundle)], check=True)
        refs = subprocess.check_output(
            [*ostree, f"--repo={repo}", "refs"], text=True).splitlines()
        ref = f"app/{APP_ID}/x86_64/stable"
        assert ref in refs
        commit = subprocess.check_output(
            [*ostree, f"--repo={repo}", "rev-parse", ref], text=True).strip()
        tree = [*ostree, f"--repo={repo}"]
        # Check the final OSTree metadata as well as the source manifest.
        policy = configparser.ConfigParser(interpolation=None)
        policy.optionxform = str  # D-Bus names are case-sensitive.
        policy.read_string(subprocess.check_output(
            [*tree, "cat", commit, "/metadata"], text=True))
        session = policy["Session Bus Policy"]
        assert session.get(CLOCKENSTEIN) == "talk"
        for name in session:
            assert not (name == "*" or (name.endswith(".*") and
                        CLOCKENSTEIN.startswith(name[:-1]))), name
        system = dict(policy.items("System Bus Policy")) if policy.has_section("System Bus Policy") else {}
        assert CLOCKENSTEIN not in system
        for name in system:
            assert not (name == "*" or (name.endswith(".*") and
                        CLOCKENSTEIN.startswith(name[:-1]))), name
        sockets = set(policy.get("Context", "sockets", fallback="").split(";"))
        assert not {"session-bus", "system-bus"} & sockets
        subprocess.run([*tree, "ls", commit, "/files/share/magnolie-organizer/python/magnolie_places.py"], check=True)
        subprocess.run([*tree, "ls", commit, "/files/share/magnolie-organizer/python/magnolie_place_preferences.py"], check=True)
        subprocess.run([*tree, "ls", commit, "/files/share/magnolie-organizer/python/magnolie_place_host.py"], check=True)
        subprocess.run([*tree, "ls", commit, "/files/share/magnolie-organizer/python/magnolie_place_bridge.py"], check=True)
        directory = "/files/share/metainfo"
        entries = subprocess.check_output([*tree, "ls", commit, directory], text=True).splitlines()
        names = {line.rsplit(maxsplit=1)[-1] for line in entries}
        # Flatpak Builder versions either retain appdata.xml or rename it.
        candidates = names & {f"{directory}/{APP_ID}.{suffix}.xml" for suffix in ("appdata", "metainfo")}
        assert len(candidates) == 1, "Expected exactly one packaged AppStream file for the application"
        [metadata] = candidates
        check_appstream(subprocess.check_output([*tree, "cat", commit, metadata]))
        return commit


if len(sys.argv) > 1:
    commit = bundle_commit(sys.argv[1])
    if len(sys.argv) > 2:
        assert bundle_commit(sys.argv[2]) == commit, "Flatpak-Nutzlast ist nicht reproduzierbar"

print("FLATPAK-PRUEFUNG BESTANDEN")
