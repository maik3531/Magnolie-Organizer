#!/usr/bin/env python3
"""Run the real Tablet HolidayService JUnit class without an Android SDK (Refs #860).

This temporary JVM project compiles whole, byte-identical product files, including
the real bounded transport. It neither builds an APK nor substitutes a service.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


TABLET = "Magnolie-Organizer-Android-Tablet-Beta"
PACKAGE = "io/gitlab/maik3531/magnolietabletbeta"
MAIN = f"{TABLET}/app/src/main/java/{PACKAGE}"
TEST = f"{TABLET}/app/src/test/java/{PACKAGE}"
SOURCES = [f"{MAIN}/{name}" for name in ("DAV.kt", "StandardBase64.kt", "HolidayService.kt", "OfficialHolidayCatalogData.kt")]
SOURCES += [f"{TEST}/HolidayServiceTest.kt"]
INPUTS = SOURCES + [f"{TABLET}/build.gradle.kts", f"{TABLET}/app/build.gradle.kts",
                   "magnolie-notes/gradlew", "magnolie-notes/gradle/wrapper/gradle-wrapper.jar",
                   "magnolie-notes/gradle/wrapper/gradle-wrapper.properties"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-commit")
    parser.add_argument("--prepare-only", action="store_true", help="Validate and render the runner; do not claim compiler/test execution")
    args = parser.parse_args()
    repo = args.repository.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    if args.expected_commit and head != args.expected_commit:
        raise SystemExit("Checkout differs from the requested verification commit")
    before = {name: sha((repo / name).read_bytes()) for name in INPUTS}
    for name in SOURCES:
        if re.search(r"^import android\.", (repo / name).read_text(), re.MULTILINE):
            raise SystemExit("The selected source now requires an Android API: " + name)
    top = (repo / TABLET / "build.gradle.kts").read_text()
    app = (repo / TABLET / "app/build.gradle.kts").read_text()
    if 'kotlin-gradle-plugin:2.4.21' not in top:
        raise SystemExit("Product Kotlin compiler version changed; review the runner")
    dependencies = ["com.squareup.okhttp3:okhttp:4.12.0", "org.threeten:threetenbp:1.7.5",
                    "junit:junit:4.13.2", "org.json:json:20240303"]
    if not all(value in app for value in dependencies):
        raise SystemExit("Product dependencies changed; review the runner")
    expected_tests = len(re.findall(r"@Test\s+fun\s+", (repo / SOURCES[-1]).read_text()))
    if expected_tests < 30:
        raise SystemExit("The holiday follow-up tests are missing")
    build = '''import java.security.MessageDigest

plugins { kotlin("jvm") version "2.4.21" }
repositories { mavenCentral() }
java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}
kotlin {
    jvmToolchain(21)
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}
dependencies {
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.threeten:threetenbp:1.7.5")
    implementation("org.json:json:20240303")
    testImplementation("junit:junit:4.13.2")
}
val verifyThreeTenRuntime = tasks.register("verifyThreeTenRuntime") {
    doLast {
        val jars = configurations.getByName("testRuntimeClasspath").resolvedConfiguration.resolvedArtifacts
            .filter { it.moduleVersion.id.group == "org.threeten" && it.moduleVersion.id.name == "threetenbp" }
        check(jars.size == 1 && jars.single().moduleVersion.id.version == "1.7.5")
        val hash = MessageDigest.getInstance("SHA-256").digest(jars.single().file.readBytes())
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        check(hash == "58c5593452f871ebf736dfda3bf8f3bc0de4e92cec61bc19c8ad81f9dfb70d72")
    }
}
tasks.withType<Test>().configureEach {
    workingDir = file(providers.gradleProperty("holidayFixtureRoot").get())
    dependsOn(verifyThreeTenRuntime)
    useJUnit()
    maxHeapSize = "512m"
    maxParallelForks = 1
    jvmArgs("-XX:ActiveProcessorCount=2")
    testLogging { events("passed", "failed", "skipped") }
}
'''
    properties = """org.gradle.jvmargs=-Xmx1536m -XX:ActiveProcessorCount=2 -Dfile.encoding=UTF-8
org.gradle.workers.max=1
org.gradle.parallel=false
org.gradle.daemon=false
kotlin.compiler.execution.strategy=in-process
"""
    result = dict(scope="actual Kotlin/JUnit service host tests; no Android runtime, APK or device acceptance",
                  checkoutCommit=head, inputSHA256=before, expectedTests=expected_tests,
                  executed=False, prepareOnly=args.prepare_only)
    (output / "build.gradle.kts").write_text(build)
    (output / "gradle.properties").write_text(properties)
    (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    if args.prepare_only:
        print(json.dumps(result, indent=2))
        return
    with tempfile.TemporaryDirectory(prefix="magnolie-holiday-host-") as temporary:
        project = Path(temporary)
        (project / "settings.gradle.kts").write_text('rootProject.name = "holiday-service-host-860"\n')
        (project / "build.gradle.kts").write_text(build)
        (project / "gradle.properties").write_text(properties)
        for name in SOURCES:
            kind = "test" if "/src/test/" in name else "main"
            target = project / "src" / kind / "kotlin" / PACKAGE / Path(name).name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / name, target)
            if sha(target.read_bytes()) != before[name]:
                raise SystemExit("Source copy did not preserve exact bytes: " + name)
        command = ["bash", str(repo / "magnolie-notes/gradlew"), "-p", str(project), "--console=plain",
                   "-PholidayFixtureRoot=" + str(repo),
                   "--no-daemon", "--max-workers=1", "--rerun-tasks", "test", "--tests",
                   "io.gitlab.maik3531.magnolietabletbeta.HolidayServiceTest"]
        print("Compiling whole source files with the product wrapper and Kotlin version", flush=True)
        try:
            exit_code = subprocess.run(command, cwd=repo, timeout=600, check=False).returncode
        except subprocess.TimeoutExpired:
            exit_code = 124
            result["timeoutSeconds"] = 600
        result.update(executed=True, exitCode=exit_code)
        reports = sorted((project / "build/test-results/test").glob("TEST-*.xml"))
        for report in reports:
            shutil.copyfile(report, output / report.name)
        suites = [ET.parse(report).getroot() for report in reports]
        result["junit"] = {key: sum(int(suite.get(key, "0")) for suite in suites)
                           for key in ("tests", "failures", "errors", "skipped")}
        after = {name: sha((repo / name).read_bytes()) for name in INPUTS}
        result["sourcesUnchanged"] = before == after
        (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2), flush=True)
        if exit_code or not result["sourcesUnchanged"] or result["junit"] != dict(
                tests=expected_tests, failures=0, errors=0, skipped=0):
            raise SystemExit("Kotlin holiday compiler/JUnit verification failed; inspect the preserved report")


if __name__ == "__main__":
    main()
