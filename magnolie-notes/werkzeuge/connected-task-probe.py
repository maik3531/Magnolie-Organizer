#!/usr/bin/env python3
"""#899: Nur synthetische Gradle-9.6.0-Wiederanlaufkontrolle, keine Android-Abnahme.

python3 connected-task-probe.py /pfad/gradle /pfad/init.gradle /neues/testroot
Das private Testroot einschließlich der vollständigen Gradle-Logs bleibt erhalten.
"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
import sys


TASK = ":app:connectedReleaseAndroidTest"
SETTINGS = """\
rootProject.name = 'Magnolie Notes'
include(':app')
if (gradle.gradleVersion != '9.6.0') {
    throw new GradleException('Erwartet: Gradle 9.6.0')
}
"""
BUILD = "import org.gradle.work.Incremental\n\nabstract class FixturePackage extends DefaultTask {\n    @Incremental\n    @InputFile\n    @PathSensitive(PathSensitivity.RELATIVE)\n    abstract RegularFileProperty getPayloadFile()\n\n    @Input\n    abstract Property<String> getVariantLabel()\n\n    @OutputDirectory\n    abstract DirectoryProperty getProductDir()\n\n    @Internal\n    abstract RegularFileProperty getJournalFile()\n\n    @TaskAction\n    void make(org.gradle.work.InputChanges changes) {\n        journalFile.get().asFile.append('produce\\n', 'UTF-8')\n        productDir.file('fixture.txt').get().asFile.bytes = payloadFile.get().asFile.bytes\n    }\n}\n\ndef journal = rootProject.file('actions.txt')\ndef payload = rootProject.file('payload.txt')\ndef variant = rootProject.file('variant.txt').getText('UTF-8')\ndef product = layout.buildDirectory.dir('package')\ndef fixture = layout.buildDirectory.file('package/fixture.txt')\ndef failure = rootProject.file('fail.txt')\n\ndef signingCheck = tasks.register('pruefeReleaseSigningKonfiguration') {\n    doLast {\n        journal.append('check\\n', 'UTF-8')\n    }\n}\n\ndef release = tasks.register('packageRelease', FixturePackage) {\n    dependsOn signingCheck\n    payloadFile.set(payload)\n    variantLabel.set(variant)\n    productDir.set(product)\n    journalFile.set(journal)\n}\n\ndef extraAction = null\nif (rootProject.file('extra.txt').exists()) {\n    extraAction = tasks.register('extraAction') {\n        dependsOn release\n        doLast {\n            journal.append('extra\\n', 'UTF-8')\n        }\n    }\n}\n\ntasks.register('connectedReleaseAndroidTest') {\n    dependsOn release\n    if (extraAction != null) {\n        dependsOn extraAction\n    }\n    doLast {\n        assert Arrays.equals(fixture.get().asFile.bytes, payload.bytes)\n        assert System.getenv('ANDROID_SERIAL') == 'emulator-5588'\n        journal.append('connected\\n', 'UTF-8')\n        if (failure.exists()) {\n            throw new GradleException('FIXTURE899_FAILURE')\n        }\n    }\n}\n"

def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_file(path, expected, label):
    require(os.path.lexists(path), f"{label} fehlt")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            f"{label}: keine eigenständige reguläre Datei")
    data = expected.encode("utf-8")
    require(info.st_size == len(data) and path.read_bytes() == data,
            f"{label}: unerwarteter Inhalt")
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def run_gradle(command, project, env, log):
    with log.open("xb") as output:
        with subprocess.Popen(command, cwd=project, env=env, stdin=subprocess.DEVNULL,
                              stdout=output, stderr=subprocess.STDOUT,
                              start_new_session=True) as process:
            try:
                return process.wait(timeout=90)
            except BaseException:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise


class ProbeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Abbruch: Drei absolute Pfade für Gradle, Init-Skript und neues Testroot erforderlich.\n")


def main():
    parser = ProbeParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("gradle", type=Path)
    parser.add_argument("init_script", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    if not all(path.is_absolute() for path in vars(args).values()):
        parser.error("Alle drei Pfade müssen absolut sein.")
    if not args.gradle.is_file() or not os.access(args.gradle, os.X_OK):
        parser.error("Gradle muss eine ausführbare lokale Datei sein.")
    if not args.init_script.is_file():
        parser.error("Lokales Init-Skript fehlt.")

    args.root.mkdir(mode=0o700)
    root = args.root.resolve(strict=True)
    project = root / "Synthetic Gradle Project"
    app = project / "app"
    home = root / "gradle-home"
    tmp = root / "tmp"
    for directory in (project, app, home, tmp, root / "local-cache"):
        directory.mkdir(mode=0o700)
    (project / "settings.gradle").write_text(SETTINGS, encoding="utf-8")
    (app / "build.gradle").write_text(BUILD, encoding="utf-8")
    env = {key: os.environ[key] for key in ("PATH", "JAVA_HOME", "LANG") if key in os.environ}
    env.update(HOME=str(root), TMPDIR=str(tmp), GRADLE_USER_HOME=str(home),
               JAVA_OPTS="-Xmx128m -XX:ActiveProcessorCount=2")

    import time
    import json
    serial = "emulator-5588"
    producer = ":app:packageRelease"
    verify = ":app:pruefeReleaseSigningKonfiguration"
    reader = Path(__file__).resolve().with_name("connected-task-receipt.py")
    journal = project / "actions.txt"
    payload = project / "payload.txt"
    product = app / "build" / "package" / "fixture.txt"
    variant = project / "variant.txt"
    variant.write_text("A")
    saved = root / "reserved-fixture.txt"
    fixed = "synthetic 899 input A\n"
    payload.write_text(fixed)
    ids = set()
    initial = None
    previous = ""
    def run(name, expected, *, target=serial, flags=(), failure=None, check_change=False):
        nonlocal initial, previous
        cold = name == "cold"
        attempt = secrets.token_hex(16)
        require(attempt not in ids, "Wiederholte Versuchs-ID")
        ids.add(attempt)
        directory = root / name
        directory.mkdir(mode=0o700)
        before = directory.stat()
        log = root / (name + ".log")
        invocation = [str(args.gradle), "--offline", "--no-daemon", "--no-configuration-cache",
                      "--no-parallel", "--max-workers=1", "--console=plain",
                      "--dependency-verification", "strict",
                      "-Dorg.gradle.jvmargs=-Xmx384m -XX:ActiveProcessorCount=2"]
        if not cold:
            invocation += ["--init-script", str(args.init_script),
                           f"-PmagnolieEvidenceRoot={project}", f"-PmagnolieEvidenceDir={directory}",
                           f"-PmagnolieEvidenceId={attempt}",
                           "-Pandroid.testInstrumentationRunnerArguments.magnolieConnectedId="+attempt]
        if "--build-cache" not in flags:
            invocation += ["--no-build-cache"]
        invocation += list(flags) + ([producer] if cold else [TASK])
        selected = dict(env)
        if target is not None:
            selected["ANDROID_SERIAL"] = target
        start = time.monotonic_ns()
        status = run_gradle(invocation, project, selected, log)
        elapsed = (time.monotonic_ns() - start) // 1_000_000
        raw = log.read_bytes()
        lines = raw.decode("utf-8").splitlines()
        actions = [line[10:] for line in lines if line.startswith("ACTION899 ")]
        reported = [line[7:] for line in lines if line.startswith("> Task ")]
        detail = [s for s in lines if any(word in s for word in
                  ("REBUILD899", "FIXTURE899", "Unzuläss", "Could not", "failed for task",
                   "No signature of method", "unknown property", "unable to resolve class"))]
        stamp = dict(name=name, attempt=attempt, ms=elapsed, code=status,
                     log=hashlib.sha256(raw).hexdigest(), actions=actions, tasks=reported)
        print("RUN899 " + json.dumps(stamp, sort_keys=True), flush=True)
        event = [s for s in lines if s.startswith("BEFORE899 ")]
        if name == "drift":
            require(event in (["BEFORE899 absent"], ["BEFORE899 present"]), "Bereinigungszustand fehlt")
            print(event[0], flush=True)
        else:
            require(not event, "Unerwartete Erzeugeraktion")
        if detail:
            print("DIAG899 " + json.dumps([s[:180] for s in detail[-4:]]), flush=True)
        require(status == (1 if failure else 0), f"{name}: Gradle-Exit {status}")
        if failure:
            require(any(failure in line for line in lines), f"{name}: falscher Abbruchgrund")
        previous += expected
        check_file(journal, previous, name + " Aktionsjournal")
        allowed = [] if cold else [verify]*expected.count("check\n")+[TASK]*expected.count("connected\n")
        require(actions == allowed, name + ": unerwartete Taskaktionen")
        if cold:
            require(reported == [verify,producer], "Kaltlauf")
        if "connected\n" in expected:
            require(reported[:2] == [verify, producer+" UP-TO-DATE"] and
                    (reported[2:] in ([TASK+" FAILED"],[TASK,TASK+" FAILED"]) if failure
                     else reported[2:] == [TASK]),
                    name + ": falscher Producer- oder Zielstatus")
        if not expected:
            require(not reported, name + ": unerwarteter Taskstart")
        require(os.path.samestat(before,directory.lstat()), "Versuchsverzeichnis ersetzt")
        positive = not cold and failure is None
        if positive:
            check_file(directory/"connected-task.txt", f"connected-v1 {attempt} {TASK} EXECUTED\n", name)
        else:
            require(not any(directory.iterdir()), name + ": unerlaubter Beleg")
        verified = subprocess.run([sys.executable, "-IB", str(reader), str(directory),
                                   str(before.st_dev), str(before.st_ino), attempt, str(status)],
                                  capture_output=True, timeout=5)
        require(verified.returncode == (0 if positive else 1) and not verified.stdout and
                verified.stderr == (b"" if positive else "Tasknachweis ungültig.\n".encode()), name)
        if cold:
            initial = check_file(product, fixed, "Kaltlauf")
        if name == "missing":
            require(not os.path.lexists(product), "Fehlendes Produkt neu gebaut")
        elif check_change and not os.path.lexists(product):
            print("DRIFT899 previous-output-removed", flush=True)
        else:
            require(check_file(product, fixed, name) == initial, name + ": Produkt geändert")
        print("DONE899 " + name + (" verified" if positive else " rejected"), flush=True)

    run("cold", "check\nproduce\n")
    with saved.open("xb") as file:
        file.write(product.read_bytes())
    saved.chmod(0o400)
    reserved = check_file(saved, fixed, "Separate Kopie")
    require(reserved[:2] != initial[:2], "Keine unabhängige Kopie")
    (project/"fail.txt").touch(exist_ok=False)
    run("failed", "check\nconnected\n", failure="FIXTURE899_FAILURE")
    (project/"fail.txt").unlink()
    run("retry", "check\nconnected\n")
    require(check_file(saved, fixed, "Nach Wiederanlauf") == reserved, "Kopie verändert")
    variant.write_text("B")
    run("drift", "check\n", failure="REBUILD899 "+producer, check_change=True)
    require(check_file(saved, fixed, "Nach Eingabewechsel") == reserved, "Kopie verändert")
    require(len(ids)==4 and previous=="check\nproduce\ncheck\nconnected\ncheck\nconnected\ncheck\n",
            "Unvollständige Versuchsfolge")
    print("INCREMENTAL899 end attempts=4 prepared=1 checked=4 connected=2 receipts=1 copy=intact")
    print("Synthetische Gradle-Proben bestanden. Keine Android- oder Notes-Abnahme.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit(f"Abbruch: {error}")
    except subprocess.TimeoutExpired:
        sys.exit("Abbruch: Gradle-Zeitlimit überschritten")
    except (OSError, subprocess.SubprocessError, ValueError):
        sys.exit("Abbruch: Datei- oder Prozessfehler")
