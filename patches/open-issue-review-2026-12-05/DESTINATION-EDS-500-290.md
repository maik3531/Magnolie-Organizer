# #500 und #290 – Aktualitätsabgleich 06.12.2026

Basis: v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; main 1621618ce8307cc862e476506546d058cfd73833. Notes v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a. 99 offene Issues einschließlich neuem #935, keine offenen PRs. Keine neue Implementierung oder native Tests.

## #500

[Issue-Übergabe](https://github.com/maik3531/Magnolie-Organizer/issues/500#issuecomment-7457354344); historischer [Codex-Kommentar](https://github.com/maik3531/Magnolie-Organizer/issues/500#issuecomment-6754692015), [Commit](https://github.com/maik3531/Magnolie-Organizer/commit/8aee0aae5551639d40b1384c3dbd320b50347c1c).

Vollständige rekursive Git-Trees, nicht abgeschnitten; diese sechs Blob-SHAs sind auf allen drei Pins identisch:

| Pfad unter magnolie-organizer-windows | Git-Blob |
|---|---|
| DeviceFileBackupLocations.cs | 41f7f06baf2d2d1bdfb5030c4a6e59a823dc4a33 |
| DeviceFileBackupRestore.cs | 2c777583e1552d8f299af7736da47ddeda00069b |
| DeviceFileDestinationAdmissions.cs | 18e3c007ed6caa66cf62a8e293345c6307b57a5d |
| DeviceFileMappedSource.cs | 60cbc0552928a4eafe595a0e7b3db2fd5a6ee036 |
| DeviceFileStoreDestinations.cs | 2347da2970ec79828e0a16667827d667f8774b62 |
| tests/DeviceFileDestinationAdmissionTests.cs | dd148b8c490a29cf8304afa24a17e66560c0a68b |

Vertragsdatei (Tag/main aed05c5ab2ef6f03d9996f9256c0c120f83c49f0) und Testregistrierung nicht identisch zum historischen Commit. Vollständige aktuelle Getterdatei gelesen: ReadNativeMediaDestination delegiert auf ReadOriginalLegacyDestination, ausdrücklich keine aktive Umschaltung. Historische 35 Windows-Gruppen laut Codex, keine neue native Ausführung. Aktiver Bearbeitungsvermerk respektiert. Keine Reaktivierung alter Rechte, keine Lockerung von HOLD.

## #290

[Issue-Übergabe](https://github.com/maik3531/Magnolie-Organizer/issues/290#issuecomment-7457351127); [Prävention #285](https://github.com/maik3531/Magnolie-Organizer/commit/3c73b07ad7a0a7a6759806c942f0878337e9741a); [Konsolidierung #267](https://github.com/maik3531/Magnolie-Organizer/issues/290#issuecomment-6861501441). Beide Vorgänger geschlossen, keine neue Doppelarbeit. Fünf vollständige Dateien je Pin geladen und verglichen:

| Pfad unter magnolie-organizer | Release-Blob | Main-Blob |
|---|---|---|
| debian/control | 0859c472b63e56c41935fd9e3f91df2884c4f8fe | identisch |
| debian/rules | 1da6ed6edc91869f9960062070f9323724fd7eb9 | identisch |
| debian/tests/gtk-webkit.py | 7227f8afa234df623d8a6d9e157436bdd9887cb4 | 091bc15742bdb542ac7efbb82bb816aa41cbeb8b |
| werkzeuge/release_bauen.sh | 545beab80ed1f78b0152f74919a4ce9f7c3ed80d | d48036b0bf69a3d29d3d567fba14f935ec7e108f |
| pruefungen/test_eds_adressbuch_sync.py | 87e7fe6482cc1cda8582a4d8e7d0e18ebe0fd1e0 | identisch |

19/19 statische Textbedingungen je Pin: dbus-daemon, Debian/Release je privates HOME, Bus und Runtime-Modus, jeweils fünf XDG-Pfade, GTK entfernter Hostbus, 0700, privater Bus, lokale VFS/Volume-Monitor, Exitweitergabe, fünf XDG-Pfade sowie vorhandene Tests fehlender Readback, fehlgeschlagener Write, keine Write-Retries. Kein Regressionstest ausgeführt. Gelesene Tests prüfen insbesondere keine Quellbaseline trotz fehlendem Readback; kein Fortschreiben bei remote Fehler; genau ein Versuch für schreibende EDS-Aufrufe. Historische lokale synthetische EDS-Tests kein Internetproviderbeleg. Kein Zugriff auf persönliche Konten/Dateien, keine Schreib-/Resetaktion; konkreter historischer Auslöser und legitimer Providerwrite offen. Kein neuer Patch auf Verdacht.

## #935

Neuer P1-Befund laut Issue: auf Linux-Integrationsbasis SAVED +9,384 s, END +10,546 s; auf #931-Kandidat +9,344 s/+10,517 s, beide lokale Aktivität am 12-s-Prüfpunkt noch nicht beendet. Kein eigener Lauf; genaue lokale Backupursache noch offen. Keine Verlängerung der Frist oder Lockerung von Schutzgrenzen. Kein Beleg für ausgelieferte Pakete.
