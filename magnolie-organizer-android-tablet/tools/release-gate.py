#!/usr/bin/env python3
"""Fail-closed production APK identity, signing and evidence gate (Refs #810).

Policy and real acceptance evidence belong in the private release procedure.
This program never creates a key, repairs a failed report or publishes a package.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
APPLICATION_ID = "io.gitlab.maik3531.magnolieorganizer.tablet"
# Public certificate fingerprint verified against the signed Magnolie Notes 1.0.21 APK.
NOTES_SIGNER_SHA256 = "ae0966d5d576ac98b2d2b844aca133815cfdd0324ea20af9ede53f0db99f008a"
ACTIVITY = "io.gitlab.maik3531.magnolietabletbeta.MainActivity"
ANDROID = "{http://schemas.android.com/apk/res/android}"
HEX64 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
MAX_APK = 256 * 1024 * 1024
MAX_JSON = 16 * 1024 * 1024
PRODUCT_CHECKS = frozenset(("uiNavigation", "touch", "stylus", "keyboard", "accessibility",
    "rotation", "permissionRevocation", "saveReopen", "backupRestore", "systemProviders"))


def fail(message):
    raise ValueError(message)


def unique_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                fail("Duplicate JSON key")
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=unique,
                      parse_constant=lambda _: fail("Non-finite JSON value"))


def regular_file(path, maximum=MAX_APK):
    path = Path(path).absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        fail("Symlink input is not accepted")
    if not path.is_file() or not 0 < path.stat().st_size <= maximum:
        fail("Missing, empty or oversized input")
    return path


def sha256(path):
    with regular_file(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def freeze_files(paths):
    return {Path(path): sha256(path) for path in paths}


def unchanged(files):
    if any(sha256(path) != expected for path, expected in files.items()):
        fail("Release input changed while it was being verified")


def read_json(path):
    result = unique_json(regular_file(path, MAX_JSON).read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        fail("Expected a JSON object")
    return result


def digest_value(value):
    if not isinstance(value, str) or not HEX64.fullmatch(value) or value == "0" * 64:
        fail("Expected an explicit SHA-256 identity")
    return value


def check_policy(policy):
    keys = {"schema", "sourceCommit", "applicationId", "versionCode", "versionName", "minSdk",
            "targetSdk", "signerSha256", "forbiddenSignerSha256", "mode", "previousApkSha256",
            "previousVersionCode"}
    if set(policy) != keys or type(policy.get("schema")) is not int or policy["schema"] != 1:
        fail("Unsupported production policy; all identity and upgrade fields are required")
    if not isinstance(policy["sourceCommit"], str) or not COMMIT.fullmatch(policy["sourceCommit"]):
        fail("A complete source commit is required")
    if policy["applicationId"] != APPLICATION_ID:
        fail("Only the independent Tablet production application ID is accepted")
    if type(policy["versionCode"]) is not int or not 1 <= policy["versionCode"] <= 2100000000:
        fail("Invalid Android versionCode")
    if not isinstance(policy["versionName"], str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", policy["versionName"]):
        fail("A stable three-part versionName is required")
    if type(policy["minSdk"]) is not int or type(policy["targetSdk"]) is not int or (policy["minSdk"], policy["targetSdk"]) != (26, 35):
        fail("Policy must match the supported Tablet minSdk 26 / targetSdk 35")
    signer = digest_value(policy["signerSha256"])
    forbidden = policy["forbiddenSignerSha256"]
    if not isinstance(forbidden, list) or any(not isinstance(item, str) for item in forbidden):
        fail("Excluded signing identities must be a list of SHA-256 fingerprints")
    if NOTES_SIGNER_SHA256 not in forbidden:
        fail("The known Magnolie Notes signing identity must be explicitly excluded")
    if len(set(forbidden)) != len(forbidden):
        fail("Duplicate excluded signing identity")
    for item in forbidden:
        digest_value(item)
    if signer in forbidden:
        fail("Tablet cannot reuse an excluded signing identity")
    if policy["mode"] == "initial":
        if policy["previousApkSha256"] is not None or policy["previousVersionCode"] is not None:
            fail("Initial release must not claim a production predecessor")
    elif policy["mode"] == "upgrade":
        digest_value(policy["previousApkSha256"])
        previous = policy["previousVersionCode"]
        if type(previous) is not int or not 1 <= previous < policy["versionCode"]:
            fail("Upgrade requires a strictly increasing versionCode")
    else:
        fail("Select initial or upgrade explicitly")
    return policy


def load_policy(path):
    frozen = freeze_files([path])
    result = check_policy(read_json(path))
    unchanged(frozen)
    return result


def write_report(path, result):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        fail("Output already exists; use a fresh private evidence directory")
    with path.open("x", encoding="utf-8") as output:
        os.chmod(path, 0o600)
        json.dump(result, output, ensure_ascii=False, indent=2)
        output.write("\n")


def tool_output(command, *, env=None, timeout=120):
    # Never forward a signer's stderr, command line or environment to public logs.
    try:
        result = subprocess.run([str(x) for x in command], check=False, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("Required Android tool failed or timed out") from error
    if result.returncode or len(result.stdout) > MAX_JSON or len(result.stderr) > MAX_JSON:
        fail("Required Android tool rejected the input")
    return result.stdout.decode("utf-8", errors="strict")


def sdk_tool(sdk, name):
    base = Path(sdk)
    location = base / ("cmdline-tools/latest/bin" if name == "apkanalyzer" else "build-tools/36.0.0") / name
    if not location.is_file() or not os.access(location, os.X_OK):
        fail("The existing SDK must provide " + name)
    return location


def parse_signature(output, policy):
    counts = re.findall(r"(?m)^Number of signers: ([0-9]+)\r?$", output)
    fingerprints = re.findall(r"(?m)^Signer #([0-9]+) certificate SHA-256 digest: ([0-9a-fA-F]{64})\r?$", output)
    dns = re.findall(r"(?m)^Signer #([0-9]+) certificate DN: (.+)\r?$", output)
    if counts != ["1"] or len(fingerprints) != 1 or fingerprints[0][0] != "1" or len(dns) != 1 or dns[0][0] != "1":
        fail("A single unambiguous production signer is required")
    signer = fingerprints[0][1].lower()
    if "android debug" in dns[0][1].lower() or signer in policy["forbiddenSignerSha256"]:
        fail("Debug or excluded signing key is not a Tablet production identity")
    if signer != policy["signerSha256"]:
        fail("APK signer differs from the independently pinned Tablet identity")
    if not re.search(r"(?m)^Verified using v2 scheme \([^\r\n]*\): true\r?$", output):
        fail("APK Signature Scheme v2 verification is required")
    return signer


def parse_manifest(xml, policy, expected_version=True):
    if "<!" in xml:
        fail("Manifest declarations/entities are not accepted")
    manifest = ET.fromstring(xml)
    if manifest.tag != "manifest" or manifest.get("package") != APPLICATION_ID:
        fail("APK is not the independent Tablet production application")
    apps, sdks = manifest.findall("application"), manifest.findall("uses-sdk")
    if len(apps) != 1 or len(sdks) != 1 or manifest.findall("instrumentation"):
        fail("Ambiguous application, SDK or test instrumentation in production APK")
    app, sdk = apps[0], sdks[0]
    for name in ("debuggable", "testOnly"):
        if app.get(ANDROID + name, "false") != "false":
            fail("Production APK is debug/test-only or has an unresolved flag")
    for name in ("allowBackup", "usesCleartextTraffic"):
        if app.get(ANDROID + name) != "false":
            fail("Production APK lost the existing storage/network protection")
    try:
        version_code = int(manifest.attrib[ANDROID + "versionCode"])
        min_sdk = int(sdk.attrib[ANDROID + "minSdkVersion"])
        target_sdk = int(sdk.attrib[ANDROID + "targetSdkVersion"])
    except (ValueError, KeyError) as error:
        raise ValueError("Unresolved numeric APK metadata") from error
    version_name = manifest.get(ANDROID + "versionName", "")
    if not 1 <= version_code <= 2100000000 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version_name):
        fail("Invalid production APK version")
    if manifest.get(ANDROID + "versionCodeMajor", "0") != "0":
        fail("Long version codes require a separately reviewed upgrade policy")
    if expected_version and (version_code != policy["versionCode"] or version_name != policy["versionName"]):
        fail("APK version differs from the approved release")
    if (min_sdk, target_sdk) != (policy["minSdk"], policy["targetSdk"]) or sdk.get(ANDROID + "maxSdkVersion") is not None:
        fail("APK SDK support differs from the approved release")
    if expected_version and app.get(ANDROID + "label") != "Magnolie Organizer Android Tablet " + policy["versionName"]:
        fail("Production APK label is stale or still identifies a debug beta")
    receiver = APPLICATION_ID + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
    expected_permissions = {"android.permission.INTERNET", "android.permission.READ_CALENDAR",
        "android.permission.READ_CONTACTS", "android.permission.POST_NOTIFICATIONS",
        "android.permission.RECEIVE_BOOT_COMPLETED", receiver}
    uses = manifest.findall("uses-permission")
    names = [entry.get(ANDROID + "name") for entry in uses]
    network_state = "android.permission.ACCESS_NETWORK_STATE"
    # The signed predecessor is checked separately against its approved hash.
    # Older packages predate network-state access; current candidates require it.
    if expected_version or network_state in names:
        expected_permissions.add(network_state)
    if len(names) != len(expected_permissions) or set(names) != expected_permissions or any(
            set(entry.attrib) != {ANDROID + "name"} for entry in uses) or any(
            entry.tag.startswith("uses-permission-") for entry in manifest):
        fail("Unexpected or ambiguous production permission declaration")
    declarations = [entry for entry in manifest if entry.tag in ("permission", "permission-tree", "permission-group")]
    if len(declarations) != 1 or declarations[0].tag != "permission" or declarations[0].get(ANDROID + "name") != receiver or declarations[0].get(ANDROID + "protectionLevel") not in ("signature", "0x2", "2"):
        fail("The dynamic receiver permission must remain signature-protected")
    if any("SyntheticDocument" in value or "NativeTabletInstrumentation" in value
           for entry in manifest.iter() for value in entry.attrib.values()):
        fail("Test component leaked into the product APK")
    return dict(applicationId=APPLICATION_ID, versionCode=version_code, versionName=version_name,
                minSdk=min_sdk, targetSdk=target_sdk,
                manifestSha256=hashlib.sha256(xml.encode()).hexdigest())


def apk_entries(apk):
    regular_file(apk)
    with zipfile.ZipFile(apk) as archive:
        rows = archive.infolist()
        names = [item.filename for item in rows]
        if len(set(names)) != len(names) or len(names) > 20000:
            fail("APK contains duplicate or excessive ZIP entries")
        if sum(item.file_size for item in rows) > 512 * 1024 * 1024:
            fail("APK expanded content exceeds its bound")
        result = {}
        for item in rows:
            name = PurePosixPath(item.filename)
            if name.is_absolute() or ".." in name.parts or "\\" in item.filename or item.flag_bits & 1:
                fail("Unsafe APK entry")
            if not item.is_dir():
                result[item.filename] = hashlib.sha256(archive.read(item)).hexdigest()
        return result


def verify_package(apk, policy, sdk, expected_version=True):
    check_policy(policy)
    before = sha256(apk)
    entries = apk_entries(apk)
    if not {"AndroidManifest.xml", "classes.dex", "assets/projection.json"} <= set(entries):
        fail("Incomplete product APK")
    signature = tool_output([sdk_tool(sdk, "apksigner"), "verify", "--verbose", "--print-certs", "-Werr", apk])
    signer = parse_signature(signature, policy)
    manifest = tool_output([sdk_tool(sdk, "apkanalyzer"), "manifest", "print", apk])
    metadata = parse_manifest(manifest, policy, expected_version)
    tool_output([sdk_tool(sdk, "zipalign"), "-c", "-P", "16", "4", apk])
    if sha256(apk) != before:
        fail("APK changed during verification")
    return dict(metadata, signerSha256=signer, apkSha256=before, apkBytes=Path(apk).stat().st_size,
                signatureVerified=True, alignmentVerified=True)


def load_source_module():
    spec = importlib.util.spec_from_file_location("tablet_release_sources", ROOT / "tools/source-proof.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_handbook_catalogs(entries):
    handbook = REPO / "magnolie-handbuch"
    languages = ["en", *(handbook / "po/LINGUAS").read_text(encoding="utf-8").split()]
    if len(set(languages)) != len(languages) or any(not re.fullmatch(r"[A-Za-z_]+", item) for item in languages):
        fail("Invalid Tablet handbook language list")
    prefix = "assets/manual/i18n/"
    actual = {name: digest for name, digest in entries.items() if name.startswith(prefix)}
    with tempfile.TemporaryDirectory(prefix="tablet-release-handbook-") as directory:
        tool_output([os.sys.executable, "-B", handbook / "werkzeuge/kataloge_bauen.py",
                     "--web-catalog-dir", directory], timeout=60)
        expected = {prefix + language + ".js": sha256(Path(directory) / (language + ".js"))
                    for language in languages}
    changed = sorted(name for name in actual.keys() | expected.keys() if actual.get(name) != expected.get(name))
    if changed:
        fail("Tablet handbook catalogs differ from the reviewed source: " + ", ".join(changed))


def verify_source_binding(policy, sources_path, apk):
    module = load_source_module()
    current = module.snapshot(REPO, policy["sourceCommit"])
    projection_path = ROOT / "app/build/generated/projection/assets/projection.json"
    rebound = module.bind(REPO, current, projection_path)
    if read_json(sources_path) != rebound:
        fail("Build source proof no longer matches the complete current checkout")
    projection = read_json(projection_path)
    if projection.get("releaseVersion") != policy["versionName"]:
        fail("Tablet web projection differs from the approved release version")
    with zipfile.ZipFile(apk) as archive:
        if archive.read("assets/projection.json") != projection_path.read_bytes():
            fail("APK projection differs from the source-bound build")
    entries = apk_entries(apk)
    outputs = projection["outputs"]
    for name in entries:
        if name.startswith("assets/manual/") and name not in outputs:
            fail("APK contains an unprojected handbook asset: " + name)
    for name, value in outputs.items():
        if name.startswith("assets/") and entries.get(name) != value:
            fail("APK asset differs from the verified source projection")
    verify_handbook_catalogs(entries)
    return rebound


def verify_build(policy_path, directory):
    directory = Path(directory)
    frozen = freeze_files([policy_path, *(directory / name for name in (
        "build.json", "unsigned.apk", "sources.json", "projection.json", "web-test-proof.json", "a3-editor-vectors.json"))])
    policy = load_policy(policy_path)
    build = read_json(directory / "build.json")
    if build.get("schema") != 1 or build.get("status") != "passed" or build.get("productionRelease") is not False:
        fail("A successful separate production build receipt is required")
    if build.get("sourceCommit") != policy["sourceCommit"] or build.get("policySha256") != sha256(policy_path):
        fail("Build used a different source or production policy")
    if build.get("unsignedApkSha256") != sha256(directory / "unsigned.apk"):
        fail("Unsigned APK changed after the build")
    tests = build.get("tests")
    if not isinstance(tests, dict) or not isinstance(tests.get("releaseUnit"), dict):
        fail("Successful nonempty Release unit tests without skips are required")
    spec = importlib.util.spec_from_file_location("tablet_release_build_validation", ROOT / "tools/release-build.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    # Reparse the actual JUnit bodies, including counts and hashes. A boolean in
    # build.json or a green header with a failed testcase is not sufficient.
    if builder.unit_results(directory / "unit-results") != tests["releaseUnit"]:
        fail("Release unit-test evidence changed after the build")
    checks = tests.get("hostChecks")
    expected_checks = [command[-1] for command, _ in builder.host_commands("unused-runtime")]
    if not isinstance(checks, list) or len(checks) != len(expected_checks):
        fail("Missing production host checks")
    for check, expected_script in zip(checks, expected_checks):
        if not isinstance(check, dict) or check.get("status") != "passed" or not isinstance(check.get("command"), list) or not check["command"] or check["command"][-1] != expected_script:
            fail("Missing or mismatched production host check")
        frozen[directory / check["log"]] = evidence_file(directory, {"path": check.get("log"), "sha256": check.get("sha256")})
    for name, expected in tests["releaseUnit"]["reportSha256"].items():
        frozen[directory / name] = evidence_file(directory, {"path": name, "sha256": expected})
    if build.get("sourcesSha256") != sha256(directory / "sources.json") or build.get("projectionSha256") != sha256(directory / "projection.json"):
        fail("Source or projection evidence changed after the build")
    for key in ("applicationId", "versionCode", "versionName"):
        if type(build.get(key)) is not type(policy[key]) or build[key] != policy[key]:
            fail("Build metadata differs from the production policy")
    if build.get("signing") != "unsigned" or build.get("nativeAcceptance") is not False:
        fail("Build receipt must identify unsigned, not natively accepted bytes")
    source = verify_source_binding(policy, directory / "sources.json", directory / "unsigned.apk")
    web = read_json(directory / "web-test-proof.json")
    reminders = read_json(directory / "a3-editor-vectors.json")
    if web.get("sourceHash") != source["projectionSourceHash"] or reminders.get("sourceHash") != source["projectionSourceHash"] or type(web.get("passed")) is not int or web["passed"] <= 0 or type(tests.get("web")) is not int or tests["web"] != web["passed"] or not isinstance(reminders.get("cases"), list) or not reminders["cases"] or tests.get("reminderCases") != len(reminders["cases"]):
        fail("Web/reminder tests do not bind this production projection")
    unchanged(frozen)
    return policy, build, source


def sign_release(policy_path, directory, keystore, key_alias, sdk):
    directory = Path(directory)
    frozen = freeze_files([policy_path, *(directory / name for name in ("build.json", "sources.json", "unsigned.apk"))])
    policy, build, source = verify_build(policy_path, directory)
    keystore = regular_file(keystore)
    if keystore.is_relative_to(REPO) or not key_alias.strip():
        fail("Use the existing private Tablet keystore outside the checkout")
    if not os.environ.get("TABLET_KEYSTORE_PASSWORD") or not os.environ.get("TABLET_KEY_PASSWORD"):
        fail("Existing Tablet signing credentials are required")
    keytool = Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/java-21-openjdk-amd64")) / "bin/keytool"
    certificate = tool_output([keytool, "-exportcert", "-rfc", "-keystore", keystore,
        "-alias", key_alias, "-storepass:env", "TABLET_KEYSTORE_PASSWORD"])
    pem = re.fullmatch(r"\s*-----BEGIN CERTIFICATE-----\s+([A-Za-z0-9+/=\r\n]+)-----END CERTIFICATE-----\s*", certificate)
    if not pem or hashlib.sha256(base64.b64decode(re.sub(r"\s", "", pem[1]), validate=True)).hexdigest() != policy["signerSha256"]:
        fail("Private key certificate differs from the approved Tablet identity; signing refused")
    final = directory / "signed.apk"
    if final.exists() or (directory / "package.json").exists():
        fail("Production signing requires fresh output names")
    unsigned = directory / "unsigned.apk"
    before_entries = apk_entries(unsigned)
    with tempfile.TemporaryDirectory(prefix=".tablet-sign-", dir=directory) as temporary:
        aligned, signed = Path(temporary) / "aligned.apk", Path(temporary) / "signed.apk"
        tool_output([sdk_tool(sdk, "zipalign"), "-P", "16", "4", unsigned, aligned])
        tool_output([sdk_tool(sdk, "apksigner"), "sign", "--ks", keystore, "--ks-key-alias", key_alias,
            "--ks-pass", "env:TABLET_KEYSTORE_PASSWORD", "--key-pass", "env:TABLET_KEY_PASSWORD",
            "--v1-signing-enabled", "false", "--v2-signing-enabled", "true", "--v3-signing-enabled", "true",
            "--v4-signing-enabled", "false", "--out", signed, aligned])
        # minSdk 26 supports v2. No JAR additions: all packaged content must match.
        if apk_entries(signed) != before_entries or sha256(unsigned) != build["unsignedApkSha256"]:
            fail("Signing changed product content or the unsigned input changed")
        metadata = verify_package(signed, policy, sdk)
        verify_build(policy_path, directory)
        unchanged(frozen)
        signed.rename(final)
    report = dict(metadata, schema=1, status="passed", sourceCommit=policy["sourceCommit"],
        policySha256=frozen[Path(policy_path)], buildReportSha256=frozen[directory / "build.json"],
        sourcesSha256=frozen[directory / "sources.json"], projectionSourceHash=source["projectionSourceHash"],
        productionRelease=False, nativeAcceptance=False)
    write_report(directory / "package.json", report)
    return report


def verify_native(report, package, policy, policy_hash, package_hash, evidence_root=None):
    required = {"schema": 1, "status": "passed", "sourceCommit": policy["sourceCommit"],
        "apkSha256": package["apkSha256"], "policySha256": policy_hash,
        "packageReportSha256": package_hash, "mode": policy["mode"],
        "runtimeApi": 35, "runtimeAbi": "x86_64", "nativeCleanup": True,
        "fullProductAcceptance": False, "upgradeDataRetention": False}
    for key, value in required.items():
        if type(report.get(key)) is not type(value) or report[key] != value:
            fail("Missing or mismatched native package evidence: " + key)
    checks = report.get("checks")
    expected = {"installedBytes": True, "firstStart": True, "restart": True, "finalBytes": True,
                "upgradeInstall": policy["mode"] == "upgrade"}
    if not isinstance(checks, dict) or set(checks) != set(expected) or any(checks[k] is not v for k, v in expected.items()):
        fail("Native install/start/restart/byte checks are incomplete")
    if policy["mode"] == "upgrade" and report.get("previousApkSha256") != policy["previousApkSha256"]:
        fail("Native upgrade tested a different predecessor")
    evidence = report.get("evidence")
    if evidence_root is None or not isinstance(evidence, list) or not evidence:
        fail("Raw native evidence files are required")
    for item in evidence:
        evidence_file(evidence_root, item)


def evidence_file(root, item):
    if not isinstance(item, dict) or set(item) != {"path", "sha256"} or not isinstance(item["path"], str):
        fail("Expected a bound native evidence file")
    name = PurePosixPath(item["path"])
    if not item["path"] or name.is_absolute() or ".." in name.parts or "\\" in item["path"] or str(name) != item["path"]:
        fail("Unsafe native evidence path")
    expected = digest_value(item["sha256"])
    if sha256(Path(root) / item["path"]) != expected:
        fail("Native evidence bytes are missing or changed")
    return expected


def verify_acceptance(path, policy, package, policy_hash):
    frozen = freeze_files([path])
    acceptance = read_json(path)
    for key, value in dict(schema=1, evidenceKind="native", sourceCommit=policy["sourceCommit"],
            apkSha256=package["apkSha256"], policySha256=policy_hash, applicationId=APPLICATION_ID,
            versionCode=policy["versionCode"], signerSha256=policy["signerSha256"]).items():
        if type(acceptance.get(key)) is not type(value) or acceptance[key] != value:
            fail("Acceptance evidence is unbound or not native: " + key)
    expected = PRODUCT_CHECKS | ({"upgradeDataRetention"} if policy["mode"] == "upgrade" else set())
    checks = acceptance.get("checks")
    if not isinstance(checks, dict) or set(checks) != expected:
        fail("Complete native Tablet acceptance is required")
    files = {}
    for name, check in checks.items():
        if not isinstance(check, dict) or set(check) != {"status", "evidence"} or check["status"] != "passed" or not isinstance(check["evidence"], list) or not check["evidence"]:
            fail("Failed, skipped or missing native check: " + name)
        for item in check["evidence"]:
            expected_hash = evidence_file(Path(path).parent, item)
            files[item["path"]] = expected_hash
            frozen[Path(path).parent / item["path"]] = expected_hash
    if policy["mode"] == "upgrade" and acceptance.get("previousApkSha256") != policy["previousApkSha256"]:
        fail("Data retention evidence must use the exact production predecessor")
    unchanged(frozen)
    return dict(checks=sorted(expected), files=files, acceptanceSha256=frozen[Path(path)])


def final_gate(policy_path, directory, native_path, acceptance_path, sdk):
    directory = Path(directory)
    frozen = freeze_files([policy_path, native_path, acceptance_path, *(directory / name for name in (
        "build.json", "unsigned.apk", "signed.apk", "sources.json", "projection.json", "package.json",
        "web-test-proof.json", "a3-editor-vectors.json"))])
    policy, build, source = verify_build(policy_path, directory)
    package_path, apk = directory / "package.json", directory / "signed.apk"
    package = read_json(package_path)
    metadata = verify_package(apk, policy, sdk)
    for key, value in dict(metadata, schema=1, status="passed", sourceCommit=policy["sourceCommit"],
            policySha256=sha256(policy_path), buildReportSha256=sha256(directory / "build.json"),
            sourcesSha256=sha256(directory / "sources.json"), projectionSourceHash=source["projectionSourceHash"],
            productionRelease=False, nativeAcceptance=False).items():
        if type(package.get(key)) is not type(value) or package[key] != value:
            fail("Stale or mismatched signed-package report: " + key)
    verify_source_binding(policy, directory / "sources.json", apk)
    native = read_json(native_path)
    verify_native(native, package, policy, sha256(policy_path), sha256(package_path), Path(native_path).parent)
    for item in native["evidence"]:
        frozen[Path(native_path).parent / item["path"]] = item["sha256"]
    acceptance = verify_acceptance(acceptance_path, policy, package, sha256(policy_path))
    for name, expected in acceptance["files"].items():
        frozen[Path(acceptance_path).parent / name] = expected
    for name, expected in build["tests"]["releaseUnit"]["reportSha256"].items():
        frozen[directory / name] = expected
    for check in build["tests"]["hostChecks"]:
        frozen[directory / check["log"]] = check["sha256"]
    unchanged(frozen)
    if sha256(apk) != metadata["apkSha256"]:
        fail("Final APK changed while checking acceptance")
    return dict(schema=1, status="passed", releaseGatePassed=True, publicationPerformed=False,
        sourceCommit=policy["sourceCommit"], applicationId=APPLICATION_ID, versionCode=policy["versionCode"],
        versionName=policy["versionName"], signerSha256=policy["signerSha256"], apkSha256=metadata["apkSha256"],
        policySha256=frozen[Path(policy_path)], packageReportSha256=frozen[package_path],
        nativeReportSha256=frozen[Path(native_path)], mode=policy["mode"],
        previousApkSha256=policy["previousApkSha256"], **acceptance)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    validate = commands.add_parser("policy")
    validate.add_argument("--policy", type=Path, required=True)
    for command in ("sign", "finish"):
        sub = commands.add_parser(command)
        sub.add_argument("--policy", type=Path, required=True)
        sub.add_argument("--build-dir", type=Path, required=True)
        sub.add_argument("--sdk", type=Path, required=True)
        if command == "sign":
            sub.add_argument("--keystore", type=Path, required=True)
            sub.add_argument("--key-alias", required=True)
        else:
            sub.add_argument("--native", type=Path, required=True)
            sub.add_argument("--acceptance", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        if args.action == "policy":
            load_policy(args.policy)
        elif args.action == "sign":
            sign_release(args.policy, args.build_dir, args.keystore, args.key_alias, args.sdk)
        else:
            output = args.output.absolute()
            if output != args.build_dir.absolute() / "gate.json" or any(
                    part.is_symlink() for part in (output, *output.parents)) or output in (
                    args.policy.absolute(), args.native.absolute(), args.acceptance.absolute()):
                fail("Final output must be the separate build-dir/gate.json receipt")
            # A failed rerun must never leave a previous successful gate receipt.
            output.unlink(missing_ok=True)
            report = final_gate(args.policy, args.build_dir, args.native, args.acceptance, args.sdk)
            write_report(output, report)
        print("Tablet production " + args.action + " gate passed; no publication performed.")
        return 0
    except (ValueError, OSError, KeyError, TypeError, ET.ParseError, zipfile.BadZipFile) as error:
        print("Tablet production gate BLOCKED: " + str(error), file=os.sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
