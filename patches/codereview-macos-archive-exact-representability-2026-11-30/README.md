# #785 – ExactBook-Repräsentierbarkeitsgrenze (Teilpatch)

Basis main `8b319a8fa90a59f3124554b5275a3b340b1cdc62`. [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7274673733). Abhängig von der bereits gelieferten gewöhnlichen Normalisierung `0e4a873b446e25450643ae7ba734c0b055905138`, dem typgebundenen Helper/Receipt `bc06d53be694acf30d7322fe54ba9fa13a33d03b` und der nativen Auswahl `287d8f625ceaea2ceeb3bfb78e1ba53de91081a8` samt Vorgängern. Nicht allein auf barem main anwenden.

## Befund und Umsetzung

Der vorhandene separate ExactBook-Python-Lesekern prüft den Windows-Originalhash, bevor irgendeine Migration stattfindet. Das belegt noch nicht die sichere Repräsentierbarkeit im nativen Swift-/späteren JavaScript-Buch. Reproduktion am originalen Document.object mit Foundation und Double auf Linux: 1e-324 wird zu 0.0; 9007199254740993 wird in der Double-Projektion zu 9007199254740992.0. Dies ist eine Gefahr einer naiven künftigen Brücke, kein nachgewiesener Fehler eines bereits ausgelieferten Mac-ExactBook-Restores. Die gewöhnliche Migration weist ExactBook bereits ab. Negative Null kann bei erneuter JSON-Serialisierung verloren gehen.

Die neue separate Methode exactBook akzeptiert den gehaltenen Checked-Payload, bindet seinen Sourcehash, Kind, Fassung, Datenschema und die im Umschlag hinterlegte Archivprüfsumme erneut an den Receipt. Der bisherige Zahlencheck wird vor der nativen Objektprojektion genutzt; für ExactBook wird zusätzlich negative Null konservativ abgewiesen, für ordinary unverändert toleriert. Dokumentvertrag und Schlüsselprüfungen verwenden die vorhandene Document-Implementierung. Keine Schemamigration, kein Anheben der Version, keine Normalisierung von Serien, Aufgaben-IDs oder Geburtstagen; unrepräsentierbare Daten werden abgewiesen. Keine Hash-Ausweichroute. Die Originalhash-Validierung selbst muss weiterhin durch den zuvor gebundenen Helper erfolgen. Der native Buchvertrag erfordert die vier Bucharrays und schließt fremde Umschlagfelder aus. Die Methode prüft nicht die vollständige fachliche Renderer-/Restore-Repräsentation, verschafft keine Wiederherstellungsautorität und ist noch nicht in den Restore-Dispatcher eingebunden.

## Tatsächlich ausgeführt

Swift 6.2.1, Linux x86_64, Swift-5-Modus. Vollständige neue ArchiveDocumentNormalization.swift (Basis lokal exakt Gitblob 076bfb60dedd5cfb6151c20226300c9c0ff3496f), originaler Auszug von Document.object/encode/plain und JSONKeys aus Contract.swift (main-Blob 13c50cc3422441d3b1e2ed8d506f45b657b2e75f). Host.swift stellt ausschließlich Doubles für Checked/Receipt, BetaError, OpaqueUTF8Identity und den nicht verwendeten Aufgaben-Graph bereit; echtes SHA-256 über sha256sum. Die Archivhashes in der Probe sind kontrollierte Receipt-Werte, kein neuer Helper-/Writer-Nachweis. Roh-Foundation-Gegenprobe wie oben. Nach Korrektur des Raw-String-Trenners der Probe 24/24 gezielte Fälle: Schema 1–3, Erhalt von Farben/Serienart/IDs/Version/Datum, repräsentierbare Dezimalwerte, Unicode, bool/null, sechs numerische Ablehnungen, falsche Receipts/Umschläge, fehlende Bucharrays, doppelte und Swift-äquivalente Schlüssel, sichere Maximalganzzahl, ordinary-Negativnull und keine ordinary-Ausweichmigration. git apply --check/apply/cmp sowie rückwärts --check/apply/cmp auf dem isolierten Basisbaum bestanden.

Reproduktion mit den vier Swift-Dateien dieses Verzeichnisses:
```sh
swiftc -swift-version 5 ArchiveDocumentNormalization.swift Host.swift ContractExcerpt.swift probe.swift -o probe
./probe
```

[Log](results.log). Keine native Apple-/WKWebView-/Produkt-SwiftPM-/Helper-/.NET-Writer-/Restore-Ende-zu-Ende-Abnahme. Kein 384-MiB-Stresstest. Kein Beleg byteidentischer Wiederherstellung des originalen Windows-Archivs, das geprüfte Original bleibt unmodifiziert. Bei ExactBook muss die beabsichtigte spätere Epoch-/Recovery-Transformation separat ausdrücklich autorisiert und der tatsächliche Ausgabehash überprüft werden; numerische Schreibweisen und die gesamte Renderer-Repräsentation sind nicht durch die Stichprobe garantiert.

## Quellenbindung und Artefakte

- [Patch](archive-exact-representability-785.patch) Gitblob 74918c68c2ceffeeaa28964a0e157fc71477d07b, SHA-256 1856544fb9d697ed58d1c9d481ccaafa3e8d0f23000a0db48b36bca9f98897b9.
- [Getestete Quelle](ArchiveDocumentNormalization.swift) Blob 7e7ae7fc0796610476443d523aa75494252e1214, SHA-256 c7e0568dc37e406e29f4b8b8432d3ce302543b99c0abcc458f4512b7afef968d.
- [Probe](probe.swift) Blob 114f42acf8169ce1fb432506235ad9f3565c3936, [Host](Host.swift) Blob 358be8fb0b8b3da5a0b7b53751e165a8d87bd86c, [Contract-Auszug](ContractExcerpt.swift) Blob 9a79be1e4b09a91cd2b149b405787104426daed9, [Log](results.log) Blob 460f0333ae3872f1fc1785a2875d0cd25c899e6a.

## Rest und Koordination

#785 bleibt Teilumfang. Nächster Schritt: getrennten ExactBook-/ordinary-Datenhandoff in abgesicherten NativeBookRestore-Pfad mit lokaler Quellenautorität, Recovery/Epoch/SaveACK, wirklichem Renderer-Abgleich, Größen-/Speichergrenzen und anschließend Dispatcher/UI/Übersetzungen. Bestehende NativeBookRestore.swift (main-Blob 6d9ea5b2fb69e37ed31e785fa217efb066f098f8) prüft den Hash der tatsächlich publizierten Ausgabe mit neuer Epoche, nicht den Windows-ExactBook-Originalhash. Beide Hashdomänen getrennt halten.

#860 Mehrquellenarbeit ist nach jüngstem [Bearbeitungsvermerk](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7274235325) durch den manuellen Lauf reserviert. Keine konkurrierende Kalender-/Provideränderung. Kein neues Issue, kein Produkt-main-Merge, kein Release. Gesamtabschluss nicht erfüllt.
