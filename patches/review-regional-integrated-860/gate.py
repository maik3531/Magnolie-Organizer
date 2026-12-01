"""Refs #860: actual generator with a temporary regional policy; never activate."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("generator", root / "tools/generate_holiday_catalog.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)
catalog, _ = generator.validated_catalog()
provider = json.loads(generator.PROVIDER_REGIONS_SOURCE.read_text())
routing = json.loads(generator.ROUTING_SOURCE.read_text())
assert generator.validated_routing(catalog, provider, routing) == routing
print("Positive current registry: accepted", flush=True)
if sys.argv[1:] == ["--baseline"]:
    fixture = copy.deepcopy(routing)
    rule = next(p for p in fixture["policies"] if p["country"] == "PL")
    rule["managedRegions"] = ["PL-MZ"]
    # The original generator silently ignores the extra ownership field.
    assert generator.validated_routing(catalog, provider, fixture) == fixture
    print("Baseline accepts unimplemented regional policy", flush=True)
    sys.exit(0)
assert sys.argv[1:] == []
# Valid existing source data; only policy ownership changes. Also exercise
# invalid/empty forms: none must become an implicit country-wide fallback.
for value in (["PL-MZ"], [], None, "PL-MZ", ["PL-MZ", "PL-MZ"], ["DE-SN"]):
    fixture = copy.deepcopy(routing)
    rule = next(p for p in fixture["policies"] if p["country"] == "PL")
    rule["managedRegions"] = value
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "routing.json"
        f.write_text(json.dumps(fixture), encoding="utf-8")
        with patch.object(generator, "ROUTING_SOURCE", f):
            try:
                generator.generated_files(catalog)
            except AssertionError as exc:
                assert "Regional ownership not yet enabled" in str(exc), exc
            else:
                raise AssertionError(f"Generator allowed regional activation: {value!r}")
    print("Rejected at activation boundary:", repr(value), flush=True)
print("Generator activation gate: 6/6 rejected; current registry accepted.")
