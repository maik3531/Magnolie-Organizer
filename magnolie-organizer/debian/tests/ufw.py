#!/usr/bin/python3
"""Ruft die produktive UFW-Einrichtung aus dem installierten Programm auf."""

from package_runtime import load_organizer

m = load_organizer()
ok, fehler = m.baum_firewall_einrichten()
if not ok:
    raise SystemExit(fehler or "UFW-Einrichtung fehlgeschlagen")
