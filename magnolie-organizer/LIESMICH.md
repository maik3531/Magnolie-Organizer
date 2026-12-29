# Magnolie Organizer – Quellpaket

Die Linux-Ausgabe des persönlichen Magnolie Organizers im Stil eines
ledergebundenen Papier-Organizers (Python 3, GTK 3, WebKit2GTK). Eine native
Windows-Ausgabe und Magnolie Notes für Android gehören ebenfalls zur
Magnolie-Produktfamilie.

WebKit2GTK bleibt unter Linux die primäre und fest paketierte Anzeige. Kann nur
dessen GI-Modul nicht geladen werden, nutzt eine normale Systeminstallation
ersatzweise ein installiertes Chromium oder Google Chrome; GTK 3 bleibt dabei
erforderlich. Das AppImage verwendet ausschließlich sein gebündeltes WebKit und
greift nie auf einen Browser des Wirts zurück.

## Kalender unter Linux Mint 27 Cinnamon

Mint 27 verwendet für die Kalenderanzeige standardmäßig Clockenstein. Auf
einer normalen Cinnamon-Installation ist die Kalenderanwendung bereits
vorhanden. Fehlt sie, prüfe zuerst mit `apt policy clockenstein-calendar`,
ob deine Distribution das Paket anbietet. Bei Bedarf installiert
`sudo apt install clockenstein-calendar` auch den passenden Hintergrunddienst
`clockenstein-daemon`. Für diesen Kalender musst du weder GNOME Online
Accounts noch die Anwendung Evolution nachinstallieren.

Nach einem Upgrade können bisherige Kalender weiterhin im Evolution Data
Server (EDS) liegen. `gsettings get org.cinnamon calendar-backend` zeigt bei
Cinnamon 6.8.7 die für das Kalender-Applet gewählte Quelle (`clockenstein`
oder `eds`). Das ist keine Liste deiner Konten. Ändere die Einstellung nicht,
um Kalender zu übertragen: Ein Wechsel kopiert keine Termine. Unter älteren
Cinnamon-Versionen kann der Schlüssel fehlen.

**Vorhandene GNOME-Online-Konten weiterverwenden:** `gnome-online-accounts`
stellt den Kontodienst bereit, `gnome-online-accounts-gtk` die Oberfläche zum
Einrichten. Die Oberfläche allein liefert keine Termine. Ist der Kalender im
Konto aktiviert und wird er von EDS bereitgestellt, kannst du diese Quelle
in Magnolie auch dann weiterverwenden, wenn Cinnamon Clockenstein anzeigt.
Für ein Google-Konto aus GNOME Online Accounts benötigt Clockenstein 2.0.9
zusätzlich `gir1.2-goa-1.0`. Wähle das vorhandene Google-Konto in Clockenstein,
statt es ein zweites Mal anzulegen. Für eigene lokale oder direkt eingerichtete
CalDAV-Kalender ist diese Erweiterung nicht erforderlich.

Für die reine Anzeige liefert Clockenstein über den Sitzungsbus Titel,
Zeitraum, Farbe und Ganztagsstatus. Bearbeite solche Termine in der
Kalenderanwendung. Für eine direkte Synchronisation mit einem CalDAV-Server
kannst du stattdessen das DAV-Konto in Magnolie verwenden. Wähle denselben
Kalender nicht zusätzlich über EDS oder Clockenstein aus, wenn du ihn schon
über DAV anzeigst. Bestehende Konten müssen nicht entfernt werden.

## Startmenü und Programminformationen

`magnolie-organizer.desktop` beschreibt den Startmenüeintrag.
`magnolie-organizer.appdata.xml` enthält die AppStream-Programminformationen für
die Softwareverwaltung. Beide sind allgemeine Produktdateien, keine Dateien
mit persönlichen Nutzerdaten.

Beim Paketbau werden sie den bestehenden technischen Anwendungskennungen
zugeordnet. Die Kennung `io.gitlab.maik3531.MagnolieOrganizer` bleibt dabei für
die Zuordnung vorhandener Installationen, Startmenüeinträge und Flatpak erhalten.
Die neutralen Quelldateinamen sind von dieser Installationskennung getrennt.

