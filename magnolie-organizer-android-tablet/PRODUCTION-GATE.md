# Produktions-Releasegate für Android-Tablet – #810

Der bisherige Kandidatenweg baut Debug-APKs. Seine APK-, JVM-, Provider- und
Webprüfungen sind Entwicklungsnachweise. Der separate Produktionsweg bindet
eine Release-APK an die freigegebene Tablet-Identität, den vollständigen
Quellcommit und die tatsächlich nativ geprüften Dateibytes.

**Ohne eingerichtete dauerhafte Tablet-Signieridentität und passende native
Abnahme entsteht kein erfolgreicher Abschlussbeleg.** Diese Werkzeuge erzeugen
keinen Schlüssel und veröffentlichen kein Paket. Der macOS-Teil von #810 und
die weitere Gesamtabnahme in #113 werden hierdurch nicht erledigt.

## Identität und Vertrauensgrenze

| Zweck | Paketidentität |
| --- | --- |
| Bestehender Debugkandidat | `io.gitlab.maik3531.magnolieorganizer.tablet.beta` |
| Produktionskandidat | `io.gitlab.maik3531.magnolieorganizer.tablet` |

Der Java-/Kotlin-Namespace bleibt unverändert. Die Produktions-App ist eine
separate Installation; eine vorhandene Debug-Beta wird nicht als reguläres
Produktionsupgrade behandelt. Ein späterer Datenumzug braucht seinen eigenen
geprüften Import-/Wiederherstellungsweg. Magnolie Notes und dessen
Signieridentität werden weder übernommen noch verändert.

Die private Releaseverantwortung muss vor dem ersten Bau die Produktions-ID,
den dauerhaften Tablet-Zertifikatsfingerprint und die ausgeschlossenen
Notes-Fingerprints festlegen. Diese Sollwerte dürfen nicht aus dem gerade
angebotenen Keystore oder APK selbst abgeleitet werden. Die Policy ist ein
vertrauenswürdiger Eingang des bestehenden privaten Releaseverfahrens,
kein vom zu prüfenden Pull Request frei lieferbarer Freigabenachweis.
Schlüsselrotation wird in diesem ersten Gate nicht stillschweigend akzeptiert.

Die externe JSON-Policy hat Schema `1` und genau diese Felder:

| Feld | Anforderung |
| --- | --- |
| `sourceCommit` | Vollständiger erwarteter Git-Commit, identisch zum sauberen Checkout |
| `applicationId` | Obige Produktions-ID |
| `versionCode` | Positive Android-Versionsnummer bis 2100000000 |
| `versionName` | Stabile Version `X.Y.Z`, ohne Beta-/Debug-Suffix |
| `minSdk`, `targetSdk` | Unverändert 26 und 35; kein stilles Anheben |
| `signerSha256` | Unabhängig festgelegter SHA-256 des dauerhaften Tablet-Zertifikats |
| `forbiddenSignerSha256` | Der im Gate gebundene öffentliche Fingerprint des Magnolie-Notes-Produktionszertifikats muss enthalten sein. Weitere Notes-Zertifikate und andere ausgeschlossene Identitäten ergänzen. |
| `mode` | Ausdrücklich `initial` oder `upgrade` |
| `previousApkSha256` | Beim Erstrelease `null`, beim Upgrade die genaue Vorgänger-APK |
| `previousVersionCode` | Beim Erstrelease `null`, beim Upgrade strikt kleiner als der neue Wert |

Fingerprints und Prüfsummen sind jeweils 64 kleingeschriebene Hexzeichen.
Weder Beispielschlüssel noch eine vorkonfigurierte Produktionsfreigabe gehören
in die öffentliche Quelle. Die konkreten privaten Werte, Aufrufparameter,
Schlüsselsicherung und Freigabeentscheidungen bleiben im vorhandenen privaten
Releaseverfahren. Der Produktionsbau verlangt Policy und neue Ausgabe außerhalb
des Checkouts.

## Vier getrennte Stufen

