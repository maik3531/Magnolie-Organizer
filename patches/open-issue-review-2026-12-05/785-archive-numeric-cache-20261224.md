# #785/#121 – begrenzter Zahlentoken-Cache im Mac-Gesamtarchiv (24.12.2026)

Basis: main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0, Datei magnolie-organizer-macos/Sources/BetaCore/ArchiveDocumentNormalization.swift, Originalblob 0379868802d509a024ff13eb1e801552185a3e1d (10549 Bytes), Kandidat e34e685a5aaddf373fc5282cead91eb47d0feb66. v2.0.34 enthält diese Datei nicht (404). Kein Befund am veröffentlichten Mac-Paket. #785 passend; Suche offene/geschlossene Issues zu Archiv/Zahlen und ArchiveDocumentNormalization, jüngste #785-Kommentare und #121/#128/#938/#113 geprüft. Eigene Teilreservierung 8016748043, keine fremden Picker-/Restore-/Provider-/Paketpfade.

Änderung: nur erfolgreich geprüfte rohe ASCII-Zahlentokens in demselben Aufruf und exactBook-Modus merken, maximal 1024 Einträge. Nach voller Kapazität und 1024 aufeinanderfolgenden Misses Cache abschalten und freigeben, danach unveränderte Prüfung. Originale Zahlengrenzen, negatives Null im ExactBook, Scanner, Anwendungs-/Hash-/Berechtigungsgrenzen unverändert. Keine Änderung des vorigen Graphpatches; beide berühren unterschiedliche Dateien. 1024/1024 bewusst als begrenzte Heuristik gewählt.

Patch: Gitblob 16a9dcc60b66dc6d1e31597d682a829dd5e6c615, SHA256 3b35074d5f1635038331616db6490c1fd69df0268325f76eaf6c875bdec2a44d. Lokale vollständige Originaldatei per git hash-object an Remote-Blob gebunden; git diff --check, Reverse-Check, Rücknahme, cmp, Apply-Check, Anwendung, cmp erfolgreich. Swift 6.2.1 Linux x86_64 Intel Xeon Platinum 8370C, swiftc -O. Extraktion der unveränderten drei numerischen Methoden aus vollständigen Original-/Kandidatdateien mit Hashprüfung, nur gleichdateiiger Wrapper für privaten Scanner; kein Stub der numerischen Prüfung. 48 identische Fallausgaben (24 je Modus: 12 gültig, 7 ungültig, 5 negative Nullwerte), davon 43 explizite Erwartungen und 5 gewöhnliche negative Nullwerte als beobachteter Vergleich, plus 3 Modusisolations-Assertions pro Variante. Ablehnung auch nach Cache-Sättigung/-Abschaltung, quoted/escaped Tokens, Genauigkeitsverlust, exponent overflow/underflow, >128 Bytes. Der Scanner allein ist kein vollständiger JSON-Syntaxvalidator. Keine vollständige Archiv-/Restore-Integration oder Mac-native Abnahme.

Je 100000 Tokens, 3 Messungen je Fall/Modus (ein Host; Kandidat zuerst), Median Sekunden:
| Fall | Modus | Original | Kandidat |
|---|---|---:|---:|
| wiederholt | ordinary | 0.499754 | 0.013318 |
| wiederholt | exact | 0.511518 | 0.013213 |
| gemischt (50% 0, sonst verschieden) | ordinary | 0.448331 | 0.291761 |
| gemischt | exact | 0.448083 | 0.290442 |
| verschieden | ordinary | 0.526504 | 0.550588 |
| verschieden | exact | 0.528656 | 0.549053 |

Vorlauf nur fester Cache, bei rein verschiedenen Tokens deutlicher Mehraufwand; deshalb adaptive Abschaltung ergänzt, alle finalen Prüfungen und Messungen neu. Final weiterhin ca. 4–5% langsamer bei ausschließlich verschiedenen Zahlen, keine garantierte Gesamtimport- oder Apple-Beschleunigung. Windows/Linux Organizer-Parser nicht geändert. Keine CI, keine Installation, kein Merge/Release. Lokaler Git-DNS-Fehler; API für Basis/Übergabe. Reproduktion: vollständige Originaldatei am Basiscommit kopieren, Patch anwenden, Extract-Skript mit Datei, erwartetem Blob und Ziel aufrufen; je extrahierte Datei mit Probe über swiftc -O kompilieren, beide ausführen, Nicht-Benchmark-Zeilen vergleichen. Original- und Kandidat-Logs enthalten echte gemessene Zeiten und Fallausgaben.

17 Releases/Assets erneut gelesen: Organizer/Handbuch 2.0.34 v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, Notes 1.0.22 v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a / notes-v1.0.22 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, Mac/Tablet 1.0.1 Beta. 134 offene Issues/15 PRs nach ursprünglicher Erstellung. #128/#691 frühere Fixes Vorfahren main (850/0, 851/0), #912 geschlossen. Vollständige fachliche Einzelneubewertung offen.
