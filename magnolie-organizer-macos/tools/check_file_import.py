#!/usr/bin/env python3
"""Real parsers and projected Mac UI for file and Thunderbird contact imports."""
import argparse
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import project_import_helper
import project_ui


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--js-runtime", required=True)
    parser.add_argument("--ui", type=Path, help="An already generated UI for independent integration review")
    parser.add_argument("--helper-python", default=os.environ.get("MACOS_BETA_IMPORT_PYTHON", sys.executable))
    args = parser.parse_args()
    snapshot = project_ui.inputs()
    with tempfile.TemporaryDirectory(prefix="macOS-file-import-ui-") as directory:
        root = project_import_helper.canonical_temporary_root(directory)
        ui = args.ui
        if ui is None:
            ui = root / "UI"
            project_ui.project(snapshot, ui)
            helper = ui / "ImportHelper"
        else:
            helper = root / "ImportHelper"
            project_import_helper.project_snapshot(snapshot, helper)
        contract = json.loads((project_ui.REPO / "contracts/or6-native-fixtures.json").read_text())
        proof = contract["files"]["known-values.or6"]
        source = gzip.decompress(base64.b64decode(proof["gzip_base64"], validate=True))
        assert len(source) == proof["bytes"] and hashlib.sha256(source).hexdigest() == proof["sha256"]
        manifest_sha = hashlib.sha256((helper / "manifest.json").read_bytes()).hexdigest()

        def parse_file(name, file_format, data):
            sha = hashlib.sha256(data).hexdigest()
            header = {"schema": 1, "format": file_format, "name": name, "language": "en",
                      "timeZone": "Europe/Berlin", "homeCountry": "DE", "byteLength": len(data), "sha256": sha}
            completed = subprocess.run([args.helper_python, "-I", "-S", "-B", str(helper / "helper.py")],
                input=json.dumps(header).encode() + b"\n" + data, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, check=True, timeout=60, cwd=root,
                env=dict(os.environ, PYTHONHOME="/not-the-runtime", PYTHONPATH="/not-an-import-grant"))
            answer = json.loads(completed.stdout)
            assert answer["ok"] and not completed.stderr
            assert (answer["sourceSHA256"], answer["parserManifestSHA256"], answer["format"], answer["name"]) == (
                sha, manifest_sha, file_format, name)
            return answer

        response = parse_file("known-values.or6", "lotus", source)
        extension = json.loads((project_ui.REPO / "contracts/or6-native-extensions.json").read_text())
        contact_proof = extension["files"]["contact-context-222.or6"]
        contact_source = gzip.decompress(base64.b64decode(contact_proof["gzip_base64"], validate=True))
        assert len(contact_source) == contact_proof["bytes"] and hashlib.sha256(contact_source).hexdigest() == contact_proof["sha256"]
        contact_response = parse_file("contact-context-222.or6", "lotus", contact_source)
        golden = project_ui.REPO / "magnolie-organizer/pruefungen/fixtures"
        contacts = {}
        for file_format in ("vcf", "ldif"):
            selected = golden / ("golden-kontakt." + file_format)
            contacts[file_format] = parse_file(selected.name, file_format, selected.read_bytes())
        boundary_notes = []
        pairs = (b'"A|B";"C"\r\n', b'"A";"B|C"\r\n')
        for index, (first, second) in enumerate((pairs, pairs[::-1])):
            csv = b'Titel;Text\r\n' + first + second + first
            boundary_notes.append(parse_file(f"note-boundaries-{index}.csv", "lotus", csv))
        thunderbird = json.loads((project_ui.REPO / "contracts/thunderbird-addressbook-fixture.json").read_text())
        properties = [[thunderbird["card"], name, value] for name, value in thunderbird["properties"]]
        contacts["thunderbird_contacts"] = parse_file("abook.sqlite", "thunderbird_contacts",
            json.dumps({"book": "a" * 20, "properties": properties}, ensure_ascii=False).encode())
        local_calendar = project_ui.REPO / "contracts/thunderbird-local-calendar-fixture.json"
        thunderbird_calendar = parse_file("local.sqlite", "thunderbird_calendar", local_calendar.read_bytes())
        school_source = golden / "openholidays-schulferien-bw-2026.ics"
        school_response = parse_file(school_source.name, "ics", school_source.read_bytes())
        fixture = root / "fixture.json"
        fixture.write_text(json.dumps({"response": response, "expected": contract["expected"],
                                        "validContactResponse": contact_response, "contacts": contacts,
                                        "thunderbirdCalendarResponse": thunderbird_calendar,
                                        "boundaryNoteResponses": boundary_notes,
                                        "schoolCalendarResponse": school_response}, ensure_ascii=False))
        command = [args.js_runtime]
        if Path(args.js_runtime).name == "deno":
            command += ["run", "--unstable-detect-cjs", "--cached-only", "--allow-read", "--allow-env", "--allow-sys"]
        subprocess.run(command + [str(project_ui.BETA / "tests/file_import.mjs"), str(ui), str(fixture)],
                       cwd=project_ui.BETA, check=True, timeout=120)
        store = root / "synthetic-host"
        store.mkdir()
        if Path(args.js_runtime).name == "deno":
            command += ["--allow-write=" + str(store)]
        subprocess.run(command + [str(project_ui.BETA / "tests/contact_file_import.mjs"), str(ui), str(fixture), str(store)],
                       cwd=project_ui.BETA, check=True, timeout=120)
        print(json.dumps({"or6SourceSHA256": response["sourceSHA256"],
                          "parserManifestSHA256": response["parserManifestSHA256"],
                          "uiApplicationSHA256": hashlib.sha256((ui / "web/anwendung.js").read_bytes()).hexdigest(),
                          "nativePickerValidated": False, "nativePersistenceValidated": False}, sort_keys=True))
    if project_ui.inventory(project_ui.inputs()) != project_ui.inventory(snapshot):
        raise RuntimeError("Sources changed during the file-import UI check")


if __name__ == "__main__":
    main()
