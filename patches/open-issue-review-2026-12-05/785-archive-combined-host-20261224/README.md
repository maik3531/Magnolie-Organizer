# #785 / #121 – kombinierter Swift-Hosttest der beiden bestehenden Archivoptimierungen, 24.12.2026

Basis main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0. Organizer/Handbuch v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, Notes 1.0.22 v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a / notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, Mac/Tablet 1.0.1 Beta. Release-Objekte, Tags, aktuelles main und beide REST-Issue-Seiten frisch gelesen: 135 offene Issues / 15 offene PRs; vollständige fachliche Einzelneubewertung offen. Beide geprüften Swift-Dateipfade fehlen am veröffentlichten v2.0.34-Tag (HTTP 404). Keine Behauptung über einen installierten Release-Fehler.

Nach [Codex-Anwendungscheck 8020541347](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-8020541347) ergänzen wir erstmals die Laufzeitprüfung BEIDER gelieferten Optimierungen zusammen im ordinary-Normalisierungsaufruf. Kein neuer Produktpatch. Die beiden bestehenden Einzelpatches bleiben unverändert und getrennt:
- [Graph](../785-archive-task-graph-sort-cache-20261224.patch) (SHA256 9cc398952519854b16469e999a3d102acea2195bfa4628f80351972bcf161ed6).
- [Zahlencache](../785-archive-numeric-cache-20261224.patch) (SHA256 3b35074d5f1635038331616db6490c1fd69df0268325f76eaf6c875bdec2a44d).

## Ausführung und Quellenbindung

Lokales git-DNS fehlgeschlagen; vollständige Swift-Dateien über GitHub-API gelesen und lokal rekonstruiert. Originalblobs exakt 0379868802d509a024ff13eb1e801552185a3e1d (ArchiveDocumentNormalization.swift) und ea285b60aa50240a7dabc49513180b56c992301d (ArchiveTaskGraph.swift). Die Änderungen der beiden früheren Patchdateien lokal rekonstruiert; Zielblobs exakt e34e685a5aaddf373fc5282cead91eb47d0feb66 und f9941e8cb643a4954db36285a5a4a117d00262c4. Damit identische Produktdateien wie im statischen Codex-Check; keine erneute Behauptung einer privaten Kandidatenprüfung.

Swift 6.2.1 Linux x86_64, -O. Beide VOLLSTÄNDIGEN Produktdateien gemeinsam kompiliert. Der Prüfaufruf führt ArchiveDocumentNormalization.normalize und darin checkNumbers und ArchiveTaskGraph.normalize aus. Kontrollierte Document.object-Ersatzfunktion verwendet echte Foundation-JSONSerialization, aber nicht den produktiven JSONKeys-Scanner; native Receipt-/ExactBook-/Hash-/Buchfunktionen sind nur nicht benutzte, abstürzende Doubles. Nur gültige syntaktische JSON-Eingaben, keine Behauptung zu Duplikatschlüsseln, AEAD, Picker, SaveACK, Gesamtrestore oder installierter Apple-Laufzeit. Quellnormalisierung ist keine Restorefreigabe. Die drei folgenden Runden sind Wiederholungen derselben Fixtures für die Messung, keine unabhängigen neuen Abdeckungsgruppen.

**10/10 Fallgruppen je Original und Kandidat** in jeder der drei finalen Runden. Vier positive Ausgaben pro Runde vollständig als sortiertes JSON gespeichert und bytegleich verglichen. Enthalten sind Schema 1/2/3, gleichzeitige Graphmigration mit Zyklus, doppelten UIDs, getrennten UTF8-Schreibweisen, Wiederholungstyp/Farbe, Geburtstags-/Jahrestagsdatum und unbekannte Felder. Negativ: unsicherer ganzzahliger Wert erst nach 3000 verschiedenen Tokens (auch nach Cache-Abschaltung), ungültiger Aufgabentyp, ungültiges Datum, Schemaabweichung, nicht erlaubte Jahresflag-Migration in Schema 3 und falscher Archivmarker.

Volumen: 20000 Aufgaben, 2230544 Bytes Eingabe mit wiederholten Zahlen und Aufgabengraph. Gemessen ist der ordinary-Normalisierungsaufruf einschließlich Foundation-JSON-Parse, ohne Aufbau der Eingabe oder Serialisierung der Ausgabe. Original 1.013979923, 0.823206158, 0.869980565 s; Kandidat 0.459944883, 0.488620051, 0.514338679 s. Median 0.869981 -> 0.488620 s, ca. 43.8% weniger Zeit in dieser synthetischen Hostprobe. Keine allgemeine Aussage über Archivimportleistung. Zuvor Pilotlauf 0.873450062 -> 0.555543167 s, ebenfalls zehn Gruppen und vier bytegleiche Ausgaben. Drei weitere orientierende Messpaare (1.011745231/0.623179967, 0.938492462/0.374904629, 1.049992658/0.689644607) nicht in den finalen Median eingerechnet; die finalen Runden kontrollierten jede vollständige Ausgabe erneut.

Reproduktion: die beiden Swift-Dateien aus der gepinnten main-Revision nach orig/ kopieren, die beiden bestehenden Patches auf einer getrennten Kopie new/ anwenden, Zielblobs wie oben prüfen. Harness-Dateien main.swift und support.swift in Arbeitsverzeichnis. Dann:
    mkdir -p origout newout
    swiftc -O orig/*.swift support.swift main.swift -o original
    swiftc -O new/*.swift support.swift main.swift -o candidate
    ./original origout
    ./candidate newout
    diff -qr origout newout

SHA256 Harness main.swift 72d85b7bfd72a2d73efdffeaac33789e0bed8714336eb3cc74ec742d2672dcac, support.swift cdfe471e8f1f1a4f13a0e4ed32129c017f5416c5d4a2ef14bf71a893adee558d. Gitblobs 275a5cc6a6f86783fb8910cb1e373e65c6f40df4 und 9b9447a444c6d6b15394f3852c801bd84a7ce4ff. Ergebnisdatei-Hashes und letzte drei Runden in results.log.

#128 neuer [Codex-Nachtrag 8020337701](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-8020337701): die sechs Mehr-Run-Cleanupgruppen wurden laut Codex mit Kotlin 2.4.21 aus dem privaten Kandidaten nochmals kompiliert und bestanden, die Methoden sind bytegleich zu main und beiden Notes-Release-Refs. Keine erneute eigene Cleanup-Wiederholung, kein vollständiger Android-Lifecycle. Gradle lokal fehlt weiterhin, #938 und #1387 nicht doppeln. #64/#75 native Nachweisgrenzen weiterhin offen. Nächster ältester unabhängiger freier Umfang #121 oder #128 nach frischem Abgleich, native Mac-Gesamtarchivkette und vollständige Android-Lifecycleprüfung getrennt offen. Keine Produkt-main-Übernahme, kein Release, keine Pause.
