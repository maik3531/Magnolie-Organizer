# Offline-Paketvorbereitung für Linux-WebKit

`places-offline/bundle.py` erzeugt zwei klassische Browser-Skripte und den
Lizenzbeileger in **einem neuen Verzeichnis außerhalb des Repositorys**.
Die normale Ausgabe lädt diese Dateien nicht. Nur die nachfolgend beschriebene
private Linux-Quellprüfung erzeugt separate Kopien von Launcher und HTML.
`_ORTSSUCHE_PAKETIERT = False` und die CSP bleiben auch dort unverändert.

## Eingänge und Prüfung

Vertrauensbasis ist der geprüfte Commit mit
[`sources.lock.json`](../places-offline/sources.lock.json). Die Datei enthält
die genaue Eingabeliste, SHA-256 je Datei, die SHA-512-Integrität beider
npm-Archive, den SHA-256 des Bun-Programms und alle Ausgabehashes. Für einen
Versionswechsel müssen Quellen, Lizenztexte, Werkzeug und Ausgaben gemeinsam
neu geprüft werden. Der Generator aktualisiert keine Pins.

* Linux, Python ab 3.11, das festgelegte Bun 1.4.4 und ein lokaler
  npm-Inhaltscache (`~/.npm/_cacache`, optional `--cache PFAD`).
  `--bun PFAD` wählt das Programm; der Hash bleibt zwingend.
* Hyparquet 1.35.2: 25 JS-Module ab `src/metadata.js` und `src/read.js`.
  fzstd 0.1.1: `esm/index.mjs`. Beide MIT-Lizenzen stehen vollständig in
  [`codec-LICENSES.txt`](../places-offline/codec-LICENSES.txt). Die Texte
  werden direkt mit den gepinnten Archiven verglichen.
* Die Inhaltsadressen werden aus den Pins abgeleitet. Der Generator prüft
  die Archive vor dem Öffnen und liest nur Paketidentität, benannte Quellen
  und Lizenzen. Bei fehlenden Bytes bricht er ab. Kein npm-Aufruf, keine
  Installationsskripte, keine Registry und kein System-`node_modules`.
* Acht lokale und 26 fremde Module werden als relative Dateien in einen
  privaten temporären Baum geschrieben. Bun erhält beide Einstiege zusammen
  mit Browser-Ziel und IIFE-Format. Die Prüfung kontrolliert das Moduldiagramm
  für beide Einstiege, verbietet externe und dynamische Importe und prüft
  die Skripte auf nachladende APIs. Die URL-Helfer aus Hyparquets `utils.js`
  sind im fertigen Worker nicht enthalten. Die abschließende Prüfung aller
  Ausgabehashes ist verbindlich.

Ab Repositorywurzel, mit eigenem beschreibbarem Arbeitsverzeichnis:

```sh
work=$(realpath "$(mktemp -d)")
python3 -IB port-adapters/places-offline/bundle.py "$work/linux"
python3 -IB port-adapters/places-offline/bundle.py --verify-only "$work/linux"
python3 -IB port-adapters/tests/test_place_bundle.py
node --disallow-code-generation-from-strings --unhandled-rejections=strict \
  port-adapters/tests/place-bundle.cjs "$work/linux"
```

`--verify-only` prüft Quellen, Cache, Lizenztexte, Dateisatz, Ausgabepins und
eingebetteten Worker ohne Bun. Der Python-Test erwartet den Standardcache.
Der JS-Test benötigt Node 22 mit `require(esm)`. Für einen zweiten Vergleich
ein neues Ausgabeverzeichnis wählen. Die Pfade der temporären Bäume, Zeitstempel
und Rechnernamen gehen nicht in die Skripte ein.

## Private Linux-Quellprüfung ohne Bau oder Aktivierung

Ab Repositorywurzel mit Python ab 3.11. `artifacts` ist der absolute,
linkfreie Pfad zum **bereits erzeugten** Dreiersatz aus dem vorigen Abschnitt.
Ein eigenes, vertrauenswürdiges Arbeitsverzeichnis außerhalb des Worktrees
und der Eingänge verwenden. Die letzte Pfadkomponente `overlay` muss beim
Schreiben neu sein. Bei abweichendem npm-Cache jeweils `--cache PFAD` ergänzen.

