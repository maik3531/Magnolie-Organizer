<p align="center">
  <strong><a href="https://maik3531.github.io/Magnolie-Organizer/">Magnolie-Website öffnen</a></strong> ·
  <a href="https://maik3531.github.io/Magnolie-Organizer/presse/">Presseschau</a>
</p>

<p align="center">
  <img src=".github/assets/magnolie-preview.png" alt="Magnolie Organizer mit seinem ledernen Bucheinband" width="100%">
</p>

<p align="center">
  <strong>Dein privater Organizer, gestaltet wie ein echtes Buch.</strong><br>
  Kalender, Aufgaben, Kontakte und Notizen für Linux, Windows, macOS und Android.
</p>

<p align="center">
  <strong>Deutsch</strong> · <a href="README.md">English</a> ·
  <a href="https://github.com/maik3531/Magnolie-Organizer/releases/latest">Downloads</a> ·
  <a href="CHANGELOG.md">Änderungen</a> ·
  <a href="docs/PRESSE.md">Presseliste</a>
</p>

## Ein persönlicher Organizer statt noch eines Cloud-Kontos

Magnolie bringt das vertraute Gefühl eines ledergebundenen Papier-Organizers auf
Rechner und Smartphone. Termine, Aufgaben, Kontakte, Notizen, Jahrestage,
Planung und Gesundheitsdaten bleiben zusammen. Im Mittelpunkt stehen lokale
Speicherung und bewusst freigegebener Datenaustausch.

- **Eine gemeinsame Gestaltung:** Leder, Papier, Ringe und Register auf allen Geräten.
- **Lokal zuerst:** Der primäre Datenbestand bleibt auf deinen Geräten.
- **Privater Abgleich:** Der Magnolienbaum tauscht freigegebene Inhalte direkt
  über das lokale Netz, VPN oder einen eingerichteten Fernendpunkt aus.
- **Praktische Einfuhr:** Kalender, vCards, Lotus-Organizer-Daten und verbreitete Notizexporte.
- **Barrierearm:** Tastaturbedienung, zuschaltbare Hilfsrahmen und anpassbare Ansichten.
- **20 Oberflächensprachen:** darunter Deutsch, Englisch, Französisch, Spanisch,
  Arabisch, Japanisch und Ukrainisch.

## Herunterladen

| Plattform | Empfohlenes Paket | Alternative |
|---|---|---|
| Linux | [Debian-Paket](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/magnolie-organizer_2.0.34_all.deb) | [Flatpak x86_64](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-2.0.34-x86_64.flatpak) · [AppImage](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-2.0.34-x86_64.AppImage) |
| Windows 10/11 x64 | [Installationsprogramm](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-Windows-2.0.34-Setup-x64.exe) | [Portables ZIP](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-Windows-2.0.34-x64.zip) |
| macOS | [Apple-Silicon-DMG](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-macOS-1.0.1-arm64-not-notarized.dmg) | [Intel-DMG](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-macOS-1.0.1-x86_64-not-notarized.dmg) |
| Android 8.0+ | [Magnolie Notes APK](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.31/Magnolie-Notes-1.0.22.apk) | [Magnolie Notes bei F-Droid](https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes) |
| Android-Tablets | [Magnolie Organizer Tablet-APK](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/Magnolie-Organizer-Tablet-1.0.1.apk) | Eigenständiger Organizer; benötigt Notes nicht |
| Handbuch | [Debian-Paket](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/magnolie-handbuch_2.0.34_all.deb) | Optionale Komponente des Windows-Installers |

