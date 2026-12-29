#!/usr/bin/env python3
"""Build source-bound unsigned tablet release bytes inside the existing owner (#810).

This process never loads a signing key and never installs or publishes an APK.
Its successful report is only an input to the separate production release gate.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
APPLICATION_ID = "io.gitlab.maik3531.magnolieorganizer.tablet"


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / filename)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


session = module("tablet_release_session", "emulator-session.py")
source = module("tablet_release_source", "source-proof.py")
offline = module("tablet_release_offline", "offline-checks.py")
organizer_version = module("organizer_release_version",
                           REPO / "magnolie-organizer/werkzeuge/organizer_release_version.py")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def nonsymlink(path):
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError("Build input/output may not use a symlink")


def preflight(policy_path, expected_commit, output):
    if not policy_path.is_absolute() or not output.is_absolute():
        raise ValueError("Policy and output paths must be absolute")
    nonsymlink(policy_path)
    nonsymlink(output)
    policy_path = policy_path.resolve()
    output = output.resolve()
    if policy_path.is_relative_to(REPO) or output.is_relative_to(REPO):
        raise ValueError("Production policy and evidence must be outside the source checkout")
    if output.exists() or not output.parent.is_dir():
        raise ValueError("A fresh output directory with an existing parent is required")
    initial_policy_sha = digest(policy_path)
    gate = module("tablet_production_gate", "release-gate.py")
    policy = gate.load_policy(policy_path)
    if digest(policy_path) != initial_policy_sha:
        raise ValueError("Production policy changed during validation")
    if policy["sourceCommit"] != expected_commit:
        raise ValueError("Production policy does not approve the expected checkout")
    # Keep Gradle inputs narrow even if future gate schema changes.
    if policy["applicationId"] != APPLICATION_ID or type(policy["versionCode"]) is not int or \
            not 1 <= policy["versionCode"] <= 2100000000 or \
            not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", policy["versionName"]):
        raise ValueError("Unsupported production application/version identity")
    organizer_version.verify_organizer_release_version(REPO, policy["versionName"], require_new_release=True)
    proof = source.snapshot(REPO, expected_commit)
    return policy, initial_policy_sha, proof


def resource_limits():
    group = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().split("::", 1)[1].lstrip("/")
    memory = (group / "memory.max").read_text().strip()
    quota, period = (group / "cpu.max").read_text().split()
    if memory == "max" or int(memory) > 6 * 1024**3 or quota == "max" or int(quota) > 2 * int(period):
        raise ValueError("Run in the existing MemoryMax=6G, CPUQuota=200% service")
    return dict(memoryMax=memory, cpuQuota=quota, cpuPeriod=period)


def gradle_command(policy, tasks, *, online=False):
    allowed = {":app:testReleaseUnitTest", ":app:assembleRelease"}
    if not tasks or any(task not in allowed for task in tasks):
        raise ValueError("Only release unit tests and the unsigned release APK may be built")
    # AGP otherwise registers unit tests only for the disabled debug build type.
    properties = ["-Pandroid.onlyEnableUnitTestForTheTestedBuildType=false",
                  "-PtabletProductionRelease=true",
                  "-PtabletReleaseVersionCode=" + str(policy["versionCode"]),
                  "-PtabletReleaseVersionName=" + policy["versionName"]]
    return offline.gradle_command([*properties, *tasks], online=online, rerun=True)


def read_unit_report(report):
    nonsymlink(report)
    if not report.is_file():
        raise ValueError("Expected a regular release unit-test report")
    with report.open("rb") as stream:
        raw = stream.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("Invalid release unit-test report")
    return raw


def unit_results(folder):
    """Require fresh, nonempty release JUnit XML with no failures or skips."""
    nonsymlink(folder)
    reports = sorted(folder.glob("*.xml"))
    if not reports:
        raise ValueError("No release unit-test reports were produced")
    total = 0
    hashes = {}
    for report in reports:
        raw = read_unit_report(report)
        if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
            raise ValueError("Invalid release unit-test report")
        suite = ET.fromstring(raw)
        if suite.tag != "testsuite":
            raise ValueError("Expected a JUnit testsuite report")
        counters = {}
        for key in ("tests", "errors", "failures", "skipped"):
            value = suite.get(key, "")
            if not re.fullmatch(r"0|[1-9][0-9]*", value):
                raise ValueError("Missing or invalid JUnit counter: " + key)
            counters[key] = int(value)
        cases = suite.findall("testcase")
        if not cases or len(cases) != counters["tests"] or any(counters[k] for k in ("errors", "failures", "skipped")):
            raise ValueError("Release unit tests were empty, failed or skipped")
        if any(next(suite.iter(tag), None) is not None for tag in ("failure", "error", "skipped")):
            raise ValueError("Release unit-test body contains failure or skip")
        total += len(cases)
        hashes["unit-results/" + report.name] = hashlib.sha256(raw).hexdigest()
    return dict(count=total, reports=len(reports), reportSha256=hashes,
                failures=0, errors=0, skipped=0)


def verify_unit_results(results, folder, units):
    if unit_results(results) != units:
        raise ValueError("Release unit-test reports changed after capture")
    if unit_results(folder) != units or \
            {p.name for p in folder.iterdir()} != {Path(name).name for name in units["reportSha256"]}:
        raise ValueError("Captured release unit-test evidence changed")


def clean_generated(path):
    nonsymlink(path)
    if path.exists():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def prepare_desktop_catalogs(owner, env):
    desktop = "magnolie-organizer"
    languages = source.safe_file(REPO, desktop + "/po/LINGUAS").read_text().split()
    if not languages or any(not re.fullmatch(r"[A-Za-z_]+", language) for language in languages):
        raise ValueError("Invalid desktop catalog language list")
    generator = source.safe_file(REPO, desktop + "/werkzeuge/po_zu_js.py")
    catalogs = REPO / desktop / "web/i18n"
    nonsymlink(catalogs)
    catalogs.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".tablet-catalogs-", dir=catalogs) as directory:
        staged = []
        for language in languages:
            target = catalogs / (language + ".js")
            nonsymlink(target)
            translation = source.safe_file(REPO, desktop + "/po/" + language + ".po")
            generated = Path(directory) / target.name
            owner.command([sys.executable, "-B", str(generator), language, str(translation), str(generated)],
                          timeout=30, env=env)
            staged.append((generated, target))
        for generated, target in staged:
            os.replace(generated, target)


def host_commands(runtime):
    return [([sys.executable, "-B", "tests/test_emulator_session.py"], 30),
            ([sys.executable, "-B", "tests/test_host_capacity.py"], 30),
            ([sys.executable, "-B", "tests/test_release_build.py"], 30),
            ([runtime, "tests/apk-permissions.test.cjs"], 30),
            ([runtime, "tests/touch-proof.test.cjs"], 30),
            ([runtime, "tests/touch-channel.test.cjs"], 30),
            ([runtime, "tools/project-web.cjs"], 60),
            ([runtime, "tests/web.test.cjs"], 120),
            ([runtime, "tests/system-import.test.cjs"], 120),
            ([runtime, str(REPO / "magnolie-organizer-windows/tests/setup-holidays.js")], 120),
            ([runtime, "tests/reminders.test.cjs"], 120)]


def run_build(args):
    policy, policy_sha, initial = preflight(args.policy, args.expected_commit, args.output)
    if args.preflight:
        print("Production build preflight passed; no build, signing or native acceptance.")
        return 0
    limits = resource_limits()
    os.chdir(ROOT)
    cpus = session.pin_two_cpus()
    runtime = os.environ.get("MAGNOLIE_JS_RUNTIME", "bun")
    config = session.parser().parse_args(["prepare"])
    # Exclusive creation prevents an old successful build.json from surviving.
    args.output.mkdir(mode=0o700)
    output = args.output.resolve()
    owner = session.Owner(runtime=870, state_path=output / "build-owner.json")
    env = dict(os.environ, JAVA_HOME=os.environ.get("JAVA_HOME", "/usr/lib/jvm/java-21-openjdk-amd64"),
               ANDROID_HOME=str(session.SDK), ANDROID_SDK_ROOT=str(session.SDK),
               MAGNOLIE_JS_RUNTIME=runtime, PYTHONDONTWRITEBYTECODE="1",
               MAGNOLIE_TABLET_WEB_RELEASE_VERSION=policy["versionName"])
    code = 1
    with owner.signals(), session.locks(session.lock_paths(config)), tempfile.TemporaryDirectory(prefix="tablet-release-", dir="/tmp/opencode") as temporary:
        env.update(TMPDIR=temporary, JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=" + temporary)
        try:
            session.idle(owner)
            if source.snapshot(REPO, args.expected_commit) != initial:
                raise ValueError("Checkout changed before acquiring the build leases")
            owner.record("production-unsigned-build", **limits, cpuAffinity=cpus,
                         dependencyDownloads=args.online, sourceCommit=args.expected_commit)
            write_json(output / "source-checkout.json", initial)
            owner.record("production-desktop-catalogs")
            prepare_desktop_catalogs(owner, env)
            results = ROOT / "app/build/test-results/testReleaseUnitTest"
            apk_folder = ROOT / "app/build/outputs/apk/release"
            for path in (results, apk_folder, ROOT / "artifacts/web-test-proof.json", ROOT / "artifacts/a3-editor-vectors.json"):
                clean_generated(path)
            checks = []
            logs = output / "checks"
            logs.mkdir(mode=0o700)
            for index, (command, timeout) in enumerate(host_commands(runtime), 1):
                owner.record("production-check", command=command)
                text = owner.command(command, timeout=timeout, env=env)
                log = logs / f"{index:02d}.log"
                log.write_text(text, encoding="utf-8")
                checks.append(dict(command=command, status="passed", log="checks/" + log.name, sha256=digest(log)))
                print(text, flush=True)
            for task, timeout, log_name in ((":app:testReleaseUnitTest", 300, "unit-tests.log"),
                                            (":app:assembleRelease", 600, "assemble.log")):
                command = gradle_command(policy, [task], online=args.online)
                owner.record("production-gradle", command=command)
                text = owner.command(command, timeout=timeout, env=env)
                (output / log_name).write_text(text, encoding="utf-8")
                print(text, flush=True)
                if task == ":app:testReleaseUnitTest":
                    units = unit_results(results)
                    captured = output / "unit-results"
                    nonsymlink(captured)
                    captured.mkdir(mode=0o700)
                    for name, expected in units["reportSha256"].items():
                        raw = read_unit_report(results / Path(name).name)
                        if hashlib.sha256(raw).hexdigest() != expected:
                            raise ValueError("Release unit-test report changed during capture")
                        with (output / name).open("xb") as target:
                            target.write(raw)
                    verify_unit_results(results, captured, units)
            verify_unit_results(results, captured, units)
            projection = ROOT / "app/build/generated/projection/assets/projection.json"
            print(owner.command([runtime, "tools/project-web.cjs", "--check"], timeout=60, env=env), flush=True)
            bound = source.bind(REPO, initial, projection)
            web = source.read_json(ROOT / "artifacts/web-test-proof.json")
            reminders = source.read_json(ROOT / "artifacts/a3-editor-vectors.json")
            if web.get("sourceHash") != bound["projectionSourceHash"] or reminders.get("sourceHash") != bound["projectionSourceHash"] or \
                    type(web.get("passed")) is not int or web["passed"] <= 0 or not reminders.get("cases"):
                raise ValueError("Host checks did not use the packaged source projection")
            unsigned = apk_folder / "app-release-unsigned.apk"
            nonsymlink(unsigned)
            if not unsigned.is_file() or unsigned.stat().st_size == 0:
                raise ValueError("The unsigned production APK was not produced")
            if sorted(p.name for p in apk_folder.glob("*.apk")) != [unsigned.name]:
                raise ValueError("Unexpected or signed APK in production build output")
            shutil.copyfile(unsigned, output / "unsigned.apk")
            if digest(unsigned) != digest(output / "unsigned.apk"):
                raise ValueError("Unsigned APK changed while capturing build evidence")
            if digest(args.policy) != policy_sha or source.snapshot(REPO, args.expected_commit) != initial:
                raise ValueError("Policy or source changed during the production build")
            write_json(output / "sources.json", bound)
            shutil.copyfile(projection, output / "projection.json")
            shutil.copyfile(ROOT / "artifacts/web-test-proof.json", output / "web-test-proof.json")
            shutil.copyfile(ROOT / "artifacts/a3-editor-vectors.json", output / "a3-editor-vectors.json")
            verify_unit_results(results, captured, units)
            report = dict(schema=1, status="passed", sourceCommit=args.expected_commit,
                          policySha256=policy_sha, unsignedApkSha256=digest(output / "unsigned.apk"),
                          sourcesSha256=digest(output / "sources.json"), projectionSha256=digest(output / "projection.json"),
                          applicationId=policy["applicationId"], versionCode=policy["versionCode"], versionName=policy["versionName"],
                          tests=dict(releaseUnit=units, hostChecks=checks, web=web["passed"], reminderCases=len(reminders["cases"])),
                          nativeAcceptance=False, productionRelease=False, signing="unsigned")
            owner.record("production-unsigned-validated", unsignedApkSha256=report["unsignedApkSha256"],
                         releaseUnitTests=units["count"], productionRelease=False)
            code = 0
        except Exception as error:
            code = 124 if isinstance(error, session.Deadline) else 1
            owner.record("failed", reason=str(error), output=str(getattr(error, "output", ""))[-8000:])
            write_json(output / "build.json", dict(schema=1, status="failed", sourceCommit=args.expected_commit,
                       productionRelease=False, reason=str(error)))
        finally:
            owner.close()
            owner.record("finished", exitCode=code)
    # Owner cleanup and lock release must also succeed. Never leave a positive
    # build report when Gradle descendants could not be reaped.
    if code == 0:
        write_json(output / "build.json", report)
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--online", action="store_true", help="Allow dependency downloads in the existing bounded build")
    parser.add_argument("--preflight", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        return run_build(args)
    except Exception as error:
        print("Production tablet build rejected: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
