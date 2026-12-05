# Linux-KDE-Connect-Empfang prüfen – #756 / #916

Der eigenständige Prüfläufer reproduziert den Empfang einer Einzeldatei und
einer Mehrfachauswahl mit dem tatsächlichen Linux-Backend. Er schließt die
bisherige Lücke zwischen simulierten Nutzdaten in den Batchtests und dem
einzelnen isolierten TLS-Test. Produktdateien werden nicht geändert.

## Aufruf

Im Repository mit einem Python-Interpreter ausführen, der die bereits vom
Organizer benötigten Pakete `cryptography` und `pyOpenSSL` enthält:

```bash
python3 -B magnolie-organizer/pruefungen/kde_receive_probe.py \
  --report /tmp/kde-receive-result.json
```

Der Bericht muss einen neuen Dateinamen erhalten. Bestehende Berichte werden
nicht überschrieben. `--scenario stable` begrenzt einen ersten Vergleich auf
die vier stabilen Übertragungen. Die Option darf wiederholt werden. Ohne diese
Option laufen alle 24 Fälle; nur die vollständige Matrix deckt den hier
beschriebenen Prüfvertrag ab.

Ein anderes Quell- oder entpacktes Paketmodulverzeichnis lässt sich ausdrücklich
mit `--source-bin /absoluter/pfad/zum/modulverzeichnis` wählen. Darin muss
`magnolie_kdeconnect.py` einschließlich seiner normalen Begleitmodule liegen.
Der Prüfer lädt ausschließlich diesen Produktstand. Im Bericht stehen der
erkennbare Git-Commit, die SHA-256-Werte der geladenen Produktmodule, die
Prüferhashes sowie Python- und Kryptografiebibliotheksversionen. Der Git-Commit
allein ist bei lokalen Änderungen kein Quellnachweis; maßgeblich sind die
zusätzlichen Modulhashes. Quellenänderungen während des Laufs blockieren den
Bericht. Es wird kein Paket installiert oder gestartet.

| Rückgabewert | Bedeutung |
| --- | --- |
| `0` / `PASS` | Alle ausgewählten Fälle haben sämtliche Prüfbedingungen erfüllt. |
| `1` / `FAIL` | Mindestens ein tatsächlich ausgeführter Fall verletzt den Prüfvertrag. |
| `2` / `BLOCKED` | Eine Voraussetzung, der Prüfläufer oder sein Cleanup verhindert einen vollständigen Nachweis. Die Fallliste kann zusätzlich echte Fehler enthalten. |

Fehlendes TLS, ein vollständig belegter lokaler KDE-Portbereich, unbekannte
Ergebniszustände und leere Falllisten werden nicht als bestandene Prüfung oder
als still übersprungene Fälle behandelt. Die lesbare Konsole ergänzt den
vollständigen JSON-Bericht; `failure_phases` benennt die Phase jedes
fehlgeschlagenen Prüfschritts. Beliebige Fehlertexte werden nicht protokolliert.

## Tatsächlich ausgeführter Weg

Der Prüfer erstellt ausschließlich temporäre, synthetische Desktop- und
Telefonidentitäten. Beide Seiten pinnen das jeweils andere Zertifikat. Sowohl
Kontrollnachrichten als auch die nacheinander übertragenen Dateinutzdaten laufen
über echte TCP-/TLS-Verbindungen auf `127.0.0.1`. Die normalen Produktfunktionen
für gegenseitige Zertifikatsprüfung, Kontrollleser, Dateisammlung, Staging und
Veröffentlichung bleiben unverändert. Kein Backend-Discoverydienst und kein
UDP-Broadcast wird gestartet. Bestehende Profile, Paarungen und Geräte werden
nicht geöffnet.

