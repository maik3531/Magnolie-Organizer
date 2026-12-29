"""Create an isolated page with the product IIFE, stopping after native unlock and normalization."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys

platform = sys.argv[1]
web = Path({"gtk": "magnolie-organizer", "edge": "magnolie-organizer-windows/app"}[platform]) / "web"
out = Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "magnolie-organizer/werkzeuge/zeitzonen_erzeugen.py",
                "--source", "port-adapters/timezones", "--output", out], check=True)
pairs = json.loads(Path("tools/waste_exception_date_locales.json").read_text(encoding="utf-8"))
langs = "ar be cs da de en es fr hi hsb it ja nb nl pl pt ru tr uk zh_CN".split()
assert set(pairs) == set(langs) and pairs["en"] == ["Original date", "Replacement date"]
assert pairs["de"] == ["Ursprüngliches Datum", "Ersatzdatum"]
assert all(len(p) == 2 and len({s.strip() for s in p if s.strip()}) == 2 for p in pairs.values())
catalogs = [f"i18n/{lang}.js" for lang in langs if lang != "en"]
(out / "i18n").mkdir(exist_ok=True)
for path in ["stil.css","qr-dialog.css","i18n.js", *catalogs]:
    shutil.copyfile(web / path, out / path)
source = (web / "anwendung.js").read_text(encoding="utf-8")
startup = '''  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }'''
assert source.count(startup) == 1
# Keep the entire lock path and the successful App.init through normalization.
# Stop before initializing unrelated services and dashboard widgets.
marker = "      DATEN = normalisiere(nutzlast.daten);"
assert source.index("    init(nutzlast) {") < source.index(marker)
source = source.replace(marker,marker+"\n      return; // #380 isolated form",1)
probe = Path(__file__).with_name("probe.js").read_text(encoding="utf-8")
injection = "  {\nconst pairs = " + json.dumps(pairs) + ";\n" + probe + "\n  }"
(out / "subject.js").write_text(source.replace(startup, injection), encoding="utf-8")
scripts = ["i18n.js", *catalogs, "normative-timezones.js", "subject.js"]
html = (web/"index.html").read_text(encoding="utf-8").split("<script",1)[0]
assert 'id="schreibtisch"' in html and 'href="stil.css"' in html
scripts.insert(0,"errors380.js")
(out/"errors380.js").write_text("""
window.errors380 = [];
window.addEventListener("error", event => {
  errors380.push(event.message || event.target.src || "script error");
  document.title = "FAIL " + errors380.join(" ");
}, true);
""",encoding="utf-8")
(out / "index.html").write_text(html + "".join(f'<script src="{p}"></script>\n' for p in scripts),
                                encoding="utf-8")
for p in (web / "index.html", web / "stil.css", web / "anwendung.js", web / "i18n.js", Path("tools/waste_exception_date_locales.json"),
          out / "subject.js", out / "normative-timezones.js"):
    print("SOURCE380", hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest(), p)