## Entwicklermodus und Notes-WLAN-Diagnose

Unter **Einstellungen > Über** die Versionsnummer links zehnmal anklicken.
Danach erscheint der zusätzliche Reiter **Entwickleroptionen**. Dort stehen
**Protokoll für die Fehlersuche führen**, **Protokoll anzeigen** und
**Entwicklermodus deaktivieren**. Deaktivieren schaltet auch das optionale
Fehlersuchprotokoll aus.

Für **Notes-WLAN-Diagnose auslesen** auf dem eigenen gekoppelten Telefon in den
Notes-Einstellungen ebenfalls die Versionsnummer zehnmal antippen und in den
Debug-Optionen **WLAN-Debug** einschalten. Die Auslese verwendet die bestehende
verschlüsselte Magnolie-WLAN-Verbindung und die beidseitige Eigengeräte- und
Gerätestatusfreigabe. Notes kann die Auslese durch Abschalten des WLAN-Debugs
oder Entwicklermodus widerrufen. Bluetooth ist hierfür nicht zugelassen.

Der technische Bericht enthält die Notes-Version und höchstens 128 Ereignisse
mit Zeitpunkt, Verbindungsstufe, Transport und Fehlerkennzeichen. Nachrichten,
Notizen, Kontakte, Schlüssel und Zugangsdaten gehören nicht in diesen Bericht.
Der Organizer zeigt ihn vorübergehend an; er wird nicht in den Datenbestand
oder die Gerätestatushistorie übernommen.

## Telefon-Dateisystem über KDE Connect

Unter **Einstellungen > KDE Connect** erscheint bei einer bestätigten aktuellen
WLAN-Verbindung der Button **„Handyname Dateisystem“** mit dem tatsächlichen
Telefonnamen. Er öffnet die vom Telefon bereitgestellten Ordner im Dateimanager.
Ohne Netzwerkverbindung, bei reinem Bluetooth oder fehlender Dateisystemfunktion
ist der Button ausgeblendet. Auf dem Telefon müssen die Speicherorte in der
KDE-Connect-Dateisystemfunktion freigegeben sein.

Mit einem vorhandenen systemseitigen KDE Connect wird dessen Dateisystemfunktion
verwendet. Die direkte Magnolie-Verbindung nutzt unter Linux SSHFS und den
registrierten Dateimanager; dafür müssen `sshfs` und `fusermount3` beziehungsweise
`fusermount` vorhanden sein. Der SSH-Hostschlüssel wird aus dem bestätigten
Telefonzertifikat geprüft. Sitzungspasswörter werden weder in die aufgerufene
Adresse noch in Programmargumente geschrieben. Die eigenen temporären
Einbindungen werden bei Verbindungsende ausgehängt.

## Tastatur und Hilfsrahmen

Die kalender- und listenübergreifende Option **Barrierefreiheit: Hilfsrahmen**
steht bewusst unter **Einstellungen > Allgemein**. Sie zeichnet das gerade mit
der Tastatur erreichte Bedienelement mit einem durchgezogenen Rahmen. Der
Hilfsrahmen ist voreingestellt deaktiviert, damit die Papierdarstellung unverändert
bleibt. Mit `Strg+Alt+H` lässt er sich im geöffneten Organizer jederzeit ein-
oder ausschalten; die Wahl wird dauerhaft gespeichert. Der einmalige
Ersteinrichtungsdialog zum Handbuch weist ebenfalls fett auf dieses Kürzel hin.
Am Termin-Notizfeld liegt der Rahmen innerhalb der rollbaren Schreibfläche,
damit er an keiner Kante abgeschnitten wird.

Die vollständige Maussperre des Hintergrunds bei geöffneten Dialogen benötigt
WebKitGTK 2.38 oder neuer. Auf älteren unterstützten Ausgaben begrenzt die
eingebaute Fokusfalle weiterhin Tastaturfokus und Escape-Behandlung auf den
obersten Dialog, während der Hintergrund auf Mausklicks reagieren kann.

