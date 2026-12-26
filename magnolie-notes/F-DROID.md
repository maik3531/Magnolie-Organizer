# Magnolie Notes für F-Droid

## Öffentlicher Bau ohne Produktionsschlüssel

Magnolie Notes verwendet GPL-3.0-or-later; siehe die übergeordnete
[`LICENSING.md`](../LICENSING.md) und den dort verlinkten vollständigen Lizenztext.
Die Android-App verwendet AndroidX/Compose, Kotlin Serialization,
Bouncy Castle und libphonenumber. Sie benötigt weder Google Play Services
noch Firebase und kann ohne Konto als lokales Notizbuch verwendet werden.

Voraussetzungen für den aktuellen Quellstand: vollständiges OpenJDK 21 mit
Compiler, Android SDK Platform 37.2 und die vom Android-Gradle-Plugin
verwendeten Build Tools. Gradle 9.6.0 ist über den geprüften
[Wrapper](gradle/wrapper/gradle-wrapper.properties) festgelegt;
Abhängigkeitsversionen und Prüfsummen sind eingecheckt. Maßgeblich ist die
[Buildkonfiguration](app/build.gradle.kts): `compileSdk` 37.2, reguläres
`targetSdk` 35 und unverändertes `minSdk` 26 (Android 8.0).
Das Compile-SDK ist keine Freigabe der getrennten Ziel-API-37-Migration aus
[Issue #691](https://github.com/maik3531/Magnolie-Organizer/issues/691).

Aus dem Verzeichnis `magnolie-notes`:

```sh
./gradlew --no-daemon --dependency-verification strict \
  -PmagnolieFdroid=true :app:assembleRelease
```

Ergebnis: `app/build/outputs/apk/release/app-release-unsigned.apk`.
Der Bau verwendet weiterhin R8 und Ressourcenoptimierung. Er liest keine
Signier-Properties ein und bindet auch dann keinen lokalen Schlüssel ein,
wenn auf dem Baurechner eine offizielle Signierkonfiguration vorhanden ist.
F-Droid kann die APK anschließend über seinen eigenen Veröffentlichungsweg
signieren. Der private Magnolie-Schlüssel wird dafür nicht benötigt.

Der zusätzliche verschlüsselte Abhängigkeits-Metadatenblock des Android-
Gradle-Plugins ist für APKs und App Bundles ausgeschaltet (`dependenciesInfo`).
Die eigentlichen App-Abhängigkeiten werden weiterhin durch die eingecheckten
Versionssperren und Prüfsummen überprüft.

Ohne `-PmagnolieFdroid=true` bleibt der bestehende offizielle Signierweg
erhalten. Der offizielle Releaseprüfer kontrolliert zusätzlich das
Produktionszertifikat und die Update-Kompatibilität.

## Paketbeschreibung und optionale Telefonfunktionen

Die Fastlane-Paketbeschreibungen liegen unter
[`../fastlane/metadata/android/de-DE/`](../fastlane/metadata/android/de-DE/)
und [`../fastlane/metadata/android/en-US/`](../fastlane/metadata/android/en-US/).
Sie beschreiben neben lokalen Notizen und Aufgaben ausdrücklich die optionale
**Magnolie Notes-Telefonverbindung** zum eigenen Organizer. Diese Verbindung
benötigt weder KDE Connect noch einen eingeschalteten Notizabgleich.
KDE-Connect-Funktionen verwenden eine andere Android-App und bleiben getrennt.

Die Langtexte erläutern die optionalen Netzwerk-, Bluetooth-, Telefon-, Kontakt-,
Benachrichtigungs- und Standortzugriffe mit ihrem jeweiligen Zweck. Die vorbereiteten
Bild-Leseberechtigungen `READ_EXTERNAL_STORAGE` (bis API 32),
`READ_MEDIA_IMAGES` und `READ_MEDIA_VISUAL_USER_SELECTED` gehören zum getrennten
Fotoquellenpfad. Sie werden nicht beim Start des Notizbuchs angefordert; die
vollständige Fotosynchronisation ist noch nicht freigeschaltet. Ein Fotozugriff
setzt die gesonderte eigene Organizer-Freigabe und eine aktuelle Android-Lesefreigabe
voraus, nicht bloß Kopplung oder Kontaktzugriff. Kamera-/Mikrofonaufnahme und
Bildschirmspiegelung werden nicht als bereits verfügbare APK-Funktionen beworben.

Neu vorgesehen, aber nicht freigegeben, sind ein eigener standardmäßig
ausgeschalteter Videoabgleich und ein optionaler Foto-Unterordner für Animationen.
Animationen wie GIF bleiben dem Bild-/Fotobereich zugeordnet, nicht dem Videoziel.
Video-Lesezugriff darf nicht aus Bild-Leserechten abgeleitet werden. Die momentan
deklarierten Bildrechte und die unten beschriebenen Paketprüfungen werden dadurch
nicht zu einer Videofreigabe. Bevor ein Video-Berechtigungspfad oder eine neue
Berechtigung freigeschaltet wird, müssen sein eigener Zweck und die tatsächliche
Abfrage gleichzeitig in Manifest, Pakettext und nativer Abnahme nachgewiesen sein.

Vor jeder Einreichung müssen Beschreibung, Quellmanifest, tatsächlich gebaute APK,
aktivierte Funktionspfade und Berechtigungsabfragen zusammenpassen. Hinzugefügte
oder aktivierte Funktionen benötigen gleichzeitig eine passende Beschreibung und
native Abnahme; ein Beschreibungstext allein ersetzt weder F-Droids Prüfung noch
einen Scanner- oder Reproduzierbarkeitsnachweis. Hierdurch wird keine neue APK
gebaut, eingereicht oder veröffentlicht.

## Signaturen und bestehende Installationen

Die Über-Seite verweist bei `magnolieFdroid=true` sowie bei einer von Android
gemeldeten Installation durch `org.fdroid.fdroid` auf Updates über den
F-Droid-Client und fragt dort keine GitHub-Releases ab. Ab Android 11 wird
`getInstallSourceInfo` verwendet, auf älteren unterstützten Versionen
`getInstallerPackageName`, jeweils nur für das eigene Paket und ohne neue
Berechtigung. Das ist ein Hinweis auf den Bezugsweg, kein Signaturnachweis.
Fehlende Angaben oder andere Installer beweisen keinen direkten Projektbezug;
ein bedingter F-Droid-Hinweis bleibt auch dann sichtbar. Weitere Clients werden
nicht anhand von Namensteilen geraten. Für manuell heruntergeladene APKs kann
die ursprüngliche Webseite unbekannt bleiben. F-Droid empfiehlt den Client:
Ein reiner Webseiten-APK-Download bietet keine Updatebenachrichtigungen.

Android akzeptiert ein Update unter derselben Anwendungskennung nur mit einer
passenden Signatur. Eine durch F-Droid selbst signierte APK ist daher nicht
automatisch ein direktes Update einer bereits über GitHub/GitLab installierten
Magnolie-APK. Vor einem Wechsel zwischen unterschiedlich signierten Ausgaben
ist eine exportierte Sicherung erforderlich. Die bisherigen offiziellen
Updates behalten ihre bisherige Signatur.

Eine Übernahme der vorhandenen Entwicklersignatur durch F-Droid kommt nur in
Frage, wenn F-Droid den veröffentlichten APK-Inhalt reproduzierbar nachbauen
und die Signatur entsprechend überprüfen kann. Ein erfolgreicher unsignierter
Bau allein ist noch kein Nachweis dafür.

Die lokale Gegenprobe für 1.0.17 mit `apksigcopier compare --unsigned` gegen
die bereits veröffentlichte APK war erfolgreich: Die kopierte öffentliche
APK-Signatur verifiziert den neu gebauten Inhalt. Die Einreichung kann deshalb
F-Droids Verfahren mit übernommener Entwicklersignatur verwenden. Die
Wiederholbarkeit auf F-Droids eigener Infrastruktur wird dort nochmals geprüft.

### Historischer Nachweis für Version 1.0.17

Die damalige offizielle APK enthielt noch den automatisch vom Android-
Gradle-Plugin erzeugten Abhängigkeits-Metadatenblock. Für die damalige
F-Droid-Einreichung wurde eine gesonderte signierte Referenz-APK bereitgestellt.
In dieser Kopie wurde ausschließlich dieser zusätzliche Signierblockeintrag
durch gleich großes Null-Padding ersetzt. Alle ZIP-Einträge waren bytegleich;
die vorhandene APK-Signatur blieb gültig. Der F-Droid-APK-Scanner und die
erneute Signaturübernahme-Gegenprobe waren erfolgreich.

Historische SHA-256 der F-Droid-Referenz für **1.0.17**:
`6b94a5e63e27f089f8f2ba0da68c8b1e9a5cad829425ddaac3e0a012b68f3a19`.

Diese Referenz-APK wurde bei der GitLab-Altbestandsbereinigung am
19. November 2026 entfernt
([Issue #698](https://github.com/maik3531/Magnolie-Organizer/issues/698)).
Die Prüfsumme bleibt als historischer Nachweis erhalten; die Datei wird hier
nicht mehr als verfügbarer Download verlinkt.

Aktuelle Magnolie-Notes-Versionen sind über den
[offiziellen F-Droid-Katalog](https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes/)
erhältlich. Die für den jeweiligen Bau verwendete Signaturreferenz ist in den
[F-Droid-Build-Metadaten](https://gitlab.com/fdroid/fdroiddata/-/blob/master/metadata/io.gitlab.maik3531.magnolienotes.yml)
festgelegt.

Die zu künftigen Notes-Versionen passenden signierten Referenzen werden im
Paket `magnolie-notes-fdroid-reference` bereitgestellt. Bei neuen Builds ist
der unerwünschte Metadatenblock bereits durch die Gradle-Konfiguration abgeschaltet.

## Aufnahme und Bezug

Magnolie Notes ist im
[offiziellen F-Droid-Katalog](https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes/)
verfügbar. Bei der erneuten Prüfung am 15. November 2026 führt der Katalog Version
**1.0.21 (Versionscode 21)**, hinzugefügt am **4. November 2026**, für
**Android 8.0 oder neuer**. Diese Ausgabe verwendet laut Katalog die ursprüngliche
Entwicklersignatur und ist dem dort verlinkten Quellarchiv zugeordnet.

Der bestehende
[Aufnahme-Merge-Request !50683](https://gitlab.com/fdroid/fdroiddata/-/merge_requests/50683)
ist zusammengeführt. Die abgeschlossene Aufnahme wird in
[Issue #147](https://github.com/maik3531/Magnolie-Organizer/issues/147) dokumentiert;
[Issue #72](https://github.com/maik3531/Magnolie-Organizer/issues/72) enthält die
ursprüngliche Bau- und Einreichungsarbeit. Die Aufnahme erfolgte bereits vor
dieser Dokumentationsaktualisierung.

Künftige Versionen benötigen weiterhin eine passende veröffentlichte
Signaturreferenz sowie die oben beschriebenen Quell-, Metadaten- und
Reproduzierbarkeitsprüfungen.

## Verbindliches Updategate für neue Notes-Versionen (#955, #1127)

Der kanonische Notes-Prüfer besitzt eine eigene F-Droid-Phase. Der normale
Aufruf von `werkzeuge/release-gate.sh` prüft den Produktionsbau und das
installierte Paket; `--signing-only` endet nach den Eingabe- und
Signierprüfungen. `--inputs-only` kontrolliert den ausführbaren Gradle-Launcher,
Wrapper-JAR, Wrapper-Properties, Verification Metadata, Lockdateien und feste
Abhängigkeitseinträge ohne Gradle oder Schlüssel.
Bei geprüften Änderungen dieser Eingaben die festen Hashes im selben
Quellpatch aktualisieren; CI prüft die Bindung vor den F-Droid-Proben.
`--fdroid-updates` baut und signiert nichts und benötigt keinen privaten Schlüssel.
Für jede neue Notes-Version zuerst den Produktionsbau abnehmen und die exakt
signierte APK am genehmigten versionierten HTTPS-Referenzpfad bereitstellen.
Dann den nachstehenden Aufruf **vor dem öffentlichen Notes-Tag** um
`--candidate-repo /pfad/zur/organizer-arbeitskopie` ergänzen.
`--approved-apk-sha256` ist in beiden Modi Pflicht. Der Prüfer legt
den geplanten Tag nur in seinem Wegwerfklon an. Ein fehlender Download, andere
Bytes oder ein ungültiges Rezept stoppen die Tag-Freigabe.

Nach dem öffentlichen Tag denselben Commit und dieselbe APK-Prüfsumme mit einem
neuen Ausgabeverzeichnis und **ohne `--candidate-repo`** prüfen. Erst dieser
zweite Lauf belegt die öffentliche Bindung vor der F-Droid-Einreichung.
Eine Organizer-Folgeversion ohne neue Notes-APK bekommt keinen neuen Notes-Tag.

Vorher die aktuellen `fdroiddata`-Metadaten sowie den vorhandenen Merge-Request
mit Diff und Reviewer-Kommentaren lesen. Den tatsächlich einzureichenden Stand
in einer eigenen `fdroiddata`-Arbeitskopie bereitstellen, einschließlich der
zugehörigen `config/`-YAML-Dateien, Übersetzungen und Bildressourcen für den Linter.
Der Prüfer verändert diese Eingaben nicht. Er verwendet
die echten installierten F-Droid-Werkzeuge; eine fehlende Installation oder ein
Fehler beendet die Prüfung erfolglos. Python und `fdroid` müssen aus derselben
Umgebung stammen. Aktuelles unterstütztes `fdroidserver` einschließlich seiner
Abhängigkeiten und ein vorhandenes aktuelles Android-SDK-`apksigner` sind nötig.

Beispiel mit ausdrücklich gesetzten, zuvor geprüften Werten:

```sh
MAGNOLIE_FDROID_PYTHON=/pfad/zur/fdroid-umgebung/bin/python \
  ./werkzeuge/release-gate.sh --fdroid-updates \
  --fdroiddata /pfad/zum/geprueften/fdroiddata \
  --tag "$NOTES_RELEASE_TAG" \
  --commit "$NOTES_RELEASE_COMMIT" \
  --approved-apk-sha256 "$APPROVED_NOTES_APK_SHA256" \
  --output /pfad/zu/einem/neuen/pruefverzeichnis \
  --apksigner /pfad/zum/android-sdk/build-tools/VERSION/apksigner
```

`--tag` muss ein `notes-vX.Y.Z`-Tag sein, `--commit` dessen vollständig geprüfter
40-stelliger Quellcommit. In der Vorabprüfung muss der Tag öffentlich noch frei
sein; nur der angegebene Commit wird aus der Arbeitskopie übernommen, keine
uncommitteten Änderungen. Nach der Tag-Veröffentlichung löst der Prüfer auch
annotierte Tags auf und vergleicht die öffentliche Bindung vor und nach dem
Klonen. Vor dem Erfolgsbeleg prüft er den öffentlichen Notes-Tagstand in
beiden Modi erneut, nachdem auch die Referenz geprüft ist. Er übernimmt
App-ID und Version ausschließlich aus dem geprüften Commit.
Ein Desktop-Tag, `main` oder ein abweichender Commit ist kein Ersatz. Bereits
vorhandene neuere öffentliche Notes-Releases sperren einen älteren Kandidaten.
Versionscodes müssen gegenüber dem vorherigen Metadatenbau und allen bereits
veröffentlichten Notes-Tags steigen. Auch bei hinterherhinkenden F-Droid-Metadaten
darf ein schon veröffentlichter Versionscode nicht erneut verwendet werden.

### Was tatsächlich geprüft wird

- Das kanonische Quellrepository, der bestehende Notes-Signaturschlüssel,
  automatische `Version`-Builds und ein ausschließlich passender Notes-Tagfilter.
- Die aktuelle Version mit echtem `fdroid checkupdates --auto --allow-dirty` und
  `fdroid lint` in einer isolierten Kopie. Bestehende Build-Einträge müssen erhalten
  bleiben; der gewählte Build muss zum erwarteten Quellcommit gehören. Seine
  `scandelete`-Pfade müssen im ausgewählten Commit nach F-Droids eigenen
  Glob-Regeln vorhanden sein.
- Eine nur lokal erzeugte Folgeversion mit höherem Versionscode: genau ein neuer
  Build-Eintrag, dessen tatsächlicher Commit und dessen wirksame neue Referenz-URL.
  Dabei gilt F-Droids Vorrangregel `build.binary` vor globalem `Binaries`.
  Ein festes altes `binary` darf keinen neuen Build scheinbar erfolgreich machen.
  Auch ein Versionsplatzhalter nur im APK-Dateinamen hinter einem festen
  Git-Raw-Quellcommit reicht nicht: Dieser alte Commit kann keine späteren APKs
  aufnehmen. Bei Raw-URLs muss die referenzierte Revision selbst mitwachsen.
- Ein weiterer `checkupdates`-Lauf muss strukturell identische Metadaten liefern.
  Desktop-Tags mit höherem Code, gleiche/niedrigere Notes-Codes und fehlende
  Notes-Tags werden mit echten Werkzeugläufen geprüft.
- Die reale aktuelle HTTPS-Referenz wird heruntergeladen. `apksigner verify`
  bestätigt ihre Signatur; Manifest-App-ID, Versionsname und Versionscode müssen
  zur geprüften Quelle passen. Die SHA-256 vom freigegebenen Produktionsbau
  bindet die heruntergeladenen Bytes an genau diese APK. Eine falsche, fehlende,
  alte oder nicht passend signierte APK lässt das Gate scheitern.

Die Eingabe-YAML bleibt einschließlich ihrer Rezeptfelder unverändert. Nur der
Git-Transport der isolierten Updateprobe wird auf den lokalen Testklon gelenkt;
F-Droid sieht weiterhin das echte `Repo`-Feld. Synthetische Tags/Commits und APKs
werden niemals veröffentlicht. Der Prüfer lädt keine synthetische Folge-APK.

`result.json` nennt Erfolg oder Fehler, Prüfmodus, Eingabe- und Werkzeughashes,
Quellbindung, die zwei Versionsstände und Referenzprüfsumme. Die Originalausgaben
der CLI und die erzeugten Metadaten liegen daneben. Das Ausgabeverzeichnis muss
neu sein, damit ein alter erfolgreicher Bericht nicht mit einem neuen Lauf
verwechselt wird. Nur `passed: true` **und** Exitcode 0 belegen diese Updatephase.

### Gesonderte Abschlussprüfungen

Die Vorabprüfung gleicht `scandelete`-Pfade ab, führt `prebuild` und den Scanner
aber nicht aus und baut keine APK. Deshalb
bleiben der echte schlüsselfreie F-Droid-Bau, die Reproduzierbarkeit gegen genau
die signierte Referenz und das installierte Upgrade mit erhaltenen Daten eigene
Pflichtschritte. Danach den vorhandenen Upstream-MR weiterführen und nach dessen
Merge Katalogversion und tatsächlichen Client-Updatepfad getrennt bestätigen.
Fehlende oder fehlgeschlagene Nachweise dürfen nicht als fertige Einreichung
gemeldet werden. Keine bestehende öffentliche Version, APK oder Tagbindung
nachträglich austauschen und nicht auf manuelle Dauerpflege ausweichen.

Die automatischen Regressionstests des Prüfers laufen ohne private Schlüssel,
SDK, Netzabruf oder App-Installation mit dem Python der F-Droid-Umgebung:

```sh
/pfad/zur/fdroid-umgebung/bin/python -B -m unittest discover \
  -s magnolie-notes/werkzeuge -p 'test_fdroid_update_gate.py' -v
```
