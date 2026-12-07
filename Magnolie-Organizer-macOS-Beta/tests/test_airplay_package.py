"""Package gate tests with synthetic Mach-O/tool responses; no native claim.

The compiled wrapper tests execute the real entry point against small GStreamer
and receiver doubles. They verify control flow, not actual codec availability.
"""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import airplay_bundle as bundle
from test_airplay_bundle import FileImageTools, SYSTEM, image


class PackageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.app = self.root / "Magnolie.app"
        self.contents = self.app / "Contents"
        self.framework = self.contents / bundle.FRAMEWORK
        version = self.framework / "Versions/1.0"
        for directory in ("lib/gstreamer-1.0", "lib/gio/modules", "libexec/gstreamer-1.0"):
            (version / directory).mkdir(parents=True, exist_ok=True)
        (self.framework / "Versions/Current").symlink_to("1.0", target_is_directory=True)
        self.helper = image(self.contents / bundle.HELPER,
                            ["@loader_path/../Frameworks/AirPlay/openssl/lib/libcrypto.3.dylib", SYSTEM])
        self.helper.chmod(0o755)
        self.scanner = image(version / "libexec/gstreamer-1.0/gst-plugin-scanner", [SYSTEM])
        self.scanner.chmod(0o755)
        self.plugin = image(version / "lib/gstreamer-1.0/libgsttest.dylib", [SYSTEM])
        self.crypto = image(self.contents / "Frameworks/AirPlay/openssl/lib/libcrypto.3.dylib", [SYSTEM])
        source = self.contents / bundle.RECEIVER_SOURCE
        source.parent.mkdir(parents=True)
        source.write_bytes(b"synthetic receiver source archive")
        components = []
        for name, version_text in (("gstreamer", "1.28.9"), ("openssl", "3.6.0"), ("libplist", "2.7.0")):
            component = {"name": name, "version": version_text, "license": "synthetic-test-only"}
            for field, directory in (("sourceArchives", "Sources"), ("licenseFiles", "Licenses")):
                path = self.contents / "Resources/AirPlay" / directory / name / "fixture"
                path.parent.mkdir(parents=True)
                path.write_bytes(b"synthetic input")
                component[field] = [{"path": path.relative_to(self.contents).as_posix(), "sha256": bundle.sha256(path)}]
            components.append(component)
        self.binaries = [self.helper, self.scanner, self.plugin, self.crypto]
        self.provenance = {
            "schemaVersion": 1, "uxplayVersion": bundle.UPSTREAM_VERSION,
            "uxplayCommit": bundle.UPSTREAM_COMMIT, "components": components,
            "receiverSourceSHA256": bundle.sha256(source),
            "sdkInputSHA256": {"sdk.json": "a" * 64},
            "binaries": {path.relative_to(self.contents).as_posix(): bundle.sha256(path) for path in self.binaries},
            "runtimeProbe": dict(bundle.RUNTIME_PROBE_RESULT),
        }
        self.manifest = {
            "schemaVersion": 1, "protocolVersion": 1, "helper": bundle.HELPER,
            "uxplayVersion": bundle.UPSTREAM_VERSION, "uxplayCommit": bundle.UPSTREAM_COMMIT,
            "architecture": "arm64", "minimumSystemVersion": "12.7", "runtime": dict(bundle.RUNTIME),
            "provenance": bundle.PROVENANCE, "dependencyClosureVerified": True,
            "runtimeProbeVerified": True, "nativeDeviceValidated": False,
        }
        self.save_metadata()
        self.apple = FileImageTools()

    def save_metadata(self):
        provenance = self.contents / bundle.PROVENANCE
        provenance.write_text(json.dumps(self.provenance))
        self.manifest["provenanceSHA256"] = bundle.sha256(provenance)
        (self.contents / bundle.MANIFEST).write_text(json.dumps(self.manifest))

    def check(self, *, probe=True, architecture="arm64"):
        with patch.object(bundle.platform, "system", return_value="Darwin"), \
             patch.object(bundle, "AppleTools", return_value=self.apple), \
             patch.object(bundle, "probe_packaged_runtime", return_value=dict(bundle.RUNTIME_PROBE_RESULT)) as runtime:
            result = bundle.check_packaged_airplay(self.app, architecture, run_probe=probe)
        self.assertEqual(runtime.call_count, int(probe))
        return result

    def test_complete_package_checks_all_binaries_framework_and_outer_signature(self):
        self.assertEqual(self.check(), self.manifest)
        self.assertEqual(set(self.apple.verified), set(self.binaries + [self.framework, self.app]))
        self.assertEqual(self.apple.signed, [])

    def test_same_gate_accepts_payload_copied_out_of_dmg(self):
        copied = self.root / "Copied From DMG.app"
        shutil.copytree(self.app, copied, symlinks=True)
        self.app = copied
        self.assertEqual(self.check()["architecture"], "arm64")

    def test_intel_and_arm64_manifest_are_bound_to_actual_target(self):
        with self.assertRaisesRegex(ValueError, "manifest"):
            self.check(architecture="x86_64")
        self.manifest["architecture"] = "x86_64"
        self.save_metadata()
        self.assertEqual(self.check(architecture="x86_64")["architecture"], "x86_64")

    def test_missing_manifest_is_not_an_optional_capability(self):
        (self.contents / bundle.MANIFEST).unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.check()

    def test_missing_helper_scanner_or_plugin_rejected(self):
        for path in self.binaries:
            with self.subTest(path=path):
                original = path.read_bytes()
                mode = path.stat().st_mode
                path.unlink()
                with self.assertRaises(ValueError):
                    self.check()
                path.write_bytes(original)
                path.chmod(mode)

    def test_non_executable_helper_and_scanner_rejected(self):
        for executable in (self.helper, self.scanner):
            with self.subTest(path=executable):
                executable.chmod(0o644)
                with self.assertRaisesRegex(ValueError, "executable"):
                    self.check()
                executable.chmod(0o755)

    def test_stale_manifest_provenance_hash_rejected(self):
        provenance = self.contents / bundle.PROVENANCE
        provenance.write_text(provenance.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()

    def test_modified_binary_license_and_source_rejected(self):
        paths = [self.plugin, self.contents / bundle.RECEIVER_SOURCE]
        for component in self.provenance["components"]:
            for field in ("sourceArchives", "licenseFiles"):
                paths.append(self.contents / component[field][0]["path"])
        for path in paths:
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b"changed")
                with self.assertRaisesRegex(ValueError, "hash mismatch"):
                    self.check()
                path.write_bytes(original)

    def test_added_unrecorded_plugin_rejected(self):
        image(self.plugin.parent / "unrecorded.dylib", [SYSTEM])
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.check()

    def test_removed_binary_inventory_entry_does_not_skip_plugin(self):
        self.provenance["binaries"].pop(self.plugin.relative_to(self.contents).as_posix())
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.check()

    def test_rehashed_external_dependency_is_still_rejected(self):
        image(self.plugin, ["/usr/local/lib/host-only.dylib"])
        self.provenance["binaries"][self.plugin.relative_to(self.contents).as_posix()] = bundle.sha256(self.plugin)
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "External dependency"):
            self.check()

    def test_forged_incompatible_deployment_still_rejected(self):
        image(self.plugin, [SYSTEM], minimum="13.0")
        self.provenance["binaries"][self.plugin.relative_to(self.contents).as_posix()] = bundle.sha256(self.plugin)
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "newer macOS"):
            self.check()

    def test_missing_component_provenance_rejected(self):
        self.provenance["components"].pop()
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "component provenance"):
            self.check()

    def test_missing_closure_or_runtime_proof_rejected(self):
        for key in ("runtimeProbeVerified", "dependencyClosureVerified"):
            with self.subTest(key=key):
                self.manifest[key] = False
                self.save_metadata()
                with self.assertRaisesRegex(ValueError, "proof"):
                    self.check()
                self.manifest[key] = True

    def test_probe_record_cannot_claim_receiver_was_started(self):
        self.provenance["runtimeProbe"]["receiverStarted"] = True
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.check()

    def test_numeric_probe_flags_are_not_boolean_proof(self):
        self.provenance["runtimeProbe"]["codecsVerified"] = 1
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.check()

    def test_manifest_path_escape_and_duplicate_key_rejected(self):
        self.manifest["helper"] = "Helpers/../../foreign"
        self.save_metadata()
        with self.assertRaisesRegex(ValueError, "manifest"):
            self.check()
        (self.contents / bundle.MANIFEST).write_text('{"schemaVersion":1,"schemaVersion":1}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.check()

    def test_framework_symlink_escape_rejected(self):
        outside = self.root / "foreign-plugin"
        outside.write_bytes(self.plugin.read_bytes())
        self.plugin.unlink()
        self.plugin.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.check()

    def test_signature_failure_and_probe_failure_block_package(self):
        with patch.object(self.apple, "verify", side_effect=subprocess.CalledProcessError(1, "codesign")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.check()
        with patch.object(bundle.platform, "system", return_value="Darwin"), \
             patch.object(bundle, "AppleTools", return_value=self.apple), \
             patch.object(bundle, "probe_packaged_runtime", side_effect=ValueError("codec unavailable")):
            with self.assertRaisesRegex(ValueError, "codec unavailable"):
                bundle.check_packaged_airplay(self.app, "arm64")

    def test_nonnative_environment_cannot_report_success(self):
        with patch.object(bundle.platform, "system", return_value="Linux"):
            with self.assertRaisesRegex(RuntimeError, "requires macOS"):
                bundle.check_packaged_airplay(self.app, "arm64")
            with self.assertRaisesRegex(RuntimeError, "requires macOS"):
                bundle.probe_packaged_runtime(self.contents)

    def test_probe_uses_empty_private_registry_and_no_host_environment(self):
        sessions = []
        success = json.dumps(bundle.RUNTIME_PROBE_RESULT, separators=(",", ":")) + "\n"

        def run(arguments, **kwargs):
            self.assertEqual(arguments, [str(self.helper), "--magnolie-check-runtime"])
            environment = kwargs["env"]
            self.assertNotIn("HOME", environment)
            self.assertNotIn("DYLD_LIBRARY_PATH", environment)
            self.assertEqual(environment["GST_PLUGIN_PATH_1_0"], "")
            self.assertEqual(environment["GST_PLUGIN_SYSTEM_PATH"], str(self.contents / bundle.RUNTIME["pluginDirectory"]))
            registry = Path(environment["GST_REGISTRY"])
            self.assertFalse(registry.exists())
            self.assertEqual(registry.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(kwargs["cwd"], registry.parent)
            self.assertEqual(kwargs["timeout"], 60)
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            registry.write_bytes(b"synthetic newly generated registry")
            sessions.append(registry.parent)
            return subprocess.CompletedProcess(arguments, 0, success, "")

        with patch.dict(os.environ, {"GST_PLUGIN_PATH_1_0": "/foreign/plugins", "DYLD_LIBRARY_PATH": "/foreign/libs", "HOME": "/foreign/home"}), \
             patch.object(bundle.platform, "system", return_value="Darwin"), \
             patch.object(bundle.subprocess, "run", side_effect=run):
            for unused in range(2):
                self.assertEqual(bundle.probe_packaged_runtime(self.contents), bundle.RUNTIME_PROBE_RESULT)
        self.assertNotEqual(sessions[0], sessions[1])
        self.assertTrue(all(not session.exists() for session in sessions))

    def test_probe_rejects_timeout_exit_failure_and_nonexact_output(self):
        valid = json.dumps(bundle.RUNTIME_PROBE_RESULT, separators=(",", ":")) + "\n"
        failures = [subprocess.TimeoutExpired("helper", 60), subprocess.CalledProcessError(69, "helper")]
        with patch.object(bundle.platform, "system", return_value="Darwin"):
            for error in failures:
                with self.subTest(error=type(error).__name__), patch.object(bundle.subprocess, "run", side_effect=error):
                    with self.assertRaises(type(error)):
                        bundle.probe_packaged_runtime(self.contents)
            for output in ("", "ready\n", valid + "extra\n", "startup\n" + valid, valid.replace("true", "1")):
                with self.subTest(output=output), patch.object(bundle.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output, "")):
                    with self.assertRaisesRegex(ValueError, "exact success"):
                        bundle.probe_packaged_runtime(self.contents)

    def test_build_writes_manifest_only_after_real_probe_stage_succeeds(self):
        # Exercise the actual Python assembly function; CMake/Mach-O operations
        # are tool doubles. A failed runtime stage must precede all success
        # metadata, not merely be checked after an AirPlay manifest was written.
        beta = self.root / "beta"
        receiver = beta / "Receiver"
        receiver.mkdir(parents=True)
        (receiver / "CMakeLists.txt").write_text("# synthetic build source\n")
        sdk_path = self.root / "sdk"
        resources = self.contents / "Resources/AirPlay"
        shutil.copytree(resources, sdk_path / "Resources/AirPlay")
        shutil.rmtree(resources)
        components = {component["name"]: component for component in self.provenance["components"]}
        sdk = SimpleNamespace(path=sdk_path, roots=[], components=components,
                              initial_hashes={"sdk.json": "a" * 64}, unchanged=lambda: None)

        def command(arguments, **kwargs):
            if arguments[:2] == ["cmake", "--build"]:
                image(Path(arguments[2]) / "magnolie-airplay-receiver", [SYSTEM])
            return subprocess.CompletedProcess(arguments, 0)

        def version(arguments, **kwargs):
            module = arguments[-1]
            name = {"gstreamer-1.0": "gstreamer", "openssl": "openssl", "libplist-2.0": "libplist"}[module]
            return components[name]["version"] + "\n"

        with ExitStack() as stack:
            stack.enter_context(patch.object(bundle.platform, "system", return_value="Darwin"))
            stack.enter_context(patch.object(bundle.shutil, "which", return_value="synthetic-tool"))
            stack.enter_context(patch.object(bundle, "SDK", return_value=sdk))
            stack.enter_context(patch.object(bundle, "verify_receiver_source"))
            stack.enter_context(patch.object(bundle, "sdk_environment", return_value={}))
            stack.enter_context(patch.object(bundle, "prepare_pkgconfig", return_value={}))
            stack.enter_context(patch.object(bundle, "check_pkgconfig_paths"))
            stack.enter_context(patch.object(bundle.subprocess, "run", side_effect=command))
            stack.enter_context(patch.object(bundle.subprocess, "check_output", side_effect=version))
            stack.enter_context(patch.object(bundle, "copy_closure", return_value=self.binaries))
            runtime = stack.enter_context(patch.object(bundle, "probe_packaged_runtime", side_effect=ValueError("codec unavailable")))
            with self.assertRaisesRegex(ValueError, "codec unavailable"):
                bundle.build_airplay_bundle(beta, self.app, sdk_path, "arm64")
            self.assertFalse(resources.exists())
            self.assertEqual(runtime.call_args.args, (self.contents,))
            runtime.side_effect = None
            runtime.return_value = dict(bundle.RUNTIME_PROBE_RESULT)
            manifest = bundle.build_airplay_bundle(beta, self.app, sdk_path, "arm64")
        self.assertTrue(manifest["runtimeProbeVerified"])
        self.assertFalse(manifest["nativeDeviceValidated"])
        self.assertEqual(json.loads((resources / "provenance.json").read_text())["runtimeProbe"], bundle.RUNTIME_PROBE_RESULT)
        self.assertEqual(bundle.sha256(resources / "provenance.json"), manifest["provenanceSHA256"])
        self.assertEqual(self.check(), manifest)


@unittest.skipUnless(shutil.which("c++"), "No existing C++ compiler")
class CompiledEntryPointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name).resolve()
        include = cls.root / "gst"
        include.mkdir()
        (include / "gst.h").write_text('''#pragma once
typedef struct FixtureFactory { int unused; } GstElementFactory;
typedef GstElementFactory GstPluginFeature;
#define GST_PLUGIN_FEATURE(p) (p)
GstElementFactory *gst_element_factory_find(const char *);
GstPluginFeature *gst_plugin_feature_load(GstPluginFeature *);
void gst_object_unref(void *);
void gst_deinit();
''')
        stub = cls.root / "stub.cpp"
        stub.write_text('''#include <cstdlib>
#include <cstring>
#include <cstdio>
#include <gst/gst.h>
extern "C" bool gstreamer_init() { return std::getenv("FAIL_CODECS") == nullptr; }
static GstElementFactory factory;
GstElementFactory *gst_element_factory_find(const char *name) {
    if (std::getenv("FAIL_AUDIO") && !std::strcmp(name, "osxaudiosink")) return nullptr;
    if (std::getenv("FAIL_VIDEO") && (!std::strcmp(name, "glimagesink") || !std::strcmp(name, "osxvideosink"))) return nullptr;
    if (std::getenv("ONLY_OSX_VIDEO") && !std::strcmp(name, "glimagesink")) return nullptr;
    return &factory;
}
GstPluginFeature *gst_plugin_feature_load(GstPluginFeature *p) {
    return std::getenv("FAIL_LOAD") ? nullptr : p;
}
void gst_object_unref(void *) {}
void gst_deinit() {}
int magnolie_receiver_main(int argc, char *argv[]) {
    std::printf("normal receiver entry argc=%d last=%s\\n", argc, argv[argc - 1]);
    return 17;
}
''')
        cls.executable = cls.root / "wrapper"
        source = Path(__file__).resolve().parents[1] / "Receiver/receiver_main.cpp"
        subprocess.run([shutil.which("c++"), "-std=c++11", "-Wall", "-Wextra", "-Werror", "-I", str(cls.root), str(source), str(stub), "-o", str(cls.executable)],
                       check=True, timeout=30, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def invoke(self, arguments, **environment):
        return subprocess.run([str(self.executable), *arguments], env=environment,
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)

    def test_probe_runs_without_ipc_and_never_enters_receiver(self):
        result = self.invoke([bundle.RUNTIME_PROBE_ARGUMENT])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, json.dumps(bundle.RUNTIME_PROBE_RESULT, separators=(",", ":")) + "\n")

    def test_normal_receiver_arguments_are_preserved(self):
        result = self.invoke(["-rc", "fixture.conf"])
        self.assertEqual(result.returncode, 17)
        self.assertEqual(result.stdout, "normal receiver entry argc=3 last=fixture.conf\n")

    def test_extra_probe_arguments_never_start_receiver(self):
        for args in ([bundle.RUNTIME_PROBE_ARGUMENT, "-pin"], ["-pin", bundle.RUNTIME_PROBE_ARGUMENT],
                     [bundle.RUNTIME_PROBE_ARGUMENT, bundle.RUNTIME_PROBE_ARGUMENT]):
            with self.subTest(args=args):
                result = self.invoke(args)
                self.assertEqual(result.returncode, 64)
                self.assertEqual(result.stdout, "")

    def test_missing_codec_output_or_unloadable_plugin_fails(self):
        for failure in ("FAIL_CODECS", "FAIL_AUDIO", "FAIL_VIDEO", "FAIL_LOAD"):
            with self.subTest(failure=failure):
                result = self.invoke([bundle.RUNTIME_PROBE_ARGUMENT], **{failure: "1"})
                self.assertEqual(result.returncode, 69)
                self.assertEqual(json.loads(result.stdout)["error"], "media_runtime")
                self.assertNotIn("normal receiver", result.stdout)

    def test_osx_video_sink_is_a_valid_fallback(self):
        result = self.invoke([bundle.RUNTIME_PROBE_ARGUMENT], ONLY_OSX_VIDEO="1")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), bundle.RUNTIME_PROBE_RESULT)


if __name__ == "__main__":
    unittest.main()
