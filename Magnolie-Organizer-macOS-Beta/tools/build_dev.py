#!/usr/bin/env python3
"""Build a local debug app or an explicit, non-notarized optimized candidate."""
import argparse
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from candidate_sources import REPO, capture
from project_ui import BETA, GENERATED, verify
from airplay_bundle import (SDK, build_airplay_bundle, check_packaged_airplay,
                            macos_deployment_target)
from import_python_bundle import bundle_runtime, sha256

LIVE_HOLIDAYS_TEST = "BetaCoreTests.HolidayServiceTests/testLivePublicHolidayServiceWhenRequested"


def verify_macos_deployment(executable, minimum):
    """Refs #806: the outer app requires the exact declared macOS minimum."""
    deployment = subprocess.check_output(["xcrun", "vtool", "-show-build", str(executable)], text=True)
    target = macos_deployment_target(deployment)
    if target not in (minimum, minimum + ".0"):
        raise RuntimeError("Built Mach-O minimum OS does not match " + minimum + ": " + repr(target))
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--airplay-sdk", type=Path,
                        help="Local, source/license-complete AirPlay SDK; builds the internal receiver into the app")
    parser.add_argument("--import-runtime", type=Path, required=True,
                        help="Private CPython SDK built by tools/import_python_bundle.py; no system-Python fallback")
    parser.add_argument("--non-notarized-output", type=Path,
                        help="New private output directory for an optimized, ad-hoc-signed candidate")
    parser.add_argument("--expected-commit", help="Full checkout commit required for the optimized candidate")
    parser.add_argument("--retry-live-holidays", type=Path,
                        help="Private CI proof of a release suite completed except for the live holiday timeout")
    arguments = parser.parse_args()
    candidate = arguments.non_notarized_output is not None
    if candidate != (arguments.expected_commit is not None):
        parser.error("--non-notarized-output and --expected-commit must be supplied together")
    if candidate and arguments.airplay_sdk is None:
        parser.error("DMG candidates require --airplay-sdk with the complete SDK for this architecture; "
                     "prepare it with tools/prepare_airplay_sdk.py stage")
    retry = arguments.retry_live_holidays
    if retry is not None and not candidate:
        parser.error("--retry-live-holidays requires a private optimized candidate")
    if platform.system() != "Darwin":
        raise RuntimeError("Apple macOS host required. Linux and UI-only tests do not provide Apple's SDK; use a suitable macOS VM or runner.")
    for tool in ("xcrun", "swift", "codesign"):
        if not shutil.which(tool):
            raise RuntimeError("Missing Apple developer tool: " + tool)
    subprocess.run(["xcrun", "--sdk", "macosx", "--show-sdk-path"], check=True)
    identity = json.loads((BETA / "Resources/BetaIdentity.json").read_text())
    minimum = identity["minimumSystemVersion"]
    if minimum != "12.7":
        raise RuntimeError("Unsupported deployment target.")
    configuration = "release" if candidate else "debug"
    architecture = platform.machine()
    if arguments.airplay_sdk is not None:
        # Reject absent sources/licenses or a misselected archive before Swift
        # compilation and output creation. The bundle builder audits the actual
        # Mach-O architecture, deployment target and dependency closure as well.
        sdk = SDK(arguments.airplay_sdk)
        target = sdk.manifest.get("target")
        if target is not None and target != {"architecture": architecture, "minimumSystemVersion": minimum}:
            raise ValueError("AirPlay SDK target differs from the native package target.")
    if retry is not None:
        prior = json.loads(retry.read_bytes())
        if (architecture != "x86_64" or os.environ.get("MACOS_BETA_LIVE_HOLIDAYS") != "1" or
                prior.get("scope") != "macos-intel-release-suite-live-timeout" or
                prior.get("portCommit") != arguments.expected_commit or prior.get("failedTest") != LIVE_HOLIDAYS_TEST):
            raise RuntimeError("The live-case retry does not match the verified Intel release suite.")
    if candidate:
        if not shutil.which("hdiutil"):
            raise RuntimeError("Missing Apple disk image tool: hdiutil")
        destination = arguments.non_notarized_output
        if destination.is_symlink() or destination.exists() or destination.resolve().is_relative_to(REPO):
            raise RuntimeError("Choose a new private candidate directory outside the source checkout.")
        output = destination.resolve()
        if architecture not in {"arm64", "x86_64"}:
            raise RuntimeError("Unsupported candidate architecture: " + architecture)
        source_proof = capture(REPO, arguments.expected_commit)
    else:
        build_root = BETA / "Output"
        if build_root.is_symlink():
            raise RuntimeError("Symlinked development output directory refused.")
        output = build_root / (identity["name"] + "-" + identity["version"])
    if output.exists() or output.is_symlink():
        raise RuntimeError("Existing versioned output retained.")
    build_environment = dict(os.environ, MACOSX_DEPLOYMENT_TARGET=minimum)
    manifest = verify()
    # Mac tests exercise the actual CryptoKit, CommonCrypto and POSIX implementation.
    test_environment = dict(build_environment, MACOS_BETA_UI_PATH=str(GENERATED))
    test_options = ["-c", configuration, "--jobs", "2"]
    if candidate:
        # A cold release compile can use most of the test execution budget on Intel.
        # swift build --build-tests does not enable @testable imports in Release.
        # Keep test-enabled modules out of the scratch directory used for the app.
        test_options += ["--scratch-path", str(BETA / ".build" / "release-tests"),
                         "-Xswiftc", "-enable-testing"]
        # A cold Intel test-enabled build exceeded 300 s in run 47287985228.
        compile_timeout = 600 if architecture == "x86_64" else 300
        subprocess.run(["swift", "build", "--build-tests", *test_options],
                       cwd=BETA, check=True, timeout=compile_timeout, env=test_environment)
        test_options.append("--skip-build")
    test_command = ["swift", "test", *test_options]
    if retry is None:
        subprocess.run(test_command, cwd=BETA, check=True, timeout=300, env=test_environment)
    else:
        print("Reusing the bound Intel release test result except for the live holiday case.", flush=True)
        test_command += ["--filter", r"^BetaCoreTests\.HolidayServiceTests/testLivePublicHolidayServiceWhenRequested$"]
        result = subprocess.run(test_command, cwd=BETA, timeout=300, env=test_environment,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        print(result.stdout, end="", flush=True)
        result.check_returncode()
        if ("Test Case '-[BetaCoreTests.HolidayServiceTests testLivePublicHolidayServiceWhenRequested]' passed (" not in result.stdout
                or "Executed 1 test, with 0 failures (0 unexpected)" not in result.stdout):
            raise RuntimeError("The selected live holiday case did not execute and pass.")
    build = ["swift", "build", "-c", configuration]
    subprocess.run([*build, "--jobs", "2"], cwd=BETA, check=True, timeout=300, env=build_environment)
    binaries = Path(subprocess.check_output([*build, "--show-bin-path"], cwd=BETA, text=True, env=build_environment).strip())
    executable = binaries / "Magnolie Organizer macOS Beta"
    verify_macos_deployment(executable, minimum)
    if candidate:
        architectures = subprocess.check_output(["xcrun", "lipo", "-archs", str(executable)], text=True).split()
        if architectures != [architecture]:
            raise RuntimeError("The optimized executable differs from the native candidate architecture.")
    else:
        output.parent.mkdir(exist_ok=True)
    output.mkdir(mode=0o700 if candidate else 0o777)
    app = output / (identity["name"] + ".app")
    if app.exists() or app.is_symlink():
        raise RuntimeError("Existing development app retained. Choose another working copy or explicitly remove your own old build first.")
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    shutil.copy2(executable, contents / "MacOS/Magnolie Organizer macOS Beta")
    shutil.copy2(BETA / "Resources/Info.plist", contents / "Info.plist")
    with (contents / "Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    assert info["CFBundleIdentifier"] == identity["bundleIdentifier"] == "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
    assert info["CFBundleName"] == info["CFBundleDisplayName"] == identity["name"]
    assert info["MagnolieBetaVersion"] == identity["version"]
    assert info["CFBundleShortVersionString"] == identity["bundleShortVersion"]
    assert info["CFBundleVersion"] == identity["bundleVersion"]
    assert info["LSMinimumSystemVersion"] == minimum
    shutil.copytree(GENERATED, contents / "Resources/UI")
    # The helper is not web-readable and runs only via bounded native stdio.
    helper = contents / "Resources/UI/ImportHelper"
    if not (helper / "manifest.json").is_file() or not (helper / "helper.py").is_file():
        raise RuntimeError("Verified current-source import helper is missing.")
    shutil.move(str(helper), str(contents / "Resources/ImportHelper"))
    import_runtime = bundle_runtime(app, arguments.import_runtime)
    airplay = None
    if arguments.airplay_sdk is not None:
        airplay = build_airplay_bundle(BETA, app, arguments.airplay_sdk, architecture, minimum)
    (contents / "Resources/Magnolie Organizer macOS Beta-build.json").write_text(json.dumps({
        "name": identity["name"], "version": identity["version"], "configuration": configuration, "architecture": architecture,
        "sourceInputs": manifest["inputs"], "swiftTestsPassed": True,
        "minimumSystemVersion": minimum, "machOMinimumVerified": True,
        "montereyRuntimeValidated": False,
        "nativeUIValidated": False, "productionRelease": False,
        "importRuntimeVersion": import_runtime["pin"]["version"],
        "importRuntimeSourceSHA256": import_runtime["pin"]["sourceSHA256"],
        "importRuntimeRelocationVerified": True,
        "importNativeUIValidated": False,
        "airplayBundled": airplay is not None,
        "airplayDependencyClosureVerified": airplay is not None,
        "airplayRuntimeProbeVerified": airplay is not None and airplay.get("runtimeProbeVerified") is True,
        "airplayNativeDeviceValidated": False,
        "signing": "ad-hoc, not notarized by Apple" if candidate else "ad-hoc development only, not notarized"
    }, indent=2) + "\n")
    verify()  # Refuse a source change during the native build as well.
    # Swift's arm64 executable may already carry an automatic ad-hoc signature.
    # Replace it only inside this newly created bundle.
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(app)], check=True)
    if airplay is not None or import_runtime is not None:
        # Helpers/libraries were signed individually before the outer bundle;
        # this verifies the enclosing seals without modifying nested signatures.
        subprocess.run(["codesign", "--verify", "--strict", "--deep", str(app)], check=True)
    airplay_record = None
    if airplay is not None:
        # Re-read the final signed bundle. Its bound probe ran during assembly;
        # the copied DMG is probed again after relocation by check_candidate_dmg.
        checked_airplay = check_packaged_airplay(app, architecture, minimum, run_probe=False)
        if (checked_airplay != airplay or checked_airplay.get("runtimeProbeVerified") is not True
                or checked_airplay.get("dependencyClosureVerified") is not True
                or checked_airplay.get("nativeDeviceValidated") is not False):
            raise ValueError("The final AirPlay bundle differs from its verified build.")
        airplay_record = {
            "manifestSHA256": sha256(contents / "Resources/AirPlay/manifest.json"),
            "provenanceSHA256": sha256(contents / "Resources/AirPlay/provenance.json"),
            "helperSHA256": sha256(contents / "Helpers/magnolie-airplay-receiver"),
            "dependencyClosureVerified": True, "runtimeProbeVerified": True,
            "nativeDeviceValidated": False,
        }
    if candidate:
        if airplay_record is None:
            raise RuntimeError("Refusing a DMG without a verified AirPlay receiver.")
        filename = f"Magnolie-Organizer-macOS-{identity['version']}-{architecture}-not-notarized.dmg"
        image = output / filename
        # Stage the image outside its source directory, which contains only the signed .app.
        with tempfile.TemporaryDirectory(prefix="magnolie-dmg-", dir=output.parent) as staging:
            unverified = Path(staging) / filename
            subprocess.run(["hdiutil", "create", "-format", "UDZO", "-fs", "HFS+",
                            "-volname", "Magnolie Organizer", "-srcfolder", str(output), str(unverified)],
                           check=True, timeout=180)
            subprocess.run(["hdiutil", "verify", str(unverified)], check=True, timeout=90)
            if source_proof != capture(REPO, arguments.expected_commit):
                raise RuntimeError("Candidate source inventory changed during the build.")
            image_hash = sha256(unverified)
            unverified.rename(image)
        source_path = output / "sources.json"
        with source_path.open("x", encoding="utf-8") as proof:
            json.dump(source_proof, proof, indent=2, sort_keys=True)
            proof.write("\n")
        record = {
            "schema": 1, "sourceCommit": arguments.expected_commit,
            "version": identity["version"], "bundleIdentifier": identity["bundleIdentifier"],
            "architecture": architecture, "configuration": configuration,
            "image": {"name": image.name, "bytes": image.stat().st_size, "sha256": image_hash},
            "sourceProofSha256": sha256(source_path),
            "airplay": airplay_record,
            "appSigning": "ad-hoc", "notarizedByApple": False,
            "nativeAcceptance": False, "publicationPerformed": False,
        }
        with (output / "candidate.json").open("x", encoding="utf-8") as file:
            json.dump(record, file, indent=2, sort_keys=True)
            file.write("\n")
        print(str(image))
    else:
        print(str(app))
    print("Optimized candidate: ad-hoc-signed app in a disk image, not notarized by Apple."
          if candidate else "Development bundle only.")
    print("No native UI acceptance or publication implied.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("macOS Beta build blocked: " + str(error), file=sys.stderr)
        sys.exit(1)
