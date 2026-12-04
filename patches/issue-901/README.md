# Ergänzungspatch zu #901: Microsoft Store im Windows-Handbuch

Der Patch ergänzt den kostenlosen Microsoft Store als Installationsweg für
Magnolie Organizer unter Windows 10/11 und ordnet die Updateanweisungen dem
jeweiligen Vertriebsweg zu. Er ist für die **Handbuchausgabe nach 2.0.31**
vorbereitet. Der laufende Release 2.0.31 wird dafür nicht neu gebaut.

- Issue: <https://github.com/maik3531/Magnolie-Organizer/issues/901>
- Geprüfte Basis: `3f6d93004754bde12389d088ba1ca17c1a8c43c3`
- Quellpatch: [0001-handbook-store-installation.patch](0001-handbook-store-installation.patch)
- Prüfsummen: [SHA256SUMS](SHA256SUMS)
- Gebundener Prüfnachweis: [verification.json](verification.json)

Der veröffentlichte Arbeitszweig enthält die Patchdatei und ihre Nachweise.
Der im Nachweis genannte lokale Quellcommit dient der Identifikation des
geprüften Stands; die vollständige übernehmbare Änderung liegt in der
Patchdatei. Der gemeinsame Standardzweig wird durch diese Übergabe nicht geändert.

## Inhalt

Die Windows-Installationsseite erklärt jetzt **Microsoft Store, Setup und
portable ZIP-Datei**. Die bisherigen Setup-Schritte bleiben erhalten; die
portable ZIP wird in der Windows-Fassung erstmals ausdrücklich genannt,
weil der bisherige Windows-Override den ZIP-Absatz der gemeinsamen Seite
ersetzte. Der Store-Abschnitt enthält den sichtbaren und anklickbaren Link
<https://apps.microsoft.com/detail/9PGN3T53HJD3>. Er setzt die Verfügbarkeit für
das jeweilige Gerät voraus und verweist andernfalls auf Setup oder ZIP.

Die Update-Seite erklärt, dass Store-Installationen Organizer und das
gebündelte Handbuch gemeinsam über den Store aktualisieren. Automatische
Store-Updates und die manuelle Suche unter Downloads/Bibliothek werden
genannt. Die bisherigen Installeranweisungen gelten ausdrücklich für die
direkt bezogene Setup-/ZIP-Ausgabe. Die weiterführenden Seiten zur
Updatesicherheit und zu den plattformspezifischen Updatewegen verwenden
dieselbe Abgrenzung.

Bearbeitet sind sechs aktive Nachrichten: zwei Windows-Varianten und vier
gemeinsame Ausgangstexte. Die 19 Zielkataloge, die POT-Vorlage und die
Extraktionsmarker sind angeglichen; zusammen mit Englisch sind alle
20 Handbuchsprachen berücksichtigt. Andere Übersetzungen, Katalogköpfe,
Versionsangaben und Produktfunktionen bleiben unverändert.

## Übernahme

Den Patch in einer sauberen Arbeitskopie des **vollständigen Repositorys**
prüfen und übernehmen. Auf der oben genannten Basis ist `git apply --check`
bestanden. Bei einer inzwischen weitergelaufenen Basis die betroffenen
Handbuchtexte vor Übernahme vergleichen.

```sh
git status --short
git apply --check /pfad/0001-handbook-store-installation.patch
git am /pfad/0001-handbook-store-installation.patch
```

Die übersetzten PO-Einträge sind bereits vollständig im Patch enthalten.
Danach mit den bestehenden Werkzeugen die Laufzeitausgaben neu erzeugen:

```sh
python3 magnolie-handbuch/werkzeuge/pot_erzeugen.py --update-markers
python3 magnolie-handbuch/werkzeuge/kataloge_bauen.py
python3 magnolie-handbuch/werkzeuge/windows_quelle.py
```

Gettext und die vorhandenen Handbuch-Testabhängigkeiten müssen verfügbar
sein. Der Quellstand verwendet weiterhin seine bisherige Handbuchversion
2.0.30; die Release-Versionierung erfolgt später über den bestehenden
Bauablauf. Es wird keine neue Release-Nummer durch diesen Textpatch vergeben.

### Warum die generierte Windows-Kopie nicht im Quellpatch steckt

Auf der geprüften Basis war die eingecheckte Kopie unter
`magnolie-organizer-windows/shared/magnolie-handbuch/web` bereits hinter der
kanonischen Quelle zurück. Eine vollständige Synchronisierung würde
zusätzlich neun schon geänderte Handbuchseiten, weitere Katalogeinträge und
13 bereits kanonische Dateien übernehmen. Diese bestehende Abweichung ist
keine neue Store-Änderung und wird nicht in den fachlichen Patch vermischt.

Der reguläre Windows-Quellarchivbau in `build/Release.Common.ps1` bevorzugt
`magnolie-handbuch/web`, schließt die alte `shared`-Kopie aus der normalen
Quellsammlung aus und befüllt die Handbuchprojektion im Archiv daraus neu.
`windows_quelle.py` führt denselben kanonischen Abgleich für die Arbeitskopie
durch. Ein separat entpackter Windows-Quellstand muss aus dieser aktualisierten
Quelle erzeugt werden; die alte eingecheckte Kopie allein genügt nicht.

