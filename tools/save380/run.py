"""One isolated book per mode, fresh native process for every readback."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

engine, location = sys.argv[1:]
page = Path(location).resolve()
langs = list(json.loads(Path("tools/waste_exception_date_locales.json").read_text(encoding="utf-8")))
skip = dict(datum="2032-01-08", ersatz="")
move = dict(datum="2032-01-15", ersatz="2032-01-17")
states = [[], [skip], [skip, move], [move], []]
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

for mode in ("date","text"):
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
        file.write_bytes(json.dumps(book).encode())
        file.chmod(0o600)
        for step in range(5):
            initial = digest(file)
            result = home/f"{step}.json"
            args = [str(profile), str(result), str(step), mode]
            command = ([sys.executable, "tools/save380/gtk.py", str(page/"index.html")] if engine=="gtk"
                       else ["dotnet", str(page.parent/"Magnolie Organizer.dll")])
            print("START380", engine, mode, step, initial, flush=True)
            subprocess.run(command+args, check=True, timeout=100, env=env)
            data = json.loads(result.read_text(encoding="utf-8-sig"))
            assert data["pass"] and data["mode"]==mode and data["phase"]==step and data["checked"]==20, data
            assert data["staleRejected"] == (step==0)
            rows = data["receipts"]
            assert [r["lang"] for r in rows] == (langs if step<4 else [])
            assert len({r["id"] for r in rows})==len(rows)
            assert all(len(r["hash"])==64 for r in rows)
            assert data["diskHash"] == digest(file) == (rows[-1]["hash"] if rows else initial)
            reopened = json.loads(file.read_text(encoding="utf-8"))
            assert reopened["syncEpoch"]=="fixture380"
            assert len(reopened["muelltermine"])==len(langs)==20
            for lang,t in zip(langs,reopened["muelltermine"]):
                assert t["id"]=="fixture-"+lang and t["intervallTage"]==7
                assert t.get("muellAusnahmen",[]) == states[min(step+1,4)]
                if step>=3:
                    assert "muellAusnahmen" not in t
            print("BOOK380",json.dumps(data,separators=(",",":")),flush=True)
print("PASS380",engine,"160 committed saves, 160 reopened series checks, 2 rejected stale saves and retries")
