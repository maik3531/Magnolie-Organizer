# #146 – Temporär nicht verfügbare native Eigenidentitätsherkunft (23.12.2026)

Basis main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0, kumulativer Linux-Speicherpatch 5d5525b6 und additiver Writerpatch 458f0f41. Eigene Teilreservierung [7974096012](https://github.com/maik3531/Magnolie-Organizer/issues/146#issuecomment-7974096012).

## Änderungskandidat

Der bisherige Speicherbaustein lässt bei einer vorübergehend nicht verfügbaren Herkunft die Ausnahme aus prepare_current_save entweichen. Der tatsächliche Writer isoliert den Fehler, speichert das normale Buch dennoch, aber die private Save-Chain erhält keinen Intent und wird beim nächsten Lesen wegen abweichenden Buchhashes gehalten. Dieser Integrationsfall wurde am noch nicht aktivierten Kandidaten im Speicher-Hosttest reproduziert; der Writer-Ablauf ist quellseitig abgeglichen, nicht in diesem Lauf erneut ausgeführt. Kein neuer Fehler eines veröffentlichten Pakets.

Der additive Patch unterscheidet einen ausdrücklich typisierten nativen temporären Status (OwnIdentitySourceUnavailable) von anderen Fehlern. Nur eine bereits bestätigte private Buchkette darf bei strukturell unveränderter Identität zum nachweislich gespeicherten neuen Buchstand fortgeschrieben werden. Lesen und Auswahlbestätigung bleiben gesperrt, solange kein aktueller passender Pin vorliegt. Nachgewiesene Pinänderungen und strukturelle Identitätsverluste behalten den bisherigen Widerruf, auch wenn eine andere Quelle vorübergehend fehlt. None und unklassifizierte Fehler gelten nicht implizit als vorübergehend. Keine neuen Providerrechte oder zusätzliche Netzwerk-/Keyring-Abfragen. Die native Herkunftserfassung und deren eindeutige Statusklassifikation sind noch nicht angebunden.

## Prüfstand

- [Zusatzpatch](146-own-identity-source-hold-20261223.patch), korrigierter Blob 91df1ce78f75e3eb0d59157f1eba62d1c7ba3e5e. Nach dem kumulativen Speicherpatch anwenden; Writerpatch unverändert.
- [Erster CI-Lauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51213364605/job/158185258940) auf ffaf1f49ee5b3a55f2909674b857ed95c61a1dec: exakte drei Patchblobs geprüft, Git-Anwendung der beiden Vorgänger und Git-Apply-Check des neuen Patches erfolgreich. Vor dem Baseline-Test Importfehler der neuen Testdatei, deshalb kein erfolgreicher Regressionstest behauptet. Separater Guard dieses Laufs 2/2 success am unveränderten CI-Baum.
- Reihenfolge der Testimporte korrigiert (Fixture setzt bin-Suchpfad). [Korrigierter CI-Job](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51213590713/job/158186025462) auf c40af3bc34567ddac10594af1bab3e6fe83bbc82 completed/success. Exakte drei Patchblobs, SHA-256, Git-Anwendungen, Diffcheck und Python-Syntax erfolgreich. Baseline 1/1 gezielt fehlgeschlagen (BaselineUnavailable aus prepare_current_save, 9 deselected). Danach **52 passed in 0.70s**, darunter zehn neue Fälle und 42 vorhandene Speicher-/Epochenfälle. Zusatzpatch SHA-256 9d5df0b252dd051a392180b63482c2d5bd0b7f8fbdc7907838e3514e95109619. [Separater Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51213590866) 2/2 success am unveränderten CI-Baum. Der tatsächliche Writerpatch wurde gemeinsam angewendet, dessen Hosttests aber in diesem Lauf nicht erneut ausgeführt. CI-only Workflow nicht übernehmen.
- Lokaler Git erneut DNS-Fehler (Could not resolve host: github.com). Keine echten Konten, GUI, Geräte, Paketabnahme oder produktive Aktivierung. 

## Weiter

Korrigierten CI-Job, exakten SHA-256 und Guard rückgelesen; eigene Teilreservierung mit Fachübergabe beenden. Nächster freier Teil: native lesende Providerherkunft mit eindeutiger Principal-/Kontogenerationsbindung außerhalb der Buchsperre, temporäre Nichtverfügbarkeit und dauerhaft ungültigen Pin sicher klassifizieren. Native Auswahl, SaveACK-/Restore-/Export-/Paketpfade, Windows und persönliche Geburtstagserinnerung bleiben offen. #276/#153/#928/#1382/#1383 nicht ändern. Kein main-Merge, kein Release.
