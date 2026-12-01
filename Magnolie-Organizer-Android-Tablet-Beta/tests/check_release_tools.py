#!/usr/bin/env python3
"""Real SDK-format checks on disposable synthetic APKs, never product acceptance.

Usage: python3 -B tests/check_release_tools.py --sdk /existing/android-sdk
Requires build-tools 36.0.0, command-line tools and an existing API 35 platform.
Only temporary, explicitly synthetic certificates and APKs are generated.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fixture_release_gate", ROOT / "tools/release-gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
fixture_spec = importlib.util.spec_from_file_location("fixture_gate_tests", ROOT / "tests/test_release_gate.py")
fixtures = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(fixtures)


def run(command, *, env=None):
    result = subprocess.run([str(x) for x in command], check=False, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=120, env=env)
    if result.returncode:
        raise RuntimeError("Synthetic SDK fixture failed: " + result.stderr.decode(errors="replace")[-4000:])
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    build = sdk / "build-tools/36.0.0"
    android = sdk / "platforms/android-35/android.jar"
    java = Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/java-21-openjdk-amd64")) / "bin"
    policy = fixtures.policy()
    with tempfile.TemporaryDirectory(prefix="tablet-synthetic-sdk-") as temporary:
        root = Path(temporary)
        env = dict(os.environ, TABLET_FIXTURE_PASSWORD="synthetic-test-only")
        key = root / "synthetic-only.p12"
        run([java / "keytool", "-genkeypair", "-keystore", key,
             "-storepass:env", "TABLET_FIXTURE_PASSWORD", "-keypass:env", "TABLET_FIXTURE_PASSWORD",
             "-alias", "synthetic", "-dname", "CN=Synthetic gate fixture, O=Not a production identity",
             "-keyalg", "RSA", "-keysize", "2048", "-validity", "2"], env=env)
        der = run([java / "keytool", "-exportcert", "-keystore", key,
                   "-storepass:env", "TABLET_FIXTURE_PASSWORD", "-alias", "synthetic"], env=env)
        policy["signerSha256"] = hashlib.sha256(der).hexdigest()
        assets = root / "assets"
        assets.mkdir()
        (assets / "projection.json").write_text('{"syntheticFixture":true}\n')
        source = root / "MainActivity.java"
        source.write_text("package io.gitlab.maik3531.magnolietabletbeta;\n"
                          "public final class MainActivity extends android.app.Activity {}\n")
        classes, dex = root / "classes", root / "dex"
        classes.mkdir()
        dex.mkdir()
        # Some CI images expose the complete compiler module without its small
        # javac launcher. Both entry points use the same installed JDK compiler.
        compiler = [java / "javac"] if (java / "javac").is_file() else [java / "java", "-m", "jdk.compiler/com.sun.tools.javac.Main"]
        run([*compiler, "-source", "17", "-target", "17", "-cp", android, "-d", classes, source])
        run([build / "d8", "--min-api", "26", "--lib", android, "--output", dex,
             *classes.rglob("*.class")])

        def package(name, xml):
            manifest = root / (name + ".xml")
            manifest.write_text(fixtures.xml(xml))
            unsigned, aligned, signed = (root / (name + suffix + ".apk") for suffix in ("-unsigned", "-aligned", "-signed"))
            run([build / "aapt2", "link", "-I", android, "--manifest", manifest,
                 "-A", assets, "-o", unsigned])
            with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as archive:
                archive.write(dex / "classes.dex", "classes.dex")
            run([build / "zipalign", "-P", "16", "4", unsigned, aligned])
            run([build / "apksigner", "sign", "--ks", key, "--ks-key-alias", "synthetic",
                 "--ks-pass", "env:TABLET_FIXTURE_PASSWORD", "--key-pass", "env:TABLET_FIXTURE_PASSWORD",
                 "--v1-signing-enabled", "false", "--v2-signing-enabled", "true",
                 "--v3-signing-enabled", "true", "--v4-signing-enabled", "false",
                 "--out", signed, aligned], env=env)
            return signed

        def sample(flag=None):
            xml = fixtures.manifest()
            app = xml.find("application")
            if flag:
                app.set(gate.ANDROID + flag, "true")
            activity = ET.SubElement(app, "activity", {gate.ANDROID + "name": gate.ACTIVITY,
                gate.ANDROID + "exported": "true"})
            intent = ET.SubElement(activity, "intent-filter")
            ET.SubElement(intent, "action", {gate.ANDROID + "name": "android.intent.action.MAIN"})
            ET.SubElement(intent, "category", {gate.ANDROID + "name": "android.intent.category.LAUNCHER"})
            return xml

        signed = package("valid-synthetic", sample())
        gate.verify_package(signed, policy, sdk)
        rejected = []
        for label, apk, candidate_policy in (
                ("wrong-certificate", signed, {**policy, "signerSha256": "9" * 64}),
                ("test-only", package("test-only", sample("testOnly")), policy),
                ("debuggable", package("debuggable", sample("debuggable")), policy)):
            try:
                gate.verify_package(apk, candidate_policy, sdk)
            except ValueError:
                rejected.append(label)
            else:
                raise AssertionError("Invalid real-tool fixture accepted: " + label)
        with zipfile.ZipFile(signed, "a") as archive:
            archive.writestr("assets/changed-after-signing.txt", "synthetic tampering")
        try:
            gate.verify_package(signed, policy, sdk)
        except ValueError:
            rejected.append("bytes-changed-after-signing")
        else:
            raise AssertionError("Modified signed fixture was accepted")
        print(json.dumps(dict(syntheticSdkChecks=5, passed=True, accepted=1,
            rejected=rejected, productApkBuilt=False, nativeAcceptance=False), sort_keys=True))


if __name__ == "__main__":
    main()