```sh
artifacts="$work/linux"
stage="$(realpath "$(mktemp -d)")/overlay"
python3 -IB port-adapters/places-offline/linux_stage.py \
  --private-linux-source-check --artifacts "$artifacts" "$stage"
python3 -IB port-adapters/places-offline/linux_stage.py \
  --private-linux-source-check --verify-only --artifacts "$artifacts" "$stage"
python3 -IB port-adapters/tests/test_place_linux_stage.py --artifacts "$artifacts"
```

Beide Werkzeugaufrufe geben dieselben fünf SHA-256-Werte mit relativen
Pfaden aus. Reproduzierbar sind Dateiinhalt und Dateimodus bei identischen
Quellen; Zeitstempel werden nicht normiert. Das Ergebnis ist ein Teilbaum
relativ zu `magnolie-organizer/`, kein startfähiges Programm:

* `bin/magnolie-organizer`: zusätzliche feste URI ausschließlich für
  `magnolie-organizer://app/places-bootstrap.js`. Die gemeinsame Liste
  für Chromium/HTTP bleibt unverändert. Der WebKit-Handler prüft vor der
  Übergabe den SHA-256 der gelesenen Skriptbytes. Bei Abweichung liefert
  er eine leere Antwort. Keine neue Laufzeitoption oder Umgebungsvariable.
* `web/index.html`: genau ein lokales klassisches Skript unmittelbar vor
  `anwendung.js`. Der ursprüngliche Linux-Index samt CSP und die zugehörige
  `web/places-NOTICE.txt` sind per SHA-256 in `linux_stage.py` gebunden.
  Änderungen an diesen Quellen erfordern eine erneute Prüfung der Pins.
* `web/places-bootstrap.js` und `web/codec-LICENSES.txt`: das Werkzeug
  nutzt `bundle.sources` und `bundle.verify` erneut, einschließlich lokaler
  Quellen, Cachearchive, beider MIT-Texte, Ausgabehashes und exakter
  Worker-Einbettung. Es schreibt die geprüften Bytes aus dem Speicher.
  Der separate Worker bleibt Prüfeingang. Lizenz und Datenquellenhinweis
  erhalten keine eigene Web-URI.

`--verify-only` rekonstruiert den Sollzustand aus dem vertrauenswürdigen
Checkout und den Eingängen. Fehlende, zusätzliche oder geänderte Dateien,
Verweise und falsche Dateimodi im Teilbaum führen zum Fehler. Die Tests
prüfen außerdem die normale Ausgabe, zwei unabhängige Erzeugungen, den
WebKit-Handler mit synthetischer Anfrage und den HTTP-Ausschluss.

### Offene Anbindung der Paketformate

Die Werkzeuge liegen außerhalb der regulären Linux-Quellauswahl.
`werkzeuge/release_bauen.sh` prüft die Kopie über `release_sources.py`
vor der weiteren Aufbereitung. Die Zeitzonenquellen werden separat gebunden;
`zeitzonen_erzeugen.py` erzeugt `web/normative-timezones.js` und
`web/timezones/`, die Sprachkataloge entstehen in `web/i18n/`.
Der Teilbaum ersetzt diese Schritte nicht. Er darf nicht in den normalen
Quellbaum kopiert werden. Für eine spätere private Paketprüfung müssen
die fünf Dateien nach der Quellprüfung gezielt in eine isolierte Kopie
übernommen und im fertigen Ziel erneut abgeglichen werden.

