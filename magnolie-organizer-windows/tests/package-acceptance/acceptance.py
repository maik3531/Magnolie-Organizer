"""#113 Windows acceptance. A run covers exactly one channel and one new directory."""
import argparse
import ctypes
import hashlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

from observe import finished, observe, save, utc

EXE = "Magnolie Organizer.exe"
DLL = "Magnolie Organizer.dll"
UNINSTALL = "Magnolie Organizer deinstallieren.exe"
STORE = "Magnolie.MagnolieOrganizer"
OLD_NAME = "Magnolie-Organizer-Windows-2.0.34-Setup-x64.exe"
OLD_HASH = "b328140b4fee65aebc51d9d63e7b599d0d15db668953d3958845b28174b55895"
GUI = (Path(__file__).resolve().parents[1] /
       "gui-preflight/bin/Release/net8.0-windows10.0.19041.0/win-x64/GuiPreflight.exe")
MARKERS = {
    "WINDOWS-TRAY-ORDER-HIDDEN-ABOUT-TO-GENERAL-OK",
    "WINDOWS-TRAY-PHONE-PREFERENCE-LAYOUT-OK",
    "WINDOWS-HANDBOOK-STORE-SETUP-ZIP-UPDATE-LINK-OK",
    "WINDOWS-ORGANIZER-SETTINGS-ABOUT-QR-OK", "WINDOWS-HANDBOOK-QR-OK",
    "WINDOWS-HANDBOOK-PORTRAIT-OK", "WINDOWS-REMINDER-LIFETIME-OK",
    "WINDOWS-BUNDLED-FONT-OK", "WINDOWS-HEALTH-LAYOUT-OK", "REMINDER-NATIVE-WINDOWS-OK",
    "WINDOWS-ANNIVERSARY-DISMISSAL-SCROLL-OK", "WINDOWS-QR-DIALOG-CANVAS-KEYBOARD-OK",
}


class Blocked(Exception):
    pass


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def need(ok, reason):
    if not ok:
        raise Blocked(reason)


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, "Duplicate JSON key: " + key)
        result[key] = value
    return result


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


def verify(path, expected):
    check(re.fullmatch("[0-9a-f]{64}", expected), "Invalid SHA-256")
    need(path.is_file(), f"Missing input: {path.name}")
    actual = sha(path)
    check(actual == expected, f"SHA-256 mismatch: {path.name}, got {actual}")
    return dict(name=path.name, bytes=path.stat().st_size, sha256=actual)


def bind_direct(record, digest, version, report):
    report["candidate"] = verify(record, digest)
    raw = record.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == digest, "Changed record")
    doc = parse(raw)
    check(doc["version"] == version, "Wrong candidate version")
    prefix = f"Magnolie-Organizer-Windows-{version}-"
    artifacts = doc["artifacts"]
    if doc["schema"] == "magnolie-desktop-candidate-v2":
        check(re.fullmatch("[0-9a-f]{64}", doc["sourceSha256"]), "Missing source identity")
        report["sourceSha256"] = doc["sourceSha256"]
        artifacts = {k: v["sha256"] for k, v in artifacts.items() if k.startswith(prefix)}
    else:
        check(doc["schema"] == "magnolie-windows-candidate-v1" and
              set(artifacts) == {prefix + s for s in
              ("Source.zip", "x64.zip", "Setup-x64.exe", "Setup-x64.exe.build.json")},
              "Unexpected candidate schema or artifact set")
        report["sourceSha256"] = artifacts[prefix + "Source.zip"]
        check(re.fullmatch("[0-9a-f]{64}", report["sourceSha256"]), "Invalid source identity")
    paths = {}
    for key, suffix in (("portable", "x64.zip"), ("setup", "Setup-x64.exe")):
        name = prefix + suffix
        need(name in artifacts, f"Candidate lacks {name}")
        paths[key] = record.parent / name
        report[key] = verify(paths[key], artifacts[name])
    return paths


def reserved(part):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def members(archive):
    seen = set()
    for entry in archive.infolist():
        name = entry.filename.rstrip("/")
        path = PureWindowsPath(name)
        check(name and not path.anchor and "\\" not in name and
              not re.search(r'[<>:"|?*\x00-\x1f]', name) and
              all(part and not part.endswith((" ", ".")) and not reserved(part)
                  for part in name.split("/")) and name.casefold() not in seen and
              (entry.external_attr >> 28) != 10, "Unsafe or duplicate archive entry: " + name)
        seen.add(name.casefold())
        if not entry.is_dir():
            yield name, entry