## Bestandene Prüfungen

| Prüfung | Ergebnis |
| --- | --- |
| `katalog_pruefen.py` | Alle 19 Zielkataloge vollständig, syntaktisch gültig und ohne fuzzy-Einträge |
| `pruefungen/katalog_test.py` | 9 bestanden |
| `tests/handbook-windows-variants.js` | 15 Windows-Varianten in 20 Sprachen, an regenerierter Quelle und regulärer Windows-Ausgabe bestanden |
| `tests/handbook-smoke.js` | 170 Seiten, Windows-Laufzeit, Navigation und Druckübergabe, an Quelle und Ausgabe bestanden |
| Gezielte Prüfung der vier betroffenen Seiten | 80/80 DOM-Prüfungen in 20 Sprachen bestanden |
| Unabhängiger Katalogvergleich | Genau sechs Schlüsselwechsel; übrige Übersetzungen, Flags und Katalogköpfe unverändert |
| `git diff --check` und Patchanwendung auf der Basis | Bestanden |

Die gezielte Prüfung umfasst den exakten Store-Link, die drei
Installationswege, lokalisierte Store-Updatehinweise, die Begrenzung der
Installerprüfungen auf Direktdownloads und auflösbare interne Verweise.

Der geprüfte Windows-Handbuchbaum wurde mit dem regulären Projektionsschritt
erzeugt, ohne ein Setup, MSIX, ZIP-Release oder anderes installierbares Paket
zu bauen:

```sh
node magnolie-organizer-windows/build/PortHandbook.js \
  magnolie-organizer-windows/shared/magnolie-handbuch/web \
  2.0.30 Magnolie-Organizer-Windows-2.0.30-Setup-x64.exe \
  /absoluter/pruefpfad/windows-handbuch
```

Die bestehenden Windows-Prüfer verwenden zwei unterschiedlich geschriebene
Umgebungsvariablen; für die erzeugte Ausgabe beide auf denselben Pfad setzen:

```sh
export MAGNOLIE_HANDBOOK_WEB=/absoluter/pruefpfad/windows-handbuch
export MAGNOLIE_HANDBUCH_WEB=/absoluter/pruefpfad/windows-handbuch
node magnolie-organizer-windows/tests/handbook-windows-variants.js
node magnolie-organizer-windows/tests/handbook-smoke.js \
  2.0.30 Magnolie-Organizer-Windows-2.0.30-Setup-x64.exe
```

Die Protokolle enthalten gekürzte Arbeitsverzeichnisse; Prüfzahlen und
Ergebnisse sind unverändert. Die geänderten Quelldateien sind zusätzlich
über SHA-256 an den Nachweis gebunden.

## Store-Status und Grenzen

Die Produkt-ID ist durch den
[Partner-Center-Nachweis in #113](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7410717142)
belegt. Die
[Einreichung zur Zertifizierung](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7411670665)
bestätigt den Basispreis von 0 Euro. Der letzte ausgewertete
[Verfügbarkeitsnachweis vom 4. Dezember 2026](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7421930285)
meldet weiterhin Zertifizierung/Vorverarbeiten und HTTP 410 beim öffentlichen
Store-Abruf. Der eigene Webabruf konnte die Produktseite ebenfalls nicht
öffnen, lieferte aber keinen selbst gemessenen HTTP-Status. Der Patch behauptet
deshalb keine bereits bestätigte öffentliche Installierbarkeit.

Microsoft dokumentiert das verwendete
[Store-Linkformat](https://learn.microsoft.com/de-de/windows/apps/publish/view-app-identity-details)
und die
[automatischen sowie manuellen Store-Updates](https://support.microsoft.com/de-de/accounts-billing/get-updates-for-apps-and-games-in-microsoft-store).
Die gemeinsame Aktualisierung des gebündelten Handbuchs entspricht dem in
[#113 dokumentierten Store-Kanal](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7379754837).

Die DOM-Prüfung ist keine echte Bildschirmabnahme. Die zusätzliche
Chromium-Sichtprüfung war in dieser Umgebung nicht ausführbar: Die
Browser-Binärdatei fehlt, und der reguläre Browserbezug wurde mit HTTP 403
abgewiesen. Es gibt keine Screenshots und keinen behaupteten Nachweis für
Überlauffreiheit. Native Windows-/WebView2- und Store-Installation wurden
ebenfalls nicht ausgeführt. Eine muttersprachliche redaktionelle Abnahme
sämtlicher 20 Sprachen ist nicht Bestandteil dieses Nachweises.

Bei der nächsten Handbuchauslieferung die öffentliche Produktseite samt
Produktidentität und kostenlosem Bezug bestätigen und die vier betroffenen
Kapitel in der endgültigen Windows-Paketfassung öffnen. Das ist die spätere
Paketabnahme; der Quellenpatch ist hier vollständig zur Prüfung und Übernahme
bereitgestellt. Issue #901 bleibt bis zur Übernahme und zu seiner vorgesehenen
Abnahme offen.
