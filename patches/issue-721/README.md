# #721 — AirPlay-SDK an den macOS-Paketbau anschließen

**Produktbasis:** `e002438e3594f0102c76f7ca9370ab6602b55584` (`main`, geprüft am
7. Dezember 2026; Desktoprelease 2.0.34).

**Arbeitszweig:** `work/721-airplay-package-sdk`.

**Issue:** <https://github.com/maik3531/Magnolie-Organizer/issues/721>.

## Bestätigte Ursache

Der vorhandene UxPlay-/Magnolie-Empfänger ist bereits in `main` enthalten.
`build_dev.py` baut ihn jedoch nur bei `--airplay-sdk`. Sowohl der öffentliche
Mac-Workflow als auch der bestehende private Pakettreiber übergaben bisher
ausschließlich die Import-Python-Laufzeit. Ein optimierter Kandidat konnte damit
ein erfolgreiches `candidate.json` erhalten, obwohl `airplayBundled` falsch war.

Das wurde mit dem tatsächlichen Python-Builder der Basis und seinem ursprünglichen
Testgerüst reproduziert: Ohne SDK entstanden Kandidatenmetadaten und eine
synthetische DMG-Datei. Apple-/Swift-Werkzeuge waren Testgegenstellen; dies ist
ein Nachweis des falschen Baupfads, kein nativer Mac-Paketnachweis.

## Änderungen

| Bereich | Ergebnis |
| --- | --- |
| SDK-Archiv | `prepare_airplay_sdk.py pack` archiviert einen vollständigen vorhandenen SDK-Baum mit Quellen/Lizenzen, Architektur und alten Präfixzuordnungen. `stage` bindet das Archiv an einen unabhängig vorgegebenen SHA-256 und prüft es vor Verwendung. |
| Bereitstellung | Vorhandene Ausgaben bleiben erhalten. Nur vollständig geprüfte neue SDK-Verzeichnisse werden atomar bereitgestellt. Framework-Links bleiben intern; Dateimodi sind auch bei `umask 077` für das ausgelieferte Paket geeignet. |
| Öffentlicher Paketbau | Vorhandene ARM64-/Intel-Matrix liest je Architektur ein vollständiges konfiguriertes SDK ein und übergibt `--airplay-sdk` an den vorhandenen Builder. Kein Rückfall auf die andere Architektur oder Hostbibliotheken. |
| Produktbuilder | Optimierte Kandidaten ohne SDK scheitern vor Swift-Bau und Ausgabeanlage. SDK- oder Paketprüffehler verhindern die DMG-Erzeugung. Ein ausdrücklich lokal aufgerufener Entwicklungsbau ohne AirPlay bleibt möglich. |
| Empfängerprobe | Der neue C++-Einstieg behandelt exakt `--magnolie-check-runtime` vor dem normalen Receiver. Der vorhandene Profilcheck lädt AAC, ALAC, H.264 und Pipeline-Factories; zusätzlich werden macOS-fähige Ausgabefactories geladen. Keine Kopplung, Wiedergabe oder Empfangssitzung startet. |
| Paketabschluss | Manifest, Quellen-/Lizenz-/Binärhashes, vollständiges Plugininventar, Abhängigkeitsabschluss und Signaturen werden vor dem DMG geprüft. Eine neue private Registry und die eingeschränkte GST/GIO-Umgebung verhindern einen scheinbaren Erfolg durch installierte Entwicklerkomponenten. |
| Exaktes DMG | Kandidatenmetadaten binden Manifest, Provenienz und Helfer. Der bestehende DMG-Prüfer prüft diese Bytes und startet die Laufzeitprobe erneut aus der tatsächlich kopierten App. |
| Privater Paketweg | Ein separater, gegen den aktuellen Transferzweig geprüfter Delta ergänzt dessen vorhandenen privaten Archivtransfer und SDK-Übergabe. Produktpatch und Transferdelta werden beide benötigt. |

Die vendorten UxPlay-Dateien und deren Hashinventar bleiben unverändert. CMake
benennt lediglich beim Kompilieren den bisherigen Programmeinstieg um; der
Magnolie-Wrapper stellt den neuen Einstieg. `nativeDeviceValidated` bleibt in
allen Nachweisen ausdrücklich `false`.

## Tatsächlich ausgeführte Prüfungen