def extract_payload(archive, target):
    hashes = {}
    for name, entry in members(archive):
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with archive.open(entry) as src, dest.open("xb") as out:
            while chunk := src.read(1048576):
                digest.update(chunk)
                out.write(chunk)
        hashes[name] = digest.hexdigest()
        check(dest.is_file() and sha(dest) == hashes[name], "Payload mismatch: " + name)
    return hashes


def portable(path, report, out):
    root = out / "portable"
    root.mkdir()
    with zipfile.ZipFile(path) as archive:
        hashes = extract_payload(archive, root)
    verify(path, report["portable"]["sha256"])
    check({EXE, DLL, "handbuch/version.json", "handbuch/index.html"} <= hashes.keys(),
          "Missing executable, assembly or handbook in ZIP root")
    check(parse((root / "handbuch/version.json").read_bytes())["version"] == report["version"],
          "Wrong handbook version")
    save(out / "portable-files.json", hashes)
    return root, hashes


def lines(folder, stream="stdout"):
    return (folder / stream).read_bytes().decode("utf-8", "replace").splitlines()


def validate_self(folder, record):
    check(finished(record), "Application did not exit or output incomplete")
    if record["outerExit"] == 2 and any(
            s.startswith("BLOCKED candidates=") for s in lines(folder, "stderr")):
        raise Blocked("German dictionary missing (#891)")
    data = lines(folder)
    check(record["outerExit"] == 0 and "ALLE WINDOWS-SELBSTTESTS BESTANDEN" in data
          and any(re.fullmatch(r"READY language=de(?:-[A-Za-z]+)? word=Haus", s) for s in data),
          "No successful application self-test with German dictionary")


def gui(out, label, app, summary):
    need(GUI.is_file() and GUI.with_suffix(".dll").is_file(), "Build the instrumented GUI preflight first")
    summary.update(preflightSha256=sha(GUI), assemblySha256=sha(GUI.with_suffix(".dll")))
    folder = out / label
    report = folder / "gui.json"
    trace = folder / "trace.txt"
    cmd = [GUI, "--report", report]
    if app:
        cmd.extend(["--run", app, "--ui-self-test"])
    record = observe(folder, cmd, app.parent if app else GUI.parent,
                     env=dict(os.environ, MAGNOLIE_GUI_TRACE=str(trace)))
    validate_gui(folder, record, app is not None, summary)


def validate_gui(folder, record, requested, summary):
    # Read partial evidence even on the historical child=0, outer=null timeout.
    summary.update(outerExit=record["outerExit"], timedOut=record["timedOut"],
                   stdout=record["stdout"], stderr=record["stderr"], childExit=None)
    trace = folder / "trace.txt"
    steps = [s.partition(" ")[2] for s in lines(folder, "trace.txt")] if trace.exists() else []
    summary["trace"] = steps
    summary["observedChildExit"] = next((int(s.split("=")[1]) for s in steps
                                         if re.fullmatch(r"child-exit=-?[0-9]+", s)), None)
    report = folder / "gui.json"
    check(report.exists(), "Missing preflight report")
    doc = parse(report.read_bytes()) if report.exists() else {}
    summary["childExit"] = doc.get("childExitCode")
    check(finished(record), "Outer process or EOF incomplete (#884)")
    check(doc.get("schema") == "magnolie.windows-gui-preflight.v1", "Invalid GUI report")
    records = [parse(s[23:]) for s in lines(folder) if s.startswith("MAGNOLIE_GUI_PREFLIGHT ")]
    check(type(doc["exitCode"]) is int and records and records[-1] == doc and doc["exitCode"] == record["outerExit"]
          and doc["childRequested"] is requested, "File/stdout/exit mismatch")
    phase = doc["phase"]
    end = [phase + ":" + s for s in ("report-flush-start", "report-flushed",
                                     "stdout-flush-start", "stdout-flushed")]
    end.extend(["report-disposed", "command-returned"])
    check(steps[-6:] == end, "Missing final flush or disposal proof")
    if phase == "preflight-complete" and not doc["childStarted"] and doc["childExitCode"] is None:
        if doc["status"] == "BLOCKED" and record["outerExit"] == 2:
            raise Blocked("Desktop not eligible (#884)")
        check(not requested and doc["status"] == "READY" and record["outerExit"] == 0,
              "No child run")
        return
    check(requested and doc["status"] == "READY" and doc["childStarted"] is True
          and phase == "test-completed" and type(doc["childExitCode"]) is int
          and doc["childExitCode"] == record["outerExit"] == 0
          and steps[-8:-6] == ["child-exit=0", "child-disposed"]
          and [d["phase"] for d in records] == [
              "preflight-complete", "test-starting", "test-running", "test-completed"],
          "Child, phase or wrapper failure")
    missing = MARKERS.difference(lines(folder))
    summary["missingMarkers"] = sorted(missing)
    summary["confirmedMarkers"] = sorted(MARKERS - missing)
    check(not missing, "Missing UI evidence: " + ", ".join(sorted(missing)))


