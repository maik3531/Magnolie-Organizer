#!/usr/bin/env python3
"""#899: Nur synthetische Gradle-9.6.0-Ziel- und Cachekontrolle, keine Android-Abnahme.

python3 connected-task-probe.py /pfad/gradle /pfad/init.gradle /neues/testroot
Das private Testroot einschließlich der vollständigen --info-Logs bleibt erhalten.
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
buildCache {
    local {
        enabled = true
        directory = new File(settingsDir, '../local-cache')
    }
}
"""

# Nur der konstante Input und der deklarierte Output gehören zum Cachevertrag.
# Das separate Journal beobachtet den Aufruf der Aktion auch bei Neuausführung.
BUILD = r"""
import org.gradle.api.tasks.CacheableTask
import org.gradle.api.tasks.Input
import org.gradle.api.tasks.OutputFile
import org.gradle.api.tasks.TaskAction

@CacheableTask
abstract class SyntheticConnectedTask extends DefaultTask {
    @Input abstract ListProperty<String> getSerialValues()
    @org.gradle.api.tasks.options.Option(option='serial', description='Synthetic target only')
    void chooseSerial(List<String> values) { getSerialValues().addAll(values) }
    @Input abstract Property<String> getPayload()
    @OutputFile abstract RegularFileProperty getControlFile()

    @groovy.transform.CompileStatic
    private static String observeSerial(List<String> values) {
        String serial = 'emulator-5588'
        if (values.size() != 1 || !serial.equals(values.get(0))) {
            throw new GradleException('Wrong fixture')
        }
        boolean removed
        try {
            removed = values.remove((Object) serial)
        } catch (UnsupportedOperationException ex) {
            if (values.size() != 1 || !serial.equals(values.get(0))) {
                throw new GradleException('List changed despite failed removal', ex)
            }
            return 'LIST899 observed=IMMUTABLE'
        }
        if (!removed || !values.isEmpty()) throw new GradleException('Unexpected removal result')
        return 'LIST899 observed=MUTABLE'
    }

    @TaskAction
    void produce() {
        getLogger().info(SyntheticConnectedTask.observeSerial(getSerialValues().get()))
        File out = getControlFile().get().getAsFile()
        File journal = new File(out.parentFile.parentFile, 'executions.txt')
        journal.append("${System.getenv('PROBE_ID')} ${getPath()}\n", 'UTF-8')
        out.setText("${getPayload().get()} ${getPath()}\n", 'UTF-8')
    }
}

tasks.register('connectedReleaseAndroidTest', SyntheticConnectedTask) {
    payload.set('synthetic-cache')
    controlFile.set(project.layout.buildDirectory.file('control.txt'))
}
"""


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


