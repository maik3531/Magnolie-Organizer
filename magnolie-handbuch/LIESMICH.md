# Magnolie Organizer – Handbuch (Quellpaket)

Das Benutzerhandbuch zum Magnolie Organizer zeigt im Querformat zwei Seiten
nebeneinander und im Hochformat eine einzelne Seite. Diese Fassung ist das
Handbuch 2.0.30 für Magnolie Organizer 2.0.30.

## Aufbau

    bin/         Anzeigeprogramm (Python, GTK 3, WebKit2GTK)
    web/         Das Buch: index.html, stil.css, handbuch.js
                 und inhalt.js – darin steht der englische Ausgangstext
    po/          Gettext-Vorlage und 19 manuell gepflegte Zielkataloge
    werkzeuge/   Katalogprüfung sowie Erzeugung von POT und Web-Katalog
    symbole/     Programmsymbol als SVG und in vier PNG-Größen
    pruefungen/  Selbsttest des Buches
    debian/      Paketbeschreibung für den Bau des .deb

## PDF-Laufzeit auf Mint 21.x / Ubuntu 22.04 (Refs #381)

Der PDF-Worker unterstützt auch das dort sicherheitsgepflegte Pillow 9.0.1.
Die festgeschriebene WeasyPrint-Laufzeit verwendet den erst mit Pillow 9.1
eingeführten Namen `Image.Transpose`. Eine begrenzte Kompatibilitätsbrücke im
Worker bildet diesen Namen auf die bereits vorhandenen, geprüften öffentlichen
Transpose-Konstanten von 9.0.1 ab. Moderne Pillow-Versionen bleiben unverändert;
andere alte oder veränderte Implementierungen werden nicht still akzeptiert.
Vendor-Dateien, Versionsangaben, Hashprüfung und Lizenzen bleiben unverändert.

DEB und RPM verlangen deshalb Pillow ab 9.0.1. Die Brücke ist mit tatsächlichem
Pillow 9.0.1 und 10.2.0 einschließlich Drehung, EXIF, PNG/JPEG, PDF-Text/Bildern
und Blattmontage geprüft. Das ersetzt keine native Installations-/Startabnahme
eines neu gebauten Pakets. Das bereits veröffentlichte Paket 2.0.30 wird durch
diese Quelländerung nicht nachträglich verändert.
Die neue paketgebundene native Abnahme wird unter #384 geführt.

## Handbuchseiten bearbeiten

Der vollständige Handbuchtext liegt in `web/inhalt.js`. Jede Seite ist
ein Eintrag mit `kapitel`, `titel` und `inhalt`. Aus dem englischen Titel wird
ein stabiler `id`-Slug gebildet; für dauerhaft verlinkte Seiten wird `id`
ausdrücklich gesetzt. Interne Verweise verwenden `data-page`, nie Seitenzahlen.
Wer eine Seite ergänzt,
setzt `imInhalt: true`, damit sie im Inhaltsverzeichnis erscheint; mit
`imInhalt: "haupt"` wird der Eintrag hervorgehoben.

Nach Textänderungen erzeugt `python3 werkzeuge/pot_erzeugen.py --update-markers`
die Vorlage und die Extraktionsmarken neu. Erfasst werden die Quellseiten,
tatsächlichen Ersetzungen und Anhänge sowie die verwendeten Windows-Varianten.
`--output DATEI` allein verändert keine Extraktionsmarken im Quellbaum.

`python3 werkzeuge/katalog_erweitern.py` übernimmt ausschließlich bereits
vorhandene, von Hand gepflegte Übersetzungen aus den bisherigen Inline-Karten.
Es übersetzt nichts und rät nicht: neue Felder bleiben leer, bis sie in allen
19 PO-Dateien von Hand übersetzt wurden. `katalog_pruefen.py` lehnt fehlende und
leere Übersetzungen ab. Insbesondere die früher nur englischen Anhänge sind
noch nicht vollständig übersetzt; ein erfolgreicher Lauf der reinen
Kataloggeneratoren ist keine Vollständigkeits- oder Freigabezusage.

`python3 werkzeuge/kataloge_bauen.py` erzeugt die MO- und JS-Laufzeitkataloge.
`python3 werkzeuge/windows_quelle.py` aktualisiert anschließend ausschließlich
die gemeinsame Windows-Quellprojektion. Der spätere Windows-Port passt beim
Bau die Ressourcenadressen an; Quellprojektion und Buildausgabe sind getrennt.
`web/version.json` wird unter DEB und RPM mitinstalliert, damit die
POT-Erzeugung auch unter einem anderen Installationspräfix ohne Debian-Quellen
funktioniert. Generierte MO-Dateien gehören nicht in das Quellarchiv.

Die Seitenzahl ist nicht fest vorgegeben. Ausführlichkeit und Vollständigkeit
gehen vor einer bestimmten Blattzahl. Die Druckprüfung achtet darauf, dass kein
Text abgeschnitten wird und keine leeren PDF-Seiten entstehen.

## Paket bauen

