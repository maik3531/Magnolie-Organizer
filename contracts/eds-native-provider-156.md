# Kalender #156: native EDS-Providerprüfungen

## Zweck und bestehender Nachweis

Diese Ergänzung prüft die tatsächlichen GI-Bindings und EDS-Dienste mit
eigenen Kalenderquellen. Zusätzlich erfasst eine rein lesende Inventur die
wirklich installierten Kalender- und Adressbuchfähigkeiten. Eine erkannte
Quelle ist noch keine Abnahme des dahinterliegenden Internetanbieters.

Ausgangspunkt ist der [abgeschlossene Quittungsnachweis in #156](https://github.com/maik3531/Magnolie-Organizer/issues/156#issuecomment-7626355837):
acht integrierte Schreibquittungsfälle und 64 vorhandene Kalender-,
Geburtstags- und Adressbuchtests, zusammen 72 ohne übersprungene Tests.
Der damalige Testkandidat ist `1af6689a81988ec9b04601792670837e2046dcfd`.
Die unveränderte Testdatei hat Git-Blob
`1dcc40e46eb77cfd838eb07613706ab0363c779a`.

Die aktuelle Arbeitsbasis `5e26fde491e6b5efdcd1f961379e42376b857628`
enthält noch denselben ursprünglichen Produktblob
`c2dbf38e19197a6c09351b4a5a1801da313b3343`.
Die drei bereits geprüften Quittungskorrekturen werden deshalb als
Voraussetzung in die Produktquelle übernommen: Create benötigt eine positive
Quittung und eine nichtleere UID; Modify und Remove benötigen ausdrücklich
`True`. Der ursprüngliche Einzelpatch hat SHA-256
`a968909274901d1d9aae3aa37bbb6e7ce83639f40533421f9812983f9923276a`.
Die Akonadi-Zweige und die bisherigen API-Signatur-Rückfälle bleiben erhalten.

## Im nativen Lauf bestätigter Readonly-Befund

Der erste echte Lauf mit EDS `3.52.3-0ubuntu1.2` bestand elf native Gruppen
und stoppte bei der erwarteten Schreibschutz-Ablehnung. Der anschließende
[Diagnoselauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48870201689)
auf `bbfd4a26b6998aff6d38b7a36b24f26c875f2d00` bestätigte die Ursache:
Der Client meldete vor und nach Create `is_readonly() == True`, die richtige
eigene Custom-Datei war mit `writable=False` gebunden, trotzdem lieferte der
Produktwrapper eine neue UID. Die native Baseline wuchs von einem auf zwei
Termine; die Datei enthielt nach der getrennt protokollierten Beobachtung
weiterhin einen Termin und hatte denselben SHA-256-Wert.

Die [passende EDS-Upstream-Quelle](https://github.com/GNOME/evolution-data-server/blob/80c262f12cae9a8b6f4f3c2d3d399d434ca7a7f2/src/calendar/backends/file/e-cal-backend-file.c)
erklärt das: Die Dateibackend-Schreibmethoden ändern den internen Bestand,
während die spätere Speicherung bei fehlender Schreibbarkeit unterbleibt.
Eine zwingende native `PERMISSION_DENIED`-Exception war deshalb keine
zulässige Annahme der ersten Testversion. Der rote Beleg bleibt erhalten.

Die enge Produktkorrektur fragt die nativen Inhaltsrechte unmittelbar vor
Create, Modify, Remove und dem abgesicherten Remove ab. Nur ausdrücklich
`is_readonly() is False` erlaubt den Schreibaufruf. Readonly wird als
produktseitiger `PermissionError` abgelehnt; fehlende, fehlerhafte oder unklare
Rechte liefern den vorhandenen Fehler für unvollständige Backend-Ergebnisse.
Die bestehende Sync-Fehlerbehandlung erhält dadurch lokale Daten, Löschmarken
und Cursor. Die native Prüfung verlangt unveränderten Speicher- und
Dateibestand und benennt die Ablehnung ausdrücklich als Produktguard.
Sie wird nicht in eine native Ablehnung des Dateibackends umetikettiert.

28 zusätzliche Hostfälle prüfen diese Grenze einschließlich Rechtewiderruf,
unbekannter Rechte und der separaten Akonadi-Pfade. Vor der Korrektur
scheiterten genau 21 Schutzfälle; sieben Positivkontrollen bestanden.
Ein bestehender Cleanup-Test erhält die echte positive Readonly-Abfrage in
seiner schreibbaren Client-Fixture; seine fachlichen Assertions bleiben erhalten.

## Wiederholbarer nativer Lauf

```bash
/usr/bin/python3 -B magnolie-organizer/pruefungen/run_eds_native_provider.py \
  --output /tmp/eds-native-156.json
```

Für jeden Lauf einen neuen Ausgabepfad verwenden. Der Starter legt ein
eigenes leeres Profil an und startet erst danach einen privaten D-Bus.
Die Probe prüft diese Isolation, bevor sie Quellen registriert. Sie verwendet
die tatsächliche Produktquelle, echte ECal-/ICalGLib-Objekte und eigene
schreibbare beziehungsweise schreibgeschützte lokale EDS-Kalender.
Der Empfänger für die Synchronisationsantwort ersetzt nur das Fenster;
der Kalenderdienst und die Produkt-Schreibmethoden werden nicht simuliert.

Der eigene Kontrollkalender bleibt außerhalb der gewählten Synchronisation.
Seine vollständige Baseline muss unverändert bleiben. Die Readonly-Quelle
verweist auf eine eigene ICS-Datei und wird über `SourceLocal.set_writable(False)`
geöffnet. Die Prüfung verlangt anschließend den tatsächlichen Readonly-Status
des Clients sowie unveränderte Providerdaten nach den vom Produktguard
abgelehnten Schreibversuchen.
Ein Quellen-Konfigurationsrecht wird nicht als Termin-Schreibrecht ausgelegt.

Der JSON-Beleg unterscheidet native Ergebnisse, Provider-Rücklesen, unabhängiges
Lesen der eigenen Kalenderdatei, Aufräumen und noch ungeprüfte Internetanbieter.
Eine zweite ECal-Verbindung kann denselben Backendcache verwenden. Auch ein
bestätigter lokaler Dateistand ist kein Google- oder Nextcloud-Serverbeleg.

Der Lauf ist insgesamt begrenzt. Fehlende GI-Bindings, ein nicht startbarer
privater D-Bus oder andere fehlende Voraussetzungen ergeben **blockiert**
mit Exitcode 2. Prüf- oder Aufräumfehler ergeben Exitcode 1. Nur ein vollständiger
erfolgreicher nativer Lauf ergibt Exitcode 0. Die CI behandelt auch
"blockiert" als fehlendes Prüfgate; sie überspringt die native Stufe nicht.

Die CI-Definition steht in
[`eds-native-provider.yml`](../.github/workflows/eds-native-provider.yml).
Sie verwendet einen Wegwerf-Linux-Runner und installiert dort die benötigten
nativen EDS-/GI-Pakete. Das lokale Prüfprogramm installiert keine Software.

## Vorhandene Systemquellen gezielt untersuchen

```bash
# Nur vorhandene Fähigkeiten auflisten; keine Kalenderverbindung öffnen.
/usr/bin/python3 -B magnolie-organizer/pruefungen/eds_provider_inventory.py

# Kennungen und Anzeigenamen nur für die bewusste lokale Auswahl ausgeben.
/usr/bin/python3 -B magnolie-organizer/pruefungen/eds_provider_inventory.py \
  --include-source-identifiers

# Genau eine ausgewählte Kalenderquelle verbinden und vollständig lesen.
/usr/bin/python3 -B magnolie-organizer/pruefungen/eds_provider_inventory.py \
  --source-uid ECHTE_QUELLEN_UID --kind calendar --read-baseline \
  --output /tmp/eds-calendar-inventory.json
```

`--kind addressbook` untersucht dieselbe Fähigkeit für ein tatsächlich
angebotenes Adressbuch. `--refresh` fordert eine unterstützte Aktualisierung
an; eine positive Quittung bedeutet ausdrücklich nur, dass die Aktualisierung
angestoßen wurde. Die Inventur bestätigt damit keinen abgeschlossenen
Serverabgleich. Ohne `--source-uid` öffnet sie keine Kalender-/Adressbuchclients.

Die Auswahl ist an die exakte Quellenkennung gebunden. Eine verschwundene,
deaktivierte, offline befindliche oder nicht eindeutig lesbare Quelle führt
zu einem eigenen Fehler-/Blockiert-Ergebnis, nicht zu einem Ersatz durch
den Standardkalender. Eine negative native Lesequittung oder ein nicht
serialisierbares Element wird nicht als leerer Kalender ausgegeben.

Standardmäßig enthält der Bericht gehashte Kennungen, Backendnamen,
Fähigkeiten, Anzahl und Digest eines vollständig serialisierten nativen
Ergebnisses. Termine, Kontakte, Kontonamen und native Fehlertexte werden nicht
ausgegeben. Die Option zur Ausgabe von Klartextkennungen ist für lokale
Auswahl gedacht; ihren Bericht vor einer öffentlichen Weitergabe prüfen.
Die Inventur führt keine Schreib-, Lösch-, Registrierungs- oder
Authentifizierungsdialogaufrufe aus.

## Aussagegrenzen und nächste Anbieterabnahme

| Ebene | Beleg / verbleibende Grenze |
| --- | --- |
| Schreibquittung und regulärer Sync | Acht integrierte Fälle mit synthetischer ECal-Gegenstelle; bestehende 64 Regressionen bleiben erhalten. |
| Native EDS-/GI-Laufzeit | Eigene lokale Kalender mit realem Dienst, Readonly-Ablehnung, Auswahlisolierung und Datenrücklesen. |
| Installierte Systemquellen | Generische, lesende Inventur tatsächlicher Erweiterungen und gezielter Fähigkeiten; kein Anbieter aus Namen geraten. |
| Tatsächliches Google-/Nextcloud-/Exchange-Konto | Muss mit einer vorhandenen, ausdrücklich gewählten Quelle in der jeweiligen Umgebung geprüft werden. Keine zweite Anmeldung oder Providerinstallation auf Verdacht. |
| Unabhängiger Server-Rückabgleich | Weiterhin gesondert nachzuweisen. EDS-Cache, Refresh-Quittung und lokale ICS-Datei reichen dafür nicht. |
| Akonadi, Windows, macOS, Tablet | Kein neuer nativer Abnahmenachweis durch diesen Linux-/EDS-Prüflauf. |
| Installierbare Pakete | Kein Paketbau, keine Veröffentlichung und keine native Paketfreigabe. |

Für einen späteren echten Anbieter-Schreibtest genau eine freigegebene
Testquelle wählen, zuerst ihre Baseline und Rechte feststellen und ausschließlich
einen selbst angelegten Testtermin ohne Teilnehmer/Alarme verwenden. Anlage,
Änderung und Entfernung über den regulären Organizer durchführen und jeden
Schritt unabhängig am tatsächlichen Anbieter rücklesen. Fehlende Quittung,
ein unvollständiges Ergebnis und eine fehlende Verbindung müssen getrennt
bleiben. Die historische Google-Meldung aus #65 bleibt bis dahin unbestätigt.

## API-Verträge

- [Client.is_readonly: Inhalts-Schreibschutz](https://gnome.pages.gitlab.gnome.org/evolution-data-server/libedataserver/method.Client.is_readonly.html)
- [Source.get_writable: ausschließlich Quellenkonfiguration](https://gnome.pages.gitlab.gnome.org/evolution-data-server/libedataserver/method.Source.get_writable.html)
- [SourceRegistry.check_enabled: wirksamer Aktivstatus](https://gnome.pages.gitlab.gnome.org/evolution-data-server/libedataserver/method.SourceRegistry.check_enabled.html)
- [SourceLocal: eigene Kalenderdatei und Readonly-Vorgabe](https://gnome.pages.gitlab.gnome.org/evolution-data-server/libedataserver/class.SourceLocal.html)
- [Client.refresh_sync: Start statt Abschluss der Aktualisierung](https://gnome.pages.gitlab.gnome.org/evolution-data-server/libedataserver/method.Client.refresh_sync.html)
- [ECal.Client.create_object_sync: tatsächliche zurückgegebene UID](https://gnome.pages.gitlab.gnome.org/evolution-data-server/libecal/method.Client.create_object_sync.html)

## Ausgeführte Prüfungen

Der [native CI-Lauf 48870804067](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48870804067)
auf `77bbd78c33c43921c2580416673d9f0a9c624c48` ist vollständig erfolgreich.
Original-Joblog, heruntergeladenes Artifact und native JSON-/JUnit-Berichte
wurden gelesen und gegen die tatsächlich geprüften Quellprüfsummen abgeglichen.

| Prüfgruppe | Bestanden | Fehler / übersprungen |
| --- | ---: | ---: |
| Bestehende Quittungs-, Kalender-, Geburtstags- und Adressbuchregressionen | 72 | 0 / 0 |
| Lesende Quelleninventur und Fehlergrenzen, Host | 34 | 0 / 0 |
| Isolierungsrunner, Zeitlimit und Nachweisvollständigkeit, Host | 16 | 0 / 0 |
| Unabhängige ICS-Belege: vollständig, abgeschnitten, mehrdeutig | 8 | 0 / 0 |
| ECal-Schreibrechtegrenze einschließlich Akonadi-Abgrenzung | 28 | 0 / 0 |
| **Hosttests insgesamt** | **158** | **0 / 0** |
| **Echte native EDS-Prüfgruppen** | **18** | **0 / 0** |

Native Laufzeit: Ubuntu 24.04, EDS `3.52.3-0ubuntu1.2`, Python 3.12.3,
PyGObject 3.48.2 und ICalGLib 3.0.17. Alle vier eigenen Quellen wurden
bestätigt entfernt; die privaten Prozesse waren beendet und das temporäre
Profil vollständig entfernt. Alle vier vom Produktguard abgelehnten
Readonly-Schreibwege ließen Kalenderbestand und Datei unverändert. Die
regulären Readonly-Syncfälle erhielten Identität, ausstehende Änderung,
abgelaufene Löschmarke und beide Cursor.

Der lokale Provider meldete `refresh_supported=False`. Bestanden ist damit
die korrekte Fähigkeitserkennung; ein unterstützter nativer Refresh oder
dessen Abschluss wird nicht behauptet. Ein Rechteentzug zwischen der
unmittelbaren Rechteabfrage und dem nativen Aufruf ist ebenfalls keine durch
diese Probe bestätigte atomare Garantie.

[Dauerhafte Originalbelege und Prüfsummen](../pruefnachweise/eds-native-provider-156/manifest.json)
erhalten den fehlgeschlagenen Diagnoselauf, den erfolgreichen nativen Lauf,
den originalen grünen JUnit-Bericht und die tatsächlichen Paketversionen.
Der Quellenstand des nativen Erfolgs bleibt der genannte Commit; spätere
reine Dokumentationsänderungen werden nicht als neue native Läufe ausgegeben.
