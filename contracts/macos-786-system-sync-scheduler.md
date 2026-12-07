# Mac #786 – automatischer Systemabgleich

Stand: 7. Dezember 2026. Quellpatch für
[Issue #786](https://github.com/maik3531/Magnolie-Organizer/issues/786).
Basis ist `main` bei `e002438e3594f0102c76f7ca9370ab6602b55584`, mit Mac-Identität
1.0.1 aus dem aktuellen gemeinsamen Stand 2.0.34.
Arbeitszweig: `work/issue-786-macos-system-sync-scheduler`.

## Ergebnis und Umfang

Der vorhandene native Dreiwege-Feldabgleich für Kalender, Kontakte und
Erinnerungen bekommt einen Scheduler. Er nutzt dieselben Provideradapter,
Freigaben, Identitäten, Baselines, Schreibjournale und tatsächlichen
Speicherbelege wie der manuelle Abgleich. Ein importiertes Automatikfeld oder
die gerade in der Oberfläche ausgewählte Quelle erteilt keine Berechtigung.

Die Automatik arbeitet, solange der Organizer läuft, das Buch entsperrt und
die Benutzersitzung aktiv ist. Nach Neustart werden die dauerhaft aktivierten
Freigaben desselben Buchs wieder gelesen. Sie startet keinen Dienst bei
geschlossener Anwendung und weckt keinen schlafenden Mac auf.

Der Scheduler ist implementiert und seine portablen Zustandsautomaten sowie
die tatsächliche projizierte Oberfläche sind geprüft. **Die geänderte native
Mac-Gesamtanwendung ist hier weder mit dem Apple-SDK gebaut noch mit echten
EventKit-/Contacts-Testquellen ausgeführt worden.** Das ist ein Quellpatch zur
Übernahme und nativen Abnahme, keine Freigabe installierbarer Pakete.

## Auslöser und Wartezeiten

| Auslöser oder Zustand | Verhalten |
| --- | --- |
| Laden/Entsperren, erfolgreiche Einrichtung oder manueller Abgleich | Automatischen Lauf vormerken |
| Erfolgreiche gewöhnliche Buchspeicherung | Änderungen vormerken; Ergebnisspeicherungen eines laufenden Abgleichs erzeugen keine eigene Schleife |
| `EKEventStoreChanged` | Kalender-/Erinnerungsquellen frisch lesen |
| `CNContactStoreDidChange` | Kontaktquellen frisch lesen |
| Aufwachen, aktive Benutzersitzung, Aktivierung der App | Fällige Arbeit kontrolliert aufnehmen |
| Fehlende Änderungsmeldung | Zusätzlicher periodischer Durchlauf nach fünf Minuten |
| Viele schnelle Meldungen | Erste Frist nach zwei Sekunden beibehalten, Meldungen zusammenfassen |
| Erfolgreich geprüfte Quelle | Fünf Sekunden Mindestabstand; zwischenzeitliche Änderungen bleiben vorgemerkt |
| Beschäftigte Oberfläche | Still verschieben, nach 15 Sekunden erneut zulassen |
| Quellenfehler | 30, 60, 120, 240, danach höchstens 300 Sekunden Wartezeit je Freigabe |

Die Timerauflösung beträgt zwei Sekunden mit einer Sekunde Toleranz. Die
Wartezeiten sind Planungsgrenzen, keine gemessenen Ende-zu-Ende-Latenzen.
Fehlerwiederholungen verschieben weder den allgemeinen Änderungslauf noch die
periodische Prüfung gesunder Quellen. Es gibt höchstens einen aktiven Pass
und eine aktive native Transaktion.

## Berechtigungen und Lebenszyklus

`SystemAccountSyncLedger.enabledGrants(epoch:)` liest ausschließlich aktivierte
native Freigaben zur konkreten Buchepoche. Der im Host aus nativ geladenen oder
gespeicherten Bytes gehaltene Epochenwert ist nur ein Auswahlhinweis. Vor dem
Providerzugriff liest der Transaktionshost weiterhin den tatsächlichen
gespeicherten Buchstand und prüft dessen Epoche. Ohne passende Freigaben wird
kein zusätzlicher vollständiger Buch-Disk-Read für einen Schedulerlauf erzeugt.

`SystemAccountSyncAutomaticRequest` rekonstruiert das genehmigte Kalenderfenster
und die Anzeigezeitzone exakt. Er rundet keine Teil-Tage und erweitert kein
Fenster anhand des aktuellen Datums. Quellenkennung, Quellfingerprint,
Buchepoche, Vertrag und Scope müssen nach dem frischen Lesen weiterhin zur
nativen Freigabe passen. Die Freigabe wird auch vor nativen Schreiboperationen
erneut geprüft. Automatische Läufe rufen weder `requestAccess` noch den nativen
Freigabedialog auf; fehlende TCC-Rechte führen in den bestehenden begrenzten
Providerlesern zu einem Quellenfehler.

Bei Schlaf, Sitzungswechsel, UI-Ausfall oder Buchinitialisierung werden
vorgemerkte Arbeiten invalidiert. Eine bereits laufende native Operation wird
dadurch nicht als beendet ausgegeben. Ihr Pass bleibt bis zum tatsächlichen
Abschluss belegt; verspätete Ergebnisse besitzen keine Rechte an einer neuen
Anfrage. Die Sitzungsbeobachter werden bereits in `applicationWillFinishLaunching`
registriert, damit auch ein Start in einer inaktiven Sitzung erkannt wird.
Der Sitzungsstatus ist kein zusätzlich behaupteter Bildschirm-Sperrnachweis.

Die Wiederherstellung invalidiert den Scheduler vor ihrem ersten asynchronen
Schritt, übernimmt danach die tatsächlich gespeicherte neue Epoche und fordert
erst nach erfolgreichem UI-Handoff neue Arbeit an. Alte Quellenfreigaben werden
nicht auf eine neue Buchepoche übertragen.

## Bedienung und Schutz gewöhnlicher Speicherungen

Vor teurem Disk-/Providerlesen wird die neue rein lesende UI-Bereitschaft
geprüft. Ein offener Editor, Einstellungen, ein Modal, eine laufende Speicherung,
ein Import, Restore, eine Sperre oder Beenden verschiebt den Versuch still.

Passive Apple-Lesevorgänge erfolgen vor der Oberflächensperre. Während dieser
Phase reserviert `SystemAccountSyncAdmission` nur ein Angebot. Bereits unterwegs
befindliche gewöhnliche Speicheranforderungen bleiben zulässig. Eine manuelle
Aktion darf das Angebot ersetzen. Vor einer nativen Importvorbereitung wird ein
noch passives Angebot korreliert freigegeben; ein verspäteter Abbruch kann
keinen neueren UI-Lauf entsperren. Erst nach stiller UI-Zulassung des exakt
gespeicherten Buchs und erneuter nativer Prüfung übernimmt die automatische
Transaktion die Mutationssperre. Alte Angebote können diese Sperre weder
übernehmen noch beim verspäteten Abschluss freigeben.

Die automatische UI-Zulassung navigiert nicht, schließt keine Fenster und
fordert keine zusätzliche Speicherung an. Änderungen zwischen passivem Lesen
und Zulassung werden über die unveränderten Buchbytes, Epoche, Generation,
Zeitzone und Entwurfsprüfungen erkannt. Der bestehende Prepare-/Commit-Weg
normalisiert weiterhin einen getrennten Kandidaten und wartet auf Save-ACK.
Die native Baseline wird erst nach unabhängig zurückgelesenen tatsächlichen
Buchbytes fortgeschrieben. Ein bestätigter UI-Abschluss wird abgewartet, bevor
die nächste Quelle angeboten wird.

Automatische Ergebnisse erscheinen ohne `zettel`-Dialog. Ein vollständig
unveränderter Lauf bleibt still. Fehler und zurückgestellte Konflikte bleiben
pro Freigabe erfasst und werden nach dem Pass zusammen angezeigt, damit der
Erfolg einer anderen Quelle sie nicht verdeckt. Auch beschädigte Journale oder
verlorene Schlüssel werden nicht als stiller Erfolg behandelt. Der bestehende
Einrichtungsdialog erklärt die nachfolgenden automatischen Läufe; neue Hinweise
und Fehler besitzen zusätzlich deutsche Texte im vorhandenen nativen Katalog.

## Keine Schreib- oder Wiederholungsschleife

Der automatische Leerlaufpfad greift nur ohne ausstehende Transaktion, ohne
native Operationen und bei unverändertem Kandidaten **und** unveränderter
Baseline. Er schreibt weder das Buch noch das Journal erneut. Deshalb führt
eine durch eigene Providerwrites erzeugte Änderungsmeldung höchstens zu einer
weiteren Prüfung, nicht zu einer fortlaufenden Speicherschleife.

Die vorhandene Wiederaufnahme bleibt maßgeblich: effektfreie Intents können
verworfen werden; ein tatsächlich gespeicherter Kandidat kann ohne erneute
native Writes abgeschlossen werden. Unsichere Writes, widersprüchliche
Teilbelege oder ein verändertes Ausgangsbuch behalten ihr Journal. Der Scheduler
fügt keinen blinden Schreibretry hinzu. Eine problematische Quelle blockiert
die unabhängigen Freigaben anderer Quellen nicht.

## Tatsächliche Prüfungen

Belege liegen unter
[`pruefnachweise/macos-system-sync-scheduler-786`](../pruefnachweise/macos-system-sync-scheduler-786/).
`source-hashes.json` bindet die geänderten Produkt-, Test- und Prüferdateien.

| Prüfung | Ergebnis und Aussagegrenze |
| --- | --- |
| Unveränderte portable Swift-Produktdateien mit ihren XCTest-Dateien, Swift 6.4.3 / Linux x86_64 | **33/33 bestanden:** 21 Scheduler- und 12 Admissionfälle; keine Apple-Stubs. Reproduzierbarer separater Bau und Test, 13,197 s insgesamt. Vorher-/Nachher-Hashes von Originalen und Kopien stimmen überein. |
| Tatsächliche erzeugte Mac-Oberfläche, EN/DE, Node 24.22.3 / JSDOM 26.1.0 | **202 Prüfungen bestanden**, einschließlich bestehender manueller Transaktionen, stiller Readiness/Zulassung, konkurrierendem Save, Entwürfen, Modalen, Neustart ohne Zusatzspeicherung, echten Normalisierungsunterschieden, No-op, Fehlern und verspäteten IDs. Provider-/Diskantworten sind synthetisch. |
| Abschließende Python-Auswahl | **3/3 Testgruppen bestanden in 42,827 s:** Systemabgleich, Bridgeinventar sowie Freeze-/Manipulationserkennung. Die gezielten UI-Zahlen werden nicht mehrfach addiert. |
| Geänderte native Swift-Integration, Scope- und Ledgerdateien | Swift-Parserprüfung mit Ziel `x86_64-apple-macosx12.7` bestanden. **Kein Apple-SDK-Typecheck oder nativer Lauf.** |
| Neue Scope-/Ledgerprüfungen | Sechs Scopefälle und zwei Ledgerfälle angelegt; hier nicht ausgeführt. CryptoKit, Security, Darwin und CommonCrypto werden nicht durch Testattrappen ersetzt. |
| Patch-/Quellprüfung | JavaScript-/Python-/JSON-Syntax, Whitespace und Anwendbarkeit gegen die bezeichnete Basis geprüft. |

### Bestätigte ältere Fehler der breiteren Tests

Zwei zusätzlich aufgerufene allgemeine Tests scheitern sowohl mit diesem Patch
als auch im sauberen, unveränderten Ausgangsstand `e002438e`:

1. `ProjectionTests.test_projection_is_reproducible_and_full_ui` erwartet
   ausdrücklich `const FASSUNG = "1.0.0"`, während die aktuelle Identität 1.0.1
   projiziert wird. Der vorherige Vergleich der beiden erzeugten Bäume passiert
   diese Stelle erfolgreich; die gesamte Testgruppe ist trotzdem fehlgeschlagen.
2. `ProjectionTests.test_actual_generated_ui_host_contract` klickt in
   `tests/ui_host.mjs` auf den nicht vorhandenen Motivknopf
   `ort-motiv-bestaetigen` und bricht mit `Cannot read properties of null
   (reading 'click')` ab.

`ui-integration.log` und `ui-baseline.log` dokumentieren denselben Fehlerort
beider Gegenläufe. Lange mit ausgegebene App-Quelltexte sind ausdrücklich gekürzt,
Arbeitsverzeichnisse durch Platzhalter ersetzt. Die Tests wurden für diesen
Schedulerpatch nicht abgeschwächt. **Eine vollständig grüne allgemeine
Mac-Testsuite wird nicht behauptet.** Diese bestehenden Testaltlasten sind vor
einem vollständigen Paket-Gate gesondert zu korrigieren.

## Wiederholung und native Abnahme

Der neue portable Prüfer läuft mit einer vorhandenen Swift-Toolchain:

```sh
python3 Magnolie-Organizer-macOS-Beta/tools/check_system_sync_scheduler.py \
  --swift /path/to/swift --output /path/to/scheduler-proof.json
```

Er verwendet den bestehenden `check_editor.run_swift`-Prozessläufer, getrennte
Bau-/Testfristen, ein temporäres SwiftPM-Paket mit unveränderten Dateien und
prüft jeden deklarierten XCTest-Fall gegen seine tatsächliche Erfolgszeile.
Ein leerer Testlauf erzeugt keinen Erfolgsbeleg.

Nach den bestehenden Vorbereitungen für gettext, Importabhängigkeiten und
JSDOM im Mac-Quellverzeichnis:

```sh
python3 tests/test_host.py \
  ProjectionTests.test_system_account_sync_transaction \
  ProjectionTests.test_bridge_inventory_distinguishes_partial_and_unavailable \
  ProjectionTests.test_freeze_and_generated_tamper_detection
```

Auf einem vorhandenen Mac-Prüfhost zunächst die unveränderte vollständige
Swift-Testzielmenge bauen, danach gezielt die betroffenen Suiten ausführen:

```sh
swift build --build-tests --jobs 2
swift test --skip-build --jobs 2 --filter SystemAccountSync
```

Zusätzlich am tatsächlichen App-Bundle mit eigens angelegten Testquellen prüfen:

- Einmalige Freigabe für Kalender, Kontakte und Erinnerungen; nach Neustart
  automatische Änderung in beide Richtungen, unveränderter Folgelauf.
- EventKit-/Contacts-Meldungen, lokales Save, Aufwachen, Sitzungswechsel und
  periodischer Rückfall; ein belegter Pass, keine parallelen Providerwrites.
- Bereits gestartete Nutzerspeicherung und manueller Abgleich während eines
  passiven automatischen Reads; keine durch die Automatik verursachte Save-NACK.
- Kein Dialog bei entzogenen Rechten, fehlender/umbenannter Quelle oder
  geänderter Zeitzone; andere freigegebene Quellen können weiterlaufen.
- Tatsächliche Provider-Frist, unsichere Write-Antwort, Save-NACK und Neustart
  mit erhaltenem Journal; kein Wiederholen ungewisser Writes.
- Wiederherstellung erzeugt eine neue Buchepoche; alte Freigaben werden nicht
  übernommen. Späte Ergebnisse verändern weder das neue Buch noch seine Sperre.
- Laufzeiten und Bedienbarkeit mit mehreren Quellen messen; die portablen
  Zeitplantests belegen keine native Performance.

Der bestehende Workflow `ports-2.0.30.yml` mit `target=macos` enthält native
Intel-/Apple-Silicon-Prüfungen samt Entwicklungsbundle. In dieser Sitzung wurde
kein neuer Mac-Lauf gestartet. Der vorhandene Connector besitzt keinen
`workflow_dispatch`-Aufruf und die CLI hat keine GitHub-Anmeldung. Es wurden
keine Workflowregeln geändert, um das zu umgehen.

## Einordnung und verbleibender Umfang von #786

Die vorher im Issue hinterlegte Kandidatenindex-Optimierung ist unabhängig und
wird nicht erneut eingebaut. Der Schedulerpatch basiert unmittelbar auf dem
aktuellen integrierten manuellen Abgleich und benötigt keine erneute Anwendung
der alten November-Patchserie.

Unverändert außerhalb dieses Schedulerpatches liegen native Neuanlagen und
Löschungen, vollständige Serien-/Sonderfeldparität, Export beliebiger neuer lokaler
Einträge, geführte Recovery unsicherer Teilwrites und Apple-Notes-Writeback.
Die bestehende Grenze von 100 nativen Einträgen je gebundener Quelle/Fenster
bleibt erhalten. #786 bleibt als übergeordnetes Issue offen.

Der Befund betrifft den Mac-spezifischen nativen Systemabgleich. Gemeinsame
Linux-/Windows-Dateien und deren Scheduler wurden nicht geändert; für sie
wird keine durch diesen Patch geprüfte Korrektur behauptet.

## Apple-Primärquellen

- [EventKit: Updating with notifications](https://developer.apple.com/documentation/eventkit/updating-with-notifications.md)
- [CNContactStoreDidChange](https://developer.apple.com/documentation/foundation/nsnotification/name-swift.struct/cncontactstoredidchange.md)
- [NSWorkspace: didWakeNotification](https://developer.apple.com/documentation/appkit/nsworkspace/didwakenotification.md)
- [NSWorkspace: sessionDidResignActiveNotification](https://developer.apple.com/documentation/appkit/nsworkspace/sessiondidresignactivenotification.md)

Die Registrierung verwendet die jeweiligen dokumentierten Notification Center.
Die Meldungen dienen als Anlass zum frischen Lesen, nicht als atomarer
Änderungsbeleg oder als zusätzliche Schreibfreigabe.
