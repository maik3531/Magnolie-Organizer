#!/usr/bin/env python3
"""Check independently reviewed MEN facts against the exact embedded product source."""
import hashlib
import json
from pathlib import Path


def main():
    package = Path(__file__).resolve().parents[1]
    evidence = package / "sources/men"
    profile = json.loads((evidence / "source-profile.json").read_text())
    routing = json.loads(Path("contracts/holiday-source-routing.json").read_text())
    actual = routing["sources"]["pl-men-general"]
    assert all(actual[key] == value for key, value in profile.items()), "Product differs from reviewed source profile"
    calendar = actual["calendar"]
    canonical = json.dumps(calendar, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(canonical).hexdigest() == actual["revision"] == "415f6d9db3c61306f0752ccb057d12dcff4b66328ebce165982538adea256dd6"
    assert calendar["schoolCoverage"] == calendar["publicCoverage"] == {}
    assert len(calendar["entries"]) == 15 and len(actual["regions"]) == 16
    assert actual["requiresRegion"] and actual["scope"] == "general-public-school"
    assert {(policy["country"], policy["art"]) for policy in routing["policies"]} == {("PL", "school-holiday")}
    assert {row["art"] for row in calendar["entries"]} == {"school-holiday"}
    assert all(row["sourceRecordId"].startswith("winter-") for row in calendar["entries"] if row["von"].startswith("2028"))
    assert not any(row["von"].startswith("2029") for row in calendar["entries"])
    print(json.dumps(dict(ok=True, source="pl-men-general", revision=actual["revision"],
                         intervals=15, regions=16, fullYearReplacementAuthority=False)))


if __name__ == "__main__":
    main()
