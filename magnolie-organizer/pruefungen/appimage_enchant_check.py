"""Compare host and packaged spelling backends for #897. See APPIMAGE-ENCHANT.md."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

from appimage_enchant_probe import loaded_libraries, probe, probe_organizer


DEFAULT_CASES = [("de_DE", "Wörterbuch", "Wörrtterbuuch"), ("en_US", "dictionary", "dictionarry")]
SCRIPT = Path(__file__).resolve()
PROGRAM = 'PROGRAM="$APPDIR/usr/bin/magnolie-organizer"'
MODULE = re.compile(r"\benchant_[\w-]+\.so\b", re.I)


def diagnostic_launcher(appdir):
    # Keep the exact image's exports and its graphics/WebKit runtime. In a
    # sibling copy only, dispatch the diagnostic as the packaged Python program.
    source = (appdir / "AppRun").read_text().splitlines(keepends=True)
    original = PROGRAM + "\n"
    if source.count(original) != 1:
        raise ValueError("Unbekannter AppRun-Einstieg. Paketlauf nicht ausgeführt.")
    source[source.index(original)] = 'PROGRAM="${MAGNOLIE_ENCHANT_WORKER:?}"\n'
    launcher = appdir / "AppRun.enchant-check"
    with launcher.open("x") as out:
        out.writelines(source)
    launcher.chmod(0o700)
    return launcher


def isolated_environment(home):
    env = dict(os.environ)
    for key in ("PYTHONHOME", "PYTHONPATH", "PYENCHANT_LIBRARY_PATH", "PYENCHANT_ENCHANT_PREFIX",
                "ENCHANT_CONFIG_DIR", "LD_PRELOAD", "LD_LIBRARY_PATH"):
        env.pop(key, None)
    # Keep loader diagnostics comparable, including "undefined symbol". Language cases
    # are passed explicitly, independent of this locale for diagnostic messages.
    env.update(HOME=str(home), LC_ALL="C.UTF-8", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    for key in ("CONFIG", "CACHE", "DATA", "STATE"):
        env[f"XDG_{key}_HOME"] = str(home / key.lower())
    return env


def run_worker(command, directory, backend, cases, appdir=None):
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        home = Path(tmp)
        env = isolated_environment(home)
        env["MAGNOLIE_ENCHANT_WORKER"] = str(SCRIPT)
        destination = home / "result.json"
        args = [*command, "--worker", backend, str(destination), json.dumps(cases)]
        if appdir:
            args.append(str(appdir))
        # The project uses GNU timeout in its AppImage checks. Its process group
        # includes the interpreter spawned by appimage_runtime.py.
        process = subprocess.run(["timeout", "-k", "5s", "120s", *args],
                                 capture_output=True, text=True, errors="replace", env=env)
        stderr = process.stderr.splitlines()
        result = {"exit_code": process.returncode, "stderr": stderr,
                  "provider_symbol_errors": [line for line in stderr
                                             if MODULE.search(line) and "undefined symbol" in line.lower()]}
        if process.returncode or not destination.is_file():
            result["error"] = "Prüfprozess ohne vollständiges Ergebnis"
        else:
            result["measurement"] = json.loads(destination.read_text())
        return result


def package_file(appdir, name):
    path = (appdir / name).resolve(strict=True)
    if not path.is_relative_to(appdir):
        raise ValueError(f"Datei liegt außerhalb des entpackten AppImages: {name}")
    return path


def worker(backend, destination, cases, appdir=None):
    cases = json.loads(cases)
    if appdir:
        appdir = Path(appdir)
        if Path(sys.executable).resolve() != package_file(appdir, "usr/bin/python3"):
            raise RuntimeError("Der Prüfprozess benutzt nicht das Python des AppImages.")
    if backend == "organizer":
        runtime = "usr/share/magnolie-organizer/python"
        # Current packages ship a CLI wrapper that starts the application.
        # Load the private implementation directly, like the installed tests do.
        name = f"{runtime}/magnolie-organizer" if (appdir / runtime).is_dir() else "usr/bin/magnolie-organizer"
        entry = package_file(appdir, name)
        sys.path.insert(0, str(entry.parent))
        report = probe_organizer(entry, *cases[0])
        report["loaded_libraries"] = loaded_libraries()
    else:
        report = probe(cases)
    report["interpreter"] = sys.executable
    Path(destination).write_text(json.dumps(report))


def copy_image(source, destination):
    digest = hashlib.sha256()
    with source.open("rb") as stream, destination.open("xb") as out:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            out.write(block)
            digest.update(block)
    destination.chmod(0o700)
    return digest.hexdigest()


def package_passed(native, organizers):
    if native["provider_symbol_errors"] or native.get("measurement", {}).get("status") != "ok":
        return False
    for item in organizers:
        result = item.get("measurement", {})
        if (item["provider_symbol_errors"] or not result.get("ok") or not result.get("provider")
                or not result.get("provider_file") or not result.get("exact_tag")):
            return False
    return bool(organizers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("appimage", type=Path)
    parser.add_argument("--sha256", required=True, help="Erwartete SHA-256 des zu prüfenden Pakets")
    parser.add_argument("--case", nargs=3, action="append", metavar=("TAG", "KORREKT", "TIPPFEHLER"))
    args = parser.parse_args()
    image = args.appimage.resolve()
    cases = args.case or DEFAULT_CASES
    if any(not w.strip() or "\x00" in w for case in cases for w in case):
        parser.error("Sprachtag und Prüfwörter müssen nichtleere Zeichenketten sein.")
    if any(good == bad for _, good, bad in cases):
        parser.error("Korrektes Wort und Tippfehler müssen verschieden sein.")
    report = {"appimage": image.name, "cases": cases,
              "host": platform.freedesktop_os_release().get("PRETTY_NAME", platform.system()),
              "architecture": platform.machine(), "passed": False}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "candidate.AppImage"
            report["sha256"] = copy_image(image, snapshot)
            if report["sha256"] != args.sha256.lower():
                raise ValueError("AppImage-SHA-256 weicht vom angegebenen Prüfwert ab.")
            report["host_enchant"] = run_worker([sys.executable, "-E", "-s", "-B", str(SCRIPT)], tmp, "native", cases)
            subprocess.run(["timeout", "-k", "5s", "120s", str(snapshot), "--appimage-extract"],
                           cwd=tmp, check=True, stdout=subprocess.DEVNULL)
            appdir = Path(tmp).resolve() / "squashfs-root"
            command = [str(diagnostic_launcher(appdir))]
            native = run_worker(command, tmp, "native", cases, appdir)
            report["appimage_enchant"] = native
            organizers = []
            for case in cases:  # Fresh product cache for every regional variant.
                result = run_worker(command, tmp, "organizer", [case], appdir)
                organizers.append(dict(result, requested=case[0]))
            report["organizer"] = organizers
            report["passed"] = package_passed(native, organizers)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:])
    else:
        sys.exit(main())
