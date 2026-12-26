"""Reject false production approvals using isolated gate fixtures (Refs #810).

No Android SDK, keystore, signed APK, emulator or physical device is used here.
Fixture receipts exercise validation only; they are not native acceptance evidence.
"""
from __future__ import annotations

from copy import deepcopy
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("tested_tablet_release_gate", ROOT / "tools/release-gate.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def policy():
    return dict(schema=1, sourceCommit="a" * 40, applicationId=gate.APPLICATION_ID,
                versionCode=20031, versionName="2.0.31", minSdk=26, targetSdk=35,
                 signerSha256="1" * 64, forbiddenSignerSha256=[gate.NOTES_SIGNER_SHA256, "2" * 64],
                 mode="initial",
                previousApkSha256=None, previousVersionCode=None)


def signature():
    return ("Verifies\nVerified using v2 scheme (APK Signature Scheme v2): true\n"
            "Number of signers: 1\nSigner #1 certificate DN: CN=Fixture Tablet Release\n"
            "Signer #1 certificate SHA-256 digest: " + "1" * 64 + "\n")


def manifest():
    value = policy()
    android = gate.ANDROID
    result = ET.Element("manifest", {"package": gate.APPLICATION_ID,
        android + "versionCode": str(value["versionCode"]), android + "versionName": value["versionName"]})
    ET.SubElement(result, "uses-sdk", {android + "minSdkVersion": "26", android + "targetSdkVersion": "35"})
    receiver = gate.APPLICATION_ID + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
    ET.SubElement(result, "permission", {android + "name": receiver, android + "protectionLevel": "signature"})
    for permission in ("android.permission.INTERNET", "android.permission.READ_CALENDAR",
                        "android.permission.READ_CONTACTS", "android.permission.POST_NOTIFICATIONS",
                        "android.permission.RECEIVE_BOOT_COMPLETED", "android.permission.ACCESS_NETWORK_STATE", receiver):
        ET.SubElement(result, "uses-permission", {android + "name": permission})
    ET.SubElement(result, "application", {android + "allowBackup": "false",
        android + "usesCleartextTraffic": "false",
        android + "label": "Magnolie Organizer Android Tablet " + value["versionName"]})
    return result


def xml(element):
    return ET.tostring(element, encoding="unicode")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def put_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def put_zip(path, entries):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # Deliberate duplicate-entry counterexample.
        with zipfile.ZipFile(path, "w") as archive:
            for name, value in entries:
                archive.writestr(name, value)
    return path


class PolicyTest(unittest.TestCase):
    def test_explicit_independent_identity_is_accepted(self):
        self.assertEqual(gate.check_policy(policy())["applicationId"], gate.APPLICATION_ID)

    def test_missing_or_empty_notes_signer_exclusion_is_blocked(self):
        missing = policy()
        missing.pop("forbiddenSignerSha256")
        for value in (missing, {**policy(), "forbiddenSignerSha256": []},
                      {**policy(), "forbiddenSignerSha256": "2" * 64}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                gate.check_policy(value)

    def test_unrelated_exclusions_cannot_authorize_the_notes_signer(self):
        with self.assertRaisesRegex(ValueError, "known Magnolie Notes"):
            gate.check_policy({**policy(), "signerSha256": gate.NOTES_SIGNER_SHA256,
                               "forbiddenSignerSha256": ["2" * 64]})

    def test_notes_debug_and_different_app_identity_are_blocked(self):
        for name in ("io.gitlab.maik3531.magnolienotes", "io.gitlab.maik3531.magnolietabletbeta",
                     gate.APPLICATION_ID + ".debug", "com.example.tablet"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                gate.check_policy({**policy(), "applicationId": name})

    def test_bool_and_unbounded_versions_are_not_numeric_approval(self):
        for key, value in (("schema", True), ("versionCode", True), ("versionCode", 0),
                           ("versionCode", 2100000001), ("versionCode", "20031"),
                           ("minSdk", True), ("targetSdk", True),
                           ("versionName", "2.0.31-debug"), ("versionName", "02.0.31")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                gate.check_policy({**policy(), key: value})

    def test_release_cannot_reuse_excluded_or_placeholder_signer(self):
        for value in (gate.NOTES_SIGNER_SHA256, "2" * 64, "0" * 64, "not-configured", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                gate.check_policy({**policy(), "signerSha256": value})

    def test_upgrade_requires_real_predecessor_and_strictly_higher_code(self):
        allowed = {**policy(), "mode": "upgrade", "previousApkSha256": "3" * 64,
                   "previousVersionCode": 20030}
        self.assertEqual(gate.check_policy(allowed)["mode"], "upgrade")
        for changed in ({"previousVersionCode": True}, {"previousVersionCode": 20031},
                        {"previousVersionCode": 20032}, {"previousApkSha256": None}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                gate.check_policy({**allowed, **changed})

    def test_initial_release_cannot_claim_a_production_predecessor(self):
        for changed in ({"previousApkSha256": "3" * 64}, {"previousVersionCode": 20030},
                        {"mode": "auto"}, {"sourceCommit": "a" * 8}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                gate.check_policy({**policy(), **changed})

    def test_duplicate_and_nonfinite_json_are_rejected(self):
        for source in ('{"schema":1,"schema":1}', '{"n":NaN}', '{"n":Infinity}'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                gate.unique_json(source)


class SignatureTest(unittest.TestCase):
    def test_exact_pinned_signer_is_read(self):
        self.assertEqual(gate.parse_signature(signature(), policy()), "1" * 64)

    def test_valid_but_wrong_signer_is_blocked(self):
        with self.assertRaises(ValueError):
            gate.parse_signature(signature().replace("1" * 64, "4" * 64), policy())

    def test_debug_dn_is_blocked_even_if_fingerprint_was_pinned(self):
        with self.assertRaises(ValueError):
            gate.parse_signature(signature().replace("Fixture Tablet Release", "aNdRoId DeBuG"), policy())

    def test_multiple_or_ambiguous_signers_are_blocked(self):
        variants = [signature().replace("Number of signers: 1", "Number of signers: 2"),
            signature() + "Signer #2 certificate SHA-256 digest: " + "4" * 64 + "\n",
            signature() + "Signer #1 certificate SHA-256 digest: " + "1" * 64 + "\n",
            signature() + "Number of signers: 1\n",
            signature().replace("Signer #1", "Signer #2")]
        for output in variants:
            with self.subTest(output=output), self.assertRaises(ValueError):
                gate.parse_signature(output, policy())

    def test_source_stamp_digest_cannot_stand_in_for_apk_signer(self):
        output = signature().replace("Signer #1 certificate SHA-256 digest", "Source Stamp Signer certificate SHA-256 digest")
        with self.assertRaises(ValueError):
            gate.parse_signature(output, policy())

    def test_missing_or_failed_v2_verification_is_blocked(self):
        for output in (signature().replace(": true", ": false"),
                       signature().replace("Verified using v2 scheme (APK Signature Scheme v2): true\n", "")):
            with self.subTest(output=output), self.assertRaises(ValueError):
                gate.parse_signature(output, policy())


class ManifestTest(unittest.TestCase):
    def test_release_gate_accepts_the_product_permission_inventory(self):
        root = manifest()
        receiver = gate.APPLICATION_ID + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
        for use in root.findall("uses-permission"):
            if use.get(gate.ANDROID + "name") != receiver:
                root.remove(use)
        main_manifest = Path(__file__).resolve().parents[1] / "app/src/main/AndroidManifest.xml"
        root.extend(ET.parse(main_manifest).getroot().findall("uses-permission"))
        gate.parse_manifest(xml(root), policy())

    def test_legacy_predecessor_does_not_need_network_state_permission(self):
        root = manifest()
        network = root.find(f"uses-permission[@{gate.ANDROID}name='android.permission.ACCESS_NETWORK_STATE']")
        root.remove(network)
        with self.assertRaisesRegex(ValueError, "Unexpected or ambiguous production permission declaration"):
            gate.parse_manifest(xml(root), policy())
        root.set(gate.ANDROID + "versionCode", "2")
        root.set(gate.ANDROID + "versionName", "1.0.1")
        self.assertEqual(gate.parse_manifest(xml(root), policy(), expected_version=False)["versionCode"], 2)

    def test_predecessor_with_network_state_permission_is_still_supported(self):
        root = manifest()
        root.set(gate.ANDROID + "versionCode", "3")
        self.assertEqual(gate.parse_manifest(xml(root), policy(), expected_version=False)["versionCode"], 3)

    def test_release_manifest_defaults_and_literal_false_are_accepted(self):
        root = manifest()
        self.assertEqual(gate.parse_manifest(xml(root), policy())["versionCode"], 20031)
        root.find("application").set(gate.ANDROID + "debuggable", "false")
        root.find("application").set(gate.ANDROID + "testOnly", "false")
        gate.parse_manifest(xml(root), policy())

    def test_debug_test_and_unresolved_resource_flags_are_blocked(self):
        for name in ("debuggable", "testOnly"):
            for value in ("true", "@bool/release_flag", "0", "False"):
                root = manifest()
                root.find("application").set(gate.ANDROID + name, value)
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    gate.parse_manifest(xml(root), policy())

    def test_unexpected_and_qualified_permissions_are_blocked(self):
        for kind in ("write", "duplicate", "sdk23", "maxSdk"):
            root = manifest()
            if kind == "write":
                ET.SubElement(root, "uses-permission", {gate.ANDROID + "name": "android.permission.WRITE_CONTACTS"})
            elif kind == "duplicate":
                root.append(deepcopy(root.find("uses-permission")))
            elif kind == "sdk23":
                root.find("uses-permission").tag = "uses-permission-sdk-23"
            else:
                root.find("uses-permission").set(gate.ANDROID + "maxSdkVersion", "25")
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                gate.parse_manifest(xml(root), policy())

    def test_signature_permission_cannot_be_weakened(self):
        for protection in ("normal", "dangerous", "signature|privileged", "@integer/protection"):
            root = manifest()
            root.find("permission").set(gate.ANDROID + "protectionLevel", protection)
            with self.subTest(protection=protection), self.assertRaises(ValueError):
                gate.parse_manifest(xml(root), policy())

    def test_wrong_version_identity_or_stale_beta_label_is_blocked(self):
        changes = [("manifest", "package", gate.APPLICATION_ID + ".debug"),
            ("manifest", gate.ANDROID + "versionCode", "20030"),
            ("manifest", gate.ANDROID + "versionName", "2.0.30"),
            ("manifest", gate.ANDROID + "versionCodeMajor", "1"),
            ("application", gate.ANDROID + "label", "Magnolie Organizer Tablet Beta"),
            ("uses-sdk", gate.ANDROID + "targetSdkVersion", "34"),
            ("uses-sdk", gate.ANDROID + "minSdkVersion", "@integer/min_sdk")]
        for selector, key, value in changes:
            root = manifest()
            (root if selector == "manifest" else root.find(selector)).set(key, value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                gate.parse_manifest(xml(root), policy())

    def test_instrumentation_and_ambiguous_app_elements_are_blocked(self):
        for tag in ("instrumentation", "application", "uses-sdk"):
            root = manifest()
            ET.SubElement(root, tag)
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                gate.parse_manifest(xml(root), policy())

    def test_entity_declarations_are_blocked(self):
        with self.assertRaises(ValueError):
            gate.parse_manifest('<!DOCTYPE manifest [<!ENTITY x "debug">]>' + xml(manifest()), policy())


class FileFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="tablet-gate-unit-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)


class ArchiveAndSourceTest(FileFixture):
    def setUp(self):
        super().setUp()
        handbook = self.folder / "magnolie-handbuch"
        (handbook / "po").mkdir(parents=True)
        (handbook / "po/LINGUAS").write_text("de\n")
        (handbook / "werkzeuge").mkdir()
        (handbook / "werkzeuge/kataloge_bauen.py").write_text(
            "from pathlib import Path\n"
            "import sys\n"
            "output = Path(sys.argv[2])\n"
            "for language in ('en', 'de'):\n"
            "    (output / (language + '.js')).write_bytes(language.encode())\n"
        )
        repository = patch.object(gate, "REPO", self.folder)
        repository.start()
        self.addCleanup(repository.stop)

    def test_duplicate_entries_cannot_override_verified_payload(self):
        apk = put_zip(self.folder / "duplicate.apk", [("classes.dex", b"verified"), ("classes.dex", b"replacement")])
        with self.assertRaises(ValueError):
            gate.apk_entries(apk)

    def test_unsafe_zip_paths_are_blocked(self):
        for index, name in enumerate(("../classes.dex", "/classes.dex", "assets/../../escape", "assets\\escape")):
            apk = put_zip(self.folder / f"unsafe-{index}.apk", [(name, b"fixture")])
            with self.subTest(name=name), self.assertRaises(ValueError):
                gate.apk_entries(apk)

    def test_incomplete_apk_stops_before_external_tools(self):
        apk = put_zip(self.folder / "incomplete.apk", [("classes.dex", b"fixture")])
        with patch.object(gate, "tool_output") as tool, self.assertRaises(ValueError):
            gate.verify_package(apk, policy(), self.folder)
        tool.assert_not_called()

    def source_fixture(self, payload=b"fixture projected asset", release_version=None, extra_assets=(),
                       catalogs=(("en", b"en"), ("de", b"de"))):
        root = self.folder / "tablet"
        projection = root / "app/build/generated/projection/assets/projection.json"
        manual = b"<title>Synthetic handbook</title>"
        handbook_catalogs = {f"assets/manual/i18n/{language}.js": data for language, data in catalogs}
        put_json(projection, {"releaseVersion": policy()["versionName"] if release_version is None else release_version,
                               "outputs": {"assets/web/app.js": digest(b"fixture projected asset"),
                                           "assets/manual/index.html": digest(manual),
                                           **{name: digest(data) for name, data in handbook_catalogs.items()}}})
        rebound = {"sourceCommit": policy()["sourceCommit"], "projectionSourceHash": "3" * 64}
        sources = put_json(self.folder / "sources.json", rebound)
        apk = put_zip(self.folder / "source.apk", [("assets/projection.json", projection.read_bytes()),
                                                    ("assets/web/app.js", payload),
                                                     ("assets/manual/index.html", manual),
                                                     *handbook_catalogs.items(), *extra_assets])
        module = SimpleNamespace(snapshot=lambda *_: {"fixture": "snapshot"}, bind=lambda *_: rebound)
        return root, projection, sources, apk, module

    def test_source_report_cannot_be_reused_for_another_checkout(self):
        root, _, sources, apk, module = self.source_fixture()
        put_json(sources, {"sourceCommit": "b" * 40, "projectionSourceHash": "3" * 64})
        with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
            with self.assertRaises(ValueError):
                gate.verify_source_binding(policy(), sources, apk)

    def test_projected_payload_must_match_packaged_asset_bytes(self):
        root, _, sources, apk, module = self.source_fixture(payload=b"different payload")
        with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
            with self.assertRaises(ValueError):
                gate.verify_source_binding(policy(), sources, apk)

    def test_projection_web_version_must_match_production_policy(self):
        root, _, sources, apk, module = self.source_fixture(release_version="9.9.9")
        with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
            with self.assertRaisesRegex(ValueError, "approved release version"):
                gate.verify_source_binding(policy(), sources, apk)

    def test_projection_json_must_match_exact_build_bytes(self):
        root, projection, sources, apk, module = self.source_fixture()
        projection.write_text(projection.read_text() + "\n", encoding="utf-8")
        with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
            with self.assertRaises(ValueError):
                gate.verify_source_binding(policy(), sources, apk)

    def test_source_binding_positive_control_uses_only_synthetic_fixture(self):
        root, _, sources, apk, module = self.source_fixture(extra_assets=[("assets/native-fixture", b"separate asset")])
        with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
            self.assertEqual(gate.verify_source_binding(policy(), sources, apk)["sourceCommit"], "a" * 40)

    def test_projected_and_packaged_handbook_catalogs_must_match_canonical_sources(self):
        for catalogs in ((), (("en", b"en"),), (("en", b"en"), ("de", b"wrong bytes"))):
            with self.subTest(catalogs=catalogs):
                root, _, sources, apk, module = self.source_fixture(catalogs=catalogs)
                with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
                    with self.assertRaisesRegex(ValueError, "Tablet handbook catalog.*de.js"):
                        gate.verify_source_binding(policy(), sources, apk)

    def test_source_binding_refuses_additional_handbook_assets_in_apk(self):
        for name in ("assets/manual/i18n/unused.js", "assets/manual/kaffee-qr.png"):
            with self.subTest(name=name):
                root, _, sources, apk, module = self.source_fixture(extra_assets=[(name, b"unprojected fixture")])
                with patch.object(gate, "ROOT", root), patch.object(gate, "load_source_module", return_value=module):
                    with self.assertRaisesRegex(ValueError, "unprojected handbook asset"):
                        gate.verify_source_binding(policy(), sources, apk)


class AcceptanceTest(FileFixture):
    def setUp(self):
        super().setUp()
        self.policy = policy()
        self.package = {"apkSha256": "4" * 64}
        self.policy_hash = "5" * 64
        self.path = self.folder / "acceptance.json"
        raw = self.folder / "raw-observation.txt"
        raw.write_text("SYNTHETIC UNIT FIXTURE; not an actual Android observation.\n", encoding="utf-8")
        self.raw = raw
        self.acceptance = dict(schema=1, evidenceKind="native", sourceCommit=self.policy["sourceCommit"],
            apkSha256=self.package["apkSha256"], policySha256=self.policy_hash,
            applicationId=gate.APPLICATION_ID, versionCode=self.policy["versionCode"],
            signerSha256=self.policy["signerSha256"], checks={name: dict(status="passed",
                evidence=[dict(path=raw.name, sha256=gate.sha256(raw))]) for name in gate.PRODUCT_CHECKS})

    def verify(self, value=None):
        put_json(self.path, self.acceptance if value is None else value)
        return gate.verify_acceptance(self.path, self.policy, self.package, self.policy_hash)

    def test_acceptance_schema_positive_control_is_only_a_fixture(self):
        self.assertEqual(set(self.verify()["checks"]), gate.PRODUCT_CHECKS)

    def test_missing_synthetic_and_wrong_artifact_acceptance_is_blocked(self):
        for key, value in (("evidenceKind", "synthetic"), ("apkSha256", "6" * 64),
                           ("sourceCommit", "b" * 40), ("signerSha256", "2" * 64),
                           ("policySha256", "7" * 64), ("versionCode", True),
                           ("applicationId", gate.APPLICATION_ID + ".debug")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify({**self.acceptance, key: value})
        missing = deepcopy(self.acceptance)
        missing.pop("evidenceKind")
        with self.assertRaises(ValueError):
            self.verify(missing)

    def test_one_missing_product_check_blocks_whole_gate(self):
        value = deepcopy(self.acceptance)
        value["checks"].pop("saveReopen")
        with self.assertRaises(ValueError):
            self.verify(value)

    def test_skipped_failed_or_empty_evidence_is_not_acceptance(self):
        for replacement in ({"status": "skipped", "evidence": self.acceptance["checks"]["touch"]["evidence"]},
                            {"status": "failed", "evidence": self.acceptance["checks"]["touch"]["evidence"]},
                            {"status": "passed", "evidence": []}, {"status": "passed"}):
            value = deepcopy(self.acceptance)
            value["checks"]["touch"] = replacement
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.verify(value)

    def test_changed_or_removed_raw_evidence_blocks_acceptance(self):
        self.raw.write_text("changed observation", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.verify()
        self.raw.unlink()
        with self.assertRaises(ValueError):
            self.verify()

    def test_acceptance_replaced_while_checking_cannot_gain_new_hash(self):
        original = gate.evidence_file
        replaced = False

        def verify_then_replace(root, item):
            nonlocal replaced
            result = original(root, item)
            if not replaced:
                replaced = True
                replacement = deepcopy(self.acceptance)
                replacement["apkSha256"] = "9" * 64
                put_json(self.path, replacement)
            return result

        with patch.object(gate, "evidence_file", side_effect=verify_then_replace), self.assertRaisesRegex(ValueError, "changed"):
            self.verify()

    def test_raw_evidence_replaced_after_last_check_is_blocked(self):
        original = gate.evidence_file
        count = 0
        last = sum(len(check["evidence"]) for check in self.acceptance["checks"].values())

        def verify_then_replace(root, item):
            nonlocal count
            result = original(root, item)
            count += 1
            if count == last:
                self.raw.write_text("Changed after its last successful hash verification", encoding="utf-8")
            return result

        with patch.object(gate, "evidence_file", side_effect=verify_then_replace), self.assertRaisesRegex(ValueError, "changed"):
            self.verify()

    def test_evidence_paths_cannot_escape_private_receipt_directory(self):
        for name in ("../raw-observation.txt", "/tmp/raw-observation.txt", "sub/../raw-observation.txt",
                     "./raw-observation.txt", "sub\\raw-observation.txt"):
            value = deepcopy(self.acceptance)
            value["checks"]["touch"]["evidence"][0]["path"] = name
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.verify(value)

    def test_symlink_evidence_is_blocked_even_when_hash_matches(self):
        link = self.folder / "alias.txt"
        link.symlink_to(self.raw)
        value = deepcopy(self.acceptance)
        value["checks"]["touch"]["evidence"][0]["path"] = link.name
        with self.assertRaises(ValueError):
            self.verify(value)

    def test_upgrade_needs_exact_predecessor_and_data_retention_check(self):
        self.policy.update(mode="upgrade", previousApkSha256="8" * 64, previousVersionCode=20030)
        with self.assertRaises(ValueError):
            self.verify()
        self.acceptance["checks"]["upgradeDataRetention"] = deepcopy(self.acceptance["checks"]["saveReopen"])
        self.acceptance["previousApkSha256"] = "9" * 64
        with self.assertRaises(ValueError):
            self.verify()
        self.acceptance["previousApkSha256"] = "8" * 64
        self.verify()


class NativeReceiptTest(FileFixture):
    def setUp(self):
        super().setUp()
        self.policy = policy()
        self.package = {"apkSha256": "4" * 64}
        self.raw = self.folder / "fixture-native.log"
        self.raw.write_text("Synthetic receipt fixture; no emulator ran.\n", encoding="utf-8")
        self.report = dict(schema=1, status="passed", sourceCommit=self.policy["sourceCommit"],
            apkSha256="4" * 64, policySha256="5" * 64, packageReportSha256="6" * 64, mode="initial",
            runtimeApi=35, runtimeAbi="x86_64", nativeCleanup=True,
            fullProductAcceptance=False, upgradeDataRetention=False,
            checks=dict(installedBytes=True, firstStart=True, restart=True, finalBytes=True, upgradeInstall=False),
            evidence=[dict(path=self.raw.name, sha256=gate.sha256(self.raw))])

    def verify(self, report=None):
        return gate.verify_native(self.report if report is None else report, self.package,
                                  self.policy, "5" * 64, "6" * 64, self.folder)

    def test_native_receipt_positive_control_is_only_a_fixture(self):
        self.verify()

    def test_stale_identity_wrong_runtime_or_unfinished_cleanup_is_blocked(self):
        for key, value in (("apkSha256", "7" * 64), ("policySha256", "7" * 64),
                           ("packageReportSha256", "7" * 64), ("sourceCommit", "b" * 40),
                           ("runtimeApi", 34), ("runtimeAbi", "arm64-v8a"), ("nativeCleanup", False),
                           ("fullProductAcceptance", True), ("status", "skipped")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify({**self.report, key: value})

    def test_missing_or_integer_check_cannot_substitute_success(self):
        for checks in ({key: value for key, value in self.report["checks"].items() if key != "firstStart"},
                       {**self.report["checks"], "restart": False}, {**self.report["checks"], "restart": 1}):
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                self.verify({**self.report, "checks": checks})

    def test_raw_native_evidence_must_exist_and_remain_identical(self):
        for evidence in (None, []):
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                self.verify({**self.report, "evidence": evidence})
        self.raw.write_text("changed fixture", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.verify()

    def test_upgrade_install_receipt_must_bind_exact_predecessor(self):
        self.policy.update(mode="upgrade", previousApkSha256="8" * 64, previousVersionCode=20030)
        self.report["mode"] = "upgrade"
        self.report["checks"]["upgradeInstall"] = True
        for previous in (None, "9" * 64):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                self.verify({**self.report, "previousApkSha256": previous})
        self.verify({**self.report, "previousApkSha256": "8" * 64})


class BuildEvidenceTest(FileFixture):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("gate_test_build_reader", ROOT / "tools/release-build.py")
        self.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.builder)
        self.policy_path = put_json(self.folder / "policy.json", policy())
        self.unsigned = self.folder / "unsigned.apk"
        self.unsigned.write_bytes(b"UNIT FIXTURE ONLY; not an Android APK")
        self.source = {"projectionSourceHash": "3" * 64}
        put_json(self.folder / "sources.json", self.source)
        put_json(self.folder / "projection.json", {"fixture": "projection"})
        self.junit = self.folder / "unit-results/TEST-fixture.xml"
        self.junit.parent.mkdir()
        self.junit.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0">'
                              '<testcase name="fixture" classname="Fixture"/></testsuite>', encoding="utf-8")
        checks = []
        for index, (command, _) in enumerate(self.builder.host_commands("fixture-runtime")):
            log = self.folder / f"checks/{index}.log"
            log.parent.mkdir(exist_ok=True)
            log.write_text("Synthetic unit fixture log; no host command executed.\n", encoding="utf-8")
            checks.append(dict(command=command, status="passed", log=log.relative_to(self.folder).as_posix(),
                               sha256=gate.sha256(log)))
        self.build = dict(schema=1, status="passed", productionRelease=False,
            sourceCommit=policy()["sourceCommit"], policySha256=gate.sha256(self.policy_path),
            unsignedApkSha256=gate.sha256(self.unsigned), sourcesSha256=gate.sha256(self.folder / "sources.json"),
            projectionSha256=gate.sha256(self.folder / "projection.json"),
            applicationId=gate.APPLICATION_ID, versionCode=20031, versionName="2.0.31",
            nativeAcceptance=False, signing="unsigned", tests=dict(
                releaseUnit=self.builder.unit_results(self.junit.parent), hostChecks=checks, web=1, reminderCases=1))
        put_json(self.folder / "web-test-proof.json", {"sourceHash": "3" * 64, "passed": 1})
        put_json(self.folder / "a3-editor-vectors.json", {"sourceHash": "3" * 64, "cases": ["fixture"]})

    def verify(self):
        put_json(self.folder / "build.json", self.build)
        with patch.object(gate, "verify_source_binding", return_value=self.source):
            return gate.verify_build(self.policy_path, self.folder)

    def test_build_evidence_positive_control_is_only_a_fixture(self):
        self.assertEqual(self.verify()[0]["versionCode"], 20031)

    def test_missing_empty_or_changed_unit_reports_block_signing(self):
        self.junit.unlink()
        with self.assertRaises(ValueError):
            self.verify()
        self.junit.write_text('<testsuite tests="0" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.verify()
        self.junit.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0">'
                              '<testcase name="different"/></testsuite>', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.verify()

    def test_green_junit_counters_cannot_hide_failed_or_skipped_body(self):
        for tag in ("failure", "error", "skipped"):
            self.junit.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0">'
                                  f'<testcase name="fixture"><{tag}/></testcase></testsuite>', encoding="utf-8")
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.verify()

    def test_missing_failed_or_changed_host_check_blocks_signing(self):
        checks = deepcopy(self.build["tests"]["hostChecks"])
        for variant in (checks[:-1], [{**checks[0], "status": "skipped"}, *checks[1:]],
                        [{**checks[0], "command": ["fixture-runtime", "wrong-test.py"]}, *checks[1:]]):
            self.build["tests"]["hostChecks"] = variant
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                self.verify()
        self.build["tests"]["hostChecks"] = checks
        (self.folder / checks[0]["log"]).write_text("changed log", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.verify()

    def test_unbound_web_results_and_projection_receipts_block_signing(self):
        put_json(self.folder / "web-test-proof.json", {"sourceHash": "4" * 64, "passed": 1})
        with self.assertRaises(ValueError):
            self.verify()
        put_json(self.folder / "web-test-proof.json", {"sourceHash": "3" * 64, "passed": 1})
        put_json(self.folder / "projection.json", {"fixture": "changed"})
        with self.assertRaises(ValueError):
            self.verify()

    def test_replaced_unsigned_apk_blocks_signing(self):
        self.unsigned.write_bytes(b"different unit fixture")
        with self.assertRaises(ValueError):
            self.verify()


class FailClosedCommandTest(FileFixture):
    def test_nonzero_android_tool_status_does_not_expose_sensitive_stderr(self):
        completed = subprocess.CompletedProcess(["fixture"], 1, b"Verifies", b"fixture secret password")
        with patch.object(gate.subprocess, "run", return_value=completed):
            with self.assertRaises(ValueError) as raised:
                gate.tool_output(["fixture"])
        self.assertNotIn("fixture secret password", str(raised.exception))

    def test_timeout_missing_tool_and_invalid_utf8_fail_closed(self):
        for failure in (subprocess.TimeoutExpired(["fixture"], 1), FileNotFoundError("fixture")):
            with self.subTest(failure=failure), patch.object(gate.subprocess, "run", side_effect=failure):
                with self.assertRaises(ValueError):
                    gate.tool_output(["fixture"])
        completed = subprocess.CompletedProcess(["fixture"], 0, b"\xff", b"")
        with patch.object(gate.subprocess, "run", return_value=completed), self.assertRaises(ValueError):
            gate.tool_output(["fixture"])

    def test_failed_finish_removes_stale_success_receipt(self):
        output = put_json(self.folder / "gate.json", {"releaseGatePassed": True})
        args = ["finish", "--policy", str(self.folder / "policy.json"), "--build-dir", str(self.folder),
                "--sdk", str(self.folder / "sdk"), "--native", str(self.folder / "native.json"),
                "--acceptance", str(self.folder / "acceptance.json"), "--output", str(output)]
        with patch.object(gate, "final_gate", side_effect=ValueError("fixture denied")), \
                patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(gate.main(args), 1)
        self.assertFalse(output.exists(), "Failed revalidation must not leave the old passed gate receipt")

    def test_finish_output_collision_does_not_delete_any_input(self):
        for name in ("policy.json", "native.json", "acceptance.json", "unsigned.apk", "signed.apk",
                     "build.json", "sources.json", "package.json"):
            path = self.folder / name
            path.write_bytes(b"UNIT FIXTURE INPUT - MUST BE PRESERVED")
            before = path.read_bytes()
            args = ["finish", "--policy", str(self.folder / "policy.json"), "--build-dir", str(self.folder),
                    "--sdk", str(self.folder / "sdk"), "--native", str(self.folder / "native.json"),
                    "--acceptance", str(self.folder / "acceptance.json"), "--output", str(path)]
            with self.subTest(name=name), patch.object(gate, "final_gate") as final, \
                    patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(gate.main(args), 1)
                final.assert_not_called()
                self.assertEqual(path.read_bytes(), before)

    def test_finish_symlink_output_cannot_erase_target(self):
        target = self.folder / "retained.json"
        target.write_bytes(b"retained fixture")
        output = self.folder / "gate.json"
        output.symlink_to(target)
        args = ["finish", "--policy", str(self.folder / "policy.json"), "--build-dir", str(self.folder),
                "--sdk", str(self.folder / "sdk"), "--native", str(self.folder / "native.json"),
                "--acceptance", str(self.folder / "acceptance.json"), "--output", str(output)]
        with patch.object(gate, "final_gate") as final, patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(gate.main(args), 1)
            final.assert_not_called()
        self.assertEqual(target.read_bytes(), b"retained fixture")

    def test_wrong_private_signing_certificate_is_refused_before_signing(self):
        put_json(self.folder / "policy.json", policy())
        put_json(self.folder / "build.json", {"fixture": "build"})
        put_json(self.folder / "sources.json", {"fixture": "source"})
        (self.folder / "unsigned.apk").write_bytes(b"UNIT FIXTURE ONLY")
        key = self.folder / "not-a-real-keystore.jks"
        key.write_bytes(b"synthetic unit fixture")
        certificate = "-----BEGIN CERTIFICATE-----\n" + base64.b64encode(b"synthetic wrong certificate").decode() + "\n-----END CERTIFICATE-----\n"
        build = (policy(), {}, {})
        with patch.object(gate, "verify_build", return_value=build), \
                patch.object(gate, "tool_output", return_value=certificate) as tool, \
                patch.object(gate, "sdk_tool") as sdk, \
                patch.dict(os.environ, {"TABLET_KEYSTORE_PASSWORD": "unit-fixture", "TABLET_KEY_PASSWORD": "unit-fixture"}):
            with self.assertRaises(ValueError):
                gate.sign_release(self.folder / "policy.json", self.folder, key, "tablet", self.folder / "sdk")
        self.assertEqual(tool.call_count, 1)
        self.assertIn("-exportcert", tool.call_args.args[0])
        sdk.assert_not_called()

    def test_policy_replaced_during_signing_cannot_create_package_receipt(self):
        certificate_bytes = b"synthetic certificate fixture, no X509 or signing operation"
        approved = {**policy(), "signerSha256": digest(certificate_bytes)}
        policy_path = put_json(self.folder / "policy.json", approved)
        put_json(self.folder / "build.json", {"fixture": "build"})
        put_json(self.folder / "sources.json", {"fixture": "source"})
        unsigned = put_zip(self.folder / "unsigned.apk", [("classes.dex", b"synthetic fixture")])
        key = self.folder / "not-a-real-keystore.jks"
        key.write_bytes(b"synthetic unit fixture")
        build = {"unsignedApkSha256": gate.sha256(unsigned)}
        source = {"projectionSourceHash": "3" * 64}
        count = 0

        def verify_build(*_):
            nonlocal count
            count += 1
            if count == 2:
                put_json(policy_path, {**approved, "versionCode": 20032})
            return approved, build, source

        def tool(command, **_):
            if "-exportcert" in command:
                return "-----BEGIN CERTIFICATE-----\n" + base64.b64encode(certificate_bytes).decode() + "\n-----END CERTIFICATE-----\n"
            if str(command[0]) == "zipalign":
                Path(command[-1]).write_bytes(Path(command[-2]).read_bytes())
            elif "sign" in command:
                Path(command[command.index("--out") + 1]).write_bytes(Path(command[-1]).read_bytes())
            else:
                self.fail("Unexpected fixture tool command")
            return ""

        with patch.object(gate, "verify_build", side_effect=verify_build), \
                patch.object(gate, "tool_output", side_effect=tool), \
                patch.object(gate, "sdk_tool", side_effect=lambda _, name: name), \
                patch.object(gate, "verify_package", return_value={"apkSha256": gate.sha256(unsigned)}), \
                patch.dict(os.environ, {"TABLET_KEYSTORE_PASSWORD": "unit-fixture", "TABLET_KEY_PASSWORD": "unit-fixture"}):
            with self.assertRaisesRegex(ValueError, "changed"):
                gate.sign_release(policy_path, self.folder, key, "tablet", self.folder / "sdk")
        self.assertEqual(count, 2)
        self.assertFalse((self.folder / "signed.apk").exists())
        self.assertFalse((self.folder / "package.json").exists())

    def test_policy_replaced_during_finish_cannot_approve_old_policy(self):
        approved = policy()
        policy_path = put_json(self.folder / "policy.json", approved)
        build = {"tests": {"releaseUnit": {"reportSha256": {}}, "hostChecks": []}}
        source = {"projectionSourceHash": "3" * 64}
        for name, value in (("build.json", build), ("sources.json", source),
                            ("projection.json", {}), ("web-test-proof.json", {}),
                            ("a3-editor-vectors.json", {})):
            put_json(self.folder / name, value)
        for name in ("unsigned.apk", "signed.apk"):
            (self.folder / name).write_bytes(b"UNIT FIXTURE ONLY")
        metadata = {"apkSha256": gate.sha256(self.folder / "signed.apk")}
        package = dict(metadata, schema=1, status="passed", sourceCommit=approved["sourceCommit"],
            policySha256=gate.sha256(policy_path), buildReportSha256=gate.sha256(self.folder / "build.json"),
            sourcesSha256=gate.sha256(self.folder / "sources.json"), projectionSourceHash="3" * 64,
            productionRelease=False, nativeAcceptance=False)
        put_json(self.folder / "package.json", package)
        native_path = put_json(self.folder / "native.json", {"evidence": []})
        acceptance_path = put_json(self.folder / "acceptance.json", {"fixture": "acceptance"})

        def replace_policy(*_):
            put_json(policy_path, {**approved, "versionCode": 20032})
            return {"files": {}, "checks": [], "acceptanceSha256": gate.sha256(acceptance_path)}

        with patch.object(gate, "verify_build", return_value=(approved, build, source)), \
                patch.object(gate, "verify_package", return_value=metadata), \
                patch.object(gate, "verify_source_binding", return_value=source), \
                patch.object(gate, "verify_native"), \
                patch.object(gate, "verify_acceptance", side_effect=replace_policy):
            with self.assertRaisesRegex(ValueError, "changed"):
                gate.final_gate(policy_path, self.folder, native_path, acceptance_path, self.folder / "sdk")

    def test_report_writer_cannot_overwrite_existing_success(self):
        output = put_json(self.folder / "finished.json", {"fixture": "old"})
        before = output.read_bytes()
        with self.assertRaises(ValueError):
            gate.write_report(output, {"fixture": "new"})
        self.assertEqual(output.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
