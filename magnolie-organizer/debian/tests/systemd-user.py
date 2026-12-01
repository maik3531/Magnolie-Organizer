#!/usr/bin/python3
"""Schaltet den echten benutzereigenen Erinnerungsdienst ein oder aus."""

import sys

from package_runtime import load_organizer

m = load_organizer()
ergebnis = m.erinnerungsdienst_einrichten(sys.argv[1] == "enable")
if not ergebnis.get("ok"):
    raise SystemExit(ergebnis.get("fehler") or "Erinnerungsdienst fehlgeschlagen")
