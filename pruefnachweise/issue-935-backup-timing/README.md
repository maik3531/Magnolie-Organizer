# Linux #935: Messpatch für den lokalen Backupabschluss

Prüfdatum: 6. Dezember 2026. Ausgangsbasis:
`1621618ce8307cc862e476506546d058cfd73833` (`main` beim Arbeitsbeginn).
Vorbereiteter Zweig: `work/issue-935-backup-timing`.

Der Patch erweitert ausschließlich Testcode und Dokumentation. Der Produktpfad
unter `magnolie-organizer/bin/` ist bytegleich zur Ausgangsbasis. Das bestehende
`ended.wait(12)`, die Protokollfristen sowie Buch-, Ziel- und Widerrufsprüfungen
bleiben unverändert. Die bereits integrierte Korrektur aus #921 bleibt bestehen.
Der Patch ist eine Messhilfe für den offenen Befund, keine Fehlerbehebung oder
Freigabe installierbarer Pakete.

## Was jetzt unterscheidbar ist

- SAVED, END-Anforderung, synchron verarbeitete END-Antwort und bestätigtes END
  aus dem Original-Worker besitzen eigene Zähler und erste Zeitmarken.
- Die Backupschleife, das Öffnen des Backups, `save_from_mappings`, Kopieren,
  Inhaltsprüfungen und Katalog-Commits erhalten eigene Laufzeitphasen.
- Wiederholte Buch-, Ziel- und Kopierpermit-Prüfungen zeigen tatsächliche Anzahl
  und Dauer, ohne eine zusätzliche Schutzprüfung auszuführen.
- Contextmanager messen ihren wirklichen Eintritt und Austritt. Die Erzeugung
  eines noch nicht ausgeführten Generators wird nicht als dessen Arbeit ausgegeben.
- Ein am Prüfpunkt noch laufender Unteraufruf bleibt mit anonymisierter
  Threadspur und Schachtelung im eingefrorenen Bericht sichtbar. Späteres Cleanup
  oder eine verspätete Rückkehr können den Bericht nicht verändern.

Die [allgemeine Anleitung](../../magnolie-organizer/pruefungen/PHOTO_RECEIVE_TIMING.md)
erläutert Format 2, alle Phasen und die Auswertung eines roten 12-s-Prüfpunkts.

## Tatsächlich ausgeführte Prüfungen

Umgebung: Linux x86_64, Python 3.13.5, pytest 9.2.0, cryptography 43.0.0,
Pillow 11.1.0; synthetische verschlüsselte Socket-Gegenstelle und echte lokale
Datei-/Backupoperationen. Kein physisches WLAN-Telefon und kein installiertes
Paketpaar. Die bereits vorhandenen Testabhängigkeiten wurden verwendet.
Die drei unten dokumentierten Quellläufe wurden getrennt ausgeführt.

| Prüfung | Ergebnis |
| --- | --- |
| Unveränderte Basis mit bisheriger #753-Messung | 1 bestanden, pytest 6,88 s; Ereigniswartephase 4,735 s |
| Finaler Kandidat mit erweiterter #935-Messung | 1 bestanden, pytest 6,10 s; Ereigniswartephase 4,678 s |
| Finaler Kandidat ohne Messoption | 1 bestanden, pytest 5,84 s |
| Recorder, Contextmanager, Ausnahme-/Rückgabeverhalten, Freeze und Verdrahtung | 28 bestanden |
| `long_copy`, `other_writer`, `book_pause`, `location_changed`, jeweils ohne/mit Messung | 8 bestanden |
| Gemeinsamer gezielter Recorder-/Backupgrenzenlauf | 36 bestanden in 21,95 s |
| `git diff --check`; Produktquellvergleich gegen die Basis | ohne Befund; keine Produktänderungen |

Der WLAN-Test bestätigt Originalbytes, genau eine Chunk-Anforderung und ein
SAVED, erfolgreichen Workerabschluss und unveränderte lokale Bearbeitung im
anschließenden Wiederholungslauf. Bei aktiver Messung prüft er zusätzlich den
eingefrorenen Beleg für genau eine END-Anforderung, Workerbestätigung und den
normalen Rücklauf einer tatsächlichen `backup.save`-Ausführung. Der Peer kann
seine Antwortmarke bei einer Threadunterbrechung verspätet schreiben; diese
beobachtete Marke ist deshalb keine zusätzliche Abschlussbedingung.
Die Backupgrenzenfälle bestätigen auch mit Instrumentierung, dass
eine Buchpause oder ein Zielwechsel die Veröffentlichung stoppt und die
Wiederherstellungsdaten erhalten bleiben. Ein unabhängiger SQLite-Schreiber
und eine simulierte lange Kopie bleiben zulässig.

Die 12-s-Freeze-Tests verwenden eine kontrollierte Uhr, um den roten Prüfpunkt
und spätere Ereignisse deterministisch zu prüfen. Sie sind kein reproduzierter
Laufzeitfehler des Original-Workers. Eine vollständige Produktsuite wurde für
diesen reinen Messpatch nicht ausgeführt.

