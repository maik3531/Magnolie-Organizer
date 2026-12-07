# In Magnolie eingebauter AirPlay-Empfänger – Bau zu #721

Der Empfänger wird aus dem enthaltenen, auf UxPlay 1.73.7 gebundenen Quellcode
gebaut und zusammen mit seinen Laufzeitbibliotheken in die Magnolie-App gelegt.
Auf dem Mac des Anwenders werden weder UxPlay noch Homebrew, CMake oder ein
separater GStreamer installiert. Das iPhone verwendet seine vorhandene
Bildschirmsynchronisierung. Dies beschreibt den implementierten Bauweg; ein
bestandener nativer Magnolie-/iPhone-Test ist damit nicht behauptet.

## Einbindung in den vorhandenen Entwicklungsbau

Der bestehende Ablauf mit `project_ui.py` und `tools/build_dev.py` bleibt der
Einstiegspunkt. Nach dem Einfrieren und Erzeugen der Projektion wird auf einem
Mac derselben Architektur gebaut:

```sh
python3 tools/build_dev.py --import-runtime /absoluter/pfad/zur/import-runtime \
  --airplay-sdk /absoluter/pfad/zum/vorbereiteten-sdk
```

Der SDK-Pfad wird bewusst vom Entwickler angegeben. Der Bau lädt nichts herunter
und startet keinen Paketmanager. Der vorhandene Mac-Bau benötigt Apples
Entwicklungswerkzeuge; für diesen zusätzlichen C/C++-Bauteil müssen CMake und
pkg-config bereits vorhanden sein. Ohne `--airplay-sdk` bleibt ein Entwicklungsbau
ohne Empfänger möglich; die Oberfläche meldet dann die fehlende eingebaute
Komponente. Ein solcher Bau ist kein AirPlay-Paket. **Optimierte DMG-Kandidaten
mit `--non-notarized-output` verlangen das SDK zwingend** und brechen bei
fehlendem Argument vor Swift-Kompilierung und Ausgabeanlage ab.

## Vollständiges SDK im vorhandenen Paketweg bereitstellen

`tools/prepare_airplay_sdk.py` verbindet einen vollständigen SDK-Baum mit dem
vorhandenen Paketbau. Es installiert keine Komponenten auf dem Anwenderrechner
und ersetzt keine fehlenden Bibliotheken durch die Homebrew-Version des Hosts.
Die beiden Unterbefehle laufen auf einem nativen Mac der Zielarchitektur:

```sh
# Einmal auf dem passenden SDK-Baurechner: vollständiges SDK prüfen/archivieren.
python3 tools/prepare_airplay_sdk.py pack \
  --sdk /absoluter/pfad/zum/vollstaendigen-sdk --architecture arm64 \
  --output /absoluter/ausgabepfad/airplay-arm64.tar.xz

# Im vorhandenen Paketlauf: genau das zuvor gebundene Archiv einlesen.
# SDK_SHA256 ist archiveSHA256 aus der Pack-Ausgabe, unabhängig vom Downloadort.
python3 tools/prepare_airplay_sdk.py stage \
  --archive /absoluter/eingabepfad/airplay-arm64.tar.xz --sha256 "$SDK_SHA256" \
  --architecture arm64 --output /absoluter/neuer/pfad/airplay-sdk
```

Für Intel werden `x86_64` und dessen eigenes Archiv verwendet. `stage` kann
alternativ mit `--url` eine ausdrücklich konfigurierte HTTPS-Quelle abrufen;
auch dabei ist `--sha256` Pflicht. Es gibt keinen automatischen Download einer
ungebundenen neuesten Version. Vorhandene Ausgaben werden nicht überschrieben.

`pack` übernimmt nur die deklarierten Komponenten, Quellen und Lizenzdateien,
normalisiert Archivmetadaten und bindet Architektur sowie macOS-Mindestziel.
Alte absolute SDK-Präfixe werden in `loadPrefixMappings` erfasst. Das Eingabe-SDK
bleibt unverändert. `stage` prüft den Archivhash **vor** dem Entpacken, interne
Framework-Links, Manifest, Quellen-/Lizenzhashes, Entwicklungspfade und sämtliche
Mach-O-Dateien. Erst danach wird das endgültige SDK-Verzeichnis bereitgestellt.
`sdk-stage.json` hält Archiv-/Manifesthash, Architektur und den tatsächlichen
Prüfumfang fest. Eine erfolgreiche SDK-Vorprüfung ist noch kein Empfängerbau
und kein Codec- oder iPhone-Nachweis.

