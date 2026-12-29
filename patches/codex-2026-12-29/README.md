# Magnolie Organizer · Übergabe an Codex vom 29.12.2026

Geprüfte Basis ist [main 2ab58bce8](https://github.com/maik3531/Magnolie-Organizer/commit/2ab58bce8a95da251657a8d207f492f61b88bc17). Der Zweig enthält ausschließlich Prüfunterlagen und Diffs. Keine Produktänderung in main, keine Paketfreigabe. Die Patches richten sich an eine getrennte Integrationskopie. Vor der Übernahme den aktuellen Hauptzweig sowie die jeweiligen laufenden Arbeiten kontrollieren.

[120 offene Issues und ein Entwurfs-PR](Offene-Punkte.md) · [Patchregister](Patchregister.csv) · [Pfad- und Blobabgleich](Dateistand.tsv) · [Testauszüge](Prueflauf.txt) · [Prüfsummen](SHA256SUMS)

## Empfohlene Reihenfolge

1. [Desktop-Gesamtpatch](desktop-gesamt.patch) auf der genannten Basis prüfen. Enthält die drei Teile #194, #1408 und #441 einschließlich neu erzeugtem Linux-/Windows-Vertrag. **Gesamtpatch und Einzelvarianten schließen sich gegenseitig aus.** Bei Einzelauswahl die Vertragsdatei nach der letzten Änderung mit dem vorhandenen Generator aktualisieren.
2. [#272 Windows-Profil und Stopp](272-profil-und-stopp.patch) separat prüfen. Auch nach dem Desktop-Gesamtpatch geprüft. Vor der Übernahme native Windows-Abnahme auf dem neuen Stand nachholen. Den Altpatch für #273 zurückstellen.
3. [#146 Eigenidentität und Paketlisten](146-module-paketlisten.patch) nur auf einem Stand ohne diese Module anwenden. Mit bestehenden privaten Modulen zuerst inhaltlich vergleichen. Kein Anschluss an den produktiven Writer, keine erneute Anwendung der DAV-Serie.
4. [#1347 Presseschau](1347-presseschau.patch) separat halten. Pages-Veröffentlichung erfordert eine eigene Entscheidung.
5. [PR #1351 Regression](1351-regression.patch) ist ein absichtlich fehlschlagender Einzeltest. Er gehört in die Fehleranalyse. Der Entwurf bleibt gesperrt.

## Was sich geändert hat

| Bereich | Ergebnis und Grenze |
|---|---|
| [#441](441-kalender-saveack.patch) | Frontend, Linux- und Windows-Jahrestagsänderung samt Tests zusammengeführt. Neuer Linux-Fix für reine Adressbuchläufe. Bei ausdrücklich leerer Kalenderauswahl und benanntem Adressbuch müssen Termine, Aufgaben und Löschmarken auf Anbieterseite unverändert bleiben. Die lokale Reihenfolge einschließlich doppelter UIDs bleibt erhalten. Bei fremder Änderung schlägt die Bestätigung fehl und das Testjournal bleibt bytegleich. Keine Ableitung der Auswahl aus Altjournalen. 50 Python-Fälle mit regulär geladenem Backend und temporären Dateien. Hauptzweig 18 bestanden, bisheriger kombinierter Kandidat 30, aktualisierte Fassung 50. Die früheren 16 Fehlfälle sind darin enthalten. Dazu kommen vier weitere zuvor rote Fälle für lokale Ergänzungen und Löschmarken. Der Windows-Teil betrifft Jahrestage. Den erweiterten Schutz bei reiner Adressbuchwahl auch für Windows prüfen. Bestehende [Prüfung](https://github.com/maik3531/Magnolie-Organizer/issues/441#issuecomment-8174782222) koordinieren. |
| [#1408 im Umfeld von #121](1408-desktop.patch) | Ausdrückliche Mehrfachauswahl bleibt beim Öffnen maßgeblich. Eine alte Primär-UID darf eine leere Liste nicht erneut füllen. Beide Desktop-Quellen zeigten vor der Korrektur die alte UID. Je acht Wiederöffnungsszenarien mit simulierter Speicherantwort, einschließlich leerer normalisierter Werte und zweiter Primärposition. Mac-Teil bereits übernommen. |
| [#194](194-snapshot.patch) | Ein als Array gelieferter Token löste auf beiden Desktops eine Kontaktzusammenführung aus. Der aktualisierte Teilpatch akzeptiert nur den ausstehenden String-Token und den booleschen Erfolg. DOM-Prüfung mit fehlerhaften Typen, Wiederholung, Abbruch und regulärer Zusammenführung. Die alte 15er-Serie scheitert bereits an Position 1. Den neueren GUI-Import und die SMS-Quittung erhalten. Keine Freigabe der restlichen MCP-Werkzeuge. |
| #272 | Drei Commits von 65dd94026 über 7d0c2cc4b bis [46650e335](https://github.com/maik3531/Magnolie-Organizer/commit/46650e33597d23026d83eb3cb6f07d98e47ed662) zusammengeführt. Der Kandidat lag drei Commits voraus und neun zurück. Die 17 Produkt- und Testpfade waren im Gegenlauf unverändert. Alle 17 Zielblobs vor der Folgekorrektur verifiziert. Workflow und alter Arbeitsstandsbericht ausgelassen. Die optionale Objektverteilung für manual scheiterte am bestehenden Paritätsparser. Zwei explizite Aufrufe bilden dieselben Nachrichten, nur der manuelle Weg sendet manual=true. Parser unverändert. Thunderbird-Umgebung, 31 Windows-Statusfälle, MCP-Kontentests beider Oberflächen und Parität bestanden. [Frühere Windows-Prüfung](https://github.com/maik3531/Magnolie-Organizer/issues/272#issuecomment-8184219466) gilt für den dortigen Kandidaten. Upgrade von 2.0.34 offen. |
| #146 | Zwei Module samt Tests aus der Epoch-Fassung und vier Paketlisten kombiniert. Ausführbarkeit des AppImage-Helfers erhalten. Mit beiden Modulen und alten Listen 22 Fehler bei 34 Fällen. Mit korrigierten Listen 34/34, zusätzlich 42/42 Identitätsfälle. DEB, RPM, Flatpak und AppImage im Staging mit vier Feature-Kombinationen geprüft. Keine echten Paketbauten. |
| #1347 | Der angekündigte Termin liegt zurück. Rücklink und Ankündigung bleiben von verifizierten Einträgen getrennt. 33 unveränderte HTML-Einträge plus eine Ankündigung. Markdown und HTML abgeglichen. Kein erneuter Portalabruf oder Pages-Bau. |
| [PR #1351](https://github.com/maik3531/Magnolie-Organizer/pull/1351#discussion_r4991453800) | Head 99baddabacf7ba0d6896829cfdf08a3ce5259077, Basis f9fa4cd6. Originaldiff auf seiner Basis anwendbar, auf der heutigen Basis Konflikte in allen drei Dateien. Im aktuellen Hauptzweig wird eine lokal geänderte und nie gesendete Revision nach einer leeren Antwort als bestätigt markiert. Nach lokaler Entfernung entsteht ein Vorschlag. Linux und Windows, Formate 1 und 2, vier Fehlfälle und vier bestandene Kontrollen. Keine Übertragung an ein Telefon. Die Versionsangabe allein genügt nicht. Vor Freigabe sind beidseitige Aushandlung, bestätigte Gegenrevision sowie Buch-, Peer- und Freigabebindung nachzuweisen. |

## Abgleich des Bestands

Die Statusprüfung umfasst die Beschreibungen und den Kommentarverlauf aller offenen GitHub-Vorgänge sowie den offenen Reviewthread. Die Liste enthält je Vorgang einen nächsten Schritt. Aussagen über frühere CI-Läufe oder private Kandidaten stammen aus dem jeweils verlinkten Verlauf. Der aktuelle Code wurde gezielt an den Patchpfaden und den ausgeführten Tests geprüft. Es gab keine vollständige Funktionsabnahme aller 120 Issues.

Das Register enthält 289 unterschiedliche Verweise mit expliziter Commit-ID und Patchpfad aus 40 Issues. Gleiche Inhalte kommen mehrfach vor. Alle 273 unterschiedlichen Patchblobs wurden anhand ihrer Git-ID geprüft. Von 545 darin erfassten Pfaden sind 346 mit identischem Blob und Dateimodus in der lokalen Prüfkopie vorhanden. 199 fehlen im aktuellen Projektbaum, darunter neu anzulegende Dateien, alte Portpfade und externe Datenbestände. Die Prüfung umfasst keine pauschale Rekonstruktion aus fremden Repositories, eingebetteten Kommentardiffs oder privaten Arbeitsständen.

| git apply --check einzeln | Verweise | Unterschiedliche Inhalte |
|---|---:|---:|
| Vorwärts passend | 60 | 55 |
| Rückwärts passend | 16 | 15 |
| Gesondert zu prüfen | 213 | 203 |

Die Einzelprüfung betrachtet jeden Diff direkt auf der Basis. Vorwärts passend belegt weder fachliche Eignung noch eine vollständige Abhängigkeitskette. Ein rückwärts passender Patch ist ein Hinweis auf vorhandene Änderungen. Bei Serienfolgen, ersetzten Vorständen, verschobenen Pfaden und abweichenden Kontexten sind beide Richtungen häufig blockiert. Die beiden Fehlerspalten enthalten den ersten Git-Fehler der jeweiligen Richtung. Die ursprüngliche Linux-Anhangsdatei zu #128 ist formal beschädigt. Die heutige Testsuite für den Anhangsabgleich besteht 23/23, deshalb den alten Diff auslassen.

## Reproduktion

In einer sauberen Arbeitskopie der Basis mit den regulären Testabhängigkeiten und erzeugten Zeitzonendateien ausführen. Die Umgebungsvariable PATCHDIR bezeichnet das Verzeichnis mit diesen Diffs.

```bash
git apply --check "$PATCHDIR/desktop-gesamt.patch"
git apply "$PATCHDIR/desktop-gesamt.patch"
git diff --check
t=magnolie-organizer-windows/tests
node "$t/generate-linux-parity-fixture.js" magnolie-organizer | cmp - "$t/resources/linux-parity-contract.json"
node "$t/linux-live-parity.js"
node "$t/contact-duplicate-review.js"
node "$t/desktop-data-regressions.js"
node "$t/sync-calendar-identity.js"
python3 -m pytest -q magnolie-organizer/pruefungen/test_nextcloud_anniversary_saveack.py magnolie-organizer/pruefungen/test_nextcloud_calendar_saveack_scope.py
```

Der separate PR-Test wird nach Anwendung des Testpatches über `node magnolie-organizer-windows/tests/personal-sync-revision-1351.cjs` gestartet. Erwartet sind derzeit vier Fehler. Alle acht Diffs wurden einzeln vorwärts angewandt und rückwärts zurückgenommen. Die gemeinsamen Tests liefen mit synthetischen Daten unter Linux. Native Windows- und Mac-Bauten, Live-Konten, Telefone, signierte Upgrades und installierte Pakete sind von diesen Läufen nicht abgedeckt.
