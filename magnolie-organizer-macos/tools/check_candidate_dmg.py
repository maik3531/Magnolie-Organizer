#!/usr/bin/env python3
"""Check the exact non-notarized Mac DMG on a fresh native GUI runner."""
import argparse
import hashlib
import json
import os
import platform
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from candidate_sources import REPO, verify
from handbook_webkit_result import handbook_test_passed
from import_python_bundle import sha256


def verified_smoke_digest(path: Path) -> str:
    """Validate the Swift success record and hash the same bounded input."""
    limit = 64 * 1024
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not info.st_mode & 0o444 or not 0 < info.st_size <= limit):
        raise ValueError("Invalid bundle smoke proof file.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(info, opened) or opened.st_nlink != 1:
            raise ValueError("Bundle smoke proof replaced before reading.")
        raw = stream.read(limit + 1)
    if len(raw) != info.st_size:
        raise ValueError("Bundle smoke proof size changed.")

    def unique_object(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate bundle smoke proof key.")
        return result

    def invalid_constant(value):
        raise ValueError("Invalid bundle smoke proof number.")

    try:
        proof = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_constant=invalid_constant)
    except RecursionError as error:
        raise ValueError("Bundle smoke proof nested too deeply.") from error
    required = ("bundleLaunch", "pidBoundVisibleWindow", "normalQuit",
                "freshNormalizedProfileSaved", "reopen", "reopenedProfileAtomicallySaved",
                "profileDataPreserved")
    if (not isinstance(proof, dict) or any(proof.get(key) is not True for key in required)
            or proof.get("success", True) is not True or "error" in proof
            or proof.get("nativeAcceptance") is not False or proof.get("productionRelease") is not False):
        raise ValueError("Missing or unsuccessful bundle smoke proof.")
    for key in ("firstProfileSHA256", "reopenedProfileSHA256"):
        digest = proof.get(key)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid bundle smoke profile digest.")
    return hashlib.sha256(raw).hexdigest()


def expected_handbook_hashes(checkout, source, catalogs):
    handbook = checkout / "magnolie-handbuch"
    prefix = "magnolie-handbuch/web/"
    expected = {name.removeprefix(prefix): receipt["sha256"]
                for name, receipt in source["sourceFiles"].items() if name.startswith(prefix)}
    required = {"index.html", "version.json", "kaffee-qr.mga", "maik-walter.mga",
                "book-layout-guide.png", "book-layout-desktop.png", "book-layout-tablet.png"}
    if not required <= expected.keys():
        raise ValueError("The reviewed handbook source is incomplete.")
    languages = ["en", *(handbook / "po/LINGUAS").read_text(encoding="utf-8").split()]
    if len(set(languages)) != len(languages) or any(not re.fullmatch(r"[A-Za-z_]+", item) for item in languages):
        raise ValueError("The reviewed handbook language list is invalid.")
    subprocess.run([sys.executable, "-B", str(handbook / "werkzeuge/kataloge_bauen.py"),
                    "--web-catalog-dir", str(catalogs)], check=True, timeout=60)
    for language in languages:
        catalog = catalogs / f"{language}.js"
        if not catalog.is_file() or not catalog.stat().st_size:
            raise ValueError("The reviewed handbook catalog was not generated: " + language)
        expected["i18n/" + catalog.name] = sha256(catalog)
    return expected


def verify_bundled_handbook(app, expected):
    manual = app
    for part in ("Contents", "Resources", "UI", "manual"):
        manual = manual / part
        if manual.is_symlink() or not manual.is_dir():
            raise ValueError("Bundled handbook directory is missing or is not a real directory.")
    actual = {}
    for path in manual.rglob("*"):
        relative = path.relative_to(manual).as_posix()
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Bundled handbook contains an unexpected file type: " + relative)
        if path.is_file():
            actual[relative] = sha256(path)
    if actual != expected:
        changed = sorted(name for name in actual.keys() | expected.keys() if actual.get(name) != expected.get(name))
        raise ValueError("Bundled handbook differs from the reviewed source: " + ", ".join(changed[:5]))


def verify_handbook_webkit(app, stage, receipt_path):
    # Build the reviewed test, but render only the handbook from the copied DMG.
    command = ["swift", "test", "--package-path", str(Path(__file__).resolve().parents[1]),
               "--scratch-path", str(stage / "handbook-test-build"), "--jobs", "2",
               "--filter", "ManualWebKitTests"]
    environment = dict(os.environ, MACOS_BETA_UI_PATH=str(app / "Contents/Resources/UI"))
    result = subprocess.run(command, env=environment, capture_output=True, timeout=480)
    log = result.stdout + result.stderr
    with receipt_path.open("xb") as receipt:
        receipt.write(log)
    if result.returncode or not handbook_test_passed(log):
        raise ValueError("Native bundled handbook rendering test did not pass; see handbook-webkit.log.")
    return hashlib.sha256(log).hexdigest()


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
        expected_handbook = expected_handbook_hashes(REPO, source, Path(work) / "handbook-catalogs")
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
                or info["CFBundleExecutable"] != identity["name"]):
            raise ValueError("The copied app does not match the candidate identity.")
        executable = copied / "Contents" / "MacOS" / info["CFBundleExecutable"]
        architectures = subprocess.check_output(["xcrun", "lipo", "-archs", str(executable)], text=True, timeout=20)
        if architectures.split() != [arch]:
            raise ValueError("The copied app does not match the candidate architecture.")
        signature = ["codesign", "--verify", "--strict", "--deep", str(copied)]
        subprocess.run(signature, check=True, timeout=45)
        verify_bundled_handbook(copied, expected_handbook)
        executable_hash = sha256(executable)
        assessment = subprocess.run(["spctl", "--assess", "--type", "execute", "--verbose=4", str(copied)],
                                    capture_output=True, timeout=60)
        (output / "gatekeeper.txt").write_bytes(assessment.stdout + assessment.stderr)
        smoke = Path(__file__).with_name("smoke_app.swift")
        subprocess.run(["swift", str(smoke), str(copied), str(output)], check=True, timeout=180)
        smoke_path = output / "bundle-smoke.json"
        smoke_digest = verified_smoke_digest(smoke_path)
        verify_bundled_handbook(copied, expected_handbook)
        handbook_log = output / "handbook-webkit.log"
        handbook_log_hash = verify_handbook_webkit(copied, Path(work), handbook_log)
        subprocess.run(signature, check=True, timeout=45)
        if sha256(executable) != executable_hash:
            raise ValueError("The copied executable changed during the smoke test.")
        verify_bundled_handbook(copied, expected_handbook)
        record = {
            "schema": 1, "sourceCommit": candidate["sourceCommit"], "architecture": arch,
            "candidateSha256": candidate_hash, "sourceProofSha256": source_hash,
            "dmgSha256": expected_image["sha256"], "copiedExecutableSha256": executable_hash,
            "smokeProofSha256": smoke_digest, "gatekeeperExit": assessment.returncode,
            "gatekeeperLogSha256": sha256(output / "gatekeeper.txt"),
            "handbookWebKitTestPassed": True, "handbookWebKitLogSha256": handbook_log_hash,
            "handbookTreeSha256": hashlib.sha256(json.dumps(expected_handbook, sort_keys=True).encode()).hexdigest(),
            "scope": "Native read-only mount, disposable copy and LaunchServices smoke; no browser-download quarantine test.",
            "nativeAcceptance": False, "notarizedByApple": False, "publicationPerformed": False,
        }
    if sha256(image) != expected_image["sha256"] or sha256(candidate_path) != candidate_hash or sha256(source_path) != source_hash:
        raise ValueError("The candidate changed during the DMG smoke test.")
    verify(REPO, candidate["sourceCommit"], source)
    if sha256(handbook_log) != handbook_log_hash:
        raise ValueError("The native handbook result changed during verification.")
    if verified_smoke_digest(smoke_path) != record["smokeProofSha256"]:
        raise ValueError("Bundle smoke proof changed during the DMG smoke test.")
    with (output / "dmg-smoke.json").open("x", encoding="utf-8") as proof:
        json.dump(record, proof, indent=2, sort_keys=True)
        proof.write("\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        print("Mac DMG smoke stopped: " + str(error), file=sys.stderr)
        sys.exit(1)
