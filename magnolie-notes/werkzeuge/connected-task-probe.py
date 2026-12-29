#!/usr/bin/env python3
"""#899: Nur synthetische Gradle-9.6.0-Proben, kein Android- oder Notes-Nachweis.

Aufruf: python3 connected-task-probe.py /pfad/gradle /pfad/init.gradle /neues/testroot
Das Testroot einschließlich aller Logs bleibt auch bei Abbruch erhalten.
"""

import argparse
import hashlib
import os
from pathlib import Path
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
    throw new GradleException("Erwartet: Gradle 9.6.0, erhalten: ${gradle.gradleVersion}")
}
"""

# Die Beleg-ID ist absichtlich kein Task-Input. Nur der Modus ändert den
# Fingerabdruck; die ersten beiden Aufrufe verwenden denselben Modus.
BUILD = r"""
def mode = System.getenv('PROBE_MODE')
def marker = file('build/control.txt')
def taskName = 'connectedReleaseAndroidTest' + (mode == 'wrong' ? 'Other' : '')

tasks.register(taskName) {
    inputs.property('mode', mode)
    outputs.file(marker)
    if (mode == 'cache') {
        outputs.cacheIf { true }
    }
    if (mode == 'empty') {
        inputs.files(fileTree('empty')).skipWhenEmpty()
    }
    onlyIf { mode != 'skip' }
    doLast { task ->
        marker.parentFile.mkdirs()
        def id = mode == 'cache' ? 'synthetic-cache' : System.getenv('PROBE_ID')
        marker.setText("${id} ${task.path}\n", 'UTF-8')
        file('executions.txt').append("${System.getenv('PROBE_ID')} ${task.path}\n", 'UTF-8')
        if (mode == 'fail') {
            throw new GradleException('PROBE_INTENTIONAL_FAILURE')
        }
    }
}
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_file(path, expected):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            f"Keine eigenständige reguläre Datei: {path}")
    data = expected.encode("utf-8")
    require(info.st_size == len(data) and path.read_bytes() == data,
            f"Unerwarteter Inhalt: {path}")
    return info.st_ino, info.st_mtime_ns, info.st_ctime_ns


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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

    # mkdir verweigert auch vorhandene leere Verzeichnisse und defekte Symlinks.
    args.root.mkdir(mode=0o700)
    root = args.root.resolve(strict=True)
    project = root / "Synthetic Gradle Project"
    app = project / "app"
    home = root / "gradle-home"
    tmp = root / "tmp"
    for directory in (project, app, home, tmp):
        directory.mkdir()
    (project / "settings.gradle").write_text(SETTINGS, encoding="utf-8")
    (app / "build.gradle").write_text(BUILD, encoding="utf-8")
    marker = app / "build" / "control.txt"
    executions = app / "executions.txt"
    performed = ""

    # Keine geerbten Gradle-/JVM-Optionen oder Projektproperties.
    env = {key: os.environ[key] for key in ("PATH", "JAVA_HOME", "LANG") if key in os.environ}
    env.update(HOME=str(root), TMPDIR=str(tmp), GRADLE_USER_HOME=str(home),
               JAVA_OPTS="-Xmx128m -XX:ActiveProcessorCount=2")
    cases = (
        ("01-executed", "run", TASK, ""),
        ("02-up-to-date", "run", TASK, " UP-TO-DATE"),
        ("03-only-if", "skip", TASK, " SKIPPED"),
        ("04-failed", "fail", TASK, " FAILED"),
        # Der unveränderte CLI-Name ist jetzt nur ein eindeutiges Präfix.
        ("05-wrong-task", "wrong", TASK + "Other", ""),
        ("06-no-source", "empty", TASK, " NO-SOURCE"),
        ("07-cache-seed", "cache", TASK, ""),
        ("08-from-cache", "cache", TASK, " FROM-CACHE"),
    )
    for name, mode, actual_task, suffix in cases:
        if suffix == " FROM-CACHE":
            marker.unlink()
        diagnostic = root / name
        diagnostic.mkdir()
        before = diagnostic.stat()
        require(not any(diagnostic.iterdir()), f"Diagnoseverzeichnis belegt: {diagnostic}")
        evidence = diagnostic / "connected-task.txt"
        probe_id = secrets.token_hex(16)
        log = root / f"{name}.log"
        command = [
            str(args.gradle), "--init-script", str(args.init_script),
            f"-PmagnolieEvidenceRoot={project}", f"-PmagnolieEvidenceDir={diagnostic}",
            f"-PmagnolieEvidenceId={probe_id}", "--offline", "--no-daemon",
            "--no-configuration-cache", "--max-workers=1", "--console=plain",
            "--dependency-verification", "strict",
            "-Dorg.gradle.jvmargs=-Xmx384m -XX:ActiveProcessorCount=2",
            *(["--build-cache"] if mode == "cache" else []), TASK,
        ]
        print(f"{name}: ID={probe_id} Log={log}", flush=True)
        code = run_gradle(command, project, dict(env, PROBE_MODE=mode, PROBE_ID=probe_id), log)
        print(f"{name}: Gradle-Exit {code}, Log-SHA256 {hashlib.sha256(log.read_bytes()).hexdigest()}", flush=True)
        require(os.path.samestat(before, diagnostic.lstat()),
                f"Diagnoseverzeichnis ersetzt: {diagnostic}")
        positive = name in ("01-executed", "07-cache-seed")
        require(code == (1 if mode == "fail" else 0), f"{name}: Gradle-Exit {code}")
        if positive:
            require(list(diagnostic.iterdir()) == [evidence], f"{name}: zusätzliche Belegdatei")
            check_file(evidence, f"connected-v1 {probe_id} {TASK} EXECUTED\n")
        else:
            require(not any(diagnostic.iterdir()), f"{name}: unerlaubter Beleg")

        # Ein beliebiger Buildfehler oder eine fehlende Task zählt nie als Kontrolle.
        text = log.read_text(encoding="utf-8", errors="replace")
        if mode == "fail":
            require("PROBE_INTENTIONAL_FAILURE" in text, f"{name}: falscher Fehler")
        task_lines = [line for line in text.splitlines() if line.startswith("> Task ")]
        require(task_lines and task_lines[-1] == f"> Task {actual_task}{suffix}"
                and all(line == f"> Task {actual_task}" for line in task_lines[:-1]),
                f"{name}: unerwarteter Task-Status: {task_lines!r}")
        if suffix in ("", " FAILED"):
            performed += f"{probe_id} {actual_task}\n"
        check_file(executions, performed)
        if suffix in (" UP-TO-DATE", " SKIPPED"):
            require(check_file(marker, original_content) == original_state,
                    f"{name}: Kontrollmarker geändert")
        elif suffix != " NO-SOURCE":
            token = "synthetic-cache" if mode == "cache" else probe_id
            content = f"{token} {actual_task}\n"
            state = check_file(marker, content)
            if positive:
                original_content, original_state = content, state
        print(f"{name}: OK (Exit {code}, Beleg {'ja' if positive else 'nein'})", flush=True)
    print("Synthetische Gradle-Proben bestanden. Keine Android- oder Notes-Abnahme.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"Abbruch: {error}")