Der vorhandene Workflow `.github/workflows/ports-2.0.30.yml` verwendet weiterhin
seine Intel-/Apple-Silicon-Matrix. Beide Mac-Paketpfade, einschließlich der
Entwicklungs-ZIPs, reichen das vorbereitete SDK an `build_dev.py` weiter. Die
Architektur wählt diese Repositoryvariablen ohne Rückfall auf die andere aus:

| Architektur | HTTPS-Quelle des vollständigen Archivs | SHA-256 des vollständigen Archivs |
| --- | --- | --- |
| `arm64` | `MACOS_AIRPLAY_SDK_ARM64_URL` | `MACOS_AIRPLAY_SDK_ARM64_SHA256` |
| `x86_64` | `MACOS_AIRPLAY_SDK_X86_64_URL` | `MACOS_AIRPLAY_SDK_X86_64_SHA256` |

Fehlende Konfiguration stoppt den vorhandenen Lauf mit einem gezielten Hinweis.
Sie wird nicht durch ein Paket ohne Empfänger ersetzt. Nur CMake und pkg-config
werden bei Bedarf im vorhandenen Buildtool-Schritt ergänzt; GStreamer, OpenSSL
und libplist müssen aus dem geprüften SDK stammen.

Der bestehende private Transferzweig ist eine gesonderte Bauquelle. Sein
[Anschlussdelta und die Quellbindung](../patches/issue-721/PRIVATE-TRANSFER.md)
verwenden den bereits vorhandenen privaten Archivtransfer. Der Produktquellstand
im dort ausgewählten Quellarchiv muss diesen Integrationspatch ebenfalls
enthalten; allein die Änderung des öffentlichen Workflows ändert den privaten
Treiber nicht.

### Woher kommen die vollständigen Komponenten?