1. **Bauen – `tools/build-release.sh` / `tools/release-build.py`:**
   Die bestehende Gradle-Version und Werkzeugkette werden weiterverwendet.
   Derselbe Owner hält dieselben fünf Locks und begrenzt den Bau auf zwei
   logische CPUs, 6 GiB und die bestehende Laufzeit. Vor der Projektion
   erzeugt er die Desktop-JavaScript-Kataloge aus den gebundenen PO-Dateien
   mit dem bestehenden Übersetzer. Der Bau führt die vorhandenen
   Host-/Webprüfungen und `testReleaseUnitTest` aus. Alte
   Release-APK-/JUnit-Ausgaben werden zuvor entfernt. Leere, fehlgeschlagene,
   übersprungene oder widersprüchliche JUnit-Berichte werden abgelehnt.
   `assembleRelease` erzeugt ausschließlich `unsigned.apk`; Gradle kennt
   keinen Produktionsschlüssel. Die Debug-Variante ist im Produktionsmodus
   deaktiviert. Ohne expliziten Produktionsmodus bleiben Release-Tasks gesperrt.

2. **Signieren und Paket prüfen – `tools/release-gate.py sign`:**
   Vor Verwendung des Schlüssels wird dessen Zertifikat ausgelesen und gegen
   die unabhängige Policy geprüft. Passwörter werden ausschließlich über die
   benannten Umgebungsvariablen an das Werkzeug übergeben. Ausrichtung kommt
   vor Signierung. Die v2-/v3-Signierung verändert keine ZIP-Nutzdaten;
   für minSdk 26 ist keine v1-JAR-Signatur erforderlich. Anschließend prüft
   `apksigner verify --verbose --print-certs -Werr` genau einen zulässigen
   Signer. `apkanalyzer` liest das verpackte Manifest: App-ID, Version, SDKs,
   `debuggable=false`, `testOnly=false`, Berechtigungen und die bestehenden
   Speicher-/Netzwerkschutzoptionen müssen stimmen. Die Quellprojektion und
   jedes projizierte APK-Asset werden bytegenau verglichen. Ergebnis:
   `signed.apk` und `package.json`, noch ohne native oder stabile Freigabe.

