"""One isolated book per mode, fresh native process for every readback."""
import itertools
import hashlib
import json
import os
import secrets
from pathlib import Path
import subprocess
import sys
import tempfile

engine, location = sys.argv[1:]
page = Path(location).resolve()
langs = list(json.loads(Path("tools/waste_exception_date_locales.json").read_text(encoding="utf-8")))
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

for route, mode in itertools.product(("pin","word"),("date","text")):
    with tempfile.TemporaryDirectory(prefix="waste-save-", ignore_cleanup_errors=True) as temp:
        home = Path(temp)
        env = os.environ.copy()
        env.update(HOME=temp, XDG_DATA_HOME=temp, XDG_CONFIG_HOME=str(home/"config"),
                   XDG_CACHE_HOME=str(home/"cache"))
        profile = home/"magnolie-organizer"
        profile.mkdir()
        file = profile/"daten.json"
        book = dict(version=6, syncEpoch="fixture380",
            einstellungen=dict(kalender=dict(muellkalenderAn=True), allgemein=dict(kalenderAuswahl=mode=="date")),
            muelltermine=[dict(id="fixture-"+lang, art="custom", name="Test "+lang, von="2032-01-01",
                              intervallTage=7, farbe="#456789") for lang in langs])
        password = ("".join(secrets.choice("0123456789") for _ in range(10)) if route=="pin"
                    else "Test-" + secrets.token_urlsafe(16))
        previous = None
        seen = set()
        for step in range(5):
            initial = digest(file) if step else "seed"
            result = home/f"{step}.json"
            args = [str(profile), str(result), str(step), mode, route]
            command = ([sys.executable, "tools/save380/gtk.py", str(page/"index.html")] if engine=="gtk"
                       else ["dotnet", str(page.parent/"Magnolie Organizer.dll")])
            print("START380", engine, route, mode, step, initial, flush=True)
            seed = json.dumps(book) if not step else ""
            subprocess.run(command+args, check=True, timeout=135, env=env,
                           input=(password+"\n"+seed+"\n").encode())
            data = json.loads(result.read_text(encoding="utf-8-sig"))
            assert data["pass"] and data["mode"]==mode and data["phase"]==step and data["checked"]==20, data
            assert data["staleRejected"] == (step==0)
            assert data["dialog"] == dict(route=route, locked=True, modal=True, submitted=1, closed=True)
            print("DIALOG380",engine,route,mode,step,"locked modal submitted-once closed",flush=True)
            rows = data["receipts"]
            assert [r["lang"] for r in rows] == (langs if step<4 else [])
            assert len({r["id"] for r in rows})==len(rows)
            if step:
                assert data["startDisk"] == initial == previous["cipher"]
                assert data["startPlain"] == previous["hash"]
            else:
                seen.add(data["startDisk"])
            for row in rows:
                assert len(row["hash"])==len(row["cipher"])==64 and row["hash"]!=row["cipher"]
                assert row["cipher"] not in seen
                seen.add(row["cipher"])
            if rows:
                previous = rows[-1]
            assert data["diskHash"] == digest(file) == previous["cipher"]
            envelope = json.loads(file.read_bytes())
            assert envelope["magnolie"]=="magnolie-verschluesselt" and envelope["fassung"]==2
            assert not {"muelltermine","syncEpoch","einstellungen"}.intersection(envelope)
            print("BOOK380",json.dumps(data,separators=(",",":")),flush=True)
print("PASS380",engine,"20 UI unlocks, 320 encrypted saves, 320 reopened series checks, 4 rejected stale saves and retries")