Die offiziellen [GStreamer-macOS-Pakete](https://gstreamer.freedesktop.org/download/)
bieten Runtime und Entwicklungsteile. Sie sind **kein vollständiges
Magnolie-SDK**: Die zusätzlichen Komponenten, alle zugehörigen Quellen und
Lizenzen sowie das Magnolie-Manifest sind weiterhin erforderlich.

Für einen nachvollziehbaren Framework-Bau dokumentiert das Projekt
[Cerbero](https://gstreamer.freedesktop.org/documentation/installing/building-from-source-using-cerbero.html).
Den verwendeten Releasecommit, die Zielkonfiguration, sämtliche Rezeptquellen
einschließlich Abhängigkeiten (`fetch-package gstreamer-1.0 --deps`), Patches,
Lizenzen und Bauhinweise zusammen aufbewahren. Ein Offline-Wiederbau prüft,
ob dieser Quellenbestand reicht. Ein einzelnes GStreamer-Core-Archiv deckt
die im Framework enthaltenen Fremdbibliotheken nicht ab. Entsprechend gehören
zu OpenSSL und libplist die tatsächlich verwendeten Quellen und Änderungen.

Dieser Patch enthält den Pack-/Einlese- und Prüfcode, aber keine vorgeblich
fertigen SDK-Binärdateien oder Platzhalterprüfsummen. Das reale, vollständige SDK
muss vor dem ersten Paketlauf auf beiden Architekturen bereitgestellt werden.

Der Bau verlangt weiterhin macOS 12.7 als Mindestziel und genau `arm64` oder
`x86_64` für die aktuelle Zielarchitektur. Auch alle gebündelten Bibliotheken und
GStreamer-Plugins müssen diese Architektur und ein höchstens so hohes
Mindestsystem tragen. Ein SDK mit ausschließlich neueren Bibliotheken wird
abgelehnt; die Anwendung hebt ihre Systemanforderung dadurch nicht still an.

## Inhalt des vorbereiteten SDK

Die folgenden Verzeichnisse enthalten die bereits gebauten Entwicklungsteile,
inklusive Headern und `.pc`-Dateien. Die drei Wurzelverzeichnisse sind fest:

| Pfad | Inhalt |
| --- | --- |
| `GStreamer.framework/` | Vollständiges offizielles oder selbst gebautes Framework; Core mindestens 1.22, Video/SDP/App/GLib sowie die für H.264/AAC/ALAC und macOS-Ausgabe benötigten Plugins |
| `openssl/` | OpenSSL 3, Header, dynamische Bibliotheken und `lib/pkgconfig` |
| `libplist/` | libplist ab 2.0, Header, dynamische Bibliotheken und `lib/pkgconfig` |
| `sdk.json` | Genaue Versionen, Lizenzen, Quellenarchive und Prüfsummen |
| Weitere deklarierte Komponenten | Nur wenn ein tatsächlich verwendetes SDK weitere nicht bereits im Framework enthaltene Bibliotheken benötigt |

Das Framework muss insbesondere diese Laufzeitpfade enthalten:

```text
GStreamer.framework/Versions/Current/lib/gstreamer-1.0/
GStreamer.framework/Versions/Current/lib/gio/modules/
GStreamer.framework/Versions/Current/libexec/gstreamer-1.0/gst-plugin-scanner
```

`Versions/Current` darf ein relativer Link innerhalb desselben Frameworks sein.
Aus dem SDK herausweisende oder kaputte Links werden abgelehnt. Die Prüfung
schließt alle Mach-O-Laufzeitdateien des Frameworks ein, auch noch nicht während
eines Tests geladene Plugins.

### `sdk.json`

Dies ist eine Vorlage mit ausdrücklich zu ersetzenden Versions- und Hashwerten.
Es ist kein herunterladbares SDK und keine Zusage, dass bestimmte Kombinationen
schon mit einem iPhone geprüft wurden. Die tatsächlichen Versionen müssen exakt
den Ausgaben der mitgelieferten pkg-config-Module entsprechen.

```json
{
  "schemaVersion": 1,
  "components": [
    {
      "name": "gstreamer",
      "version": "EXAKTE-SDK-VERSION",
      "root": "GStreamer.framework",
      "license": "Lizenzen aller enthaltenen GStreamer- und SDK-Komponenten",
      "licenseFiles": [
        {"path": "notices/gstreamer-sdk-notices.txt", "sha256": "ERSETZEN"}
      ],
      "sourceArchives": [
        {"path": "sources/gstreamer-sdk-corresponding-source.tar.xz", "sha256": "ERSETZEN"}
      ]
    },
    {
      "name": "openssl",
      "version": "3.EXAKTE.VERSION",
      "root": "openssl",
      "license": "Apache-2.0",
      "licenseFiles": [
        {"path": "notices/openssl-LICENSE.txt", "sha256": "ERSETZEN"}
      ],
      "sourceArchives": [
        {"path": "sources/openssl-corresponding-source.tar.gz", "sha256": "ERSETZEN"}
      ]
    },
    {
      "name": "libplist",
      "version": "EXAKTE-SDK-VERSION",
      "root": "libplist",
      "license": "LGPL-2.1-or-later",
      "licenseFiles": [
        {"path": "notices/libplist-COPYING.txt", "sha256": "ERSETZEN"}
      ],
      "sourceArchives": [
        {"path": "sources/libplist-corresponding-source.tar.gz", "sha256": "ERSETZEN"}
      ]
    }
  ],
  "loadPrefixMappings": {
    "/Library/Frameworks/GStreamer.framework": "GStreamer.framework"
  }
}
```

Jeder Hash ist der SHA-256 des tatsächlich bereitgestellten Dokuments/Archivs.
Der Paketverantwortliche stellt die vollständigen zugehörigen Quellen,
Änderungen, Lizenztexte und nötigen Bauhinweise für die ausgelieferten
Bibliotheken bereit. Der technische Check prüft deren Vorhandensein und
Prüfsummen; er entscheidet nicht selbst, ob der angegebene Quelleninhalt alle
Lizenzpflichten erfüllt.

Bibliotheken aus einem bereits vorbereiteten Bau können noch ihren früheren
absoluten Installationspfad tragen. Dafür kann `loadPrefixMappings` genau diesen
Präfix auf die entsprechende SDK-Wurzel abbilden. Der Bau liest dadurch keine
Bibliothek aus dem alten Verzeichnis. Das ist eine ausdrückliche Zuordnung auf
die bereitgestellte Kopie. Nicht zugeordnete `/opt/homebrew`, `/usr/local` oder
andere fremde Laufzeitpfade führen zum Abbruch. `.pc`-Präfixe werden nur in
privaten Baukopien umgeschrieben; das Eingabe-SDK bleibt unverändert.

## Paketinhalt und technische Prüfungen

| App-Pfad relativ zu `Contents` | Bedeutung |
| --- | --- |
| `Helpers/magnolie-airplay-receiver` | Der aus der Magnolie-Quelle gebaute interne Helfer |
| `Frameworks/GStreamer.framework` | Mitgelieferter Renderer, Plugins und Plugin-Scanner |
| `Frameworks/AirPlay/…` | Zusätzlich tatsächlich benötigte Bibliotheken aus den deklarierten SDK-Komponenten |
| `Resources/AirPlay/manifest.json` | Kleine, versionierte Laufzeitbeschreibung; wird nur nach vollständig bestandener Paketprüfung geschrieben |
| `Resources/AirPlay/provenance.json` | SDK-Eingangshashes, Binärhashes, Komponenten und Quellen-/Lizenzzuordnung |
| `Resources/AirPlay/Magnolie-AirPlay-Receiver-source.tar.gz` | Exakte integrierte Empfängerquelle einschließlich Magnolie-Änderungen |
| `Resources/AirPlay/Licenses` und `Sources` | Bereitgestellte Bibliothekslizenzen und zugehörige Quellenarchive |

Alle nicht zu Apple gehörenden dynamischen Verweise müssen innerhalb des Bundles
auflösbar sein. Der Bau schreibt sie auf präzise `@loader_path`-Referenzen um,
entfernt bisherige Runpaths und prüft die gesamte Abhängigkeitskette erneut.
Nicht auflösbare, mehrdeutige oder aus dem Bundle herausweisende Verweise brechen
ab. Systembibliotheken sind auf `/usr/lib/` und `/System/Library/` begrenzt.

Nach Relocation und innerer Signierung startet der gebündelte Helfer mit genau
`--magnolie-check-runtime`. Dieser frühe Einstieg läuft vor Empfänger-IPC,
Konfigurations-/Kopplungsdateien, Cocoa-Hauptschleife und Netzwerkstart. Er lädt
die für das vorhandene Empfangsprofil benötigten Factories, einschließlich AAC,
ALAC, eines geeigneten H.264-Decoders und macOS-fähiger Audio-/Videoausgänge.
Er öffnet keine Empfangssitzung und spielt nichts ab.

Die Probe verwendet eine neue private Registry und dieselben eingeschränkten
GST-/GIO-Pfade wie die App. Geerbte Pluginpfade, Entwicklerregistries und
`DYLD_*`-Variablen gelten dort nicht. Zeitüberschreitung, fehlende Codecs oder eine
abweichende Erfolgsantwort verhindern das AirPlay-Manifest. Die Provenienz bindet
den Probebefund; das Manifest erhält erst dann `runtimeProbeVerified: true`.

Vor der DMG-Erstellung prüft `check_packaged_airplay()` den fertigen signierten
App-Baum erneut: Manifest, vollständiges Binärinventar, Quellen-/Lizenzhashes,
Abhängigkeitsabschluss und Signaturen. `candidate.json` bindet zusätzlich die
Hashes von AirPlay-Manifest, Provenienz und Helfer. `check_candidate_dmg.py`
verlangt diese Angaben, prüft sie nach Kopie aus dem exakten DMG und startet
die netzwerkfreie Probe erneut am verschobenen Paket. Ein alter Kandidat ohne
Empfänger besteht diese Prüfung nicht.

Signiert wird von innen nach außen: einzelne Mach-O-Dateien, Framework-Bundles,
danach die Magnolie-App. Diese Ad-hoc-Signierung gehört zum bestehenden
Entwicklungsbau; sie ist weder eine Developer-ID-Signierung noch Notarisierung
oder Release-Freigabe. Eine native Paketabnahme und die echte iPhone-Strecke
bleiben gesondert erforderlich. Vor einem Release gehören insbesondere die
Plugin-/Codec-Verfügbarkeit, macOS-Netzwerkberechtigung, Bild, Ton, Rotation,
Sperren/Stop, erneutes Verbinden und längere Sitzungen auf beiden Architekturen
zur Abnahme.

## Portable Prüfung

```sh
python3 tests/test_airplay_bundle.py
python3 tests/test_prepare_airplay_sdk.py
python3 tests/test_airplay_package.py
python3 tests/test_build_dev.py
python3 tests/test_candidate_dmg_airplay.py
```

Diese Tests prüfen mit synthetischen Dateigraphen die transitive
Bibliotheksauflösung, Plugin-Erfassung, Relocation, Quellenidentität sowie
Abbruchfälle für fremde Bibliotheken, Mehrdeutigkeit, Symlink-Ausbruch und
unpassendes Mindest-macOS. Sie führen keine macOS-Binärdatei aus und ersetzen
keine native Build-/Signatur-/Geräteprüfung.

Die neuen Archivtests entpacken und prüfen echte synthetische Tar-Dateien.
Die Paket-/DMG-Tests verwenden synthetische Mach-O-Dateien und Werkzeugantworten;
die Kontrollflusstests kompilieren den echten C++-Einstieg mit kleinen
GStreamer-/Receiver-Testgegenstellen. Sie prüfen Fehlerweitergabe und die
Trennung von Probe und Empfängerstart, keine echten Mac-Codecs.