3. **Native Paketprüfung – `tools/release-native.py`:**
   Die vorhandene eigene, frische Google-APIs-AVD mit API 35/x86_64 und der
   bestehende Owner werden verwendet. Der Aufrufer muss den alleinigen
   nativen Slot sowie die vorhandenen 6-GiB-/Zwei-CPU-Grenzen bereitstellen.
   Installiert wird exakt die signierte Datei ohne `-t` oder `-d`. Der Prüfer
   liest die installierte `base.apk` zurück, vergleicht den SHA-256, startet
   die echte Activity, verlangt den laufenden App-Prozess, den tatsächlichen
   Vordergrund, passende native Bereitschaftsmeldungen sowie sichtbaren
   WebView-Inhalt. Danach folgen Prozessstopp und kalter Neustart mit erneutem
   Bytevergleich. Es gibt keine Debug-Instrumentierung und keine Änderung
   des bestehenden `FLAG_SECURE` oder des WebView-Debugschutzes.
   Ein Produktionsupgrade installiert zuerst die genau freigegebene
   Vorgänger-APK, danach dieselbe neue APK mit `install -r`; kein Deinstallieren
   und kein Löschen von Appdaten. Der positive Beleg entsteht erst nach
   erfolgreichem Cleanup. Das ist Installations-/Start-/Neustartevidenz,
   noch keine visuelle Vollabnahme oder Datenerhaltsprüfung.

   **Wiedereinstieg nach einem Fehllauf:** Ursache beheben, das Ende des
   bisherigen Owners samt Cleanup prüfen und die ausdrückliche Freigabe des
   freien nativen Slots durch den Haupt-Owner abwarten. Policy, komplettes
   Bauverzeichnis samt Belegen und ggf. Vorgänger-APK erhalten. Vor dem
   Wiederholen Commit, Werkzeugversionen und SHA-256-Werte mit dem geprüften
   Stand abgleichen.
   Bei unveränderten Eingaben Schritt 3 vollständig wiederholen, ohne die
   APK neu zu bauen oder zu signieren. Bei geänderten Quellen, geänderter
   Policy, anderer Bauumgebung oder ungültigen Baubelegen ab Schritt 1
   beginnen. Ist nur `signed.apk` oder `package.json` ungültig, Schritt 2
   mit vollständigen, geprüften Ausgaben aus Schritt 1 und freien Ausgabenamen
   neu ausführen. Alte Dateien zur Diagnose behalten, nicht überschreiben.

   `release-native.py` prüft Policy und signierte APK erneut und vergleicht
   Paketdaten, Policy-Hash und `sourceCommit` mit `package.json`. Beim Upgrade
   prüft es auch Hash, App-ID, Signer und Versionscode der Vorgänger-APK.
   Die Eingabehashes überwacht es nur innerhalb des Laufs. Erst `finish`
   gleicht beim Wiedereinstieg die Bindungen an Checkout, Quellprojektion,
   Bau- und Testbelege erneut ab und prüft den Hash von `package.json` im
   nativen Bericht sowie die Rohbelege und die separate Produktabnahme.

   Beispiel für `upgrade` im bestehenden begrenzten Dienst mit gesetzten
   Pfadvariablen (bei `initial` das Argument `--previous-apk "$PREVIOUS_APK"`
   weglassen). Pro Versuch einen neuen Namen wählen: Weder `native-02.json`
   noch das daraus abgeleitete Verzeichnis `native-02.evidence` darf existieren.

   ```sh
   python3 tools/release-native.py --main-slot-granted --policy "$POLICY" \
     --package-report "$BUILD_DIR/package.json" --apk "$BUILD_DIR/signed.apk" \
     --previous-apk "$PREVIOUS_APK" --output "$REPORT_DIR/native-02.json"
   ```

   Nur nach Erfolg diesen neuen Bericht mit `--native "$REPORT_DIR/native-02.json"`
   an `finish` übergeben. Die zugehörigen Rohbelege am Platz belassen.

4. **Abschließen – `tools/release-gate.py finish`:**
   Das Gate liest APK, Signatur, Quelldateien, Policy, Build-/Paket-/nativen
   Beleg und Rohdateien erneut. Zusätzlich ist der unten beschriebene native
   Produktabnahmebeleg zwingend. Erst dann entsteht `gate.json` mit
   `releaseGatePassed=true` und `publicationPerformed=false`.
   Die Ausgabedatei ist ausschließlich `gate.json` im zugehörigen Bauverzeichnis.
   Eine fehlgeschlagene erneute Abschlussprüfung entfernt einen alten
   Erfolgsbeleg; Eingabedateien dürfen dabei nicht als Ausgabe gewählt werden.

Die Werkzeuge bieten jeweils `--help`. Der endgültige Publisher muss `finish`
als zwingenden Schritt vor dem Upload ausführen und genau die dort über
`apkSha256` bezeichnete Datei weitergeben. Danach darf es keinen Neubau,
keine erneute Signierung und keinen APK-Austausch geben. Der öffentliche
Testworkflow enthält keine Signierzugänge, native Freigaben oder Publisher.
Die Anbindung an das private Produktionsverfahren bleibt eine Voraussetzung
für die tatsächliche Veröffentlichung.

## Vollständiger nativer Abnahmebeleg

Ein Startbeleg allein schaltet den Abschluss bewusst nicht frei. Der externe
Produktbeleg ist Schema `1`, `evidenceKind="native"` und enthält die identischen
Felder `sourceCommit`, `apkSha256`, `policySha256`, `applicationId`,
`versionCode` und `signerSha256`. Beim Upgrade ist zusätzlich der identische
`previousApkSha256` erforderlich.

`checks` muss genau diese Prüfumfänge enthalten:

