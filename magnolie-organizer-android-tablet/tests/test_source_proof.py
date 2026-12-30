#!/usr/bin/env python3
"""Real-Git regression tests for the tablet checkout/projection boundary (#790)."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tablet_source_proof", ROOT / "tools/source-proof.py")
proof = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proof)


class SourceProofTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="tablet-source-proof-test-")
        self.addCleanup(self.temporary.cleanup)
        self.repo = Path(self.temporary.name)
        self.git("init", "-q")
        fixtures = {name: ("fixture " + name + "\n") for name in proof.REQUIRED}
        fixtures.update({
            ".gitignore": proof.TABLET + "/app/build/\n" + proof.TABLET + "/artifacts/\n"
                          + "magnolie-organizer/web/i18n/\n**/ignored.kt\n",
            "magnolie-organizer/po/LINGUAS": "de\n",
            "magnolie-organizer/po/de.po": "committed catalog input\n",
            "magnolie-organizer/werkzeuge/po_zu_js.py":
                "import pathlib,sys\npathlib.Path(sys.argv[3]).write_text("
                "sys.argv[1]+':'+pathlib.Path(sys.argv[2]).read_text())\n",
        })
        for name, text in fixtures.items():
            self.write(name, text)
        self.commit()
        self.old = self.git("rev-parse", "HEAD").strip()
        self.write("magnolie-organizer/web/anwendung.js", "current desktop, not the old release\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), "-c", "user.name=Tablet source test",
             "-c", "user.email=tablet-source-test@example.invalid", *args],
            stderr=subprocess.PIPE, text=True)

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "isolated provenance fixture")

    def projection(self, *, catalog=False):
        inputs = {}
        for name in proof.REQUIRED:
            inputs[name] = proof.digest((self.repo / name).read_bytes())
        if catalog:
            name = "magnolie-organizer/web/i18n/de.js"
            generated = self.write(name, "de:committed catalog input\n")
            inputs[name] = proof.digest(generated.read_bytes())
        output_name = "assets/web/app.js"
        projection_root = self.repo / proof.TABLET / "app/build/generated/projection"
        output = projection_root / output_name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"generated projection output")
        value = dict(sourceHash=proof.digest(proof.encoded(inputs)), inputs=inputs,
                     outputs={output_name: proof.digest(output.read_bytes())})
        manifest = projection_root / "assets/projection.json"
        manifest.write_text(json.dumps(value))
        return manifest

    def candidate(self, manifest):
        source = proof.read_json(manifest)
        directory = self.repo / proof.TABLET / "artifacts"
        directory.mkdir(exist_ok=True)
        # Synthetic bytes exercise provenance binding; the real APK verifier
        # remains a separate mandatory stage in the product build.
        app = directory / "app.apk"
        test = directory / "test.apk"
        app.write_bytes(b"synthetic app verifier fixture")
        test.write_bytes(b"synthetic instrumentation verifier fixture")
        value = dict(name=app.name, sha256=proof.digest(app.read_bytes()),
                     testApk=test.name, testApkSha256=proof.digest(test.read_bytes()),
                     sourceHash=source["sourceHash"], stale=False,
                     apkAssetsVerified=True, instrumentationTestOnly=True)
        candidate = directory / "candidate.json"
        candidate.write_text(json.dumps(value))
        return candidate

    def test_clean_current_checkout_and_projection_bind(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        result = proof.bind(self.repo, before, manifest, self.candidate(manifest))
        self.assertEqual(result["portCommit"], self.head)
        self.assertEqual(result["desktopCommit"], self.head)
        self.assertFalse(result["nativeAcceptance"])
        self.assertFalse(result["productionRelease"])
        self.assertEqual(result["projectionSourceHash"], proof.read_json(manifest)["sourceHash"])

    def test_clean_commit_must_include_both_gradle_wrapper_files(self):
        names = ("magnolie-notes/gradlew", "magnolie-notes/gradle/wrapper/gradle-wrapper.jar")
        for name in names:
            self.write(name, "synthetic wrapper input\n")
        self.commit()
        complete = proof.snapshot(self.repo, self.git("rev-parse", "HEAD").strip())
        self.assertTrue(set(names) <= complete["inputs"].keys())
        for name in names:
            with self.subTest(name=name):
                self.git("rm", "--", name)
                self.commit()
                self.assertEqual(self.git("status", "--porcelain"), "")
                with self.assertRaisesRegex(ValueError, "missing from Git: " + re.escape(name)):
                    proof.snapshot(self.repo, self.git("rev-parse", "HEAD").strip())
                self.write(name, "synthetic wrapper input\n")
                self.commit()

    def test_linux_handbook_version_sources_cannot_change_after_checkout(self):
        names = ("magnolie-handbuch/bin/magnolie-handbuch", "magnolie-handbuch/debian/changelog")
        for name in names:
            with self.subTest(name=name):
                path = self.repo / name
                original = path.read_text()
                path.write_text("changed version input\n")
                try:
                    with self.assertRaisesRegex(ValueError, "Tracked tablet build inputs differ"):
                        proof.snapshot(self.repo, self.head)
                finally:
                    path.write_text(original)

    def test_committed_tablet_additions_bind_without_historical_git_objects(self):
        additions = ("web/system-import.js", "web/system-import-i18n.json",
                     "tests/system-import.test.cjs")
        for name in additions:
            self.write(proof.TABLET + "/" + name, "new committed tablet input\n")
        self.commit()
        with tempfile.TemporaryDirectory(prefix="tablet-source-shallow-test-") as temporary:
            clone = Path(temporary) / "checkout"
            subprocess.check_call(["git", "clone", "--quiet", "--no-tags", "--depth=1",
                                   self.repo.as_uri(), str(clone)])
            self.repo = clone
            self.head = self.git("rev-parse", "HEAD").strip()
            self.assertEqual(self.git("rev-parse", "--is-shallow-repository").strip(), "true")
            with self.assertRaises(subprocess.CalledProcessError):
                self.git("cat-file", "-e", self.old)
            before = proof.snapshot(self.repo, self.head)
            manifest = self.projection(catalog=True)
            value = proof.read_json(manifest)
            for name in additions:
                source = proof.TABLET + "/" + name
                value["inputs"][source] = proof.digest((self.repo / source).read_bytes())
                self.assertIn(source, before["inputs"])
            value["sourceHash"] = proof.digest(proof.encoded(value["inputs"]))
            manifest.write_text(json.dumps(value))
            result = proof.bind(self.repo, before, manifest)
            self.assertEqual(result["projectionSourceHash"], value["sourceHash"])

    def test_clean_old_expected_commit_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected current commit"):
            proof.snapshot(self.repo, self.old)

    def test_restoring_published_desktop_bytes_is_rejected(self):
        self.git("restore", "--source=" + self.old, "--", "magnolie-organizer/web/anwendung.js")
        with self.assertRaisesRegex(ValueError, "differ from the checkout"):
            proof.snapshot(self.repo, self.head)

    def test_staged_source_edit_is_rejected(self):
        self.write("magnolie-organizer/web/anwendung.js", "uncommitted source")
        self.git("add", "magnolie-organizer/web/anwendung.js")
        with self.assertRaisesRegex(ValueError, "differ from the checkout"):
            proof.snapshot(self.repo, self.head)

    def test_untracked_native_source_is_rejected(self):
        self.write(proof.TABLET + "/app/src/main/java/Unexpected.kt", "class Unexpected")
        with self.assertRaisesRegex(ValueError, "Uncommitted"):
            proof.snapshot(self.repo, self.head)

    def test_a_new_commit_invalidates_an_earlier_capture(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        self.write("magnolie-organizer/web/anwendung.js", "new commit")
        self.commit()
        with self.assertRaisesRegex(ValueError, "expected current commit"):
            proof.bind(self.repo, before, manifest)

    def test_projection_from_older_input_is_rejected(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        value = proof.read_json(manifest)
        value["inputs"]["magnolie-organizer/web/anwendung.js"] = proof.digest(b"old source")
        value["sourceHash"] = proof.digest(proof.encoded(value["inputs"]))
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "changed source bytes"):
            proof.bind(self.repo, before, manifest)

    def test_edited_projection_output_is_rejected(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        (manifest.parent / "web/app.js").write_bytes(b"different output")
        with self.assertRaisesRegex(ValueError, "projection changed"):
            proof.bind(self.repo, before, manifest)

    def test_ignored_source_cannot_be_smuggled_through_projection(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        name = proof.TABLET + "/app/src/main/java/ignored.kt"
        self.write(name, "class IgnoredSource")
        value = proof.read_json(manifest)
        value["inputs"][name] = proof.digest((self.repo / name).read_bytes())
        value["sourceHash"] = proof.digest(proof.encoded(value["inputs"]))
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "not a generated catalog"):
            proof.bind(self.repo, before, manifest)

    def test_generated_catalog_is_reproduced_from_committed_input(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection(catalog=True)
        self.assertTrue(proof.bind(self.repo, before, manifest)["generatedCatalogsVerified"])

    def test_forged_generated_catalog_is_rejected(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection(catalog=True)
        name = "magnolie-organizer/web/i18n/de.js"
        self.write(name, "catalog from an older source")
        value = proof.read_json(manifest)
        value["inputs"][name] = proof.digest((self.repo / name).read_bytes())
        value["sourceHash"] = proof.digest(proof.encoded(value["inputs"]))
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "not from the current PO"):
            proof.bind(self.repo, before, manifest)

    def test_symlink_output_is_rejected(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        output = manifest.parent / "web/app.js"
        other = output.with_name("other.js")
        output.rename(other)
        output.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            proof.bind(self.repo, before, manifest)

    def test_stale_candidate_is_rejected(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        candidate = self.candidate(manifest)
        value = proof.read_json(candidate)
        value["sourceHash"] = "0" * 64
        candidate.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "current projection"):
            proof.bind(self.repo, before, manifest, candidate)

    def test_changed_apk_bytes_are_rejected(self):
        before = proof.snapshot(self.repo, self.head)
        manifest = self.projection()
        candidate = self.candidate(manifest)
        (candidate.parent / "app.apk").write_bytes(b"replaced candidate bytes")
        with self.assertRaisesRegex(ValueError, "Candidate bytes changed"):
            proof.bind(self.repo, before, manifest, candidate)

    def test_duplicate_json_keys_are_rejected(self):
        path = self.write(proof.TABLET + "/artifacts/duplicate.json", '{"sourceHash":"old","sourceHash":"new"}')
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            proof.read_json(path)


class BuildWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = (ROOT.parent / ".github/workflows/ports-2.0.30.yml").read_text()
        cls.macos, cls.tablet = cls.workflow.split("\n  tablet:", 1)
        cls.steps = dict(re.findall(r"^      - name: ([^\n]+)\n(.*?)(?=^      - |\Z)",
                                    cls.tablet, re.M | re.S))

    @staticmethod
    def expression(value, context):
        # Exercise the actual workflow's boolean/string selection expressions.
        # This deliberately supports only their small AST subset, not Actions execution.
        value = value.strip().removeprefix("${{").removesuffix("}}").strip()
        value = re.sub(r"\b(?:inputs\.(?:target|component)|matrix\.suite|github\.event_name|steps\.tablet_build\.outcome)\b",
                       lambda match: repr(context[match[0]]), value)
        value = value.replace("&&", " and ").replace("||", " or ")
        value = re.sub(r"!(?!=)", " not ", value).strip()
        tree = ast.parse(value, mode="eval")
        functions = {"fromJSON": json.loads, "format": str.format, "always": lambda: True,
                     "cancelled": lambda: context.get("cancelled", False)}
        allowed = (ast.Expression, ast.Constant, ast.Call, ast.Name, ast.Load,
                   ast.BoolOp, ast.And, ast.Or, ast.Compare, ast.Eq, ast.NotEq, ast.UnaryOp, ast.Not)
        for node in ast.walk(tree):
            if not isinstance(node, allowed) or isinstance(node, ast.Name) and node.id not in functions:
                raise AssertionError("Unsupported workflow selection expression")
        return eval(compile(tree, "workflow-selection", "eval"), {"__builtins__": {}, **functions})

    def step_enabled(self, name, context):
        condition = re.search(r"^        if: (.+)$", self.steps[name], re.M)
        return self.expression(condition[1], context) if condition else True

    def test_dispatch_matrix_preserves_all_existing_targets(self):
        options = re.search(r"^        options: \[([^\]]+)\]$", self.workflow, re.M)[1].split(", ")
        self.assertEqual(options, ["all", "macos", "macos-dmg", "tablet", "tablet-aosp", "tablet-components",
                                   "tablet-api26-components", "tablet-timezone-interop", "tablet-build-only",
                                   "tablet-system-records", "tablet-lockscreen-notifications"])
        self.assertIn("        default: all\n", self.workflow)
        matrix = re.search(r"^        suite: (.+)$", self.tablet, re.M)[1]
        macos_if = re.search(r"^    if: (.+)$", self.macos, re.M)[1]
        tablet_if = re.search(r"^    if: (.+)$", self.tablet, re.M)[1]
        api = re.search(r"^      TABLET_RUNTIME_API: (.+)$", self.tablet, re.M)[1]
        image = re.search(r"^      TABLET_SYSTEM_IMAGE: (.+)$", self.tablet, re.M)[1]
        for target in ["", *options]:
            for component in ("all", "services", "files", "domains"):
                with self.subTest(target=target, component=component):
                    context = {"inputs.target": target, "inputs.component": component,
                               "github.event_name": "workflow_dispatch" if target else "push"}
                    expected = ["build"] if target == "tablet-build-only" else ["timezone"] if target == "tablet-timezone-interop" else ["ui"]
                    if target == "tablet-system-records":
                        expected = ["system-records"]
                    if target == "tablet-lockscreen-notifications":
                        expected = ["lockscreen-notifications"]
                    if target in ("tablet-components", "tablet-api26-components"):
                        expected = ["services", "files", "domains"] if component == "all" else [component]
                    self.assertEqual(self.expression(matrix, context), expected)
                    self.assertEqual(self.expression(macos_if, context), target in ("", "all", "macos", "macos-dmg"))
                    self.assertEqual(self.expression(tablet_if, context), target not in ("macos", "macos-dmg"))
                    self.assertEqual(self.expression(api, context), "26" if target == "tablet-api26-components" else
                                     "35" if target == "tablet-lockscreen-notifications" else "34")
                    self.assertEqual(self.expression(image, context), "default" if target == "tablet-aosp" else "google_apis")

    def test_build_only_retains_full_gate_and_skips_every_native_step(self):
        build = "Build and verify debug APKs within the original locks and resource limits"
        for command in ("bash tools/build-beta.sh --readiness", "bash tools/build-beta.sh --online",
                        "python3 -B tools/source-proof.py bind", "--candidate artifacts/candidate.json"):
            self.assertIn(command, self.steps[build])
        runtime_steps = {name for name, body in self.steps.items()
                         if any(token in body for token in ("/dev/kvm", "system-images;", "tools/native-checks.py", "artifacts/native-evidence"))}
        self.assertEqual(len(runtime_steps), 9)
        for outcome in ("success", "failure"):
            for cancelled in (False, True):
                context = {"matrix.suite": "build", "steps.tablet_build.outcome": outcome, "cancelled": cancelled}
                for name in runtime_steps:
                    with self.subTest(step=name, outcome=outcome, cancelled=cancelled):
                        self.assertFalse(self.step_enabled(name, context))
        context = {"matrix.suite": "build", "steps.tablet_build.outcome": "success"}
        self.assertTrue(self.step_enabled(build, context))
        self.assertTrue(self.step_enabled("Preserve build diagnostics even when a gate fails", context))
        prepare = "Prepare the official Android runtime image"
        collect = "Collect synthetic native evidence"
        native = {suite: next(name for name, body in self.steps.items() if "--suite " + suite + " " in body)
                  for suite in ("ui", "services", "files", "domains", "timezone", "system-records", "lockscreen-notifications")}
        for suite in native:
            context = {"matrix.suite": suite, "steps.tablet_build.outcome": "success"}
            expected = {prepare, collect, native[suite]}
            if suite == "ui":
                expected.update((native["services"], native["files"]))
            with self.subTest(existing_suite=suite):
                self.assertEqual({name for name in runtime_steps if self.step_enabled(name, context)}, expected)

    def test_build_only_receipt_and_artifact_do_not_claim_native_acceptance(self):
        build = self.steps["Build and verify debug APKs within the original locks and resource limits"]
        script = textwrap.dedent(re.search(r"          python3 - <<'PY'\n(.*?)\n          PY(?:\n|$)", build, re.S)[1])
        for suite, image in (("build", "google_apis"), ("build", "default"), ("ui", "google_apis"),
                             ("ui", "default"), ("services", "google_apis"), ("timezone", "google_apis"),
                             ("system-records", "google_apis"), ("lockscreen-notifications", "google_apis")):
            api = 35 if suite == "lockscreen-notifications" else 34
            with self.subTest(suite=suite, image=image), patch.dict(os.environ, {
                "TABLET_COMPONENT_SUITE": suite, "TABLET_SYSTEM_IMAGE": image,
                "TABLET_RUNTIME_API": str(api), "DESKTOP_COMMIT": "historical-reference"}, clear=True), \
                 patch("pathlib.Path") as path, patch("builtins.print"):
                path.return_value.read_text.return_value = json.dumps({"nativeAcceptance": False, "productionRelease": False})
                exec(compile(script, "workflow-proof-metadata", "exec"), {})
                result = json.loads(path.return_value.write_text.call_args.args[0])
                self.assertEqual(result["buildOnly"], suite == "build")
                self.assertFalse(result["nativeAcceptance"])
                self.assertFalse(result["productionRelease"])
                self.assertFalse(result["googleAcceptance"])
                self.assertEqual(result["runtimeApi"], None if suite == "build" else api)
                self.assertEqual(result["systemImage"], None if suite == "build" else image)
                self.assertEqual(result["componentSuite"], None if suite == "build" else suite)
                self.assertEqual(result["componentOnly"], suite not in ("ui", "build"))
                self.assertEqual(result["systemProviderOnly"], suite == "system-records")
                self.assertEqual(result["debugLockscreenOnly"], suite == "lockscreen-notifications")
                self.assertEqual(result["diagnosticComparison"], suite != "build" and image == "default")
        artifact = self.steps["Preserve build diagnostics even when a gate fails"]
        expression = re.search(r"\$\{\{(.*?)\}\}", artifact)[1]
        self.assertEqual(self.expression(expression, {"inputs.target": "tablet-build-only", "matrix.suite": "build"}),
                         "build-only-no-native-acceptance")

    def test_system_records_is_explicit_api34_provider_only_with_original_limits(self):
        target = {"inputs.target": "tablet-system-records", "matrix.suite": "system-records"}
        api = re.search(r"^      TABLET_RUNTIME_API: (.+)$", self.tablet, re.M)[1]
        image = re.search(r"^      TABLET_SYSTEM_IMAGE: (.+)$", self.tablet, re.M)[1]
        self.assertEqual(self.expression(api, target), "34")
        self.assertEqual(self.expression(image, target), "google_apis")
        name = "Verify local Android contacts and calendar providers in an isolated API34 session"
        step = self.steps[name]
        for suite in ("build", "ui", "services", "files", "domains", "timezone", "system-records", "lockscreen-notifications"):
            for outcome in ("success", "failure"):
                for cancelled in (False, True):
                    context = {"matrix.suite": suite, "steps.tablet_build.outcome": outcome, "cancelled": cancelled}
                    self.assertEqual(self.step_enabled(name, context), suite == "system-records" and outcome == "success" and not cancelled)
        for required in ("systemd-run --user --wait --pipe --collect", "MemoryMax=6G", "MemorySwapMax=0",
                         "CPUQuota=200%", "RuntimeMaxSec=620", "TimeoutStopSec=10", "KillMode=control-group",
                         "UMask=0077", "--main-slot-granted --suite system-records", "34:google_apis"):
            self.assertIn(required, step)
        artifact = re.search(r"\$\{\{(.*?)\}\}", self.steps["Preserve build diagnostics even when a gate fails"])[1]
        self.assertEqual(self.expression(artifact, target), "system-records-API34-provider-only")

    def test_system_records_suite_preserves_other_suites_and_requires_owner_before_side_effects(self):
        spec = importlib.util.spec_from_file_location("system_records_native_checks", ROOT / "tools/native-checks.py")
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        self.assertEqual(native.SUITES, {
            "ui": ["basics", "restart", "layout", "time"],
            "navigation": ["basics", "navigation"],
            "services": ["services"],
            "files": ["calendar-files", "calendar-detached-files", "calendar-detached-files-repeat", "calendar-detached-files-reimport"],
            "calendar-watermarks": ["calendar-watermarks"],
            "calendar-occurrence-reopen": ["calendar-occurrence-save", "calendar-occurrence-reopen"],
            "calendar-metadata-reopen": ["calendar-metadata-save", "calendar-metadata-reopen"],
            "calendar-pair-repair": ["calendar-pair-repair"],
            "calendar-same-uid-repair": ["calendar-same-uid-repair-save", "calendar-same-uid-repair-reopen"],
            "contact-merge": ["contact-merge-save", "contact-merge-reopen"],
            "contact-trash": ["contact-trash-save", "contact-trash-restore", "contact-trash-reopen"],
            "contact-photo": ["contact-photo-save", "contact-photo-reopen"],
            "contact-photo-draft": ["contact-photo-draft-save", "contact-photo-draft-reopen"],
            "contact-photo-choice": ["contact-photo-choice-save", "contact-photo-choice-reopen"],
            "domains": ["domains"],
            "timezone": ["timezone-interop"],
            "system-records": ["system-records"],
            "system-cancel": ["system-cancel"],
            "permissions": ["permissions", "permissions-revoked"],
            "permissions-active": ["permissions", "permissions-revoked"],
            "storage": ["basics", "saf", "fault", "print"],
            "restore-restart": ["basics", "saf", "saf-restart", "fault", "fault-restart"],
            "handbook": ["handbook"],
            "print": ["basics", "print"],
            "print-domains": ["print-contacts", "print-tasks", "print-calendar"],
            "print-lifecycle": ["print-lifecycle"],
            "print-saf-readback": ["print-saf-readback"],
            "print-renderer-loss": ["print-renderer-loss"],
            "print-late-finish": ["print-late-finish"],
            "print-planner": ["print-anniversaries", "print-planner-month"],
            "notifications": ["notifications"],
            "absolute-notifications": ["absolute-notifications"],
            "lockscreen-notifications": ["lockscreen-notifications"],
        })
        self.assertIn("system-records", native.session.STAGES)
        self.assertIn("handbook", native.session.COLD_START_STAGES)
        # Like the existing services stage this probe starts no Activity and issues no input.
        self.assertNotIn("system-records", native.session.COLD_START_STAGES)
        with patch.object(native.session, "pin_two_cpus") as pin, \
             patch.object(native.session, "locks") as locks, patch.object(native.session.subprocess, "Popen") as process:
            with self.assertRaisesRegex(SystemExit, "grant the sole slot"):
                native.main(["--suite", "system-records"])
            with self.assertRaisesRegex(SystemExit, "grant the sole slot"):
                native.main(["--suite", "system-cancel"])
            with self.assertRaisesRegex(SystemExit, "grant the sole slot"):
                native.main(["--suite", "restore-restart"])
            for api, image in ((26, "google_apis"), (35, "google_apis"), (34, "default")):
                with self.subTest(api=api, image=image), self.assertRaisesRegex(SystemExit, "explicit API34"):
                    native.main(["--main-slot-granted", "--suite", "system-records", "--api", str(api), "--image", image])
                with self.subTest(api=api, image=image), self.assertRaisesRegex(SystemExit, "explicit API34"):
                    native.main(["--main-slot-granted", "--suite", "system-cancel", "--api", str(api), "--image", image])
                with self.subTest(api=api, image=image), self.assertRaisesRegex(SystemExit, "explicit API34"):
                    native.main(["--main-slot-granted", "--suite", "restore-restart", "--api", str(api), "--image", image])
            pin.assert_not_called()
            locks.assert_not_called()
            process.assert_not_called()

    def test_lockscreen_dispatch_is_isolated_debug_evidence_with_original_limits(self):
        target = {"inputs.target": "tablet-lockscreen-notifications", "matrix.suite": "lockscreen-notifications"}
        job_name = re.search(r"^    name: (.+)$", self.tablet, re.M)[1]
        self.assertEqual(self.expression(job_name, target), "tablet-lockscreen-notifications-API35-debug-only")
        name = "Verify reminder privacy on the API35 debug lock screen"
        self.assertIn("        working-directory: magnolie-organizer-android-tablet", self.steps[name].splitlines())
        for suite in ("build", "ui", "services", "files", "domains", "timezone", "system-records", "lockscreen-notifications"):
            for outcome in ("success", "failure"):
                for cancelled in (False, True):
                    context = {"matrix.suite": suite, "steps.tablet_build.outcome": outcome, "cancelled": cancelled}
                    with self.subTest(suite=suite, outcome=outcome, cancelled=cancelled):
                        self.assertEqual(self.step_enabled(name, context),
                                         suite == "lockscreen-notifications" and outcome == "success" and not cancelled)
        for required in ("systemd-run --user --wait --pipe --collect", "MemoryMax=6G", "MemorySwapMax=0",
                         "CPUQuota=200%", "RuntimeMaxSec=620", "TimeoutStopSec=10", "KillMode=control-group",
                         "UMask=0077", "--main-slot-granted --suite lockscreen-notifications", "35:google_apis"):
            self.assertIn(required, self.steps[name])
        artifact = re.search(r"\$\{\{(.*?)\}\}", self.steps["Preserve build diagnostics even when a gate fails"])[1]
        self.assertEqual(self.expression(artifact, target), "lockscreen-notifications-API35-debug-only")

    def test_lockscreen_workflow_collects_only_the_designated_receipt(self):
        body = self.steps["Collect synthetic native evidence"].split("python3 - <<'PY'\n", 1)[1]
        script = textwrap.dedent(body.rsplit("\n          PY", 1)[0])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runs = root / ".local/share/magnolie-testing/tablet-beta"
            for name in ("completed", "interrupted"):
                evidence = runs / name / "evidence"
                (evidence / "lockscreen").mkdir(parents=True)
                (evidence / "raw-ui.json").write_text("private fixture text")
                (evidence / "lockscreen/raw-screen.png").write_bytes(b"raw picture")
            receipt = runs / "completed/evidence/lockscreen/lockscreen-notifications.json"
            receipt.write_text('{"passed":false}\n')
            subprocess.run(
                ["python3", "-B", "-c", script], cwd=root, check=True,
                env=dict(os.environ, HOME=temporary, TABLET_COMPONENT_SUITE="lockscreen-notifications"),
            )
            target = root / ROOT.name / "artifacts/native-evidence"
            self.assertEqual([path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file()],
                             ["completed/lockscreen-notifications.json"])
            self.assertEqual((target / "completed/lockscreen-notifications.json").read_bytes(), receipt.read_bytes())

    def test_lockscreen_suite_rejects_missing_slot_or_wrong_runtime_before_host_side_effects(self):
        spec = importlib.util.spec_from_file_location("lockscreen_native_checks", ROOT / "tools/native-checks.py")
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        self.assertEqual(native.SUITES["lockscreen-notifications"], ["lockscreen-notifications"])
        self.assertIn("lockscreen-notifications", native.session.STAGES)
        self.assertIn("lockscreen-notifications", native.session.COLD_START_STAGES)
        self.assertEqual(native.session.TEST, 120)
        with patch.object(native.session, "pin_two_cpus") as pin, \
             patch.object(native.session, "locks") as locks, patch.object(native.session.subprocess, "Popen") as process, \
             patch.object(native.os, "chdir") as chdir:
            with self.assertRaisesRegex(SystemExit, "grant the sole slot"):
                native.main(["--suite", "lockscreen-notifications", "--api", "35"])
            for api, image in ((26, "google_apis"), (34, "google_apis"), (26, "default"),
                               (34, "default"), (35, "default")):
                with self.subTest(api=api, image=image), self.assertRaisesRegex(SystemExit, "explicit API35"):
                    native.main(["--main-slot-granted", "--suite", "lockscreen-notifications", "--api", str(api), "--image", image])
            for effect in (pin, locks, process, chdir):
                effect.assert_not_called()
            # The accepted runtime enters the same bounded host path; no SDK is invoked here.
            pin.side_effect = RuntimeError("reached the resource-limit path")
            with self.assertRaisesRegex(RuntimeError, "resource-limit path"):
                native.main(["--main-slot-granted", "--suite", "lockscreen-notifications", "--api", "35"])
            pin.assert_called_once_with()
            locks.assert_not_called()
            process.assert_not_called()

    def test_tablet_uses_current_checkout_but_keeps_historical_oracle(self):
        workflow = (ROOT.parent / ".github/workflows/ports-2.0.30.yml").read_text()
        _, tablet = workflow.split("\n  tablet:", 1)
        self.assertNotIn("git restore", tablet)
        self.assertIn("source-proof.py capture", tablet)
        self.assertIn('--expected-commit "$GITHUB_SHA"', tablet)
        self.assertIn("source-proof.py bind", tablet)
        self.assertIn("referenceDesktopCommit", tablet)
        self.assertIn("po_zu_js.py", tablet)
        self.assertIn("RuntimeMaxSec=890", (ROOT / "tools/build-beta.sh").read_text())
        self.assertIn("MemoryMax=6G", tablet)

    def test_shared_wrapper_toolchain_uses_current_repository_plugin_versions(self):
        catalog = (ROOT.parent / "magnolie-notes/gradle/libs.versions.toml").read_text()
        versions = {name: re.search(r'^' + name + r' = "([^"]+)"$', catalog, re.M).group(1)
                    for name in ("agp", "kotlin")}
        build = (ROOT / "build.gradle.kts").read_text()
        self.assertIn('version "' + versions["agp"] + '"', build)
        self.assertIn('kotlin-gradle-plugin:' + versions["kotlin"], build)
        self.assertNotIn('id("org.jetbrains.kotlin.android")', build)
        gate = (ROOT / "tools/offline-checks.py").read_text()
        self.assertIn("magnolie-notes/gradlew", gate)

    def test_public_reminder_and_error_use_the_installed_app_label(self):
        manifest = (ROOT / "app/src/release/AndroidManifest.xml").read_text()
        self.assertIn('android:label="Magnolie Organizer Android Tablet ${tabletReleaseVersionName}"', manifest)
        receiver = (ROOT / "app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/ReminderReceiver.kt").read_text()
        title = ".setContentTitle(context.applicationInfo.loadLabel(context.packageManager))"
        public_reminder = receiver.split(".setPublicVersion(", 1)[1].split(".build()", 1)[0]
        error_notification = receiver.split("manager.notify(0,", 1)[1]
        self.assertIn(title, public_reminder)
        self.assertIn(title, error_notification)
        self.assertNotIn('.setContentTitle("Magnolie Organizer Android Tablet Beta")', receiver)

    def test_portable_encrypted_backup_suggests_the_regular_tablet_filename(self):
        activity = (ROOT / "app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt").read_text()
        export = activity.split('"tablet_export" ->', 1)[1].split('"tablet_replace" ->', 1)[0]
        self.assertIn("Portable.seal(data.toString(),chars)", export)
        self.assertIn("Intent.ACTION_CREATE_DOCUMENT", export)
        self.assertEqual(re.findall(r'putExtra\(Intent\.EXTRA_TITLE,\s*"([^"]+)"\)', export),
                         ["Magnolie-Organizer-Android-Tablet-encrypted.json"])

    def test_sdk_preparation_keeps_minimum_and_behavior_target(self):
        app = (ROOT / "app/build.gradle.kts").read_text()
        self.assertIn("minSdk = 26", app)
        self.assertIn("targetSdk = 35", app)
        self.assertIn("release(37) { minorApiLevel = 2 }", app)
        self.assertIn('jvmToolchain(21)', app)
        self.assertIn("JvmTarget.JVM_17", app)
        self.assertNotIn('id("org.jetbrains.kotlin.android")', app)
        self.assertNotIn("kotlinOptions", app)
        self.assertIn("prepareSharedStorageSources", app)
        for name in ("DatenDateiKrypto.kt", "DateiDauerhaft.kt"):
            self.assertIn(name, app)
        self.assertNotIn('srcDir(rootProject.file("../magnolie-notes/app/src/main/java"))', app)


if __name__ == "__main__":
    unittest.main()