Vollständiger Lauf: [verification.txt](verification.txt).

| Prüfsuite | Bestanden |
| --- | ---: |
| SDK-Archiv, SHA-256, Extraktion, Bereitstellung und Modi | 23 |
| Bestehender AirPlay-Abhängigkeits-/Relocationvertrag | 27 |
| Paketvalidator und netzwerkfreier Probeweg | 28 |
| Builder und Kandidatenrouting | 11 |
| AirPlay-Bindung der kopierten DMG-App | 7 |
| Bestehende Kandidaten-Quellbindung | 7 |
| **Gesamt** | **103** |

Keine Fehler oder übersprungenen Tests. Dazu bestanden YAML-Prüfung und
Bashsyntax der öffentlichen Mac-Schritte, Anwendung/Syntax des privaten
Transferdeltas sowie `git diff --check`.

Die Archiv-, SHA-, Git- und Dateisystemtests arbeiten mit tatsächlichen
Dateien. Fünf der neuen Pakettests kompilieren und starten den echten
C++-Einstieg mit `-Wall -Wextra -Werror`; GStreamer und Receiver sind dabei
Testgegenstellen. Die übrigen Apple-/Mach-O-/Signierantworten werden simuliert.
Der vorhandene Originalbau wird also nicht als nativ erfolgreich ausgegeben.

Das unabhängige Integrationsreview fand einen Dateimodusfehler: Im privaten
`umask 077`-Pfad entstanden zunächst Framework-Verzeichnisse mit `0700`, die
`copytree` ins App-Paket übernommen hätte. Nach der Korrektur bleiben SDK-Wurzel
und temporäre Ablage privat; echte innere Verzeichnisse erhalten `0755`,
gewöhnliche Dateien `0644`, ausführbare Dateien `0755`. Der Prüfer folgt beim
Normalisieren keinen Symlinks. Der ursprüngliche Reproduktionsfall bestand
anschließend auch im unabhängigen Review.

## Übernahme

Der Commit des Arbeitszweigs enthält den Produktpatch und seine Tests. Die
[Bauanleitung](../../Magnolie-Organizer-macOS-Beta/AIRPLAY-BUILD.md) beschreibt
Packen, Einlesen, die Architekturvariablen und die bereits vorhandenen
SDK-Inhaltsanforderungen.

Für den **gesonderten bestehenden Transferzweig**:
[private-transfer-sdk.patch](private-transfer-sdk.patch) und
[PRIVATE-TRANSFER.md](PRIVATE-TRANSFER.md). Der Delta ist gegen
`b1e0b98f57ab96248fe4bc85d49b832c046c6c42` geprüft und gehört nicht als Patch
auf Produkt-`main`. Bei späteren Änderungen die dort genannten Eingaben erneut
abgleichen. Keine unverwandten Transfer-/Windows-/Tabletänderungen überschreiben.

## Konkreter Restumfang

Dieser Auftrag liefert den Integrationspatch. **Es wurden keine vollständigen
Produktions-SDK-Archive hergestellt oder in einer Registry bereitgestellt.**
Die offiziellen GStreamer-Pakete allein enthalten nicht den vollständigen
Magnolie-SDK-Vertrag mit allen zugehörigen Quellen/Lizenzen sowie gesondertem
OpenSSL und libplist. Die Konfiguration verwendet deshalb keine erfundenen
Archiv-URLs oder Platzhalterhashes. Ohne echte SDK-Eingaben stoppt der Bau.

Die vollständigen Archive sind nativ für Intel und Apple Silicon vorzubereiten
und im vorhandenen Paketweg bereitzustellen. Danach müssen tatsächlicher
Receiverbau, Codecladung, Signierung und das kopierte DMG bestehen. Erst die
anschließende iPhone-Strecke belegt Kopplung, Bild/Ton, Rotation, Stop/Sperre,
Neuverbindung sowie längere Sitzungen und Last. Codecladbarkeit beweist keine
erfolgreiche Dekodierung oder flüssige Bild-/Tonausgabe.

Keine native macOS-Kompilierung, kein echtes SDK-/Codec-/Signier-/DMG-Ergebnis,
kein iPhone-Lauf, Main-Merge, Workflowstart oder Release ist Teil des hier
erzielten Nachweises. #721 bleibt für diesen tatsächlichen Rest offen.