| Prüfschlüssel | Geforderter nativer Inhalt |
| --- | --- |
| `uiNavigation` | Register/Ansichten und Dialoge der endgültigen APK tatsächlich bedienen |
| `touch`, `stylus`, `keyboard` | Berührung, Stift und Bildschirm-/Hardwaretastatur einschließlich Eingaben prüfen |
| `accessibility` | Beschriftung, Reihenfolge und Bedienung mit TalkBack prüfen |
| `rotation` | Drehen/Fensterwechsel ohne verlorene oder blockierte Inhalte |
| `permissionRevocation` | Berechtigungsdialoge, Ablehnung und tatsächlichen Widerruf prüfen |
| `saveReopen` | Bestätigtes Speichern und Wiederöffnen derselben Daten nach Prozessneustart |
| `backupRestore` | Sichern und Wiederherstellen mit tatsächlichem Datenvergleich |
| `systemProviders` | Kontakte/Kalender gemäß der erteilten Leseberechtigung, ohne Notes-/KDE-Voraussetzung |
| `upgradeDataRetention` | Nur bei `mode=upgrade`: kontrollierte Vorgängerdaten nach echtem Upgrade und Neustart unverändert wiederfinden |

Jeder Check hat `status="passed"` und eine nicht leere `evidence`-Liste mit
Objekten `{ "path": "relativer/beleg", "sha256": "…" }`. Die Rohdateien liegen
relativ zum Produktbeleg. Fehlende Dateien, andere Hashes, Symlinks,
Verzeichniswechsel und `skipped` werden abgewiesen. Die privaten Rohbelege
müssen die tatsächliche Umgebung, Schritte und Ergebnisse nachvollziehbar
enthalten. Ein manuell ausgefülltes Boolean, Host-/DOM-Test, Debug-APK-Beleg
oder synthetischer Test dieses Belegformats ersetzt keinen nativen Durchlauf.
Die Freigabeverantwortung muss die Herkunft dieser Belege im privaten
Verfahren kontrollieren; das JSON-Format ist keine kryptografische Bestätigung
einer menschlichen Beobachtung.

Beim ausdrücklich genehmigten Erstrelease wird keine historische
Upgradeabnahme erfunden. Ab der nächsten Version sind echter Produktionsvorgänger,
identischer Signer, höherer `versionCode`, erfolgreiche Installationsaktualisierung
und separat belegter Datenerhalt zwingend.

## Prüfung der Werkzeuge und verbleibende Freigaben

`tests/test_release_build.py`, `tests/test_release_gate.py` und
`tests/test_release_native.py` prüfen die Steuerlogik und negative Fälle mit
isolierten Fixtures. Der neue Workflow `tablet-releasegate-tests.yml` führt
diese Prüfungen ohne Produktionsgeheimnisse aus. Sie sind als synthetische
Werkzeugtests gekennzeichnet und können keine APK- oder Geräteabnahme erzeugen.

`tests/check_release_tools.py` prüft zusätzlich die echten SDK-Ausgabeformate
mit einer temporären synthetischen APK und einem ausschließlich für diesen
Test erzeugten kurzlebigen Zertifikat. Positivkontrolle, falscher Zertifikatspin,
Debug-/Testflags und nachträglich veränderte signierte Bytes werden geprüft.
Das ist ein Test der Werkzeuge, kein Bau oder Start des Tablet-Produkts.

Die reale Produktionssignierung, ein tatsächlicher Release-Gradle-Bau, die
native Prüfung der finalen APK und die vollständige Produktabnahme sind jeweils
mit ihrem eigenen tatsächlichen Ergebnis zu dokumentieren. Das Vorhandensein
dieser Werkzeuge oder ein grüner Vertragstest schließen #810 nicht.

Technische Primärquellen:
[APK-Signierung](https://developer.android.com/tools/apksigner),
[APK-Manifestanalyse](https://developer.android.com/tools/apkanalyzer),
[ZIP-Ausrichtung](https://developer.android.com/tools/zipalign),
[Anwendungssignatur und Updates](https://developer.android.com/studio/publish/app-signing).