Unter **Einstellungen > Allgemein > Registerkarten** lassen sich Aufgaben,
Adressen, Notizen, Jahrestage, Planer und Gesundheit unabhängig voneinander
ausblenden. Zugehörige Einstellungs- und Exportoptionen verschwinden ebenfalls;
die gespeicherten Inhalte bleiben erhalten. Der Kalender ist immer verfügbar.
Mit weniger Registern werden die Zungen höher, bei höchstens drei sichtbaren
Bereichen läuft die Beschriftung von oben nach unten. Ist nur der Kalender
sichtbar, benötigt und zeigt er keine Registerzunge.

## Handbuchdownload

Ist `magnolie-handbuch` installiert, bietet der einmalige Hinweis weiterhin das
direkte Öffnen an. Fehlt es, ruft der Organizer beim ersten Aufschlagen das
Aktualisierungsmanifest unabhängig von der täglichen Updateoption ab und bietet
das dort angegebene Handbuchpaket zum Download an. Der optionale Abschnitt hat
folgende Form:

    <manual>
      <version>1.9.10</version>
      <deb>https://…/magnolie-handbuch_1.9.10_all.deb</deb>
      <sha256>64 hexadezimale Zeichen</sha256>
    </manual>

Die Laufzeit akzeptiert nur HTTPS-Pakete aus derselben festgelegten
GitLab-Ablage, einen zur Version passenden Dateinamen und eine vollständige
SHA-256-Prüfsumme. Ein fehlender oder ungültiger Abschnitt erzeugt kein
Downloadangebot und verbraucht den einmaligen Hinweis nicht.

Organizer-Aktualisierungen enthalten zusätzlich das passende AppImage:

    <appimage>
      <architecture>x86_64</architecture>
      <url>https://…/Magnolie-Organizer-2.0.30-x86_64.AppImage</url>
      <sha256>64 hexadezimale Zeichen</sha256>
    </appimage>

Eine Debian-Installation erhält ausschließlich das Debian-Paket. Erkennt die
Laufzeit die AppImage-Umgebung, verwendet sie ausschließlich URL und Prüfsumme
aus diesem AppImage-Abschnitt; ein fehlender Abschnitt führt nicht zu einem
falschen Debian-Angebot.

## ODS-Kontakttabelle

Der ODS-Export legt Hauptanschrift, Festnetz, Mobilnummer und E-Mail-Adressen in
eigenen Spalten ab. In diesen Spalten stehen nur die Werte, nicht noch einmal
Bezeichnungen wie „E-Mail“ oder „Mobil“. Straße/Hausnummer und PLZ/Ort bleiben
getrennt. Weitere Anschriften und Rufnummern stehen mehrzeilig in eigenen
Zusatzspalten; dort bleiben freie oder zur Unterscheidung nötige Bezeichnungen
erhalten.

## Aufbau

    bin/         Startprogramm (Python: Fenster, Datenablage, ICS/vCard/
                 Lotus-CSV-Parser, Abgleich mit dem Evolution-Data-Server)
    web/         Oberfläche (index.html, stil.css, anwendung.js)
    symbole/     Programmsymbol als SVG und in vier PNG-Größen
    werkzeuge/   Erzeuger des Erinnerungsklangs sowie Release-, AppImage- und Flatpak-Bau
    flatpak/     GNOME-49-Manifest und festgeschriebene Python-Abhängigkeiten
    pruefungen/  Selbsttests (siehe unten)
    debian/      Paketbeschreibung für den Bau des .deb

## Paket bauen

    sudo apt install build-essential debhelper gettext nodejs node-jsdom
    dpkg-buildpackage -us -uc -b

Das fertige Paket liegt danach eine Ebene höher und wird installiert mit:

    sudo apt install ../magnolie-organizer_2.0.30_all.deb

Die optionale KDE-Integration ist ein separates natives Paket. Der kanonische
Bauer erzeugt ein gemeinsames DEB mit drei getrennten nativen Backends:

    python3 werkzeuge/kde_deb_bauen.py /tmp/opencode/kde-component

Das Paket `magnolie-organizer-kde_2.0.30_amd64.deb` ist identisch auf:

- Ubuntu 24.04 / Linux Mint 22 (Qt5/KF5)
- Debian 13 (Qt6/KF6)
- Ubuntu / Kubuntu 26.04 (Qt6/KF6)

