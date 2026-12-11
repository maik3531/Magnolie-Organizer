# #972 – veraltete DAV-Testfixture

Basis main 63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e; Testblob 55ad26bd27a508620231b81de4ffce67b53809d4, identisch in v2.0.34. Original-Kontomodul 2313f17cdfc955a636e57d89053b1261c5f653d0; DAV-Modul 2e0deac57f55ad3d2bc23357fe285a02a9b67594.

Der alte Test übergibt SimpleNamespace, obwohl der native Konstruktor den exakten NextcloudSettingsStore-Typ verlangt. Der korrigierte Test instanziiert den echten Store ohne Kontoanlage, verbietet Buch-, Snapshot-, Konfigurations- und Credential-Lesezugriffe und prüft, dass keine Konfigurationsdatei entsteht. Ein separater Negativtest erhält die native Typgrenze. Nur Testcode, keine Änderung der Produktrechte oder #967-Worker.

Textuelle exakte Vorwärts-/Rückwärtsrekonstruktion bestanden. Workflow prüft Originalfehler, Git-Anwendung, beide gezielten Tests, die vollständige betroffene Credential-Testdatei und Rücknahme. CI-Ergebnis noch offen. Keine installierte Abnahme, kein Live-Konto, keine Produkt-main-Änderung oder Veröffentlichung.