## Finale Quellmessung

Alle folgenden Zeitmarken beziehen sich auf den Messstart, nicht den Beginn
der zwölfsekündigen Wartephase:

| Ereignis | Zeit |
| --- | ---: |
| Beginn der Ereigniswartephase | +0,038 s |
| SAVED beim synthetischen Telefon | +3,240 s |
| END-Anforderung beim synthetischen Telefon | +3,507 s |
| END-Antwort synchron verarbeitet | +3,526 s |
| END im Worker bestätigt | +3,527 s |
| Lokale Backupschleife begonnen | +3,528 s |
| Lokale Backupschleife zurückgekehrt | +4,715 s |
| Aktivität beendet | +4,716 s |

Alle genannten Abschlussereignisse wurden genau einmal erfasst; null
Gegenstellenfehler. Am Prüfpunkt war nur das normale Warten des synthetischen
Telefons auf eine nächste Nachricht aktiv.

| Phase | Aufrufe | Inklusive Dauer |
| --- | ---: | ---: |
| Gesamte lokale Backupschleife | 1 | 1,187 s |
| Backup öffnen/anlegen | 1 | 0,177 s |
| Gespeicherte Originalversion sichern | 1 | 0,900 s |
| Katalog-Commit | 3 | 0,121 s |
| Kopierfunktion einschließlich ihrer Prüfungen | 1 | 0,237 s |
| Kopierpermit prüfen | 441 | 1,069 s |
| Sicherungsziel geschützt lesen | 52 | 1,058 s |

Diese Phasen sind verschachtelt und **dürfen nicht addiert werden**. Im lokalen
Vergleich beanspruchen die wiederholten Schutzprüfungen den Großteil der
Backupzeit. Das ist ein konkreter Ansatz für die nächste Messung, aber kein
Nachweis, welche Prüfung unnötig wäre oder warum der ursprüngliche Prüfstand
zwölf Sekunden überschritt. Die vier direkten Raw-Prüfungen enthalten eine
regulär abgefangene Exception am anfangs leeren neuen Backupobjekt.

Der frühere Hänger aus #935 wurde auf dieser Umgebung nicht reproduziert.
Unterschiede zwischen diesen einzelnen Läufen erlauben weder eine belastbare
Messaufwandschätzung noch eine behauptete Beschleunigung. Der Quellstand enthält
keine Änderung der Produktlaufzeit. Der getrennte Archivhalt #933 und die
Paketabnahme #914 bleiben eigenständige offene Aufgaben.

## Reproduktion und Übergabe

Den Patch gegen die oben genannte Basis prüfen; bei späterem `main` zuerst
abweichende Dateien und vorhandene Messpunkte abgleichen. Der Zweig enthält
den vollständigen Patch zur Übernahme. Aus seinem Commit lässt sich der
Mailpatch mit `git format-patch -1 --stdout <Commit>` erzeugen.

```bash
python3 -m pytest -q -p no:cacheprovider \
  --photo-receive-timing=/tmp/magnolie-935.json \
  'magnolie-organizer/pruefungen/test_media_support_draft.py::test_actual_reader_joins_only_original_wlan_after_acks_and_never_uses_outbox[wifi-phone_to_pc-images-True]'

python3 -m pytest -q -p no:cacheprovider \
  magnolie-organizer/pruefungen/test_photo_receive_timing.py \
  magnolie-organizer/pruefungen/test_media_backups.py::test_actual_saved_end_backup_uses_active_copy_owner_not_cleanup_writer_transaction
```

Für die unveränderte Gegenprobe den ersten Aufruf ohne Messoption ausführen.
Pro Messlauf einen neuen Ausgabepfad verwenden, nicht parallel ausführen und
den pytest-Ausgang zusammen mit dem JSON aufbewahren. Auf dem betroffenen
Prüfstand sind nach bestätigtem END die aktiven Backup-Unterphasen am unverändert
roten Prüfpunkt auszuwerten. #935 bleibt bis zur Ursachenklärung beziehungsweise
passend nachgewiesenen Korrektur offen.

## Belege

- [baseline.json](baseline.json): vorhandene Messung der unveränderten Basis.
- [measured.json](measured.json): finale erweiterte Messung des Kandidaten.
- [validation.txt](validation.txt): unveränderte pytest-Ergebniszeilen.
- [source-sha256.json](source-sha256.json): Basis, Umgebung sowie SHA-256 der
  geänderten Testquellen, Anleitung und Rohmessungen.

Die Rohmessungen enthalten ausschließlich feste Phasennamen, Zahlen,
boolesche Prüfergebnisse und monotone Zeiten. Sie enthalten keine Foto-Inhalte,
Dateipfade, Gerätekennungen, Schlüssel oder Exceptiontexte.
