#!/usr/bin/env python3
"""Refs #855: compile actual C# holiday bridge/parser with bounded HTTP doubles.

Uses an existing .NET 8 SDK; downloads/installs nothing. Build files remain in
the explicitly supplied scratch directory. --source-root supports baseline
replay with exactly the same case file and unchanged public entry point.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--prepare-only", action="store_true", help="Write source-bound test host without claiming a compiler run")
    args = parser.parse_args()
    project = args.source_root / "magnolie-organizer-windows"
    target = args.build_dir.resolve()
    target.mkdir(parents=True, exist_ok=True)
    bridge = (project / "BridgeDispatcher.cs").read_text()

    def between(start, end):
        if bridge.count(start) != 1 or bridge.count(end) != 1:
            raise RuntimeError("Actual C# source boundary changed: " + start)
        first, last = bridge.index(start), bridge.index(end)
        if last <= first:
            raise RuntimeError("Actual C# source boundaries are reordered")
        return bridge[first:last]

    members = [between("    private async Task FetchHolidaysAsync(", "    private async Task ImportAsync("),
               between("    private static string Text(", "    private static int Integer("),
               between("    private static bool Boolean(", "    private static int Port(")]
    record = "    private sealed record HolidayRegion(string Code, string Name);"
    if bridge.count(record) != 1:
        raise RuntimeError("Actual HolidayRegion declaration changed")
    members.append(record)
    actual = "#nullable enable\nnamespace MagnolieOrganizer.Windows; public sealed partial class HolidayFetchCoverageHost {\n" + "\n".join(members) + "\n}\n"
    (target / "ProviderMethods.g.cs").write_text(actual)
    setup = (project / "FirstRunSetupState.cs").read_text()
    boundary = "internal sealed class FirstRunSetupState\n"
    if setup.count(boundary) != 1:
        raise RuntimeError("Actual setup normalizer source boundary changed")
    setup_normalizer = setup[:setup.index(boundary)]
    (target / "SetupNormalizer.g.cs").write_text("#nullable enable\n" + setup_normalizer)
    # The optional setup zone contract shares the exact product validator.
    # Older source-root baselines did not reference it.
    zone_path = project / "TimeZoneManagement.cs"
    zone_member = None
    if "TimeZoneManagement.ZoneId(" in setup_normalizer:
        zone = zone_path.read_text()
        start, end = "    internal static string? ZoneId(", "    internal static string? SystemZone("
        if zone.count(start) != 1 or zone.count(end) != 1 or zone.index(end) <= zone.index(start):
            raise RuntimeError("Actual setup zone validator source boundary changed")
        zone_member = zone[zone.index(start):zone.index(end)]
        (target / "SetupZoneId.g.cs").write_text("#nullable enable\nusing System.Text.RegularExpressions;\n"
            "namespace MagnolieOrganizer.Windows; internal static class TimeZoneManagement {\n"
            + zone_member + "\n}\n")
    else:
        (target / "SetupZoneId.g.cs").unlink(missing_ok=True)
    (target / "OpenHolidayData.cs").write_text((project / "OpenHolidayData.cs").read_text())
    catalog_sources = [project / name for name in ("OfficialHolidayCatalog.cs", "OfficialHolidayCatalogData.Generated.cs")]
    for source in catalog_sources:
        if source.exists():
            (target / source.name).write_bytes(source.read_bytes())
    fixture = Path(__file__).with_suffix(".cs.txt")
    (target / "Cases.cs").write_text(fixture.read_text())
    # Refs #860: replay the original provider replies directly through the real
    # C# bridge/parser. No Python parser output or regenerated holiday rows.
    capture_root = args.source_root / "contracts/fixtures/holiday-provider-regions-2026-11-30"
    manifest_path = capture_root / "source-manifest.json"
    manifest_raw = manifest_path.read_bytes()
    manifest = json.loads(manifest_raw)
    capture_target = target / "provider-fixtures"
    capture_target.mkdir(exist_ok=True)
    (capture_target / "source-manifest.json").write_bytes(manifest_raw)
    capture_bindings = {}
    capture_keys = set()
    for source in manifest["sources"]:
        name = source["file"]
        if Path(name).name != name or not name.endswith(".json"):
            raise RuntimeError("Provider fixture path is not a plain JSON filename")
        raw = (capture_root / name).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        parsed = urlsplit(source["url"])
        fields = parse_qs(parsed.query)
        endpoint = {"public-holiday": "/PublicHolidays", "school-holiday": "/SchoolHolidays"}[source["kind"]]
        expected_fields = {"countryIsoCode": [source["country"]], "subdivisionCode": [source["region"]],
                           "languageIsoCode": ["EN"], "validFrom": [f'{source["year"]}-01-01'],
                           "validTo": [f'{source["year"]}-12-31']}
        if (digest != source["sha256"] or source["status"] != 200 or not source["fetchedAt"]
                or parsed.scheme != "https" or parsed.netloc != "openholidaysapi.org"
                or parsed.path != endpoint or fields != expected_fields):
            raise RuntimeError("Provider capture binding mismatch: " + name)
        rows = json.loads(raw)
        if not isinstance(rows, list) or len(rows) != source["records"]:
            raise RuntimeError("Provider capture row count mismatch: " + name)
        key = (source["country"], source["region"], source["kind"], source["year"])
        if key in capture_keys:
            raise RuntimeError("Duplicate provider capture key: " + name)
        capture_keys.add(key)
        capture_bindings[str((capture_root / name).relative_to(args.source_root))] = digest
        (capture_target / name).write_bytes(raw)
    if (len(capture_keys) != 32 or sum(source["records"] for source in manifest["sources"]) != 301
            or {source["country"] for source in manifest["sources"]} != {"IT", "ES", "PT", "RO", "SI", "SK"}):
        raise RuntimeError("Unexpected provider capture corpus")
    (target / "GlobalUsings.cs").write_text("global using System.Globalization;\nglobal using System.Text.Json;\n")
    (target / "HolidayCoverage.csproj").write_text('''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable><TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <RestoreSources></RestoreSources></PropertyGroup>
  <ItemGroup><None Update="provider-fixtures/**/*.json" CopyToOutputDirectory="PreserveNewest" /></ItemGroup>
</Project>
''')
    (target / "NuGet.Config").write_text('<configuration><packageSources><clear /></packageSources></configuration>\n')
    inputs = {str(path.relative_to(args.source_root)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in (project / "BridgeDispatcher.cs", project / "OpenHolidayData.cs", project / "FirstRunSetupState.cs")}
    if zone_member is not None:
        inputs[str(zone_path.relative_to(args.source_root))] = hashlib.sha256(zone_path.read_bytes()).hexdigest()
        inputs["extracted_zone_id_sha256"] = hashlib.sha256(zone_member.encode()).hexdigest()
    inputs["case_file_sha256"] = hashlib.sha256(fixture.read_bytes()).hexdigest()
    inputs["host_preparer_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    inputs[str(manifest_path.relative_to(args.source_root))] = hashlib.sha256(manifest_raw).hexdigest()
    inputs.update(capture_bindings)
    inputs.update({str(path.relative_to(args.source_root)): hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in catalog_sources if path.exists()})
    inputs["extracted_members_sha256"] = hashlib.sha256(actual.encode()).hexdigest()
    (target / "source-bindings.json").write_text(json.dumps(inputs, indent=2) + "\n")
    if args.prepare_only:
        print(json.dumps({"status": "prepared-only", "source_bindings": inputs}, indent=2))
        return 0
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
               DOTNET_CLI_HOME=str(target / "cli-state"))
    build = subprocess.run([args.dotnet, "build", str(target / "HolidayCoverage.csproj"), "--configuration", "Release",
                            "--nologo", "-p:UseSharedCompilation=false"], env=env, text=True, capture_output=True)
    (target / "build.log").write_text(build.stdout + build.stderr)
    print(build.stdout + build.stderr, end="")
    if build.returncode:
        return build.returncode
    run = subprocess.run([args.dotnet, str(target / "bin/Release/net8.0/HolidayCoverage.dll")], env=env,
                         text=True, capture_output=True)
    (target / "run.log").write_text(run.stdout + run.stderr)
    print(run.stdout + run.stderr, end="")
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
