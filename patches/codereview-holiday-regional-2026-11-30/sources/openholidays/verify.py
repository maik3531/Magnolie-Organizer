#!/usr/bin/env python3
"""Verify retained licensed original responses and the six real region trees."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
COUNTS = {"IT": 126, "ES": 76, "PT": 328, "RO": 42, "SI": 214, "SK": 8}


def load_originals(folder, manifest):
    expected = [record["rawFile"] for record in manifest["records"]]
    assert len(expected) == len(set(expected)) == 142
    assert all(name.startswith("raw/") and Path(name).name == name.removeprefix("raw/")
               and name.endswith(".json") for name in expected)
    paths = list((folder / "raw").iterdir())
    assert all(path.is_file() and not path.is_symlink() for path in paths)
    names = [path.relative_to(folder).as_posix() for path in paths]
    assert len(names) == 142 and set(names) == set(expected), "exact original-response file inventory"
    return {name: (folder / name).read_bytes() for name in expected}


def validate(registry, manifest, raw):
    checks = 0
    def require(value, reason):
        nonlocal checks
        assert value, reason
        checks += 1
    require(set(registry["countries"]) == set(COUNTS), "six country identities")
    require(len(manifest["records"]) == 142, "actual response count")
    records = {}
    corrections = json.loads((HERE / "name-corrections.json").read_text())["corrections"]
    for source in manifest["records"]:
        body = raw[source["rawFile"]]
        require(hashlib.sha256(body).hexdigest() == source["sha256"], "raw source hash")
        require(len(body) == source["bytes"] and source["status"] == 200, "raw byte/status binding")
        values = json.loads(body)
        require(len(values) == source["records"], "raw record count")
        records[source["country"], source["endpoint"]] = values
    for country, count in COUNTS.items():
        profile = registry["countries"][country]
        expected, parents = [], {}
        def descend(nodes, ancestors):
            for node in nodes:
                code = node["code"]
                require(code.startswith(country + "-") and code not in expected, "country-bound unique original code")
                expected.append(code)
                parents[code] = list(ancestors)
                original = {n["language"].lower(): n["text"] for n in node["name"]}
                for language, name in original.items():
                    fix = next((c for c in corrections if c["code"] == code and c["language"] == language), None)
                    if fix:
                        require(name == fix["from"] and fix["to"] == original[fix["evidenceLanguage"]], "reviewed same-identity source label correction")
                        name = fix["to"]
                    label = profile["regionNames"][code][language]
                    require(label.endswith(" / " + name) if ancestors else label == name,
                            "original locality name preserved")
                descend(node.get("children", []), [code] + ancestors)
        descend(records[country, "Subdivisions"], [])
        require(len(expected) == count and profile["regions"] == expected, "complete exact provider metadata tree")
        require(profile["regionParents"] == parents, "only real parent ancestry")
        require(not records[country, "Groups"], "no hidden school group substitution")
        require(profile["allowAllRegions"] is False, "no union of mixed levels")
        require(profile.get("nameCorrections", []) == [c for c in corrections if c["code"].startswith(country + "-")], "all label corrections are declared")
        for kind, field in [("PublicHolidays", "public"), ("SchoolHolidays", "school")]:
            values = records[country, kind]
            for year in [2026, 2027, 2028]:
                count_in_year = sum(int(row["startDate"][:4]) <= year <= int(row["endDate"][:4]) for row in values)
                require(profile["availability"][field][str(year)] == count_in_year,
                        "available positive entries are not invented future years")
    require(registry["countries"]["SI"]["regionParents"]["SI-VR-SA-LU"] == ["SI-VR"], "missing intermediate prefix is not a parent")
    require(registry["countries"]["IT"]["regionParents"]["IT-TO-FI"] == ["IT-TO"], "Florence parent is Tuscany")
    labels = registry["countries"]["ES"]["regionNames"]
    for code, language, expected in [("ES-CN-LP-FV", "en", "Fuerteventura"), ("ES-CN-LP-FV", "ca", "Fuerteventura"),
                                      ("ES-CL-AV", "en", "Ávila"), ("ES-CT-GI", "en", "Girona"), ("ES-CL-SO", "de", "Soria")]:
        require(labels[code][language].endswith(" / " + expected), "independent reviewed locality label")
    for country in ["ES", "IT", "RO", "SI"]:
        require(registry["countries"][country]["availability"]["school"]["2027"] == 0,
                "years without captured positive school records remain a gap")
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-root", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    manifest = json.loads((HERE / "source-manifest.json").read_text())
    registry = json.loads((args.product_root / "contracts/holiday-provider-regions.json").read_text())
    raw = load_originals(HERE, manifest)
    checks = validate(registry, manifest, raw)
    mutations = [
        ("foreign-region", lambda r: r["countries"]["IT"]["regions"].append("DE-SN")),
        ("missing-region", lambda r: r["countries"]["PT"]["regions"].pop()),
        ("wrong-parent", lambda r: r["countries"]["SI"]["regionParents"].update({"SI-VR-SA-LU": ["SI-ZR"]})),
        ("prefix-parent-invention", lambda r: r["countries"]["SI"]["regionParents"]["SI-VR-SA-LU"].append("SI-VR-SA")),
        ("invented-future-dates", lambda r: r["countries"]["ES"]["availability"]["school"].update({"2027": 1})),
        ("all-levels-unioned", lambda r: r["countries"]["IT"].update({"allowAllRegions": True})),
        ("wrong-island-label", lambda r: r["countries"]["ES"]["regionNames"]["ES-CN-LP-FV"].update({"en": "Canary Islands / Las Palmas / Lanzarote"})),
    ]
    for name, mutate in mutations:
        bad = copy.deepcopy(registry); mutate(bad)
        try: validate(bad, manifest, raw)
        except AssertionError: pass
        else: raise AssertionError("Mutation not detected: " + name)
    # Reproduction is separate from the independent original-tree assertions.
    import build
    with tempfile.TemporaryDirectory(prefix="openholidays-originals-") as td:
        directory = Path(td); (directory / "raw").mkdir()
        (directory / "source-manifest.json").write_text(json.dumps(manifest))
        for name, body in raw.items(): (directory / name).write_bytes(body)
        reproduced, inventory, _ = build.build(directory)
        assert reproduced == registry
        assert inventory == json.loads((HERE / "provider-availability.json").read_text())
        encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        assert encode(reproduced) == (args.product_root / "contracts/holiday-provider-regions.json").read_bytes()
        assert encode(inventory) == (HERE / "provider-availability.json").read_bytes()
        sample_name = manifest["records"][0]["rawFile"]
        sample_path, sample_body = directory / sample_name, raw[sample_name]
        extra = directory / "raw/UNEXPECTED.json"
        original_mutations = [
            ("missing-original-file", sample_path.unlink, lambda: sample_path.write_bytes(sample_body)),
            ("changed-original-hash", lambda: sample_path.write_bytes(sample_body + b" "), lambda: sample_path.write_bytes(sample_body)),
            ("unexpected-original-json", lambda: extra.write_bytes(b"[]"), extra.unlink),
        ]
        for name, mutate, restore in original_mutations:
            mutate()
            try:
                try: validate(registry, manifest, load_originals(directory, manifest))
                except AssertionError: pass
                else: raise AssertionError("Original-file mutation not detected: " + name)
            finally:
                restore()
    report = {"ok": True, "actualOriginalResponses": 142, "auditedProviderCountries": 35,
              "selectableCountriesAdded": 0, "newRegionCountries": 6, "newRegionChoices": 794,
              "independentAssertions": checks, "rejectedMutations": [name for name, _ in mutations],
              "rejectedOriginalFileMutations": [name for name, _, _ in original_mutations],
              "originalResponseLayout": "142 individual raw/*.json files",
              "sourceManifestSHA256": hashlib.sha256((HERE / "source-manifest.json").read_bytes()).hexdigest(),
              "deterministicRegistryAndAvailabilityBytes": True,
              "completeWorldwideSchoolCoverage": False}
    if args.report: args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__": main()