def checked(folder, argv, cwd, env=None):
    result = observe(folder, argv, cwd, env=env)
    check(finished(result) and result["outerExit"] == 0, "Process failed: " + folder.name)


def powershell(folder, code, **variables):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    checked(folder, [shell, "-NoProfile", "-NonInteractive", "-Command",
                     "$ErrorActionPreference='Stop'; [Console]::OutputEncoding="
                     "[Text.UTF8Encoding]::new($false); " + code], folder.parent,
            dict(os.environ, **variables))
    return parse((folder / "stdout").read_bytes())


def installed_matches(root, hashes):
    for name, digest in hashes.items():
        if not name.lower().endswith(".pdb"):
            check((root / name).is_file() and sha(root / name) == digest,
                  "Installed file differs from ZIP: " + name)


def lifecycle(out, paths, report, hashes, run_ui):
    import winreg
    base = Path(os.environ["LOCALAPPDATA"])
    root = base / "Programs" / "Magnolie Organizer"
    need(base.is_absolute() and not root.exists() and not (base / "Magnolie Organizer").exists(),
         "Only a clean disposable Windows account may run setup")
    for key in (r"Software\Magnolie Organizer",
                r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Magnolie Organizer"):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | view):
                    raise Blocked("Existing installer registration")
            except FileNotFoundError:
                pass
    old = paths["setup"].with_name(OLD_NAME)
    need(report["version"] == "2.0.35", "Update the reviewed predecessor for this version")
    report["predecessor"] = verify(old, OLD_HASH)
    status = observe(out / "runtime", [out / "portable" / EXE,
                     "--phone-filesystem-runtime-status"], out / "portable")
    need(finished(status) and status["outerExit"] == 0,
         "Phone filesystem runtime must already be present before silent setup")
    verify(old, OLD_HASH)
    checked(out / "install-old", [old, "/S"], old.parent)
    check((root / EXE).is_file() and
          parse((root / "handbuch/version.json").read_bytes())["version"] == "2.0.34",
          "Predecessor installation missing")
    sentinel = root / "notes-from-user.txt"
    with sentinel.open("xb") as file:
        file.write(b"preserve")
    report["steps"]["predecessor"] = "PASS"
    if report["guided"] and sys.stdin.isatty():
        print(root / EXE)
        reply = input("2.0.34 starten, Testnotiz mit dem Text MO-113 anlegen und beenden. "
                      "Gespeichert und vollständig beendet? [ja/nein/offen] ").strip().lower()
        check(reply != "nein", "Predecessor smoke check failed")
        need(reply == "ja", "Predecessor not ready")
        report["steps"]["old-note"] = "PASS"
    for label in ("upgrade", "reinstall"):
        verify(paths["setup"], report["setup"]["sha256"])
        checked(out / label, [paths["setup"], "/S"], paths["setup"].parent)
        installed_matches(root, hashes)
        check(sentinel.read_bytes() == b"preserve", "User file lost during " + label)
        uninstaller = root / UNINSTALL
        uninstaller_hash = sha(uninstaller)
        report[label + "UninstallerSha256"] = uninstaller_hash
        report["steps"][label] = "PASS"
        run_ui(label + "-ui", root / EXE)
        verify(uninstaller, uninstaller_hash)
        checked(out / (label + "-remove"), [uninstaller, "/S"], out)
        # NSIS may return before its temporary uninstaller has finished.
        end = time.monotonic() + 30
        while time.monotonic() < end and any((root / n).exists() for n in
                (EXE, UNINSTALL, ".magnolie-core.manifest", ".magnolie-handbook.manifest")):
            time.sleep(.2)
        remaining = [n for n in (*hashes, UNINSTALL, ".magnolie-core.manifest",
                                 ".magnolie-handbook.manifest") if (root / n).exists()]
        check(not remaining and sentinel.read_bytes() == b"preserve" and
              (root / ".magnolie-installer").is_file(), "Uninstall or preserved remainder failed")
        report["steps"][label + "-remove"] = "PASS"


def inspect_msix(archive, version):
    entries = dict(members(archive))
    check({"AppxManifest.xml", "AppxSignature.p7x", "AppxBlockMap.xml"} <= entries.keys(),
          "Missing MSIX metadata")
    manifest = ET.fromstring(archive.read("AppxManifest.xml"))
    ident = manifest.find("{*}Identity")
    check(ident is not None and ident.get("Name") == STORE and
          ident.get("Version") == version + ".0" and ident.get("ProcessorArchitecture") == "x64",
          "Unexpected MSIX identity")
    apps = [a.attrib["Executable"].replace("\\", "/") for a in
            manifest.findall("./{*}Applications/{*}Application") if
            PureWindowsPath(a.get("Executable", "")).name == EXE]
    check(len(apps) == 1 and apps[0] in entries, "Unknown Store entry point")
    manual = str(Path(apps[0]).parent.joinpath("handbuch/version.json").as_posix())
    check(parse(archive.read(manual))["version"] == version, "Store handbook version mismatch")
    return entries


def store(out, path, report):
    need(path.suffix.lower() == ".msix", "Exact Microsoft-signed MSIX required")
    report["msix"] = verify(path, report["expectedSha256"])
    with zipfile.ZipFile(path) as archive:
        entries = inspect_msix(archive, report["version"])
        report["steps"]["identity"] = "PASS"
        native(report)
        tool = shutil.which("signtool.exe")
        need(tool, "Windows SDK SignTool missing")
        checked(out / "signature", [tool, "verify", "/pa", "/v", path], out)
        registration = powershell(out / "registration", """
        $p = @(Get-AppxPackage -Name Magnolie.MagnolieOrganizer)
        if ($p.Count -ne 1) { Write-Output 'null'; exit 0 }
        $p = $p[0]
        @{name=$p.Name; version=$p.Version.ToString(); arch=$p.Architecture.ToString();
          signature=$p.SignatureKind.ToString(); status=$p.Status.ToString();
          development=$p.IsDevelopmentMode; location=$p.InstallLocation;
          fullName=$p.PackageFullName} | ConvertTo-Json -Compress
        """)
        need(registration and registration["version"] == report["version"] + ".0",
             "Exact installed Store version missing")
        check(registration["name"] == STORE and registration["signature"] == "Store" and
              registration["arch"].lower() == "x64" and registration["status"] == "Ok"
              and registration["development"] is False, "Unacceptable Store registration")
        root = Path(registration["location"])
        need(root.is_absolute() and root.is_dir(), "Installed Store folder unavailable")
        report["registration"] = registration
        digests = {}
        for name, entry in entries.items():
            if name == "[Content_Types].xml":
                continue  # Container metadata, not installed.
            with archive.open(entry) as src:
                digest = hashlib.file_digest(src, "sha256").hexdigest()
            verify(root / name, digest)
            digests[name] = digest
        save(out / "store-files.json", digests)
    verify(path, report["expectedSha256"])
    report["steps"]["store-signature-and-files"] = "PASS"
    gui(out, "desktop", None, report.setdefault("desktop", {}))
    report["steps"]["desktop"] = "PASS"
    guided(out, report, "Store", "Startmenü, registrierte Store-App " + registration["fullName"])


def native(report):
    need(os.name == "nt" and sys.maxsize > 2**32, "64-bit Windows required")
    need(report["isolated"], "Requires explicit --isolated on a disposable standard account")
    need(not ctypes.windll.shell32.IsUserAnAdmin(), "Elevated session refused")
    if report["guided"]:
        need(sys.stdin.isatty(), "Guided checks require an interactive console")


def guided(out, report, label, launch):
    observations = report.setdefault("observations", {})[label] = {}
    if not report["guided"] or not sys.stdin.isatty():
        return
    print(f"{label} – {launch}")
    version = report["version"]
    for key, question in (
        ("start", f"Normal gestartet, Version {version}, Ansichten bedienbar, kein Hänger?"),
        *((("old-note", "Testnotiz MO-113 aus 2.0.34 unverändert vorhanden?"),)
          if label in ("upgrade-ui", "reinstall-ui") else ()),
        ("withoutPhone", "Ohne Telefon, aus Über ins Tray verborgen, Öffnen vor Einstellungen, "
                         "echter Klick auf Einstellungen zeigt Allgemein?"),
        ("withPhone", "Mit verbundenem Testtelefon denselben Klick erfolgreich wiederholt?"),
        ("locked", "Gesperrtes Testbuch bleibt beim Tray-Klick gesperrt, Einstellungen geschlossen?"),
        ("manual", f"Handbuch geöffnet, Installation zeigt Magnolie-Organizer-Windows-{version}-Setup-x64.exe, "
                   "ZIP, https://apps.microsoft.com/detail/9PGN3T53HJD3 und internen Sprung zu "
                   "Version und Updates mit gemeinsamer Store-Aktualisierung?"),
        ("shutdown", "Anwendung vollständig beendet, keine Start-, Dienst- oder Absturzfehler?")):
        reply = input(question + " [ja/nein/offen] ").strip().lower()
        observations[key] = {"at": utc(), "result": {"ja": "PASS", "nein": "FAIL"}.get(reply, "OPEN")}
        save(out / "summary.json", report)
        check(reply != "nein", f"Manual check failed: {label}/{key}")
        need(reply == "ja" or key != "shutdown", "Close application before continuing")
    if all(v["result"] == "PASS" for v in observations.values()):
        report["steps"][label + "-manual"] = "PASS"


def direct(out, path, report, install):
    paths = bind_direct(path, report["expectedSha256"], report["version"], report)
    root, hashes = portable(paths["portable"], report, out)
    report["steps"]["identity"] = "PASS"
    native(report)
    app = root / EXE
    version = powershell(out / "version", """
    $f = [Diagnostics.FileVersionInfo]::GetVersionInfo($env:MO_DLL)
    @{version=('{0}.{1}.{2}' -f $f.FileMajorPart,$f.FileMinorPart,$f.FileBuildPart)} |
        ConvertTo-Json -Compress
    """, MO_DLL=str(root / DLL))
    check(version["version"] == report["version"], "Wrong Windows assembly version")
    verify(app, hashes[EXE])
    verify(root / DLL, hashes[DLL])
    folder = out / "self-test"
    result = observe(folder, [app, "--self-test"], root)
    report["applicationExit"] = result["outerExit"]
    validate_self(folder, result)
    report["steps"]["zip-self-test"] = "PASS"

    def run_ui(label, exe):
        installed_matches(exe.parent, hashes)
        gui(out, label, exe, report.setdefault(label, {}))
        report["steps"][label] = "PASS"
        if label != "portable-ui":
            guided(out, report, label, str(exe))

    run_ui("portable-ui", app)
    if install:
        lifecycle(out, paths, report, hashes, run_ui)
    # A regular portable start may create the default profile. Do it last.
    installed_matches(root, hashes)
    guided(out, report, "portable-ui", str(app))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--direct", type=Path, help="Windows v1 provenance or desktop v2 candidate")
    group.add_argument("--store", type=Path, help="Microsoft-signed .msix")
    parser.add_argument("--sha256", required=True, help="Trusted digest of the record or MSIX")
    parser.add_argument("--version", default="2.0.35")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--isolated", action="store_true", help="Run in a disposable Windows account")
    parser.add_argument("--install-upgrade", action="store_true", help="Install, upgrade and remove Direct")
    parser.add_argument("--guided", action="store_true", help="Collect interactive operator observations")
    args = parser.parse_args(argv)
    if args.store and args.install_upgrade:
        parser.error("Cannot run Direct setup for Store")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.version):
        parser.error("Invalid version")
    args.sha256 = args.sha256.lower()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    steps = (["identity", "desktop", "store-signature-and-files", "Store-manual"] if args.store else
             ["identity", "zip-self-test", "portable-ui", "portable-ui-manual", "predecessor", "old-note",
              "upgrade", "upgrade-ui", "upgrade-ui-manual", "upgrade-remove",
              "reinstall", "reinstall-ui", "reinstall-ui-manual", "reinstall-remove"])
    report = dict(schema="magnolie.windows-acceptance.v1", channel="Store" if args.store else "Direct",
                  version=args.version, started=utc(), platform=platform.platform(), isolated=args.isolated,
                  guided=args.guided, expectedSha256=args.sha256, steps=dict.fromkeys(steps, "OPEN"),
                  status="INCOMPLETE", releaseAuthorized=False)
    save(out / "summary.json", report)
    try:
        if args.store:
            store(out, args.store.resolve(), report)
        else:
            direct(out, args.direct.resolve(), report, args.install_upgrade)
        need(all(v == "PASS" for v in report["steps"].values()), "Required checks open")
        report["status"] = "FUNCTIONAL_PASS"
        return 0
    except (Blocked, EOFError) as exc:
        report.update(status="BLOCKED", reason=str(exc))
        return 2
    except Exception as exc:
        report.update(status="FAIL", reason=f"{type(exc).__name__}: {exc}")
        return 1
    finally:
        report["ended"] = utc()
        save(out / "summary.json", report)
        print(report["status"], report.get("reason", ""), out)


if __name__ == "__main__":
    sys.exit(main())