Die Testdateien enthalten Binärdaten einschließlich Nullbytes sowie UTF-8-Text;
ihre Namen enthalten Leerzeichen und Umlaute. Gleiche Paketzeitstempel dürfen
keine Datei verschlucken. Ein bereits vorhandenes Zieloriginal muss erhalten
bleiben, die neue Datei einen Kollisionsnamen erhalten. Die unabhängige
Zielprüfung vergleicht genaue Dateimenge, Größe und SHA-256. Zusätzliche Dateien,
falsche Ziele und doppelte Ausgabe sind Fehler.

Pro vollständiger Auswahl wird genau ein Angebot mit der vollständigen
Dateiliste verlangt. Es gibt einen primären Backend-Annahmeaufruf. Nach
erfolgreicher Annahme wird derselbe Aufruf absichtlich wiederholt: Er muss
abgewiesen werden und darf keine weitere Ausgabe erzeugen. Das prüft die
Wiederholbarkeit eines Aufrufs, nicht die Anzahl sichtbarer GUI-Dialoge.

## Fallmatrix

| Szenario | Auswahl und Ziel | Erwartung |
| --- | --- | --- |
| `stable` | Eine / zwei Dateien × festes / ausgewähltes Ziel | Vollständige bytegleiche Ausgabe. |
| `reader-ended` | Eine / zwei Dateien × beide Ziele | Nach vollständig angebotenem Staging wird der echte Kontroll-TLS-Kanal geschlossen. Der echte Reader endet; dieselbe bestätigte Paarung bleibt. Die vollständige Auswahl muss weiterhin annehmbar sein. |
| `same-settings` | Eine / zwei Dateien × beide Ziele | Erneutes Setzen exakt derselben normalisierten Empfangseinstellungen darf die vollständige Auswahl nicht verwerfen. |
| `unpaired` | Zwei Dateien × beide Ziele | Ein echtes `pair=False`-Paket über Kontroll-TLS macht die Auswahl ungültig. Keine neue Ausgabe. |
| `receive-disabled` | Zwei Dateien × beide Ziele | Entzug der Empfangsfreigabe nach vollständigem Staging verhindert die Ausgabe. |
| `certificate-changed` | Zwei Dateien × beide Ziele | Eine neue gültige Zertifikatsidentität für dieselbe synthetische Geräte-ID ersetzt den bestätigten Pin. Die alte Auswahl darf nicht ausgegeben werden. |
| `expired` | Zwei Dateien × beide Ziele | Die injizierte Testuhr wird über die unveränderte Angebotsfrist gesetzt. Keine neue Ausgabe. |
| `incomplete` | Zwei angekündigte Dateien × beide Ziele | Nur der erste Member wird vollständig übertragen. Ende des echten Kontrolllesers muss die unvollständige Sammlung ohne Angebot und Ausgabe beseitigen. |
| `later-file` | Zwei Dateien × beide Ziele | Eine zusätzliche Einzeldatei erhält ein eigenes Angebot und wird durch Annahme der ersten Liste nicht mitgespeichert. |

Nach jedem Fall werden freie Empfangsslots, entfernte Angebote, leeres Staging
und beendete Probe-/Produktthreads geprüft. Bereits vorhandene Originale bleiben
auch in den Ablehnungsfällen unverändert.

## Ergebnis auf der öffentlichen Ausgangsbasis

Der gespeicherte [Originalbericht](../../pruefnachweise/kde-receive-756-2026-12-06/linux-main.json)
prüft die Produktmodule von
`ae9d8123967ad2643b274294e0db1874d884b53d`. Er enthält **24 Fälle: 18 bestanden,
6 fehlgeschlagen**, keine blockierten oder übersprungenen Fälle.