Der Starter verwendet nur das zur vorhandenen, vollstaendig installierten
KDE-Umgebung passende Backend und prueft dessen echte Bibliotheksabhaengigkeiten.
Das optionale Paket installiert keine KDE-PIM-Umgebung nach. Es ersetzt beim
Upgrade das alte Paket `magnolie-organizer-akonadi`; ein weiteres Uebergangspaket
ist nicht erforderlich. Voraussetzungen und Bauziele stehen in
[KDE DEB Targets](native/akonadi-helper/DEB-TARGETS.md).

Normale Eigenbauten enthalten kein Contributor-Branding. Offizielle Binärbauten
können über `MAGNOLIE_CONTRIBUTOR_HASH` eine 64-stellige SHA-256-Hexfolge
erhalten. Nur dann wird eine `build-config.json` in DEB, RPM oder AppImage
erzeugt. Die Konfiguration und der Klartextschlüssel gelangen nicht in Debian-
Quellpaket, Source0 oder SRPM.

### RPM und SRPM

Das Bauwerkzeug verlangt ein ausdrückliches Distributionsprofil, erzeugt ein normalisiertes
`magnolie-organizer-2.0.30.tar.xz` mit dem gleichnamigen obersten Verzeichnis
und baut daraus RPM und SRPM. Bereits vorhandene Debian-Bauverzeichnisse,
generierte Kataloge und die generierte WAV-Datei gelangen nicht in Source0:

    sudo dnf install rpm-build rpmdevtools gettext python3-devel \
        python3-cryptography python3-zeroconf desktop-file-utils appstream
    werkzeuge/rpm_bauen.sh --distro fedora

Zulässige Profile sind `fedora`, `opensuse`, `mageia`, `openmandriva`,
`pclinuxos` und `rosa`. Jedes Profil erzeugt getrennte, im Spec und SRPM
festgeschriebene Zielmetadaten. Die Nicht-Fedora-Profile sind noch keine
Freigabegates; insbesondere das rollende PCLinuxOS-Profil muss vor einer
Veröffentlichung gegen einen festgeschriebenen Repository-Stand gebaut und
installiert werden. Nur der festgeschriebene Fedora-42-Wrapper wird derzeit für
eine Veröffentlichung gebaut, installiert und geprüft.

Die Ergebnisse liegen getrennt unter `bau/rpm/PROFIL/RPMS/noarch/` und
`bau/rpm/PROFIL/SRPMS/`. Das erzeugte Spec enthält das Profil fest und das RPM
stellt `magnolie-rpm-profile(PROFIL)` bereit. Ein
bereits erzeugtes Source0 lässt sich auch unmittelbar mit dem Spec bauen:

    rpmbuild -ba --define "_topdir $PWD/bau/rpm/fedora" \
        bau/rpm/fedora/SPECS/magnolie-organizer.spec

Ein sauberer Fedora-Chroot-Bau des SRPM und die anschließende Prüfung erfolgen
beispielsweise mit (die Fedora-Version bei Bedarf anpassen):

    sudo dnf install mock rpmlint
    sudo usermod -a -G mock "$USER"
    mock -r fedora-42-x86_64 --rebuild \
        bau/rpm/fedora/SRPMS/magnolie-organizer-2.0.30-1.fc42.src.rpm
    rpmlint bau/rpm/fedora/SPECS/magnolie-organizer.spec \
        bau/rpm/fedora/SRPMS/magnolie-organizer-2.0.30-1.fc42.src.rpm \
        bau/rpm/fedora/RPMS/noarch/magnolie-organizer-2.0.30-1.fc42.noarch.rpm

Das lokale RPM kann mit DNF installiert und wieder entfernt werden, ohne dass
die Paket-Scriptlets Firewallregeln öffnen oder Benutzerdaten verändern:

    sudo dnf install bau/rpm/fedora/RPMS/noarch/magnolie-organizer-2.0.30-1.fc42.noarch.rpm
    sudo dnf remove magnolie-organizer

