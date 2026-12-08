# #683 — Mac DAV: unvollständiger Legacy-Hash und fehlende Remote-Ressource

08.12.2026 · P1 Datenintegrität · **abgegrenzter, hostgeprüfter Quellkandidat, keine vollständige DAV-Implementierung**.

Basis main e002438e3594f0102c76f7ca9370ab6602b55584; Release v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (Mac-Asset 1.0.1 Beta, keine geprüfte DMG-Quellbindung). Planner-Blobs main e19a366f2516aae3bd594e600d135b5ad0051764 / Tag e1b59adc5885159240428abb289cb1d24a40ac3b; Baseline main dabf478e512cf6ddc3f37228448f71ba36398b25 / Tag f79c0b4d02bf9296800b6e0831b67dc80223dd38. Der gesamte Remote-Absence-Zweig und die Legacy-Projektionsmethode sind zwischen beiden Pins textgleich.

Der Legacy-Hash für Termine (linux-calendar-2) und Aufgaben (linux-1) enthält akzentFarbe nicht. Der bisherige Remote-Absence-Zweig behandelt den unveränderten Legacy-Hash als sichere lokale Lösch-/Entbindungsentscheidung. Bei einer einzigen Quelle wird die Zeile aus dem Kandidaten entfernt, bei mehreren Quellen der bisherige DAV-Quellenbezug abgetrennt. Eine nur lokal geänderte Farbe kann dabei nicht erkannt werden. Kein tatsächlich eingetretener Anwenderdatenverlust behauptet: der pure Planer ist noch nicht durch einen vollständigen Mac-DAV-Koordinator in einen dauerhaften Buchabschluss integriert.

**Korrekturentscheidung:** Wenn ausschließlich ein alter, inhaltsunvollständiger Hash für die lokale Clean-Annahme vorliegt, bei fehlender Remote-Ressource weder löschen noch neu hochladen. Lokalen Datensatz unverändert erhalten und den alten Baseline-Eintrag (Format, Hashes, ETag, Herkunft, Schlüssel) für den nächsten Lauf beibehalten, nicht zu einem nativen bestätigten Eintrag hochstufen. Der Plan exponiert quarantinedRemoteAbsences als separate ungelöste Anzahl für den späteren Koordinator. Eine legitime Remote-Löschung mit Legacy-Basis wird bewusst nicht automatisch vollzogen; dies ist eine konservative Entscheidung des Reviews, bis sichere Auflösung möglich ist. Vollständig belegte native Clean-Fälle sowie bereits erkannte Legacy-Änderungen und deren vorhandene conditional-create-Regeln bleiben unverändert. Kein Eingriff in ETag-Grammatik, PUT/DELETE-Guards, Journalkryptografie, Konto-/Rechtepfade oder andere Plattformen. #958 ist getrennt aktiv reserviert; dessen Änderungen später konfliktfrei mit dem vorliegenden Einzelumfang kombinieren.

[Zweidateien-Quellpatch](https://github.com/maik3531/Magnolie-Organizer/commit/c5e69ffdcf5f1e390f7a1812354675565d217e09.patch) (Parent exakt main, Source-Blob a1c8649601333c270ffbf94eacc0c1098c32e477, Test-Blob c85d663e2834df0577f1db644a417e3dea908b75). Sieben eindeutige Quellersetzungen plus eine Testerweiterung textuell vorwärts/rückwärts exakt geprüft. GitHub-Commitdifferenz rückgelesen; lokaler Git-DNS blockiert, kein echter git apply auf vollständigem Checkout.

## Tatsächlich ausgeführte Prüfungen

Swift 6.2.1 Linux x86_64, native Foundation, synthetische Eingaben. Die Hostdateien enthalten den produktgebundenen Remote-Absence-Zweig (mit unvermeidbarer Umrahmung durch kontrollierte Hosttypen), die tatsächliche Legacy-Projektionsmethode, Feldlisten und Recurrence-Helfer. Sortiertes JSON ist ein **Gleichheits-Digest-Double**, native Hashprojektion, Item/Entry/Source/Planumgebung sind Doubles. Der Host testet den Zweig, nicht den gesamten BetaCore-Planer, die Finalisierung oder reale HTTP-/Disk-/CryptoKit-Pfade. Zwei vollständige, tatsächlich ausgeführte Host-Proben:
```sh
swiftc legacy-absence-probe.swift -o /tmp/magnolie683-before
/tmp/magnolie683-before > before.log # erwarteter Exit 1
swiftc legacy-absence-probe-candidate.swift -o /tmp/magnolie683-after
/tmp/magnolie683-after > after.log # Exit 0
```

30/48 -> 48/48 Prüfbedingungen. Einzel- und Mehrquellenbindungen, Termine/Aufgaben, Farbänderung ohne Legacy-Hashänderung, Quarantänebeleg, kein neuer Schreibauftrag, wiederholte fehlende Antwort, native Clean-Löschung, native/Legacy bekannte lokale Änderung, Restore/Additivität und fehlende Baseline. Der Wiederholungstest reicht die gehaltene Host-Entry weiter; kein tatsächlicher Finalize-/Restart-Nachweis. Quellcode, Logs und Hashes entsprechen den tatsächlich ausgeführten Dateien:

| Datei | SHA-256 |
|---|---|
| legacy-absence-probe.swift | 0c981e5527fbc081d9a9bd3aa963f3465650735d09ab7ec9686f2e7d659adde7 |
| legacy-absence-probe-candidate.swift | 318c993504b5c198afa365574a15c133d16fc7312b93673ba7f882ba1c5830b3 |
| before.log | 5911670e838b71c2f26027bc9654677d74fd91f99b8b85021acebfe55f92501c |
| after.log | d748bef2fcb9885c45f141c822465121f24b431aae93acd917b729b9610dcf3b |

Die neue XCTest-Methode im tatsächlichen Testmodul bindet die komplette Plan-/Finalize-/Wiederkehrmatrix (inklusive exaktem lokalen JSON und altem Baseline-Beleg) an die tatsächlichen Codec-/Plannerpfade. **Nicht ausgeführt**: lokales swiftc kann CryptoKit nicht importieren; keine native macOS-Laufzeit. Der auf dem Quellcommit ausgelöste [Release storage guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48010476379) war grün, ist keine Swift-Testsuite. Kein zugelassener Live-DAV-Server; kein echter Konto-/Buchzugriff, kein Produkt-main-Merge, kein Paketbau/Release.

Nächster Schritt: tatsächliche XCTest-Gruppe auf autorisiertem macOS-Runner gegen die endgültig kombinierte Revision (separater #958-Guard) ausführen, anschließend noch fehlenden Koordinator mit dauerhaftem Save-/Journalabschluss und sichtbarem ungelöstem Status anbinden. Der vollständige #683-Rest bleibt offen; der historische Achtdateienpatch 0c367735 nicht erneut anwenden. #243 bleibt mangels unabhängiger Originalprogramm-Sollreferenz offen.
