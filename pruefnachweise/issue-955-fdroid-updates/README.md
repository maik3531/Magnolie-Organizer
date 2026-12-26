# Notes: F-Droid-Updategate – Prüfpatch zu #955

## Zweck und Quellstand

Der Patch ergänzt den kanonischen Notes-Prüfer um
`release-gate.sh --fdroid-updates`. Diese Phase muss vor jeder F-Droid-Einreichung
mit den tatsächlich einzureichenden Metadaten bestanden sein. Sie verwendet die
echte F-Droid-CLI, eine öffentliche Notes-Tag-/Commitbindung und die tatsächliche
signierte Referenz-APK. Die Bedienung und verbleibenden Pflichtprüfungen stehen in
[`F-DROID.md`](../../magnolie-notes/F-DROID.md).

- Issue: [#955](https://github.com/maik3531/Magnolie-Organizer/issues/955).
- Patchbasis: `e002438e3594f0102c76f7ca9370ab6602b55584`.
- Tatsächliche Notes-Quelle: `notes-v1.0.22`,
  `0a3a981a7b9461c09794a171e6f2c204a41f0a6c`, Version 1.0.22/22.
- Geprüfter fdroiddata-MR !60603:
  `656de7fcf8b6a0b6368aedb37a28074340cf1df9`.
- Geprüfter fdroiddata-master:
  `d4091e539918501d38487b31dc43dda1aa8aed78`.
- Aktueller fdroidserver-Quellstand:
  `e9dcaa11bccec6c0376563055756f7d96eb45ce5`.

Die Vollsuite lief mit dem in `full-suite-inputs.sha256` festgehaltenen Helper.
Der abschließende Helper ändert daran ausschließlich das Protokolllabel des
synthetischen Desktop-Tag-Befehls von `desktop` zu `desktop-source`, damit sein
Log nicht vom anschließenden F-Droid-Lauf überschrieben wird. Der gesamte
Vorwärts-/Wiederholungs-/Negativlauf wurde danach auf beiden Werkzeugständen
erneut geprüft, einschließlich eindeutiger Logdateien. Die letzten ergänzten
Raw-URL-Fälle wurden ebenfalls auf beiden Ständen gezielt wiederholt.
`source-manifest.json` nennt die abschließenden Quelldateihashes.

## Tatsächliche Ergebnisse vom 8. Dezember 2026

| Prüfung | Ergebnis | Nachweis |
| --- | --- | --- |
| Vollsuite mit fdroidserver 2.4.6 | 26/26, keine Fehler/Skips | `final-tests-stable.log` |
| Vollsuite mit aktuellem fdroidserver-Quellstand | 26/26, keine Fehler/Skips | `final-tests-master.log` |
| Abschließender vollständiger Updateprobenlauf, stabile CLI | 1/1 | `final-label-tests-stable.log`, `update-probes-stable/` |
| Derselbe Lauf, aktueller Quellstand | 1/1 | `final-label-tests-master.log`, `update-probes-master/` |
| Zusätzliche GitLab-Raw-API-/GitHub-Tag-URL-Fälle | je 1/1 | `final-reference-policy-*.log` |
| Tatsächliche Referenz-APK mit Android Build Tools 37 | Signatur und Manifest gültig | `reference22-apksigner.log`, `reference22-aapt.log` |
| Unveränderte MR-Metadaten an öffentlichem Notes-Tag | erwartete Ablehnung: `AutoUpdateMode: None` | `public-mr-rejection/result.json` |
| Unveränderte master-Metadaten an öffentlichem Notes-Tag | erwartete Ablehnung: ungefiltertes `Tags` | `public-master-rejection/result.json` |
| Nur `AutoUpdateMode` in einer Diagnosekopie auf `Version` gestellt | echte aktuelle/folgende Builds entstehen, festes altes `binary` wird abgewiesen | `public-source-stale-binary/result.json` und `next.yml` |

Die Master-CLI meldet aufgrund ihrer upstreamseitigen Paketmetadaten `2.4.2`.
Das ist kein verwendeter alter Quellstand: Die installierten Module sind gegen
den oben genannten Master-Commit per SHA-256 abgeglichen (`runtime-report.json`).

Die beiden positiven CLI-Prüfketten verwenden ausdrücklich synthetische, nur
lokale Git-/Gradle-Fixtures. Sie sind kein grüner Nachweis für die aktuell noch
fehlerhaften Upstream-Metadaten. Die drei öffentlichen Diagnosefälle verwenden
dagegen die tatsächliche Notes-Quelle und bytegebundene öffentliche Metadaten.
Die Diagnosekopie des dritten Falls ändert ausschließlich `AutoUpdateMode`; sie
ist weder eine eingereichte Korrektur noch eine Freigabe. Die Originaleingaben
blieben unverändert.

### Abgesicherte Fehlermöglichkeiten

Die tatsächlichen F-Droid-Läufe prüfen aktuelle Version, genau einen neuen
Folgebuild, Quellcommit, wirksame Referenz-URL und idempotente Wiederholung.
Desktop-Tags mit höherem Code, gleiche/niedrigere Notes-Codes sowie fehlende
Notes-Tags bilden die Gegenproben. `AutoUpdateMode: None` wurde mit echtem
Exitcode 0 ohne neuen Build reproduziert; der Gate-Validator weist das ab.
Auch F-Droids tatsächliches Kopieren eines festen Build-`binary` wurde
reproduziert. Ein globaler `Binaries`-Versionspfad kann diesen Fehler nicht heilen.

Die Quellbindung berücksichtigt annotierte und einfache Tags sowie alle bereits
veröffentlichten Notes-Versionscodes. Ein neuer Versionsname mit erneutem Code 22
wird auch dann abgewiesen, wenn F-Droid noch bei Code 21 steht. Falsche Quellen,
Signaturschlüssel, Versionsfelder, doppelte YAML-Schlüssel und zu breite
Tagfilter scheitern ebenfalls. YAML 1.2 verhindert eine falsche Interpretation
von Gradles `yes`. Der Linter erhält seine originalen Konfigurationsdateien,
Übersetzungen und Iconressourcen; private ausführbare Konfiguration bleibt außen.

Die signierte öffentliche Referenz hat App-ID
`io.gitlab.maik3531.magnolienotes`, Version 1.0.22/22, 5.964.038 Bytes und SHA-256
`5fd70a0b13a3bbed077c6596cde40824741b69ad660a4994912e051e81637375`.
`apksigner verify` bestätigt APK-Signaturschema v2 und den erhaltenen Zertifikatpin
`ae0966d5d576ac98b2d2b844aca133815cfdd0324ea20af9ede53f0db99f008a`.
Dieselben Bytes erfüllen weder die Folgeversionsidentität noch einen anderen
erwarteten Signaturschlüssel. Die Tests haben keine APK gebaut oder installiert.

## Umfang und Grenzen

Der normale Notes-Produktionsbau liegt vor dieser zusätzlichen Einreichungsphase,
weil die öffentliche Signaturreferenz erst nach Bereitstellung existiert. Der
neue Modus benötigt keine privaten Signierschlüssel. Ohne vollständige Eingaben,
Werkzeuge oder verfügbare, richtige Referenz gibt es keinen erfolgreichen Bericht.
Ein altes Ausgabeverzeichnis wird nicht wiederverwendet.

Die Updateprobe führt weder `prebuild` noch `scandelete` aus. Ein schlüsselfreier
F-Droid-APK-Bau, Reproduzierbarkeit gegen die exakte signierte Referenz,
installiertes Upgrade mit erhaltenen Daten und die spätere Katalogaufnahme sind
weiterhin gesondert nachzuweisen. Das Gate prüft die URL der synthetischen
Folgeversion strukturell; es veröffentlicht oder lädt keine synthetische APK.

Der bestehende MR !60603 benötigt weiterhin eine wiederverwendbare Rezept-/URL-
Korrektur. Die vorhandene konkrete 1.0.22-Referenz ist erreichbar; der globale
generische Paketpfad für 1.0.22 lieferte HTTP 404. Weder bloßes Aktivieren von
`Version` noch bloßes Entfernen von `binary` reicht deshalb als vollständige
Korrektur. Keine Upstream-Metadaten, öffentlichen Tags, Signaturen oder Pakete
wurden für diesen Prüfpatch verändert.

Die beigefügten CLI-/Diagnoselogs enthalten tatsächliche Ausgaben. Lokale absolute
Arbeits- und temporäre Pfade wurden durch gekennzeichnete Platzhalter ersetzt,
Leerraum am Zeilenende entfernt. Ergebnisse, Identitäten und Feldinhalte bleiben
erhalten. APK-Dateien, private Schlüssel und private Betriebsnachweise
sind nicht enthalten.

Die vollständigen einzelnen Befehls-/CLI-Protokolle einschließlich der lokalen
Git-Prüfschritte sind nach ursprünglichem Dateinamen in
[`CLI-PROTOKOLLE.txt`](CLI-PROTOKOLLE.txt) zusammengefasst. Die Testzusammenfassungen, Ergebnisberichte und maßgeblichen erzeugten
Metadaten liegen außerdem unmittelbar in diesem Verzeichnis und seinen Unterordnern.
