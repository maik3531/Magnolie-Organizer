# #306 – Notes-Zeitübersicht: aktualisierte Abnahmegrundlage (07.12.2026)

**P2, weiterhin offen: native GUI und physischer verschlüsselter Rundlauf.** Kein neuer Produktpatch: der frühere #304/#307/#308/#314-Umfang ist im betrachteten Quellpfad integriert. Eine widersprüchliche historische Abnahmeformulierung in #306 ist nachweislich überholt: die Karte soll nach #314 direkt **unter** den ortsfesten Schiebern erscheinen, damit der Start-/Stopp-Schieber während der Geste nicht springt. [#314 Abgrenzung](https://github.com/maik3531/Magnolie-Organizer/issues/314#issuecomment-6569948254), [Korrektur und historischer Prüfnachweis](https://github.com/maik3531/Magnolie-Organizer/issues/314#issuecomment-6570163466), Commit 1782b8cfd3de752f7e3ae6f047873a8d305c7a99. Die aktuelle ZeiterfassungBlatt.kt enthält weiterhin den ausdrücklichen Anchoring-Kommentar, beide Schieber im ersten LazyColumn-Item und die laufende Karte im nachfolgenden Item. CustomNotificationUiTest prüft weiterhin die obere Position und sichtbaren Start-/Laufzeittexte. Nicht wieder nach oben umstellen, ohne #314 zu berücksichtigen. Keine aktuelle Pixel-/Gestenabnahme behauptet.

## Quellenbindung

GitHub-Releases/Assets zehn jüngste frisch gelesen: Organizer v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b (05.12.2026 10:18:36 UTC, kein Draft/Prerelease), Linux/Windows/KDE/Handbuch 2.0.34, Mac/Tablet 1.0.1 Beta. Notes-APK 1.0.22 in v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a; Notes-Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Main e002438e3594f0102c76f7ca9370ab6602b55584. F-Droid 1.0.21 (04.11.2026) live gelesen; Store und Google Play nicht abrufbar, keine exakte signierte Store-/F-Droid-Paket-Commitbindung behauptet.

Elf vollständige Notes-Dateien je zwischen main, v2.0.31 und notes-v1.0.22 blobidentisch (33 Dateiabrufe bzw. Vergleiche, nicht 33 verschiedene Dateien), Pfade unter magnolie-notes/app/src/{main,test}/java/io/gitlab/maik3531/magnolienotes:
- daten/Zeiterfassung.kt 6154594c1f529764590f108762f75f20893128dd
- daten/ZeiterfassungStand.kt e9d389477604b7e51356dfba50415ac2559a7973
- daten/ZeitPausenlauf.kt 80382db49872caecad5cb72a3628a0c577492cbb
- ui/ZeiterfassungBlatt.kt f3fd643456ff2e97041ccc6660562b82d0ea66cf
- telefon/SharedSyncSettings.kt e64fdc9b7a01f6d0a4dc9cd3041e1756d9e0ee23
- test daten/ZeitStartUebersichtTest.kt 35e404f6cd9ef9f8ceecb94dbd40e0a3abe9216f
- test CustomNotificationUiTest.kt 28da9be3515a462b2dea9105bb065e83453fec23
- test telefon/BackgroundLifecycleTest.kt f7799c810712cd9c2ec93172b18e4ae7b5c48365
- ui/ZeitArtOptionen.kt b878555630aa8a1e5f779298c1cb2ec2cd1fa4ff
- ui/ZeiteintragAktionen.kt 16139528c054950c48a3a6c31e96d1b13d07a9bf
- test daten/ZeitArtVorgabeTest.kt cd0f65b14b695fd2a16b95479ad0e5b6d7070efe

Zusätzlich je Release v2.0.34/main vollständige SharedSync-Settings-Dateien Linux 473bfbd0867a4083291873a24deceda8ff92954a und Windows d4c26e7a3e39ffc59b24927e34bb9ff5085408ba identisch. Alle drei aktuellen Implementierungen enthalten time_enabled=true als fehlenden Default und lösen boolesche Konflikte konservativ über All/all; vorhandene Notes-Testdatei prüft explizite false- und true-Werte. Die echten Transportsicherungen nicht aus Defaultwerten ableiten. #307 horizontale Editoraktionszeile und #308 eigene Art/Training/Meeting/Freitext weiterhin vorhanden. Die historischen Tests nicht neu ausgeführt; keine Gesamtreproduktion aus der Blobgleichheit ableiten.

## Neu tatsächlich ausgeführt

Kotlin/JVM 1.9.0, JRE 21.0.12.1. Die vollständige originale Zeiterfassung.kt manuell übertragen, per git hash-object mit Remote-Blob 6154594c1f529764590f108762f75f20893128dd exakt gebunden; SHA-256 c01b3ac7486e6cabeaf550b40f99ef4b67c6df2723b7aa8139efffcefefa08dd. Keine Produktänderung. Compiler mit drei Annotation-Doubles und einem absichtlich fehlschlagenden (nicht betretenen) ZeitPausenplan-Double, keine echte Serialisierung. [Probe](306-time-zone-probe.kt), [tatsächliche Ausgabe](306-time-zone-results.txt). 13/13 Fälle bestanden, einschließlich wiederholter Stunde bei Winterzeit (gleiche lokale 02:30, 60 tatsächliche Minuten), Pause/Fortsetzen/Finish über den Wechsel, Frühjahrssprung, 45-Minuten-Zeitzonenoffset und Tageswechsel, 12/24h, über 24h Dauer, Rücksprung vor Beginn (nichtnegative Anzeige; unzulässige Pause verweigert ohne Objektmutation), 1440 Minutenprojektionen ohne Objektänderung, Korrektur/Identität. Kein Nachweis einer vollständigen Ablaufpersistenz, Uhrkorrektur während einer bestehenden komplexen Pause, DateFormat-Datumsanzeige unter Android, Berechtigungsprüfung, Geräte- oder Sync-Abnahme. Kein Geschwindigkeitsgewinn behauptet.

Reproduktion im temporären Verzeichnis: exakte Datei Zeiterfassung.kt aus notes-v1.0.22 kopieren, git hash-object verifizieren; Probe und beide folgenden Stubs daneben speichern, dann `kotlinc Zeiterfassung.kt Stubs.kt PauseStub.kt 306-time-zone-probe.kt -include-runtime -d probe.jar && java -jar probe.jar`. Gradle/ADB hier nicht verfügbar, Git-DNS blockiert. Compiler meldete erwartete Warnung unbenutzter entry-Parameter im Stub.

Stubs.kt:
```kotlin
package kotlinx.serialization
annotation class Serializable
annotation class EncodeDefault
@RequiresOptIn annotation class ExperimentalSerializationApi
```
PauseStub.kt:
```kotlin
package io.gitlab.maik3531.magnolienotes.daten
class ZeitPausenplan { fun validate(entry: Zeiteintrag): Nothing = error("not in scope") }
```

## Koordination / nächster Schritt
#306 einschließlich beider Kommentare gelesen; #304 geschlossen, #314 ist spätere maßgebliche Korrektur; #302 betrifft getrennte Restore-/Mixed-Controller-Reste. Keine aktive Implementierungsreservierung für #306 festgestellt, keine fremden Arbeiten verändert. #953 für Windows-Medienereignisse #937 inzwischen offen; diese Arbeit nicht doppeln. #306 verbleibt echte native, installierte GUI- und verschlüsselte physische Notes↔Organizer-Abnahme mit separater Richtungs-/Own-device-/Permission-Matrix. Keine persönliche Datenänderung, Installation, Freigabe, Schließung oder Produkt-main-Übernahme.
