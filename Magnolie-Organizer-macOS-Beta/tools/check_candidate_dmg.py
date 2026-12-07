#!/usr/bin/env python3
"""Check the exact non-notarized Mac DMG on a fresh native GUI runner."""
import argparse
import json
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from candidate_sources import REPO, verify
from import_python_bundle import sha256
from airplay_bundle import check_packaged_airplay, safe_relative


def airplay_record(candidate):
    """Refs #721: a legacy receiver-free candidate is not an AirPlay package."""
    record = candidate.get("airplay")
    if (not isinstance(record, dict) or record.get("dependencyClosureVerified") is not True
            or record.get("runtimeProbeVerified") is not True or record.get("nativeDeviceValidated") is not False
            or any(not isinstance(record.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", record[key])
                   for key in ("manifestSHA256", "provenanceSHA256", "helperSHA256"))):
        raise ValueError("The candidate lacks a bound, verified AirPlay receiver; rebuild with --airplay-sdk.")
    return record


def verify_copied_airplay(app, candidate, minimum="12.7"):
    """Load only the receiver/registry from the disposable copy of the exact DMG."""
    record = airplay_record(candidate)
    contents = Path(app) / "Contents"
    for key, path in (("manifestSHA256", "Resources/AirPlay/manifest.json"),
                      ("provenanceSHA256", "Resources/AirPlay/provenance.json"),
                      ("helperSHA256", "Helpers/magnolie-airplay-receiver")):
        if sha256(safe_relative(contents, path)) != record[key]:
            raise ValueError("The copied AirPlay bundle differs from the candidate: " + key)
    manifest = check_packaged_airplay(app, candidate["architecture"], minimum, run_probe=True)
    if manifest.get("runtimeProbeVerified") is not True or manifest.get("nativeDeviceValidated") is not False:
        raise ValueError("The copied AirPlay runtime has no valid probe result.")
    return dict(record, probeFromCopiedDMG=True, nativeDeviceValidated=False)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    arch = platform.machine()
    if platform.system() != "Darwin" or arch not in {"arm64", "x86_64"}:
        raise RuntimeError("A native Intel or Apple Silicon macOS runner is required.")

    directory = args.candidate.resolve(strict=True)
    candidate_path = directory / "candidate.json"
    source_path = directory / "sources.json"
    candidate_hash = sha256(candidate_path)
    candidate = json.loads(candidate_path.read_text())
    airplay_record(candidate)
    source_hash = candidate["sourceProofSha256"]
    if (candidate["schema"] != 1 or candidate["architecture"] != arch
            or candidate["configuration"] != "release" or candidate["appSigning"] != "ad-hoc"
            or candidate["notarizedByApple"] is not False or candidate["nativeAcceptance"] is not False
            or candidate["publicationPerformed"] is not False):
        raise ValueError("This runner needs the matching optimized, locally signed candidate.")
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", candidate["version"])
            or not re.fullmatch(r"[0-9a-f]{40,64}", candidate["sourceCommit"])):
        raise ValueError("Candidate version or source commit is invalid.")
    name = f"Magnolie-Organizer-macOS-{candidate['version']}-{arch}-not-notarized.dmg"
    image = directory / name
    expected_image = candidate["image"]
    if (image.is_symlink() or expected_image["name"] != name or image.stat().st_size != expected_image["bytes"]
            or sha256(image) != expected_image["sha256"] or sha256(source_path) != source_hash):
        raise ValueError("The DMG or source proof differs from the frozen candidate.")
    source = json.loads(source_path.read_text())
    verify(REPO, candidate["sourceCommit"], source)
    identity = json.loads((Path(__file__).resolve().parents[1] / "Resources/BetaIdentity.json").read_text())
    if candidate["version"] != identity["version"] or candidate["bundleIdentifier"] != identity["bundleIdentifier"]:
        raise ValueError("The candidate identity differs from the frozen source.")
    app_name = identity["name"] + ".app"
    output = args.output.resolve()
    if output.is_relative_to(directory) or output.is_relative_to(REPO):
        raise ValueError("Use a new private evidence directory outside the sources and candidate.")
    output.mkdir(mode=0o700)

    subprocess.run(["hdiutil", "verify", str(image)], check=True, timeout=90)
    with tempfile.TemporaryDirectory(prefix="magnolie-dmg-native-") as work:
        mount = Path(work) / "volume"
        mount.mkdir()
        applications = Path(work) / "Applications"
        applications.mkdir()
        copied = applications / app_name
        subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", str(mount), str(image)],
                       check=True, timeout=60)
        try:
            mounted = mount / app_name
            if not mounted.is_dir() or mounted.is_symlink():
                raise ValueError("Expected app bundle missing from the mounted image.")
            subprocess.run(["ditto", str(mounted), str(copied)], check=True, timeout=90)
        finally:
            subprocess.run(["hdiutil", "detach", str(mount)], check=True, timeout=45)

        with (copied / "Contents" / "Info.plist").open("rb") as info_file:
            info = plistlib.load(info_file)
        if (info["CFBundleIdentifier"] != candidate["bundleIdentifier"]
                or info["MagnolieBetaVersion"] != candidate["version"]
                or info["CFBundleDisplayName"] != identity["name"]
                or info["CFBundleShortVersionString"] != identity["bundleShortVersion"]
                or info["CFBundleVersion"] != identity["bundleVersion"]
                or info["CFBundleExecutable"] != "Magnolie Organizer macOS Beta"):
            raise ValueError("The copied app does not match the candidate identity.")
        executable = copied / "Contents" / "MacOS" / info["CFBundleExecutable"]
        architectures = subprocess.check_output(["xcrun", "lipo", "-archs", str(executable)], text=True, timeout=20)
        if architectures.split() != [arch]:
            raise ValueError("The copied app does not match the candidate architecture.")
        signature = ["codesign", "--verify", "--strict", "--deep", str(copied)]
        subprocess.run(signature, check=True, timeout=45)
        # This launches only the network-free runtime probe, before the GUI
        # smoke. No iPhone pairing, permission prompt or receiver service starts.
        airplay_proof = verify_copied_airplay(copied, candidate, identity["minimumSystemVersion"])
        executable_hash = sha256(executable)
        assessment = subprocess.run(["spctl", "--assess", "--type", "execute", "--verbose=4", str(copied)],
                                    capture_output=True, timeout=60)
        (output / "gatekeeper.txt").write_bytes(assessment.stdout + assessment.stderr)
        smoke = Path(__file__).with_name("smoke_app.swift")
        subprocess.run(["swift", str(smoke), str(copied), str(output)], check=True, timeout=180)
        subprocess.run(signature, check=True, timeout=45)
        if sha256(executable) != executable_hash:
            raise ValueError("The copied executable changed during the smoke test.")
        record = {
            "schema": 1, "sourceCommit": candidate["sourceCommit"], "architecture": arch,
            "candidateSha256": candidate_hash, "sourceProofSha256": source_hash,
            "dmgSha256": expected_image["sha256"], "copiedExecutableSha256": executable_hash,
            "smokeProofSha256": sha256(output / "bundle-smoke.json"), "gatekeeperExit": assessment.returncode,
            "gatekeeperLogSha256": sha256(output / "gatekeeper.txt"),
            "airplay": airplay_proof,
            "scope": "Native read-only mount, disposable copy and LaunchServices smoke; no browser-download quarantine test.",
            "nativeAcceptance": False, "notarizedByApple": False, "publicationPerformed": False,
        }
    if sha256(image) != expected_image["sha256"] or sha256(candidate_path) != candidate_hash or sha256(source_path) != source_hash:
        raise ValueError("The candidate changed during the DMG smoke test.")
    verify(REPO, candidate["sourceCommit"], source)
    with (output / "dmg-smoke.json").open("x", encoding="utf-8") as proof:
        json.dump(record, proof, indent=2, sort_keys=True)
        proof.write("\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        print("Mac DMG smoke stopped: " + str(error), file=sys.stderr)
        sys.exit(1)
