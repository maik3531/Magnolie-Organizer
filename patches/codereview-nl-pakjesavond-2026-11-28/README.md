# #853 – Niederländischer Pakjesavond

Basis `f50b9ee48eacbd4c58c02722e78422ff73d6ac2c`; beide Ausgangsblobs `43d8568da8a544291c73d90fec35f3e19d74fdd2`. Erweiterung, kein neuer Fehlerbefund: Der 5. Dezember lieferte für NL kein Motiv. Jetzt eigenes SVG aus Schuh, Geschenk und Gedicht; bestehender 6. Dezember bleibt unberührt (keine historische oder religiöse Neubewertung dieses Legacy-Motivs). Konservativer Anzeigezeitraum ab 2000, kein behauptetes Ursprungsjahr. Keine Daten- oder Berechtigungsänderungen, keine gesetzliche Feiertagsbehauptung. Keine Zuordnung über UI-Sprache. Vorhandene SVG-/CSS-Darstellung und Druckregeln unverändert.

Quellen am 28.11.2026: [Niederländisches Tourismusportal – Sinterklaas 5. Dezember, Geschenke und Gedichte](https://www.holland.com/global/tourism/travel-essentials-1/winter), [Kenniscentrum Immaterieel Erfgoed – Schuhe, Pakjesavond und Gedichte](https://www.immaterieelerfgoed.nl/nl/sinterklaas-aanmelden). Eigenständige Pfade, keine Fremdgrafiken.

## Tatsächlich ausgeführt

magnolie-organizer/web/appearance.js: 43/63 → 63/63; 30688 Vergleichsdatumsfälle, 0 unerwartete Abweichungen
magnolie-organizer-windows/app/web/appearance.js: 43/63 → 63/63; 30688 Vergleichsdatumsfälle, 0 unerwartete Abweichungen

Vollständige Produktmodule im kontrollierten V8-DOM-Double-Host. Identische Vorher-/Nachher-Probe; exakte Kontext-Hunk-Anwendung und Rücknahme. Der Jahresvergleich prüft alle Tage in sechs Jahren und 14 Ländereingaben; ausschließlich die beabsichtigten NL-Datumsfälle dürfen abweichen. Die vorhandene Vorschau bleibt standardmäßig aus. Erste Probe hatte einen falschen numerischen SVG-Attributvergleich; auf den tatsächlichen Stringvertrag korrigiert, dann beide Quellen erneut geprüft. Keine Git-Anwendung (Checkout DNS blockiert), kein echtes DOM/Rendering/Druck, keine native Portprojektion und keine Handbuchänderung. [Einzelpatch](pakjesavond-853.patch), [Probe](probe.cjs), [Ergebnisse](results.json). Nach isolierter Patchanwendung: node magnolie-organizer/pruefungen/test-nl-pakjesavond-853.cjs /pfad/zum/checkout /pfad/zur/unveränderten/basis (zweiter Pfad optional, für Jahresvergleich).

#395: Codex hat den Messwerkzeugpatch bytegleich in 278244d8 übernommen und einen 30,554-s GTK-Piloten mit fünf Zyklen und 35 Messpunkten belegt ([Kommentar](https://github.com/maik3531/Magnolie-Organizer/issues/395#issuecomment-7245634976)); kein Monatslauf. #128 weiterhin umfangreiche Codex-Integration, Marker 8 unbeworben; #691 bereits übernommen. Keine neuen Issues, kein Produktmerge.
