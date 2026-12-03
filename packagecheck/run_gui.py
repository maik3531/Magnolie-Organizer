"""Run on a disposable macOS GUI runner against an already installed bundle."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

bundle, evidence, repo = map(lambda value: Path(value).resolve(), sys.argv[1:])
evidence.mkdir(parents=True, exist_ok=True)
driver = Path(__file__).with_name("contact-ui.js")
profile = Path.home() / "Library/Application Support/io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
document = profile / "organizer.json"
recovery = profile / "Recovery-macOS-Beta"
events = []
def step(message):
    print(message, flush=True)
    events.append(message)
    (evidence / "contact-ui-progress.json").write_text(json.dumps(events, ensure_ascii=False, indent=2))

def ax(action, argument=""):
    p = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(driver), str(bundle), action, str(argument)],
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=55)
    if p.returncode:
        raise RuntimeError(p.stderr.strip())
    return p.stdout.strip()

def wait(message, condition, seconds=25):
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        if condition():
            step(message)
            return
        time.sleep(.25)
    raise RuntimeError("Timeout: " + message)

def read_book(path=document):
    return json.loads(path.read_bytes())

def checkpoints():
    return set(recovery.glob("*.json"))

def launch():
    subprocess.run(["/usr/bin/open", "-n", "-a", str(bundle), "--args", "-AppleLanguages", "(en)", "-AppleLocale", "en_US"], check=True)
    wait("Launched exact installed bundle", lambda: ax("running") == "1")
    step(ax("settings", "observe"))

def quit_app():
    step(ax("quit"))
    wait("Normal application shutdown completed", lambda: ax("running") == "0")

expected = [
    ("vcf", "Jörg", "Müller", "joerg@example.org", "--02-29"),
    ("ldif", "Änne", "Bei,spiel", "aenne@example.org", "1980-04-03"),
]
def verify(count):
    book = read_book()
    rows = book["kontakte"]
    if len(rows) != count:
        return False
    for _, first, family, email, birth in expected[:count]:
        if sum(1 for row in rows if (row.get("vorname"), row.get("nachname"), row.get("email"), row.get("geburtstag")) == (first, family, email, birth)) != 1:
            return False
    assert book["futureRoot"] == {"test": "898"}
    return True

def field_changes(old, new, path=()):
    if type(old) != type(new):
        yield {"kind": "changed", "path": path, "before": old, "after": new}
    elif isinstance(old, dict):
        for key in sorted(old.keys() | new.keys()):
            child = path + (key,)
            if key not in old:
                yield {"kind": "added", "path": child, "after": new[key]}
            elif key not in new:
                yield {"kind": "removed", "path": child, "before": old[key]}
            else:
                yield from field_changes(old[key], new[key], child)
    elif isinstance(old, list):
        if len(old) != len(new):
            yield {"kind": "length", "path": path, "before": len(old), "after": len(new)}
        for i, (a, b) in enumerate(zip(old, new)):
            yield from field_changes(a, b, path + (i,))
    elif old != new:
        yield {"kind": "changed", "path": path, "before": old, "after": new}

def is_normalizer_default(change, before):
    if change["kind"] != "added" or len(change["path"]) != 3:
        return False
    group, i, field = change["path"]
    if type(i) is not int or group not in ("kontakte", "jahrestage"):
        return False
    if group == "kontakte":
        defaults = {
            "fotoManuell": False, "telefonGruppenAenderung": None, "telefonGruppenStand": None,
            "telefonGruppenTitelAenderung": None, "telefonWerteStand": None, "telefonWerteBeobachtet": None,
            "telefonWerteAenderung": None, "baumKontakt": None, "syncQuellen": {},
        }
        if before[group][i].get("email") == "aenne@example.org":
            defaults["vcardParameter"] = {}
    else:
        defaults = {"akzentFarbe": "", "icsSerienUid": "", "icsQuelleName": "", "icsQuelleId": "",
                    "syncKalenderUid": "", "syncQuellen": {}, "geaendert": 0}
    return field in defaults and type(change["after"]) is type(defaults[field]) and change["after"] == defaults[field]

def reopen(baseline, phase, allow_first_defaults=False):
    inode = document.stat().st_ino
    launch()
    quit_app()
    current = read_book()
    changes = list(field_changes(baseline, current))
    report = {
        "beforeInode": inode, "afterInode": document.stat().st_ino,
        "changes": changes, "originalContactUIDs": [r["uid"] for r in baseline["kontakte"]],
    }
    (evidence / (phase + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    unexpected = [c for c in changes if not (allow_first_defaults and is_normalizer_default(c, baseline))]
    assert not unexpected, phase + ": unexpected model changes: " + json.dumps(unexpected, ensure_ascii=False)
    assert verify(2), phase + ": missing or changed contact after reopening"
    assert report["afterInode"] != inode, phase + ": no new atomic write by reopened app"
    step(phase + ": " + str(len(changes)) + " normalization additions; all previous fields and values retained")
    return current

if not bundle.is_dir() or bundle.suffix != ".app" or profile.exists() or ax("running") != "0":
    raise SystemExit("A fresh disposable user profile, no running copy and an installed .app are required.")
profile.mkdir(mode=0o700)
seed = {"termine": [], "aufgaben": [], "kontakte": [], "notizen": [], "futureRoot": {"test": "898"},
        "einstellungen": {"allgemein": {"handbuchHinweisGezeigt": True}}}
document.write_text(json.dumps(seed))
document.chmod(0o600)
try:
    launch()
    for i, (fmt, *_details) in enumerate(expected):
        fixture = repo / ("magnolie-organizer/pruefungen/fixtures/golden-kontakt." + fmt)
        assert fixture.is_file()
        previous = checkpoints()
        step(ax("settings"))
        step(ax("import"))
        step(ax(fmt))
        step(ax("openPanel"))
        step(ax("chooseFile", fixture))
        step(ax("apply"))
        wait("Persisted correct "+fmt+" contact", lambda: verify(i + 1))
        after = checkpoints() - previous
        pre = [p for p in after if len(read_book(p)["kontakte"]) == i]
        assert len(pre) >= 2, "Missing mandatory pre-import snapshots for "+fmt
        step("Verified "+fmt+" pre-import checkpoints: "+str(len(pre)))
    quit_app()
    assert verify(2)
    normalized = reopen(read_book(), "first-reopen", allow_first_defaults=True)
    reopen(normalized, "second-reopen")
    step("Fresh process reopened both exact Unicode records and both birthdays")
    (evidence/"contact-ui-result.json").write_text(json.dumps({"result":"pass","formats":["VCF","LDIF"],
        "bundle":bundle.name,"system":subprocess.check_output(["sw_vers","-productVersion"],text=True).strip(),
        "arch":os.uname().machine,"lastProfileSHA256":hashlib.sha256(document.read_bytes()).hexdigest(),
        "observedNativePanels":2,"checkpointVerification":True,"normalCloseAndReopen":True},indent=2))
except Exception as exc:
    step("FAILED: "+str(exc))
    try:
        (evidence/"contact-ui-tree.txt").write_text(ax("inspect"))
        if ax("running") == "1": ax("quit")
    except Exception as inspection:
        step("Diagnostic: "+str(inspection))
    raise
