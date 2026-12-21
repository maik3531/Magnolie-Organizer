# Offline-Paketvorbereitung für Linux-WebKit

`places-offline/bundle.py` erzeugt zwei klassische Browser-Skripte und den
Lizenzbeileger in **einem neuen Verzeichnis außerhalb des Repositorys**.
Die Anwendung lädt diese Dateien derzeit nicht. Der Schalter im Launcher,
die Liste erlaubter Webressourcen, HTML, CSP und Installer bleiben unverändert.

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
work=$(mktemp -d /tmp/opencode/magnolie-places-offline.XXXXXXXX)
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
Bootstrap angeboten. Für die spätere Einbindung muss die geprüfte Datei
unter dem Organizer-Schema zugelassen sein. Keine `file:`- oder HTTP-Alternative.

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