| Format | Bestehender Weg und ausstehende Prüfung |
|---|---|
| DEB | `debian/rules` erzeugt Webressourcen, `debian/install` listet Launcher unter `usr/bin` und Webdateien unter `usr/share/magnolie-organizer/web` einzeln. Für die private Kopie fehlen zwei Manifesteinträge für Bootstrap und Lizenz. `web_startskripte_pruefen.py` prüft die Skripte; die Lizenz benötigt zusätzlich den Bytevergleich. Die privaten Telefon-/Medienoptionen von `phone_features.py` bleiben unabhängig. |
| RPM | `werkzeuge/rpm_bauen.sh` erstellt eine eigene Quellkopie. In `rpm/magnolie-organizer.spec` müssten die zwei Dateien in die explizite `%install`-Liste unter `%{_datadir}/%{name}/web` und die Inhaltsprüfung aufgenommen werden. Launcher unter `%{_bindir}`, Startskriptprüfung am Buildroot und `%files` prüfen. |
| Flatpak | `flatpak/io.gitlab.maik3531.MagnolieOrganizer.json` installiert nach `/app/bin` und kopiert `web/.` nach `/app/share/magnolie-organizer/web/`. Private Eingänge vor dem Kopieren isoliert bereitstellen und danach den genauen Dateisatz kontrollieren. |
| AppImage | `werkzeuge/appimage_jammy_bauen.sh` ruft `appimage_bauen.sh` auf. Dieser installiert den Launcher nach `AppDir/usr/bin`, kopiert `web/.` nach `AppDir/usr/share/magnolie-organizer/web/` und erzeugt dort die Zeitzonen. Die private Prüfung müsste das endgültige AppDir vor dem Verpacken abgleichen. |

Keines dieser Rezepte ruft `linux_stage.py` auf. Die synthetische
Startskriptprüfung verwendet Platzhalter für reguläre Skripte und bestätigt,
dass das unveränderte DEB-Manifest den privaten Index ablehnt.

## Übergabe an eine spätere GTK-Probe

| Datei unter `$work/linux/` | Verwendung |
|---|---|
| `places-bootstrap.js` | Einziges einzubindendes Skript, einmal vor `anwendung.js`, nach Einrichtung des nativen Kanals. |
| `places-worker.js` | Bytegenaue Referenz des bereits eingebetteten Workers. Keine zusätzliche Webressource erforderlich. |
| `codec-LICENSES.txt` | Beide vollständigen MIT-Texte mit den Skripten weitergeben. |

Der Bootstrap prüft das Hauptfenster, `location.href` und `document.URL`
auf die vollständige Launcher-URI `magnolie-organizer://app/index.html`
ohne Zusatz, den injizierten Namen `bridge_` mit 32 kleinen Hexzeichen und
den zugehörigen WebKit-Handler. Diese Prüfung ergänzt die native
`_organizer_vertraut`-Prüfung. Bei falschem Kontext, fehlendem Worker,
vorhandenem Anbieter oder bereits gesetztem `window.App` wird kein
Bootstrap angeboten. Die private Quellprüfung lässt die geprüfte Datei
unter dem Organizer-Schema zu. Keine `file:`- oder HTTP-Alternative.

Die spätere Einbindung in `anwendung.js` verwendet einmalig
`MagnoliePlacesBootstrap({scope, send, changed, getDefaultPlace})`. Es gelten
der [Clientvertrag](PLACE-WORKER.md) und die
[native Sitzungsbindung](../../magnolie-organizer/pruefungen/ORTSSUCHE.md).
Die optionale Lesefunktion liefert ausschließlich eine lokal gefilterte
PLZ-Ort-Zeile. Ohne sie bleibt `hasDefaultPlace` falsch. Änderungen meldet
die Oberfläche mit `defaultChanged()`, auch bei leerem Absender.
Erst ein Suchauftrag erzeugt einen neuen
Worker aus der bei der Erzeugung fest eingesetzten
`data:text/javascript;base64,…`-URI. Die Factory akzeptiert keine Quelle
vom Client. Das Worker-Skript verbindet `portPlaceWorker` mit
[`portPlaceDecoder`](PLACE-READER.md#fester-worker-decoder), Leser, Provider
und Ortsauflösung. Der Bootstrap enthält `portPlaceClient` und den Worker-Host.

## Aussagekraft

Die beiden Referenzläufe erzeugten bytegleiche Dateien. Der synthetische
JS-Test prüft auch abweichende URLs, Rahmen, fehlende Kanäle, Doppelanmeldung,
die genaue Worker-URI und einen fehlerhaften Footer bis `stop`. Er verwendet
einen Node-Worker mit den geprüften identischen Bytes. Die Ausführung einer
`data:`-URI unter der tatsächlichen WebKit-CSP und die Einbindung ins Paket
bleiben gesonderte Abnahmeschritte. Die dokumentierten RAM-Grenzen des
Decoders gelten weiterhin. Eine andere Bun-Binärdatei, auch derselben
Versionsnummer, erfordert eine neue Freigabe.