Die mitgelieferte firewalld-Servicebeschreibung ist nur eine Vorlage. Falls
Magnolienbaum Verbindungen von anderen Rechnern annehmen soll, muss sie bewusst
vom Administrator aktiviert werden; die Paketinstallation tut dies nicht.
Bei eingeschaltetem Magnolienbaum registriert der Organizer zusätzlich ein
authentifiziertes Bluetooth-Classic-/RFCOMM-Profil bei BlueZ. Das ist optional,
benötigt keine Firewallregel und bleibt ohne BlueZ oder Bluetooth-Adapter still
aus, während WLAN unverändert weiterläuft.

## AppImage und vollständiger Releasebau

Der AppImage-Bau bündelt Python, PyGObject, GTK/WebKit-Laufzeitbibliotheken,
Typelibs, Übersetzungen und alle Organizer-Ressourcen. Die verwendeten Fassungen
von `linuxdeploy` und `appimagetool` sind mitsamt SHA-256-Prüfsummen im Bauplan
festgeschrieben. Der Jammy-Bau benötigt `bwrap` für den isolierten Enchant-Quellbau
und bündelt Broker, kompatible Provider sowie deutsche und US-englische
Hunspell-Wörterbücher. Weitere Hunspell-Wörterbücher können aus den üblichen
System- und Benutzerpfaden gelesen werden. Quellen und Lizenztexte der
gebündelten Rechtschreibkomponenten liegen unter
`usr/share/doc/magnolie-organizer/spelling-source` im AppImage.
Gebaut und gegen den gepackten Programmkern geprüft wird mit:

    werkzeuge/appimage_jammy_bauen.sh
    pruefungen/test_appimage.sh ../Magnolie-Organizer-2.0.30-x86_64.AppImage

Unter Wayland verwendet das AppImage standardmäßig den nativen Grafikpfad mit
DMA-BUF. Falls ein bestimmter Grafiktreiber damit ein leeres Fenster oder einen
WebKit-Absturz verursacht, startet `MAGNOLIE_GRAPHICS_COMPAT=1` den konservativen
XWayland-Fallback. Das gilt für AppImage, DEB und RPM; beim AppImage lautet der
Aufruf beispielsweise
`MAGNOLIE_GRAPHICS_COMPAT=1 ./Magnolie-Organizer-2.0.30-x86_64.AppImage`. Der
Fallback ist wegen zusätzlicher Bildkopien nicht für den normalen Betrieb
vorgesehen.

### WebKit-Absturz unter TUXEDO OS untersuchen

Für die native DEB-Version 2.0.24 unter TUXEDO OS/KDE Plasma wurde ein
`WebKitWebProcess`-Abbruch mit `SIGABRT` im WebKit-/GBM-/DRI-/Gallium-Grafikpfad
gemeldet. Laut Nutzer trat er bei einer Gegenprobe mit
`WEBKIT_DISABLE_DMABUF_RENDERER=1` nicht mehr auf. Das grenzt den betroffenen
Grafikpfad ein, ist aber keine Behebung der Ursache. Ziel der Untersuchung ist
ein stabiler Betrieb mit dem normalen Grafikpfad. Der gezielte Gegenversuch
deaktiviert den DMA-BUF-Renderer, nicht sämtliche Grafikbeschleunigung; er ist
auch vom umfassenderen `MAGNOLIE_GRAPHICS_COMPAT=1`-Modus oben zu unterscheiden.