| Vergleich | Ergebnis |
| --- | --- |
| Stabile Einzel- und Mehrfachauswahl, beide Ziele | 4 / 4 bestanden |
| Kontrollkanal endet nach vollständigem Staging | Einzeldatei 2 / 2 bestanden; Mehrfachauswahl 2 / 2 fehlgeschlagen |
| Dieselben Empfangseinstellungen erneut angewendet | Einzel- und Mehrfachauswahl 4 / 4 fehlgeschlagen |
| Entpaarung, Freigabeentzug, anderer Zertifikatspin, Ablauf, unvollständige Sammlung | 10 / 10 bestanden |
| Zusätzliche spätere Einzeldatei bleibt getrennt | 2 / 2 bestanden |

Alle sechs Fehler entstehen bei der Annahme eines zuvor vollständig angezeigten
Backend-Angebots: `ProtocolError`, keine neue Zieldatei und kein `file_ready`.
Der bereits vorhandene Zielinhalt bleibt erhalten. Der Bericht ist ausdrücklich
ein roter Regressionsnachweis und wird nicht als Produktfreigabe gewertet.

Die Abschlusskommentare in [#756](https://github.com/maik3531/Magnolie-Organizer/issues/756#issuecomment-7443316815)
nennen neuere private Korrekturstände. Deren Wirkung ist in dieser öffentlichen
Ausgangsbasis noch nicht vorhanden. Vor Übernahme den tatsächlich verfügbaren
Korrekturstand abgleichen; keine zweite unabhängige Produktkorrektur aus diesem
Prüfpatch ableiten. Danach die vollständige Matrix auf den korrigierten Modulen
mit einem neuen Bericht ausführen. Die bisherigen Tests, die einen bloßen
Verbindungswechsel nach vollständigem Staging als Widerruf behandeln, und
`contracts/kde-file-batches.md` müssen bei der Produktintegration gemeinsam mit
dem präzisierten Vertrag geprüft werden. Unvollständige Sammlungen bleiben an
ihren ursprünglichen Kontrollkanal gebunden.

## Prüfung des Prüfläufers

```bash
python3 -B -m pytest -q magnolie-organizer/pruefungen/test_kde_receive_probe.py
```

Die Werkzeugtests prüfen insbesondere falsche gleichlange Zielbytes,
unerwartete Dateien/Symlinks, unveränderbare ältere Berichte, fehlende
Voraussetzungen, gemischte/veränderte Quellen und Cleanupfehler. Zwei Fälle
führen den stabilen Empfang tatsächlich mit TLS aus; eine nachträglich
eingebrachte Cleanupstörung muss trotz zuvor korrekter Dateien fehlschlagen.
Der vollständige Regressionsprüfer ist ein expliziter Aufruf und kein als
`xfail` verdeckter Standardtest.

Im gemeinsamen Lauf mit den gezielt ausgewählten bisherigen Backend-,
Staging- und Hintergrundtests bestanden
[53 Tests, darunter 18 neue Werkzeugtests](../../pruefnachweise/kde-receive-756-2026-12-06/host-tests.json).
Es gab keine Fehler oder übersprungenen Tests. Diese grünen Werkzeugtests
ändern nichts an den sechs separat belegten roten Produktfällen.

## Grenzen und Folgeabnahme

Die Vorabkopplung, der Ersatz eines Testzertifikats und die Testuhr sind
synthetisch. Die Auswahl des Zielverzeichnisses erfolgt als Backend-Argument;
es gibt keinen GTK-Ordnerdialog, keine Desktop-Benachrichtigung und keine echte
Telefon-App. Ein geladenes Paketmodul ist keine Abnahme seines installierten
Programms. Der Prüfer öffnet auch kein Telefon-Dateisystem.

[#916](https://github.com/maik3531/Magnolie-Organizer/issues/916) behält die
Abnahme mit den exakten Linux-/Windows-Kandidaten, echter KDE-Connect-App,
Hintergrund-/Tray-Bedienung, nativer Zielwahl und anschließendem
Telefon-Dateisystemzugriff. Bestehende Geräte- und Installationsfreigaben gelten
weiter. Dieser Prüfpatch setzt dafür keine zusätzliche Freigabe voraus.
