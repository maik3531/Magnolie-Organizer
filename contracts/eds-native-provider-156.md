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
des Clients sowie unveränderte Providerdaten nach abgelehnten Schreibversuchen.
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

Die endgültigen Lauf- und Quellenbelege werden nach Abschluss der nativen
CI-Stufe hier ergänzt. Ein fehlgeschlagener oder blockierter Lauf wird nicht
als erfolgreicher Providerbeleg ausgegeben.