def cache_info(lines, seed_key):
    # Nur feste Kategorien ausgeben, auch bei unbekanntem Gradle-Wortlaut.
    target = f"task '{TASK}'"
    prefix = f"Build cache key for {target} is "
    keys = {line[len(prefix):] for line in lines if line.startswith(prefix)
            and re.fullmatch("[0-9a-f]{32,64}", line[len(prefix):])}
    key = next(iter(keys)) if len(keys) == 1 else None
    findings = []
    if key is None:
        findings.append("Schlüssel nicht eindeutig erkennbar")
    elif seed_key:
        findings.append("Schlüssel gleich" if key == seed_key else "Schlüssel geändert")
    else:
        findings.append("Schlüssel erkannt")
    for token, label in (
        (f"Caching disabled for {target}", "Task-Caching deaktiviert"),
        ("Build cache is disabled", "Build-Cache deaktiviert"),
        (f"Stored cache entry for {target}", "Eintrag gespeichert"),
        (f"Loaded cache entry for {target}", "Eintrag geladen"),
        (f"Could not load entry for {target}", "Laden fehlgeschlagen"),
        (f"Could not store entry for {target}", "Speichern fehlgeschlagen"),
        ("Could not read entry", "Cache-Lesefehler"),
        ("Could not write entry", "Cache-Schreibfehler"),
    ):
        if any(token in line for line in lines):
            findings.append(label)
    if f"> Task {TASK} FROM-CACHE" in lines:
        findings.append("FROM-CACHE gemeldet")
    elif f"> Task {TASK}" in lines:
        findings.append("Taskheader ohne FROM-CACHE")
    return key, ", ".join(findings)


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
    marker = app / "build" / "control.txt"
    executions = app / "executions.txt"
    content = f"synthetic-cache {TASK}\n"
    env = {key: os.environ[key] for key in ("PATH", "JAVA_HOME", "LANG") if key in os.environ}
    env.update(HOME=str(root), TMPDIR=str(tmp), GRADLE_USER_HOME=str(home),
               JAVA_OPTS="-Xmx128m -XX:ActiveProcessorCount=2")

    cli = [TASK, "--serial", "emulator-5588"]
    argument = "-Pandroid.testInstrumentationRunnerArguments.magnolieConnectedId="
    def command(script, directory, request, probe_id, runner):
        return [
            str(args.gradle), "--init-script", str(script),
            f"-PmagnolieEvidenceRoot={project}", f"-PmagnolieEvidenceDir={directory}",
            f"-PmagnolieEvidenceId={probe_id}", "--offline", "--no-daemon",
            "--no-configuration-cache", "--max-workers=1", "--console=plain",
            "--dependency-verification", "strict",
            "-Dorg.gradle.jvmargs=-Xmx384m -XX:ActiveProcessorCount=2",
            "--build-cache", "--info",
        ] + ([] if runner is None else [argument + runner]) + request

    original = root.parent / "original.init.gradle"
    require(hashlib.sha256(original.read_bytes()).hexdigest() ==
            "ceb3e59a81975ec2c2d367a07c73899d3915cce87de927827637325afdebefbb", "Altes Skript")
    denied = "Unzulässige Connected-Taskanfrage"
    wrong_id = "Abweichende Connected-Runner-ID"
    for name, script, request, reason in (
        ("old", original, cli, "Unzulässiger Connected-Aufruf"),
        ("bare", args.init_script, [TASK], denied),
        ("different", args.init_script, [TASK, "--serial", "other-fixture"], denied),
        ("twice", args.init_script, cli + cli[1:], denied),
        ("extra", args.init_script, cli + [":app:help"], denied),
        ("missing-id", args.init_script, cli, wrong_id),
        ("different-id", args.init_script, cli, wrong_id),
    ):
        probe_id = secrets.token_hex(16)
        runner = probe_id
        if name == "missing-id":
            runner = None
        elif name == "different-id":
            runner = ("0" if probe_id[0] != "0" else "1") + probe_id[1:]
        diagnostic = root / name
        diagnostic.mkdir(mode=0o700)
        before = diagnostic.stat()
        log = root / f"{name}.log"
        cmd = command(script, diagnostic, request, probe_id, runner)
        code = run_gradle(cmd, project, dict(env, PROBE_ID=probe_id), log)
        raw = log.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        require("LIST899" not in text, f"{name}: unerwartete Listenbeobachtung")
        require(code == 1 and reason in text and "BUILD FAILED" in text and "> Task " not in text,
                f"{name}: Ablehnungsgrund fehlt, Exit {code}")
        require(os.path.samestat(before, diagnostic.lstat()) and not any(diagnostic.iterdir())
                and not os.path.lexists(marker) and not os.path.lexists(executions),
                f"{name}: unerwarteter Beleg oder Aktionsaufruf")
        print(f"DENIED899 {name} sha256={hashlib.sha256(raw).hexdigest()}", flush=True)

    seed_key = None
    seed_id = secrets.token_hex(16)
    diagnostics = []
    for name, suffix in (("07-cache-seed", ""), ("08-from-cache", " FROM-CACHE")):
        positive = not suffix
        probe_id = seed_id if positive else secrets.token_hex(16)
        if not positive:
            require(probe_id != seed_id, "Wiederholte Versuchs-ID")
            marker.unlink()
        require(not os.path.lexists(marker), f"{name}: Kontrollmarker bereits vorhanden")
        diagnostic = root / name
        diagnostic.mkdir(mode=0o700)
        before = diagnostic.stat()
        require(not any(diagnostic.iterdir()), f"{name}: Diagnoseverzeichnis belegt")
        evidence = diagnostic / "connected-task.txt"
        log = root / f"{name}.log"
        invocation = command(args.init_script, diagnostic, cli, probe_id, probe_id)
        print(f"{name}: ID={probe_id} Log={log}", flush=True)
        code = run_gradle(invocation, project, dict(env, PROBE_ID=probe_id), log)
        raw = log.read_bytes()
        print(f"{name}: Gradle-Exit {code}, Log-SHA256 {hashlib.sha256(raw).hexdigest()}", flush=True)
        lines = raw.decode("utf-8", errors="replace").splitlines()
        key, summary = cache_info(lines, seed_key)
        diagnostics.append(f"{name}: {summary}")
        try:
            require(code == 0, f"{name}: Gradle-Exit {code}")
            observations = [line for line in lines if "LIST899" in line]
            if name == "07-cache-seed":
                require(len(observations) == 1 and observations[0] in (
                    "LIST899 observed=IMMUTABLE", "LIST899 observed=MUTABLE"
                ), f"{name}: ungültige Listenbeobachtung")
                observation = observations[0]
            else:
                require(not observations, f"{name}: unerwartete Listenbeobachtung")
            require(os.path.samestat(before, diagnostic.lstat()),
                    f"{name}: Diagnoseverzeichnis ersetzt")
            task_lines = [line for line in lines if line.startswith("> Task ")]
            require(task_lines and task_lines[-1] == f"> Task {TASK}{suffix}"
                    and all(line == f"> Task {TASK}" for line in task_lines[:-1]),
                    f"{name}: unerwarteter Task-Status")
            if positive:
                seed_key = key
                require(list(diagnostic.iterdir()) == [evidence], f"{name}: Belegbestand falsch")
                check_file(evidence, f"connected-v1 {probe_id} {TASK} EXECUTED\n", "Beleg")
            else:
                require(not any(diagnostic.iterdir()), f"{name}: unerlaubter Beleg")
                require(not seed_key or not key or seed_key == key, "Cache-Schlüssel geändert")
            reader = Path(__file__).resolve().with_name("connected-task-receipt.py")
            invocation = [sys.executable, "-IB", str(reader), str(diagnostic),
                          str(before.st_dev), str(before.st_ino), probe_id, str(code)]
            verified = subprocess.run(invocation, capture_output=True, timeout=5)
            require(verified.returncode == (0 if positive else 1) and not verified.stdout and
                    verified.stderr == (b"" if positive else "Tasknachweis ungültig.\n".encode()),
                    f"{name}: unabhängige Belegprüfung widersprüchlich")
            print("READER899 " + name + (" verified" if positive else " rejected"), flush=True)
            state = check_file(executions, f"{seed_id} {TASK}\n", "Ausführungsjournal")
            if positive:
                original_state = state
            else:
                require(state == original_state, f"{name}: Ausführungsjournal verändert")
            check_file(marker, content, "Kontrollmarker")
        except (OSError, RuntimeError):
            if not positive:
                try:
                    check_file(executions, f"{seed_id} {TASK}\n{probe_id} {TASK}\n",
                               "Ausführungsjournal")
                except (OSError, RuntimeError):
                    pass
                else:
                    diagnostics.append("08-from-cache: zweite Aktion im Journal bestätigt")
            print("Cache-Diagnose: " + "; ".join(diagnostics), file=sys.stderr)
            raise
        print(f"{name}: OK (Exit {code}, Beleg {'ja' if positive else 'nein'})", flush=True)
    print(observation, flush=True)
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
