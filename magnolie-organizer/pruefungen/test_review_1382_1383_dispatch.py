"""CI-only combined anniversary dispatch probe. No native notification or real account."""
import copy
from datetime import datetime, timedelta
from pathlib import Path
import sys
import pytest
from modul_laden import quellmodul_laden

@pytest.mark.parametrize("kind", ["birthday", "wedding-anniversary", "death-anniversary", "Personal milestone"])
def test_year_boundary_dispatch(monkeypatch, kind):
    monkeypatch.setitem(sys.modules, "gi", None)
    native = quellmodul_laden("review_combined_anniversary", Path(__file__).resolve().parents[1] / "bin/magnolie-organizer")
    monkeypatch.setattr(native, "_", lambda x: x)
    state = {}
    calls = []
    outcome = [""]
    def save(value):
        state.clear()
        state.update(copy.deepcopy(value))
        return True
    def notify(title, body, style, **kwargs):
        calls.append((title, body, kwargs))
        return outcome[0]
    monkeypatch.setattr(native, "erinnerung_zustand_lesen", lambda: copy.deepcopy(state))
    monkeypatch.setattr(native, "erinnerung_zustand_schreiben", save)
    monkeypatch.setattr(native, "melden", notify)
    monkeypatch.setattr(native, "wecker_notiz", lambda text: None)
    monkeypatch.setattr(native, "ton_abspielen", lambda *args, **kwargs: None)
    data = {"jahrestage": [{"id": "fixture", "name": "Fixture", "datum": "--12-31", "typ": kind}]}
    cfg = dict(an=True, art="notification", stil="magnolie", aufgaben=False, jahrestage=dict(an=True, tage=0, amTag=True, stunde=23))
    run = lambda now: native._erinnerungslauf_aus_daten(data, now, cfg)
    due = datetime(2026, 12, 31, 23)
    key = "jt-fixture-2026-0"
    assert run(due + timedelta(hours=2))["gemeldet"] == 0
    assert len(calls) == 1 and key not in state["gemeldet"]
    outcome[0] = "magnolie"
    assert run(due + timedelta(hours=14))["gemeldet"] == 1
    assert len(calls) == 2 and key in state["gemeldet"]
    assert calls[-1][1] == "Fixture: %s — 2026-12-31" % native.jahrestag_typ_text(kind)
    assert run(due + timedelta(hours=14))["gemeldet"] == 0
    assert len(calls) == 2
    state.clear()
    assert run(due + timedelta(hours=14, microseconds=1))["gemeldet"] == 0
    assert len(calls) == 2 and key not in state["gemeldet"]
