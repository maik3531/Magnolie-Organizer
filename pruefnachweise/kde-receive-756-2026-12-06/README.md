# Linux-KDE-Connect-Prüfpatch #756 / #916 – 6. Dezember 2026

Produktbasis: `ae9d8123967ad2643b274294e0db1874d884b53d`.
Der Prüfpatch ändert nur Prüfwerkzeuge und Dokumentation.

- [Originaler Matrixbericht](linux-main.json): 24 Fälle mit echtem gegenseitig
  gepinntem Kontroll- und Payload-TLS, 18 bestanden / 6 fehlgeschlagen.
- [Zusammenfassung der gezielten Hosttests](host-tests.json): 53 bestanden,
  darunter 18 neue Werkzeugtests; keine Fehler oder übersprungenen Tests,
  123 nicht zum ausgewählten Umfang gehörende Fälle abgewählt. Die Datei enthält
  die Einzeltestnamen und die Hashes der geprüften Tests. Sie ist eine aus dem
  JUnit-Ergebnis abgeleitete Zusammenfassung ohne Hostname oder lokale Pfade.
- [Prüfvertrag und reproduzierbare Aufrufe](../../magnolie-organizer/pruefungen/KDE-RECEIVE-PROBE.md).

Die fehlgeschlagenen Fälle sind beabsichtigt sichtbar gehaltene Befunde am
geprüften Produktstand. Sie sind keine bestandene Produkt- oder Paketabnahme.
Die privaten Korrekturpins aus den Abschlusskommentaren von #756 wurden in
diesem Lauf nicht geprüft. Ihre Übernahme und anschließende erneute Prüfung
sowie die echte Geräteabnahme bleiben im offenen Folgeumfang von #916.

Der JSON-Bericht enthält ausschließlich synthetische Fixture-Dateinamen und
Hashes, festgelegte Phasen-/Fehlerklassen, Zähler und Quellbindungen. Temporäre
Identitäten, Schlüssel, echte Geräteangaben und absolute Profildateipfade sind
nicht enthalten. Git-HEAD und Modulhashes bezeichnen den geprüften Produktstand;
die separaten Prüferhashes bezeichnen die dabei ausgeführten neuen Werkzeuge.
