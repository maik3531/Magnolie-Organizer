"""Isolated Windows CI fixture only. Do not copy upstream XPIs to real profiles."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

root = Path(__file__).resolve().parents[2]
p = root / "magnolie-organizer-windows/werkzeuge/account_runtime.py"
src = p.read_text(encoding="utf-8")
# hash-object uses the repository's canonical filters when a path is supplied;
# compare the canonical Git blob directly, irrespective of Windows CRLF checkout.
assert subprocess.check_output(["git", "rev-parse", "HEAD:magnolie-organizer-windows/werkzeuge/account_runtime.py"], cwd=root, text=True).strip() == "ad5a1e3f2ae5b11085c4898a591b073fbc914a1e"
runtime, cache = map(lambda value: Path(value).resolve(), sys.argv[1:])
runner = Path(__import__("os").environ["RUNNER_TEMP"]).resolve()
assert runtime.parent == runner and cache.parent == runner
assert runtime.name == "owner-runtime" and cache.name == "owner-downloads"
assert src.count('!= "157.*"') == 1
assert src.count('gecko["strict_max_version"] = "158.*"') == 1
ns = {"__file__": str(p), "__name__": "review_272"}
exec(compile(src.replace('!= "157.*"', '!= "160.*"').replace("158.*", "160.*")
             .replace("5.3.8", "5.3.9").replace("5.3.11", "5.3.13"), str(p), "exec"), ns)
specs = copy.deepcopy(ns["COMPONENTS"])
# The earlier replacement also changes version strings in notices, not the
# pinned URLs/digests used here: replace both full specs explicitly.
specs["tbsync"].update(version="5.3.9", url="https://github.com/jobisoft/TbSync/releases/download/v5.3.9/tbsync_5_3_9_beta.xpi", sha256="576f53a3131ff5cad8fbf7391d55790b8cefdd5a71e9d165c47d6c6c311bc0f0")
specs["eas"].update(version="5.3.13", url="https://github.com/jobisoft/EAS-4-TbSync/releases/download/v5.3.13/eas-4-tbsync_5_3_13_beta.xpi", sha256="44225e7fe914dadf3e56e528d2d016c753d379d238a1c2470ec55670b3fdd3ad")
ns["COMPONENTS"] = specs
marker = runtime / "runtime.json"
old = json.loads(marker.read_text(encoding="utf-8"))
assert old["thunderbird"] == specs["thunderbird"]
assert old["tbsync"]["version"] == "5.3.8" and old["eas"]["version"] == "5.3.11"
ns["prepare_extensions"](runtime, cache)
for name, suffix in (("tbsync", ".4"), ("eas", ".2")):
    spec = specs[name]
    xpi = runtime / "magnolie-extensions" / (spec["id"] + ".xpi")
    with zipfile.ZipFile(xpi) as z:
        m = json.loads(z.read("manifest.json"))
        gecko = m["browser_specific_settings"]["gecko"]
        assert m["version"] == spec["version"] + suffix
        assert gecko["id"] == spec["id"] and gecko["strict_min_version"] == "153.0" and gecko["strict_max_version"] == "160.*"
        assert "update_url" not in gecko
        assert z.read("modules/" + name + "-managed.mjs") == (p.parents[1] / "app/account-bridge" / (name + "-managed.mjs")).read_bytes()
    print("272 TEMPORARY PROVIDER", name, m["version"], hashlib.sha256(xpi.read_bytes()).hexdigest(), flush=True)
marker.write_text(json.dumps(specs, indent=2) + "\n", encoding="utf-8")
assert p.read_text(encoding="utf-8") == src