Unter Windows 10 und 11 kannst du Magnolie Organizer auch kostenlos aus dem
[Microsoft Store](https://apps.microsoft.com/detail/9PGN3T53HJD3) beziehen.
Diese Ausgabe erhält ihre Updates über den Store.

Die macOS-App hat keine Apple-Developer-ID-Signatur und ist nicht notarisiert.
macOS kann beim ersten Start warnen oder den Start blockieren.

Magnolie Organizer ist auch im [AppImage-Katalog](https://appimage.github.io/Magnolie-Organizer) verzeichnet.
F-Droid ist eine weitere Bezugsquelle für Notes; angebotene Versionen und
Signaturzertifikate können vom direkten Projekt-APK abweichen. Sichern Sie vor
einem Wechsel Ihre Daten und deinstallieren Sie eine vorhandene App nicht,
um einen Signaturkonflikt zu umgehen. F-Droid empfiehlt seinen Client für
Installation und Updates: Ein reiner APK-Download von der Webseite bietet
keine Updatebenachrichtigungen.

### DEB-Hauptprogramm – auch für KDE Plasma

**`magnolie-organizer_2.0.34_all.deb` ist das vollständige Hauptprogramm.**
Es wird auch unter KDE Plasma verwendet, beispielsweise auf Kubuntu oder
Ubuntu-basiertem TuxedoOS; die Wahl zwischen GNOME, Cinnamon, Xfce und KDE
erfordert kein anderes Hauptpaket.

### Optionales KDE-Zusatzpaket – Hauptprogramm erforderlich

**`magnolie-organizer-kde` ergänzt ausschließlich die Anbindung vorhandener
KDE-/Akonadi-Kalender und -Adressbücher. Es enthält keine eigene
Organizer-Oberfläche und ersetzt das Hauptprogramm nicht.**
Das Zusatzpaket verlangt `magnolie-organizer` als harte Paketabhängigkeit.
APT installiert ein verfügbares Hauptpaket mit; ohne erfüllbare Abhängigkeit
wird die Installation abgewiesen. Bei einzeln heruntergeladenen DEBs beide
Dateien gemeinsam installieren:

```bash
sudo apt install ./magnolie-organizer_2.0.34_all.deb ./magnolie-organizer-kde_2.0.34_amd64.deb
```

Für den Organizer auf KDE allein genügt das Hauptpaket. Das Zusatzpaket wird
nur für den Zugriff auf die dort eingerichteten KDE-Kalender/-Adressbücher benötigt.

| Distribution | KDE-Integrations-Zusatz (amd64 / x86_64; Hauptprogramm erforderlich) |
|---|---|
| Debian 13, Ubuntu / Kubuntu 24.04 und 26.04, Linux Mint 22 | [KDE-Zusatz-DEB](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/magnolie-organizer-kde_2.0.34_amd64.deb) |
| Fedora 42 | [KDE-Zusatz-RPM](https://github.com/maik3531/Magnolie-Organizer/releases/download/v2.0.34/magnolie-organizer-kde-2.0.34-1.fc42.x86_64.rpm) |

Das optionale KDE-DEB wählt eines von drei internen nativen Backends anhand der
bereits konfigurierten KDE-Pakete und ihrer vollständigen ABI-Abhängigkeiten.
Es installiert keine KDE-PIM-Suite. Es gibt keinen Übergangspaket-Download.

**KDE-Erweiterung installiert, aber nicht verfügbar?** Auf einer frischen
TUXEDO-Installation kann die Akonadi-Laufzeit fehlen, obwohl Plasma vorhanden ist.
Wenn Sie KDE-Kalender oder -Adressbücher anbinden möchten, installieren Sie die
Voraussetzungen aus den bereits eingerichteten Paketquellen:

```bash
sudo apt install akonadi-server kdepim-runtime
/usr/libexec/magnolie-organizer/magnolie-akonadi-helper --check
```

Die Prüfung startet keinen Akonadi-Server und verändert keine Konten. Bei Erfolg
meldet sie `"ok": true` und `"activated": false`. Der interne Profilname folgt den
tatsächlich installierten KDE-Bibliotheken, nicht dem Distributionsnamen; auch
auf TUXEDO mit Ubuntu-24.04-Basis kann deshalb `ubuntu26.04` korrekt sein.
Für den anschließenden Abgleich müssen die gewünschten Kalender bzw. Adressbücher
in KDE eingerichtet und im Organizer ausgewählt sein.

Beim alten Paketnamen wird `magnolie-organizer-kde` ausdrücklich installiert;
versionierte Paketbeziehungen erhalten das Upgrade von der freigegebenen 1.0.0.
Die suffixierten 2.0.19-Dateien waren unveröffentlichte Testkandidaten und werden
von dpkg höher als 2.0.19 einsortiert: Ihr Ersatz braucht eine ausdrückliche
Downgrade-Entscheidung des Testers. Siehe [KDE-Anforderungen und Upgrade-Regeln](magnolie-organizer/native/akonadi-helper/DEB-TARGETS.md).

### AppImage entfernen: Erinnerungen und Hintergrundstarts vorher abschalten

Ab **2.0.28** verwenden AppImage-Registrierungen einen kleinen unabhängigen Starter
und eine Benutzer-Pfadüberwachung. Bei Löschen oder Verschieben des AppImages
werden nur die genau diesem Starter zugeordneten Timer-, Dienst- und
Autostart-Einträge deaktiviert und entfernt; der Benutzermanager wird neu geladen
und der Fehlerstatus bereinigt. Persönliche Daten und die Registrierung eines
nachfolgenden AppImages bleiben erhalten. Der Starter prüft außerdem beim nächsten
Anmelden. Beim Start bereinigt der neue Organizer das gemeldete alte
Erinnerungsdienst-/Timer-Paar, wenn dessen AppImage fehlt.

Die folgenden manuellen Schritte gelten insbesondere für **ältere AppImages**,
deren Registrierungen noch direkt auf die AppImage-Datei zeigen.

Ein AppImage besitzt keinen Paket-Deinstallierer. Wenn Erinnerungen eingerichtet
wurden, verwendet Magnolie in der Linux-Benutzersitzung unter anderem **systemd**:
`magnolie-erinnerung.timer` startet `magnolie-erinnerung.service` regelmäßig.
Die Unit enthält den Pfad zum AppImage. Ein Sitzung-Autostart kann ebenfalls
eingerichtet sein. Das Löschen oder Verschieben der AppImage-Datei entfernt diese
Einträge nicht; ein zurückgebliebener Timer kann dann jede Minute einen
fehlgeschlagenen Start und neue Protokollmeldungen verursachen.

**Vor dem Löschen** die eingerichteten Erinnerungen und Hintergrundstarts im
Organizer abschalten und das Programm beenden. Wurde das AppImage schon gelöscht,
die alten Benutzer-Units im Terminal **ohne `sudo`** deaktivieren:

```bash
systemctl --user disable --now magnolie-erinnerung.timer magnolie-erinnerung.service
systemctl --user show magnolie-erinnerung.timer magnolie-erinnerung.service -p FragmentPath
```

Die zweite Zeile zeigt die tatsächlichen Unit-Dateien. Die von Magnolie erzeugten
Einträge liegen normalerweise in `${XDG_CONFIG_HOME:-$HOME/.config}`. Wenn die
angezeigten Pfade diese alten Magnolie-Einträge bestätigen, nur sie entfernen:

```bash
rm -f -- "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/magnolie-erinnerung.service" \
          "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/magnolie-erinnerung.timer" \
          "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/magnolie-erinnerung.desktop"
systemctl --user reset-failed magnolie-erinnerung.service
systemctl --user daemon-reload
```

`reset-failed` leert die Fehleranzeige dieses Dienstes; alte Journalmeldungen
werden dadurch nicht gelöscht. Falls eine Unit an einem anderen Pfad liegt, den
angezeigten `FragmentPath` prüfen. Persönliche Organizer-Dateien und Sicherungen
müssen für diese Bereinigung nicht gelöscht werden. Bei einem AppImage-Update am
besten einen festen Ablageort verwenden und den Dienst anschließend im neuen
Organizer erneut einrichten, damit er auf die aktuelle Datei verweist.

SHA-256-Prüfsummen und Quellarchive liegen in der
[aktuellen Freigabe](https://github.com/maik3531/Magnolie-Organizer/releases/latest).

## Einblick

<table>
  <tr>
    <td width="50%"><img src="magnolie-handbuch/web/02-woche.png" alt="Wochenansicht des Kalenders"></td>
    <td width="50%"><img src="magnolie-handbuch/web/03-aufgaben.png" alt="Aufgabenliste"></td>
  </tr>
  <tr>
    <td align="center"><strong>Die Woche auf einen Blick</strong></td>
    <td align="center"><strong>Aufgaben übersichtlich verwalten</strong></td>
  </tr>
</table>

<p align="center">
  <img src="magnolie-handbuch/web/14-karteikarte.png" alt="Magnolie-Karteikarte" width="70%"><br>
  <strong>Kontakte wie vertraute Karteikarten</strong>
</p>

## Projektfamilie

| Bestandteil | Technik | Quellen |
|---|---|---|
| Magnolie Organizer für Linux | Python 3, GTK 3, WebKit2GTK | [`magnolie-organizer`](magnolie-organizer/) |
| Magnolie Organizer für Windows | C#, .NET 8, WinForms, WebView2 | [`magnolie-organizer-windows`](magnolie-organizer-windows/) |
| Magnolie Organizer für macOS | Swift, AppKit, WKWebView | [`magnolie-organizer-macos`](magnolie-organizer-macos/) |
| Magnolie Organizer für Android-Tablets | Kotlin, Android WebView | [`magnolie-organizer-android-tablet`](magnolie-organizer-android-tablet/) |
| Magnolie Notes für Android | Kotlin, Jetpack Compose | [`magnolie-notes`](magnolie-notes/) |
| Magnolie-Handbuch | Python, GTK, HTML/CSS/JavaScript | [`magnolie-handbuch`](magnolie-handbuch/) |

Siehe die Tags für [Organizer 2.0.34](https://github.com/maik3531/Magnolie-Organizer/tree/v2.0.34)
und [Notes 1.0.22](https://github.com/maik3531/Magnolie-Organizer/tree/notes-v1.0.22).
Die [Release-Seite](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.34)
enthält die Pakete und ihre Quellarchive.

## Sicherheit und Datenschutz

Magnolie setzt auf lokale Dateien, verschlüsselten Datenaustausch und
ausdrückliches Vertrauen zwischen gekoppelten Geräten. Signierschlüssel,
Zugangsdaten und private Konfigurationen gehören nicht in dieses Repository.
Sicherheitsprobleme bitte vertraulich nach [SECURITY.md](SECURITY.md) melden.

## Mitwirken

Fehlerberichte, Übersetzungen und klar abgegrenzte Verbesserungen sind
willkommen. Hinweise stehen in [CONTRIBUTING.md](CONTRIBUTING.md). Bitte die
Issue-Vorlagen verwenden und Änderungen möglichst auf einen Bestandteil begrenzen.

## Lizenz

Programm- und Handbuchquellen stehen unter **GPL-3.0-or-later**, soweit eine
Datei nichts anderes nennt. Mitgelieferte Schriften behalten ihre eigenen
Lizenzen. Für den geschützten Kaffee-QR und das Porträt gilt der gesonderte
[Nutzungshinweis](PROTECTED-ASSETS-LICENSE.txt).
Eine Übersicht steht in [LICENSING.md](LICENSING.md).