Die vollständigen Debian-Bauabhängigkeiten stehen in `debian/control`.
Die QR-Bauausgabe benötigt `python3-qrcode` für die QR-Matrix. Der
Handbuchgenerator schreibt daraus ein einheitliches SVG in Zeilenreihenfolge,
damit die eingebetteten QR-Bytes und die zugehörigen Gettext-Schlüssel
zwischen den unterstützten Bauumgebungen gleich bleiben. `debian/rules`
erzeugt die QR-Ausgabe vor den Katalog- und Handbuchprüfungen (Refs #889).

In einer sauberen Baukopie aus dem Verzeichnis `magnolie-handbuch` arbeiten.
Der Pakettest benötigt das DEB **und** das Quellarchiv desselben Stands.
Beim Bau aus dem Repository zuerst die [PDF-Laufzeit](#pdf-laufzeit-für-quell--und-paketbau)
vorbereiten. Im vollständigen Quellarchiv ist sie bereits enthalten.

    sudo apt build-dep ./
    sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
    dpkg-buildpackage -us -uc -b
    dpkg-buildpackage -us -uc -S

Erst nach erfolgreicher Paketprüfung unten lässt sich das geprüfte Paket
mit `sudo apt install "../magnolie-handbuch_${version}_all.deb"` installieren.
Die Prüfung liest `version` aus `debian/changelog`.

Für RPM-Systeme muss das Ziel ausdrücklich gewählt werden:

    werkzeuge/rpm_bauen.sh --distro fedora

Die Profile `fedora`, `opensuse`, `mageia`, `openmandriva`, `pclinuxos` und
`rosa` erzeugen getrennte Ergebnisse unter `bau/rpm/PROFIL/`; das ausgewählte
Profil wird in Spec und SRPM festgeschrieben. Nur Fedora 42 ist derzeit ein
gebautes, installiertes und geprüftes Freigabegate. Die übrigen Profile sind
noch nicht release-validiert; insbesondere PCLinuxOS muss gegen einen
festgeschriebenen Stand seines rollenden Repositorys geprüft werden.

## Prüfen

Beim Prüfen die vorhandene Übersetzungsvorlage nicht überschreiben.
Der Bau des Quellarchivs entfernt die erzeugten Laufzeitkataloge.
Erzeugen Sie diese für den Leser- und Drucktest in der Baukopie neu:

    version=$(dpkg-parsechangelog -SVersion)
    (
      set -e
      while read -r sprache; do
        python3 werkzeuge/katalog_pruefen.py po/magnolie-handbuch.pot "po/$sprache.po"
      done < po/LINGUAS
      python3 -B werkzeuge/kataloge_bauen.py
      TZ=Europe/Berlin node pruefungen/handbuch_test.js
      python3 -m pytest -q pruefungen/katalog_test.py
      TZ=Europe/Berlin python3 pruefungen/druck_test.py
      node pruefungen/paket_inhalt_test.js \
        "../magnolie-handbuch_${version}_all.deb" "../magnolie-handbuch_${version}.tar.xz"
    )

`npm install` ist weder ein Quell- noch ein Prüfschritt. Unter Debian liefert
`node-jsdom` die Testabhängigkeit. Ist sie bereits in einem anderen Projekt
vorhanden, zeigt `NODE_PATH` auf dessen `node_modules`, ohne dieses Handbuch zu
verändern.

Die Druckprüfung erzeugt den Seitenumbruch im nativen GTK/WebKit und benutzt
anschließend denselben Unicode-PDF-Renderer und GTK-Dateidruck wie das Programm.
Sie benötigt zusätzlich `pdfinfo`, `pdftotext` und die vorbereitete PDF-Laufzeit.
Die Paketprüfung läuft erst nach dem Paketbau. Sie entpackt das gebaute DEB in
ein temporäres Verzeichnis und vergleicht SHA-256, Seitenzahl und Slug-Liste von
`web/inhalt.js` mit dem sauberen Quellbaum; eingecheckte Debian-Stagingdateien
werden dabei weder verwendet noch akzeptiert.

## Ohne Installation ausprobieren

    MAGNOLIE_HANDBUCH_WEB=$(pwd)/web python3 bin/magnolie-handbuch

## PDF-Laufzeit für Quell- und Paketbau

Die unterstützten reinen Python-Abhängigkeiten sind in
`bin/pdf-runtime-lock.json` mit Version und SHA-256 festgeschrieben. Vor dem
Paketbau wird daraus `bin/pdf-runtime` erzeugt; bei der Programmausführung
werden keine Abhängigkeiten heruntergeladen. Der vorhandene Gesamtbau bereitet
dies nach der Prüfung seiner Quellkopie vor und nimmt die unveränderten
Upstream-Quellen samt Lizenztexten auch ins Handbuch-Quellarchiv auf.

Für einen einzelnen Quellbau mit einem vorhandenen Wheel-Cache:

    python3 werkzeuge/pdf_runtime.py bin/pdf-runtime --cache /pfad/zum/wheel-cache

Mit `--offline` müssen alle festgeschriebenen Wheels bereits im Cache liegen.
`--update` ersetzt nur eine unveränderte, anhand ihres Manifests überprüfte
generierte Laufzeit. Zusätzliche Dateien oder Verzeichnisse werden erhalten
und verhindern diesen Austausch. CFFI, Pillow ab 9.1 und die nativen
Pango-/Fontconfig-Bibliotheken kommen aus den Paketabhängigkeiten; das
Jammy-AppImage erhält eine dazu passende festgeschriebene Pillow-Version.

Die gezielten nativen Prüfungen laufen ausschließlich mit dem virtuellen
Dateidrucker:

    PYTHONPATH=bin/pdf-runtime xvfb-run -a python3 -B pruefungen/native_print_pdf.py
    PYTHONPATH=bin/pdf-runtime xvfb-run -a python3 -B pruefungen/native_sheet_order.py
