"""Refs #860: use the exact patched Linux test host for desktop roundtrip inputs."""
import json
from pathlib import Path
import sys
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "magnolie-organizer/pruefungen"))
from test_holiday_regional_ownership import RegionalOwnershipTests
host = RegionalOwnershipTests()
host.setUp()
host.profile.update(name="Synthetic school test only", url="https://example.invalid/school",
                    reviewedOn="2026-12-01")
keys = ("name", "url", "provider", "country", "art", "status", "revision", "reviewedOn",
        "requiresRegion", "regions", "years", "scope")
routing = host.routing
metadata = {"schemaVersion": routing["schemaVersion"], "sources": {
    sid: {k: profile[k] for k in keys} for sid, profile in routing["sources"].items()},
    "policies": routing["policies"], "publicRegionAliases": routing.get("publicRegionAliases", {})}
owned = host.fetch("DE-SN")
sibling = host.fetch("DE-BY")
host.profile["status"] = "blocked"
blocked = host.fetch("DE-SN")
host.profile["status"] = "verified"
assert len(host.host.schools(owned)) == len(host.host.schools(sibling)) == 1
assert not host.host.schools(blocked)
assert all(not any(r["art"] == "school-holiday" for r in result["abrufbereiche"])
           for result in (owned, sibling, blocked))
Path(sys.argv[1]).write_text(json.dumps({"metadata": metadata, "owned": owned, "sibling": sibling,
    "blocked": blocked}, ensure_ascii=False), encoding="utf-8")
print("Actual patched Python router emitted three controlled responses.")
