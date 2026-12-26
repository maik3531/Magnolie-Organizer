"""Synthetic regression for the real anniversary scheduler; no OS delivery."""
import ast
import sys
from datetime import datetime, timedelta
from pathlib import Path


def load(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names = {"_jahrestag_im_jahr", "faellige_jahrestage"}
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == 2
    env = dict(datetime=datetime, _maschinen_datum=lambda value: value,
               _maschinen_monat_tag=lambda value: value[-5:] if isinstance(value, str) else None,
               gruppen_ausschluss_pruefer=lambda _: lambda row: row.get("excluded", False),
               jahrestagstext=lambda *args: ("heading", "body"))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)
    return env["faellige_jahrestage"]


def checks(run):
    cases = []
    def add(name, ok):
        cases.append((name, bool(ok)))
    def schedule(now, hour=23, day="--12-31", lead=0, on=True, receipt=None, excluded=False):
        row = dict(id="fixture", name="Fixture", typ="birthday", datum=day, excluded=excluded)
        return run({"jahrestage": [row]}, now, ergebnis=receipt,
                   tage_vorher=lead, auch_am_tag=on, stunde=hour)
    for hour in range(24):
        due = datetime(2026, 12, 31, hour)
        for now in (datetime(2027, 1, 1), datetime(2027, 1, 1, 1),
                    datetime(2027, 1, 1, 13), datetime(2027, 1, 1, 13, 1),
                    datetime(2027, 1, 1, 14), datetime(2027, 1, 2)):
            result = schedule(now, hour)
            expected = now - due <= timedelta(hours=14)
            old = "jt-fixture-2026-0"
            entries = result["faellig"]
            add(f"hour={hour} now={now.isoformat()} delivery and receipt", (len(entries) == 1 and entries[0]["id"] == old and entries[0]["datum"] == "2026-12-31" and entries[0]["beginn"] == due.strftime("%Y-%m-%d %H:%M") and old in result["zustand"]["gemeldet"]) if expected else not entries and old not in result["zustand"]["gemeldet"])
    now = datetime(2027, 1, 1, 1)
    old = "jt-fixture-2026-0"
    old_lead = "jt-fixture-2026-2"
    state = {"faellig": [], "verpasst": [], "zustand": {"gemeldet": {old: "2026-12-31 23:00"}, "letzter_lauf": ""}}
    res = schedule(now, receipt=state)
    add("existing receipt prevents duplicate", not res["faellig"] and res["zustand"]["gemeldet"][old] == "2026-12-31 23:00")
    res = schedule(now, lead=2)
    add("old advance not retroactively marked", old_lead not in res["zustand"]["gemeldet"])
    add("excluded group remains excluded", not schedule(now, excluded=True)["faellig"])
    add("other date not marked for previous year", not any(key.startswith("jt-fixture-2026-") for key in schedule(now, day="--05-10")["zustand"]["gemeldet"]))
    add("previous-year advance-only remains absent", not schedule(now, lead=2, on=False)["faellig"])
    add("current-year punctual", schedule(datetime(2027, 1, 1, 23), day="--01-01")["faellig"][0]["id"] == "jt-fixture-2027-0")
    add("next-year advance punctual", schedule(datetime(2026, 12, 30, 23), day="--01-01", lead=2)["faellig"][0]["id"] == "jt-fixture-2027-2")
    add("next-year advance after midnight", schedule(datetime(2026, 12, 31, 1), day="--01-01", lead=2)["faellig"][0]["id"] == "jt-fixture-2027-2")
    add("leap fallback", schedule(datetime(2027, 2, 28, 23), day="--02-29")["faellig"][0]["datum"] == "2027-02-28")
    add("ordinary day unchanged", schedule(datetime(2027, 5, 10, 23), day="--05-10")["faellig"][0]["id"] == "jt-fixture-2027-0")
    return cases


def test_year_boundary():
    source = Path(__file__).resolve().parents[1] / "bin/magnolie-organizer"
    failures = [name for name, ok in checks(load(source)) if not ok]
    assert not failures, failures


if __name__ == "__main__":
    results = checks(load(sys.argv[1]))
    for name, ok in results:
        if not ok:
            print("FAIL", name)
    print(f"{sum(ok for _, ok in results)}/{len(results)} passed")
    sys.exit(not all(ok for _, ok in results))