Für die Ursachenanalyse werden der vollständige symbolisierte Backtrace des
`WebKitWebProcess`, die Meldung unmittelbar vor `SIGABRT`, genaue GTK-/WebKitGTK-
und Treiberversionen, GPU-Modell und die tatsächlich verwendete X11-/Wayland-
Sitzung benötigt. Ein vollständiges Speicherabbild gehört nicht in ein
öffentliches Issue, da es persönliche Inhalte enthalten kann. Details und Stand:
[Issue #53](https://github.com/maik3531/Magnolie-Organizer/issues/53).

Der Stack und diese Gegenprobe belegen keinen eigenständigen Mesa-Fehler.
Zusätzliche Absturzmeldungen nach einer Neuanmeldung können ein separates
Folgeproblem sein: Im gemeldeten Fall stellte Plasma zuvor gespeicherte
`drkonqi-coredump-launcher` aus `~/.config/ksmserverrc` wieder her. Eine solche
Sitzungsbereinigung muss sich auf die nachgewiesenen DrKonqi-Einträge begrenzen;
die gesamte Sitzungsdatei oder andere Programme wie DiscoverNotifier zu entfernen
ist keine Magnolie-Reparatur. Der bereits korrigierte Python-GI-Cairo-Fehler der
Ersteinrichtung ist ebenfalls ein anderer Befund.

## Flatpak

Das Flatpak verwendet die zusammengehörige GTK-/WebKit-Laufzeit von GNOME 49.
Es erhält Netzwerk-, Wayland-/X11- und den PulseAudio-kompatiblen Audiosocket,
aber keinen direkten Zugriff auf das Wirtsdateisystem oder das Grafikgerät. Der
Audiosocket funktioniert sowohl mit PulseAudio als auch mit `pipewire-pulse`.

    flatpak install --user flathub org.gnome.Sdk//49 org.flatpak.Builder
    werkzeuge/flatpak_bauen.sh
    flatpak install --user ../Magnolie-Organizer-2.0.30-x86_64.flatpak

Das Ergebnis liegt als `Magnolie-Organizer-2.0.30-x86_64.flatpak` eine Ebene
oberhalb des Quellordners. `pruefungen/test_flatpak.py` prüft Manifest,
Abhängigkeitshashes, Sandboxrechte und auf Wunsch das fertige Bündel.

Für eine Freigabe ist ausschließlich der vollständige Releasebau vorgesehen:

    MAGNOLIE_CONTRIBUTOR_HASH=<SHA-256> \
        MAGNOLIE_AUTOPKGTEST_QEMU_IMAGE=/pfad/debian-autopkgtest.qcow2 \
        werkzeuge/release_bauen.sh

Er führt Parser-, DOM- und Import-/Export-Vertragstests, die 30.000er-Lasttests,
den Debian-Quell- und Paketbau von Organizer, optionaler KDE-Integration und
Handbuch, das vollständige `autopkgtest`, den RPM-/SRPM-Bau einschließlich
KDE-Integration mit Fedora-Installation sowie AppImage- und
Flatpak-Bau samt Prüfungen aus. Ein vorhandener Windows-Cross-Build bleibt in ZIP und
Installer maschinenlesbar als nicht laufzeitvalidiert und unsigniert markiert. Die
verifizierten Summen stehen danach in `Magnolie-Organizer-PRUEFSUMMEN.sha256`.
Fehlende Systemwerkzeuge brechen die Freigabe ab. Nur für ausdrücklich nicht
veröffentlichbare lokale Bauten dürfen beide Systempaketprüfungen gemeinsam mit
`--skip-system-package-tests` übersprungen werden. Mit `--skip-autopkgtest` wird
nur das externe QEMU-Gate ausgelassen; Fedora-Pakete und deren Installationstest
werden weiterhin gebaut und geprüft. Die ausgelassene QEMU-Prüfung muss wie bei
Version 2.0.1 in den Release-Hinweisen genannt werden.

### Ein Quellarchiv erneut prüfen

Ist nach einem abgebrochenen Bau das Quellarchiv noch vorhanden, lässt sich
dessen Listen- und Inhaltsprüfung ohne Neubau wiederholen. Dafür müssen die
ursprünglich dokumentierte SHA-256-Summe des Archivs (64 kleine Hex-Zeichen)
und `MAGNOLIE_CONTRIBUTOR_HASH` aus demselben Bau vorliegen. Die Sollsumme
nicht nachträglich aus der zu prüfenden Datei ableiten. `VERSION` im
Format `Zahl.Zahl.Zahl` aus dem ursprünglichen Bau übernehmen.

    werkzeuge/release_bauen.sh --recheck-source-archive organizer \
        "$VERSION" "$QUELLARCHIV" "$ERWARTETE_SHA256"

Die Auswahl richtet sich nach dem Aufbau der Quelldatei `.tar.xz`,
nicht nach dem Namen des fertigen Pakets:

- Organizer (Debian und Fedora): `organizer`
- Handbuch (Debian) mit `magnolie-handbuch/`: `handbook-deb`
- Handbuch (Debian) mit `magnolie-handbuch-VERSION/`, wie beim
  veröffentlichten Quellarchiv 2.0.34: `handbook-deb-versioned`
- Handbuch (Fedora): `handbook-rpm`
- KDE-Helfer: `kde-deb` oder `kde-rpm`

Es gibt keinen automatischen Wechsel zwischen den Varianten. Geprüft
werden die Pflichtpfade des aktuellen Prüfskripts. Ältere Quellen können
deshalb an später hinzugekommenen Pflichtdateien scheitern. Die Ausgabe
`archive-check-only` bestätigt die Prüfung des Archivs, nicht unabhängig
dessen Versionsnummer. Sie ersetzt weder die übrigen Quell- und
Paketprüfungen noch die Installationstests und erteilt keine Freigabe.

## Prüfungen

Die Parser-, Abgleich- und Oberflächentests laufen ohne grafische Oberfläche
und werden beim Paketbau automatisch ausgeführt:

    TZ=Europe/Berlin python3 pruefungen/test_parser.py
    TZ=Europe/Berlin python3 pruefungen/test_import_export_vertrag.py
    python3 pruefungen/test_paketinhalt.py
    TZ=Europe/Berlin node pruefungen/test.js

Das Debian-Quellpaket enthält zusätzlich `autopkgtest`-Prüfungen gegen die
installierten Dateien. Datei-, DOM- und GTK-/WebKit-Tests laufen ohne Eingriff
in das System. Die echten User-systemd- und UFW-Lebenszyklen sind mit
`isolation-machine` gekennzeichnet und dürfen nur in einem wegwerfbaren
Maschinen-Testbed ausgeführt werden:

    autopkgtest ../magnolie-organizer_2.0.30.dsc -- qemu TESTABBILD

Für den Umstieg von Lotus Organizer gibt es zusätzlich Belastungstests
mit je 30.000 Terminen, Adressen, Aufgaben, Jahrestagen und Notizen:

    python3 pruefungen/erzeuge_lotus.py 30000 /tmp/lotus-gross.csv
    TZ=Europe/Berlin python3 pruefungen/last_test.py /tmp/lotus-gross.csv
    TZ=Europe/Berlin node pruefungen/last_test.js

Unter Debian und Ubuntu stellt `node-jsdom` die Testbibliothek ohne einen
Netzwerkzugriff während des Paketbaus bereit. Ist Node.js lokal nicht
installiert, kann die DOM-Suite auch mit `bun pruefungen/test.js` laufen.

## Aktualisierungen signieren

Die Aktualisierungsprüfung kann Ed25519-signierte Metadaten mit der
SHA-256-Prüfsumme des Debian-Pakets prüfen. Der private Release-Schlüssel bleibt
außerhalb des Quellbaums und muss die Rechte `0600` besitzen:

    python3 werkzeuge/update_signieren.py /sicherer/pfad/release.pem update.xml ../magnolie-organizer_VERSION_all.deb ../Magnolie-Organizer-VERSION-x86_64.AppImage

Das Werkzeug trägt die Prüfsummen von Debian-Paket und AppImage sowie die
gemeinsame `signature` in `update.xml` ein und gibt den
zugehörigen öffentlichen Base64-Schlüssel aus. Dieser wird vor dem ersten
signierten Release als `UPDATE_SIGNATUR_SCHLUESSEL` in
`bin/magnolie-organizer` fest eingebettet. Solange dort kein gültiger Schlüssel
eingetragen ist, wird die Aktualisierungsprüfung ohne Netzabruf abgebrochen und
es werden weder Manifestdaten noch Paketadressen akzeptiert.

## Datenablage

Speicheraufträge laufen seriell in einem Arbeitsfaden, damit Verschlüsselung,
Datei- und Verzeichnis-`fsync` die GTK-Oberfläche nicht anhalten. Jeder Auftrag
trägt eine Vorgangskennung; Schließen, Sicherung und Wiederherstellung warten
auf den zuletzt dauerhaft bestätigten Datenstand.

Bei Kennwortschutz verschlüsselt ein zufälliger 256-Bit-Datenschlüssel die
Hauptdaten. PBKDF2 leitet nur den Schlüssel zum Umhüllen dieses Datenschlüssels
ab. Normales Speichern benötigt daher keine erneute Schlüsselableitung, und ein
Kennwortwechsel ersetzt nur den Umschlag. Bestehende Hüllen der Fassung 1 werden
nach erfolgreicher Authentisierung atomar auf Fassung 2 migriert.

Importdateien sind auf 32 MiB und Sicherungsdateien auf 256 MiB begrenzt.
OpenHolidays-Antworten dürfen einzeln 1 MiB und je Abruf insgesamt 8 MiB
umfassen. Die Leser prüfen reguläre Dateien ohne symbolische Verweise und
brechen auch bei HTTP-Antworten ohne verlässliche Längenangabe begrenzt ab.

Native tägliche, wöchentliche, monatliche und jährliche ICS-Wiederholungen
werden einschließlich Monatsende, Schaltjahr, inklusivem Serienende und der
exakten Dauer mehrtägiger Wiederholungen verlustfrei übernommen. Regeln mit
`EXDATE`, `RDATE`, `RECURRENCE-ID`, mehreren RRULEs, einer abweichenden
Zeitzone oder nicht abbildbaren RRULE-Teilen werden nicht angenähert:
Ihre Komponenten erscheinen als einzelne Termine, und der Import meldet diese
Produktgrenze ausdrücklich. Abgetrennte Instanzen erhalten dabei eine stabile
eigene Kennung, damit sie nicht als vermeintliches Duplikat verschwinden.
Komplexe Serien werden beim EDS-Abgleich nicht verändert oder zurückgeschrieben.

## Lokale Telefonablage und Datenschutz

Die Telefonidentität, Partnerdaten und Warteschlange werden lokal verschlüsselt
abgelegt. Ohne ein Hauptkennwort liegt der dafür erzeugte `storage.key` jedoch im
selben nur für das Benutzerkonto lesbaren Verzeichnis wie `peers.json` und
`phone.db`. Die Verschlüsselung schützt damit versehentlich einzeln weitergegebene
Dateien oder unvollständige Sicherungen, aber nicht gegen jemanden, der das gesamte
Benutzerverzeichnis lesen kann.

## Wetter und Datenschutz

Die optionale Wettervorhersage sendet Anfragen an `wttr.in`. Zuerst verwendet
sie den Ort aus der eigenen Anschrift, danach ausschließlich lokal gelesene
LibreOffice-Benutzerdaten. Fehlt dort ebenfalls ein Ort, kann `wttr.in` den Ort
anhand der bei jeder Verbindung sichtbaren öffentlichen IP-Adresse ungefähr
bestimmen. Die Kalenderoption „Wetter ohne Ort nicht abrufen“ beendet diesen
Fall im Backend vor jedem Netzwerkzugriff.

## Direktstart ohne Installation

    MAGNOLIE_ORGANIZER_WEB=$(pwd)/web python3 bin/magnolie-organizer

## Datumsfelder

Datumsangaben lassen sich ohne Unterbrechung als `TTMMJJJJ` tippen. So wird
`11021982` als `11.02.1982` übernommen. Der native Popup-Kalender ist
standardmäßig aus. Er lässt sich unter Allgemein ▸ Barrierefreiheit bei Bedarf
einschalten.

## Tray-Diagnose

Für sporadische Tray-Probleme den Organizer vollständig beenden und anschließend
mit Diagnose starten:

    magnolie-organizer --tray-start --debug

Das private, rotierende Protokoll liegt unter
`~/.local/state/magnolie-organizer/debug.log`. Es enthält technische Start-,
Sitzungs-, Fenster- und Tray-Zustände, aber keine Organizer-Inhalte. Bei einem
nur während der Anmeldung auftretenden Fehler kann im eigenen Autostarteintrag
vorübergehend `--debug` an den `Exec`-Aufruf angehängt werden.
Der optionale Tageszähler wird bei AppIndicator und XApp sichtbar neben dem
Tray-Symbol angezeigt; bei der alten `Gtk.StatusIcon`-Schnittstelle steht er im
Tooltip.
