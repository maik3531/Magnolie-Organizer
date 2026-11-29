# #395 – geprüfter Folgepatch für den Tray-Dauertest

Stand: 29.11.2026. Dies ist der anschließende Prüfwerkzeugpatch nach dem bereits
übernommenen Streaming-Messwerkzeug und dem kleinen nativen Pilotlauf.

- Ausgangsstand und zuletzt gegengeprüfter `main`: `e7175d169afd62c094214363602397866f769608`.
- Geprüfter Quellcommit: `177ab46fa24d15b390086f149c9c7bab868f205b`.
- Arbeitszweig: `chatgpt/issue395-tray-endurance-20261129`.
- Vollständiger Patch: [issue395-tray-endurance.patch](issue395-tray-endurance.patch).
- Patch-SHA-256: `cd414ce6385c2062b074c94be3b526918b47157578712266296a774acc869b0c`.
- Umfang: acht Dateien, einschließlich Anleitung und gezieltem Arbeitsstand;
  kein Produktfix und keine Paketveröffentlichung. `main` bleibt unverändert.

## Änderung

Der vorhandene native GTK-/Tray-Prüfer kann den vorhandenen Generator mit
50.000 oder 250.000 Gesamteinträgen verwenden. Die Messzeit beginnt nach
bestätigter Buchinitialisierung und normalem SaveACK. Die Probe navigiert durch
sechs Ansichten, wechselt Fenstergrößen und führt tatsächliche Tray-Menüaktionen
zum Verbergen und Wiederherstellen aus.

Periodische native Sichtbarkeits-/Prozessmessungen laufen auch innerhalb langer
verborgener Phasen, ohne JavaScript-Aufrufe. Quellmanifest, Eingabefixture,
Rendererinhalt und bestätigte Buchdatei sind gebunden. Die Rendererprüfung liest
kleine Abschnitte und hält keine vollständige zweite Buchkopie. Ein tatsächlicher
Rendererabbruch verhindert den erfolgreichen Abschluss. Vorbereitung,
Messdauer, Verifikation und Bereinigung bleiben zeitlich getrennt.

Die neue Offline-Auswertung prüft die vollständige JSONL-Folge einschließlich
abschließendem Bereinigungsbeleg. Sie zeigt Leerlauf-Speicherverlauf, Messlücken,
CPU-Differenzen gleicher Prozessidentitäten und Prozesswechsel. Ein
beschreibender RSS-Trend wird nicht als Leckdiagnose oder Stabilitätsfreigabe
bewertet. Vollständige und verkürzte Leerlaufabschnitte sind getrennt.

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis | Nachweis |
| --- | --- | --- |
| Messwerkzeug-/Steuerfälle | 25/25 bestanden | [Protokoll](tool-tests.txt) |
| Datei-/Quell-/Renderer-Fingerprints | 13/13 bestanden | [Quellbindung und Laufdaten](tool-tests.json) |
| Streaming-Auswertung einschließlich Recorder-Rundlauf | 19/19 bestanden | [Protokoll](tool-tests.txt) |
| Speicherung/Auswertung von jeweils 22.000 synthetischen Punkten | Begrenzte Speicherhaltung bestätigt | Teil der genannten Werkzeugfälle |
| Gegenprobe auf ursprünglichem Skript | Zwei Fälle erwartungsgemäß rot (sechs Assertions einschließlich fünf Untermodi) | [Negativkontrolle](baseline-negative-control.txt) |
| Vollständiger Patch | Vorwärts/rückwärts anwendbar; alle acht Ergebnisdateien bytegenau, Rücknahme stellt die Basis wieder her | [Anwendungsnachweis](patch-verification.json) |
| Zusätzlicher Fingerprint-Großbestand | 250.000 synthetische Datensätze, unverändert gleich; Änderung am letzten Notizeintrag erkannt | [Messdaten](renderer-scale-check.json), [Runner](renderer-scale-check.py) |

Die Negativkontrolle belegt die zusätzlich erforderliche Absicherung beim
Kombinieren der zuvor getrennten Modi: Ohne Anpassung wäre die Frist weiterhin
240 Sekunden, und separate Teilmodi würden im vorgezogenen Tray-Pfad übergangen.
Der bisherige Hauptzweig verbot die Großbestand-/Tray-Kombination ausdrücklich;
dies wird nicht als bereits aufgetretener Produktfehler behauptet.

Der zusätzliche Node-Großbestand enthält 50.000 Einträge je Termine, Aufgaben,
Kontakte, Notizen und Jahrestage, insgesamt 33.850.182 rekonstruierte JSON-Bytes.
Drei vollständige Durchgänge dauerten 2,490 / 2,057 / 2,038 Sekunden. Pro Durchgang
wurden 980 Arrayabschnitte übertragen, jeweils höchstens 256 Zeilen; die größte
Antwort hatte 51.470 Bytes. Zwei unveränderte Inhaltsfingerprints stimmen exakt
überein, eine Änderung an Notiz Nr. 49.999 ändert den Hash. Die maximal gemessene
Python-Allokation betrug 489.831 Bytes. Das sind **synthetische Hilfswerkzeugdaten**,
keine native Organizer-, Normalisierungs-, N100- oder Monatsmessung.

## Native Grenze

Für diesen Folgepatch wurden **0 Sekunden nativer Organizerbetrieb und 0 native
Organizer-Ressourcenpunkte** erzeugt. Bereits der Vorabcheck
`socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)` scheitert mit `EPERM`.
Zusätzlich fehlen Xvfb und WebKit2 in dieser Umgebung. Kein Schutzmechanismus
wurde abgeschaltet, kein nativer Dauerlauf gestartet und kein fortlaufender
Hintergrundtest behauptet. [Konkreter Vorabcheck](native-preflight.json).

Der früher in #395 dokumentierte 30,554-s-Lauf betrifft die bisherige kleine
Probe. Der nächste native Schritt ist ein kleiner Kontrolllauf dieses Patches,
danach ein Kontrolllauf mit dem beabsichtigten Großbestand und schließlich der
ununterbrochene Lauf auf einem dauerhaft verfügbaren isolierten Testhost.
Die [vollständige Startanleitung](../../magnolie-organizer/pruefungen/TRAY-DAUERTEST.md)
enthält die Parameter für 600 Sekunden und 30 aktive Tage.

Telefon-/Baumtransporte, Erinnerungen, echtes Suspend/Resume, physische Eingabe,
Monitor-/DPI-Wechsel, Windows, N100 und installierte Pakete bleiben getrennt
abzunehmen. Auch ein vollständig durchgelaufener isolierter Test setzt
`full_issue_395_acceptance` nicht auf `true`.

## Anwendung durch Codex

Auf dem aktuellen unveränderten Stand zuerst prüfen:

```sh
git apply --check patches/issue395-tray-endurance-2026-11-29/issue395-tray-endurance.patch
```

Danach entweder den Quellcommit übernehmen oder den vollständigen Einzelpatch
anwenden, nicht beides. Bei inzwischen verändertem `main` zuerst den aktuellen
Issue-Bearbeitungsstand lesen und Konflikte gezielt erhalten/auflösen.
Die Belege gehören zum genannten Quellcommit und ersetzen keine Prüfung einer
späteren abweichenden Integration. Der maschinenlesbare [Status](STATUS.json)
weist keinen aktiven reservierten Dauerlauf aus. #395 bleibt offen.
