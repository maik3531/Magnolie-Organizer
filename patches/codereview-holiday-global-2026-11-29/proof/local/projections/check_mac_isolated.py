#!/usr/bin/env python3
"""Refs #860: existing Mac projector with its canonical pin in an isolated cache.

Copies current projection inputs, runs the unmodified prepare_dependencies()
and project() functions, and removes the disposable tree. No pip installation,
source-freeze change, source-check bypass, native build or device access.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = "Magnolie-Organizer-macOS-Beta"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def part(data, start, end):
    assert data.count(start) == data.count(end) == 1, "Calendar projection anchor changed"
    return data[data.index(start):data.index(end)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--gettext-metadata", type=Path, help="Existing tool selection JSON with bin/lib/version; no installation")
    parser.add_argument("--dependency-cache", type=Path, default=HERE / "isolated-dependency-cache", help="Verified reusable wheel cache outside the product checkout")
    parser.add_argument("--expected-notice-sha256", help="Optional explicit binding to the final canonical attribution bytes")
    args = parser.parse_args()
    gettext_tool = None
    if args.gettext_metadata:
        selection = json.loads(args.gettext_metadata.read_text())
        os.environ["PATH"] = selection["bin"] + os.pathsep + os.environ.get("PATH", "")
        os.environ["LD_LIBRARY_PATH"] = selection["lib"] + os.pathsep + os.environ.get("LD_LIBRARY_PATH", "")
        version = subprocess.check_output(["msgfmt", "--version"], text=True).splitlines()[0]
        gettext_tool = {"version": version, "selectedPackageVersion": selection["version"],
            "binarySha256": sha((Path(selection["bin"]) / "msgfmt").read_bytes()), "existingToolReused": True}
    repo = args.repo.resolve()
    roots = [
        "magnolie-organizer/web", "magnolie-organizer/symbole", "contracts", "port-adapters",
        MAC + "/Projection", MAC + "/Sources", MAC + "/Resources", MAC + "/Receiver",
        "magnolie-handbuch/web", "magnolie-organizer/bin", "magnolie-organizer/po", MAC + "/ImportHelper",
    ]
    names = {
        "LICENSE.md" if (repo / "LICENSE.md").is_file() else "LICENSING.md",
        "PROTECTED-ASSETS-LICENSE.txt", "magnolie-organizer-windows/LICENSE",
        "magnolie-organizer-windows/app/web/calendar-data-NOTICE.txt",
        "magnolie-organizer-windows/app/web/appearance.js",
        "magnolie-organizer-windows/BridgeDispatcherContract.cs", "magnolie-organizer-windows/EncryptionService.cs",
        MAC + "/Package.swift", MAC + "/tools/build_dev.py", MAC + "/tools/airplay_bundle.py",
        MAC + "/tools/import_python_bundle.py", MAC + "/tools/project_ui.py", MAC + "/tools/project_import_helper.py",
        "magnolie-organizer/werkzeuge/po_zu_js.py", "magnolie-organizer/werkzeuge/appimage_bauen.sh",
    }
    for name in roots:
        source_root = repo / name
        assert not source_root.is_symlink()
        for path in source_root.rglob("*"):
            relative = path.relative_to(source_root)
            if any(p in {".build", "build", "CMakeFiles", "__pycache__"} for p in relative.parts):
                continue
            assert not path.is_symlink(), f"Refusing symlinked canonical input {name}"
            if path.is_file():
                names.add(path.relative_to(repo).as_posix())
    source_bytes = {name: (repo / name).read_bytes() for name in sorted(names)}
    protected = {name: (repo / name).read_bytes() if (repo / name).exists() else None for name in (
        MAC + "/SourceFreeze.json", "Magnolie-Organizer-Android-Tablet-Beta/artifacts/candidate.json",
    )}
    notice_name = "magnolie-organizer-windows/app/web/calendar-data-NOTICE.txt"
    app_name = "magnolie-organizer/web/anwendung.js"
    appearance_name = "magnolie-organizer/web/appearance.js"
    festival_name = "contracts/holiday-festival-identities.json"
    source, notice = source_bytes[app_name], source_bytes[notice_name]
    appearance = source_bytes[appearance_name]
    assert appearance == source_bytes["magnolie-organizer-windows/app/web/appearance.js"], "Desktop appearance sources diverge"
    if args.expected_notice_sha256:
        assert sha(notice) == args.expected_notice_sha256, "Canonical attribution bytes changed after the final review binding"
    with tempfile.TemporaryDirectory(prefix="mac-canonical-projection-860-", dir=HERE) as temp:
        stage = Path(temp)
        isolated = stage / "repo"
        for name, data in source_bytes.items():
            target = isolated / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        tools = isolated / MAC / "tools"
        sys.path.insert(0, str(tools))
        spec = importlib.util.spec_from_file_location("project_ui", tools / "project_ui.py")
        projection = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(projection)
        import project_import_helper
        # Unmodified canonical preparation verifies URL host, version and SHA.
        pin_expected = project_import_helper.phone_pin(source_bytes[project_import_helper.PHONE_PIN])
        cached_wheel = args.dependency_cache.resolve() / pin_expected["filename"]
        cache_reused = cached_wheel.exists()
        pin = project_import_helper.prepare_dependencies(isolated, wheel=cached_wheel if cache_reused else None)
        assert pin["version"] == "9.0.38"
        # Store only the already verified canonical bytes for a possible later
        # scoped recheck; no library installation or product-cache write.
        if not cache_reused:
            cached_wheel.parent.mkdir(parents=True, exist_ok=True)
            cached_wheel.write_bytes(project_import_helper.dependency_path(isolated, pin).read_bytes())
        assert sha(cached_wheel.read_bytes()) == pin["sha256"]
        snapshot = projection.inputs()
        for name, data in snapshot.items():
            if name != project_import_helper.PHONE_SNAPSHOT:
                assert data == source_bytes[name], f"Copied input changed: {name}"
        projection.project(snapshot, stage / "UI")
        app = (stage / "UI/web/anwendung.js").read_bytes()
        assert (stage / "UI/Licenses/calendar-data-NOTICE.txt").read_bytes() == notice
        assert (stage / "UI/web/appearance.js").read_bytes() == appearance, "Festival appearance projection differs from canonical bytes"
        sections = []
        for name, begin, end in (
            ("country-region-registry-and-source-notices", b"  function hatSchulferiengruppen(land)", b"  let feiertageLaufen = false;"),
            ("holiday-classification-and-rendering", b"  function feiertagRegionen(", b"  function vergangenAusgeblendet("),
            ("holiday-replacement-authority-and-merge", b"  function entferneFeiertageDaten(", b"  function mcpFeiertagWerkzeuge("),
        ):
            expected = part(source, begin, end)
            assert part(app, begin, end) == expected, name
            sections.append({"section": name, "bytes": len(expected), "sha256": sha(expected), "byteIdentical": True})
        assert projection.inventory(projection.inputs()) == projection.inventory(snapshot), "Isolated inputs changed while projecting"
        result = {
            "platform": "macOS", "status": "pass", "nativeBuildOrDeviceRun": False,
            "projector": MAC + "/tools/project_ui.py", "projectorSha256": sha(source_bytes[MAC + "/tools/project_ui.py"]),
            "method": "Unmodified existing prepare_dependencies(isolatedRepo), inputs(), and project(snapshot, temporaryTarget); exact copied canonical bytes; no freeze/generate CLI action.",
            "dependency": {**pin, "preparedInIsolatedCache": True, "isolatedCacheReused": cache_reused, "installed": False, "sourceGateBypassed": False},
            "gettext": gettext_tool,
            "copiedSourceFiles": len(source_bytes), "copiedSourceBytes": sum(map(len, source_bytes.values())),
            "canonicalAppSha256": sha(source), "projectedAppSha256": sha(app),
            "noticeSha256": sha(notice), "noticeBytes": len(notice), "noticeByteIdentical": True,
            "appearanceSha256": sha(appearance), "appearanceBytes": len(appearance),
            "appearanceByteIdentical": True, "desktopAppearanceSourcesIdentical": True,
            "festivalIdentityContractSha256": sha(source_bytes[festival_name]),
            "calendarBlocks": sections,
        }
    # Keep evidence bound to real current inputs, not only an old isolated copy.
    changed = [name for name, data in source_bytes.items() if (repo / name).read_bytes() != data]
    assert not changed, f"Canonical inputs changed concurrently: {changed}"
    for name, data in protected.items():
        assert ((repo / name).read_bytes() if (repo / name).exists() else None) == data
    result["canonicalInputBytesUnchanged"] = True
    result["sourceFreezeAndCandidateUnchanged"] = True
    result["isolatedTreeRemoved"] = True
    (HERE / "mac-projection-result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS Mac: exact pinned wheel prepared in isolated cache, no installation or gate bypass")
    print("PASS Mac: final notice byte-identical; current country/source, rendering and replacement blocks byte-identical")
    print("PASS Mac: complete appearance.js including current festival identities is byte-identical to both desktop sources")
    print("PASS Mac: canonical inputs, source freeze and candidate unchanged; disposable tree removed")


if __name__ == "__main__":
    main()
