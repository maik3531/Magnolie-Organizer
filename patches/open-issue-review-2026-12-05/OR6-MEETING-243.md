# #243 – OR6-Serien und Metadaten: Diagnose der Feldgleichheitsgrenze (06.12.2026)

Fachissue: https://github.com/maik3531/Magnolie-Organizer/issues/243#issuecomment-7456537593

## Basis und Koordination
- main 1621618ce8307cc862e476506546d058cfd73833; v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; Tag/Release und Assets über GitHub geprüft.
- #243 aktuelle zwei historischen Kommentare sowie eigener Diagnosevermerk rückgelesen. #614/#616 geschlossen und dokumentiert; #615 Busy-Verfügbarkeit und #611 Containerbindung separat. Keine konkurrierende Implementierung. 0 offene PRs.
- Ausschließlich synthetische Methodenwerte; keine privaten Originaldateien, keine ausgeschlossenen Rubriken, keine Ausführung von Lotus, kein Versand, keine Konten-/Netzwerkaktivierung.

## Quellbindung
Git-Trees vollständig (truncated=false). Folgende 11 Blobs sind auf main, v2.0.34 und dem historischen #616-Commit e130dd44 identisch:

| Datei | Git-Blob-SHA |
|---|---|
| magnolie-organizer/bin/magnolie_or6.py | fe9b2c35d82253d720d9654e7d63efa33cc02e8e |
| magnolie-organizer-windows/Or6Codec.cs | 100ebf56638e86f800a28e214f14cbf9c74c6c6d |
| contracts/or6-import.md | 884fe14bc76f419949b2f8256ed4e3b60d14bc97 |
| contracts/or6-native-appointment-overrides.json | 2605b6ad9ea3fa70695a0af47dbdc2d68d3b6221 |
| contracts/or6-native-calendar-history.json | db63fb73a1d618f9aa32b9ee7b127485674a13c5 |
| magnolie-organizer/pruefungen/test_or6_appointment_overrides.py | b35eb318be0847e14df91177ea3f78227e816624 |
| magnolie-organizer/pruefungen/test_or6_calendar_history.py | c961f2476f555ba551b43c948ff40121b8598691 |
| magnolie-organizer-windows/tests/Or6AppointmentOverrideTests.cs | 8be97324db5540f9bd42f4905bd0f7d3a41fbdb5 |
| magnolie-organizer-windows/tests/Or6CalendarHistoryTests.cs | 1fc1ab03492c650dc3259ad79dd75de5dbe46b8b |
| magnolie-organizer-windows/tests/or6-appointment-overrides.js | 2b08e4884281a268e24a347864c3dde893b61d2d |
| magnolie-organizer-windows/tests/or6-calendar-history.js | 038d35a0941211fe92c6264ef5b9dad2a3149b09 |

Die Override-Fixture und drei Override-Tests sind zusätzlich seit #614/47384da9 blobidentisch. Die beiden Parser wurden in #616 ergänzt; keine alte Gesamtänderung erneut anwenden. Historische #614/#616-Windows-/ICS-/GUI-Nachweise sind nicht neu ausgeführt.

## Neuer abgegrenzter Methodenbefund

Python `_finite_series` (Zeilen 394–484) prüft Gleichheit aller Felder außer dem explizit ignorierten Set. `_common` und die anschließende Terminprojektion geben nur ausgewählte Felder aus. `_finite_calendar_series` (549 ff.) benutzt zuerst den gewöhnlichen Pfad; weitere Pfade halten unterschiedliche unbekannte Inhalte zurück. C# `FiniteSeries`/`Common` zeigen denselben Vergleichs-/Projektionsaufbau (Quellprüfung, kein C#-Lauf). Der generische OR6-Bericht nennt Einschränkungen; eine vollständig verlustfreie Konvertierung ist nicht zugesichert. Die Gleichheit eines Feldes über sämtliche Vorkommen allein ist kein Nachweis seiner korrekten Abbildung.

Neue tatsächliche Python-Methodenprobe: sieben Bedingungen. Synthetische zwei eindeutig indizierte Termine; Feld 32766 bewusst frei erfunden, keine Behauptung über native Feld-ID. Feld 15 ist im vorhandenen Busy-Gegentest verwendet; die beiden hier künstlichen Werte sind **keine** Aussage über native Busy-Bedeutung. Beide gleichförmigen Varianten ergeben jeweils exakt dieselbe Zielserie wie der Basistest ohne Feld. Abweichende bzw. nur einseitig vorhandene Werte werden hingegen gehalten. Damit ist die Grenze der aktuellen Gleichheitsprüfung reproduziert, **kein** Nachweis, dass eine echte gleichförmige Meetingserie mit diesen Eigenschaften im Originalprogramm erzeugt oder im vollständigen OR6-Parser akzeptiert wird.

Probe: [243-metadata-probe.py](243-metadata-probe.py). Lokal mit kopierten exakten Produktmethoden (nicht kompletter Checkout) ausgeführt; Zeilenbereiche 28–38, 329–353, 383–485, 698–699 stimmen nach Länge und FNV-1a32 über LF-Text mit den über GitHub gelesenen Produktzeilen überein: e7b47164, ae153ffe, 9f7f5396, 6eb0384f. SHA-256 des lokalen Methodenhosts: 894fc3828a39559154edbe2ba5e0081dcbec871da3f098836874a678380d272d. Probe-SHA-256: 9be35bb3418719a8c9dcc5664d38bed4c8d30420c2bba329711e33ca227c6c02.
[Log](243-metadata-probe.log).

## Verbleibender konkreter Nachweis / Entscheidung
- Ohne unabhängige native Feldsemantik weder alle gleichförmigen Felder als bedeutungslos behandeln noch alle unbekannten Felder pauschal ablehnen (könnte gültige Serien entfernen).
- Original-Sollfall: unabhängige synthetische Teilnehmerzustände, Organizer-/Teilnehmer-/Antwort-/Einladungslinks, gleiche vs. unterschiedliche Metadaten über mehrere Vorkommen; nur ohne tatsächlichen Versand/Konten/Netzwerk und innerhalb vorhandener Freigaben. Der historische Invite-Dialog war deaktiviert. Falls kein sicherer Erzeugungspfad vorhanden ist, Blocker erhalten.
- #615 Busy: Vorläufigkeit ist unabhängig belegt, die Zuordnung zu TRANSP nicht. #611: kein Filter nach sichtbaren Namen. Echte Serienidentität, aktuelle/historische Links, aktive Orphans, ICS-/Save/Reopen, lokale Benutzeränderungen und Python/C#-Parität erhalten.
- Kein neuer Produktpatch; diagnostische Lieferung ausschließlich Reviewzweig. Kein C#-Compiler, Git-DNS nicht verfügbar, kein vollständiger Binärparser-/Originalprogramm-/Native-/Paketlauf. Historische Tests nicht wiederholt. Keine Produktänderung, kein Merge/Release. Eigenes Diagnosepaket abgeschlossen; #243 bleibt offen.
