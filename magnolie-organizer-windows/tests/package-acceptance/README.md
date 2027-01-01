# Gemeinsame Windows-Abnahme für 2.0.35

Grundlage ist [#113 vom 31.12.2026](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-8240033631).
Der Läufer ändert weder die Anwendungsquellen noch den Paketbau. Er setzt für Direct die
UI-Tests mit den Erweiterungen aus #1179 und #901 voraus. Keine Übernahme von Messwerten
aus 2.0.31, 2.0.34 oder einem anderen Vertriebskanal.

## Vorbereitung

Im Verzeichnis `magnolie-organizer-windows` mit 64-Bit-Python ab 3.11 und .NET 8
für Windows x64 arbeiten. Die Tests verwenden nur die Python-Standardbibliothek.
Ausgaben kommen in einen **neuen**, privaten Ordner außerhalb der Quellen und
des Installationsziels. Darin liegen auch die entpackte Anwendung, absolute Pfade
und Diagnoseausgaben. Nicht als öffentliche Nachweise hochladen.

```powershell
py -3 -B -W error tests/package-acceptance/test_acceptance.py -v
dotnet run --project tests/gui-preflight/policy-tests/GuiPreflightPolicyTests.csproj -c Release
dotnet build tests/gui-preflight/GuiPreflight.csproj -c Release
```

Jeden Schritt nur nach Exit 0 fortsetzen. Der Vorprüfer muss aus diesem Patch
gebaut sein. Die C#-Regeltests ersetzen den Lauf in der echten Sitzung nicht.
Je Kanal ein isoliertes, deutschsprachiges Windows-Standardkonto mit WebView2,
deutschem Wörterbuch, Testtelefon und geeignetem interaktivem Desktop verwenden.
Die WinForms-Vorprüfung misst weiterhin mindestens 1200 × 700 Clientpixel nach
HWND-Erzeugung und die Arbeitsfläche einschließlich Rahmen. Keine Anpassung der Anzeige.
Keine produktiven Profile verwenden. `--isolated` bestätigt die Isolation durch
den Bediener, der Schalter erzeugt keine VM. Ein erhöhtes Konto wird abgelehnt.

## Direct

Den unabhängig bestätigten SHA-256-Wert des Kandidatendokuments als
`$env:MO_DIRECT_SHA256` bereitstellen. Das Dokument aus dem Windows-Bau
(`magnolie-windows-candidate-v1`) oder `candidate.json` aus dem Desktop-Bau
(`magnolie-desktop-candidate-v2`) muss die beiden kanonischen Paketnamen
mit ihren Sollwerten enthalten. Die Dateien liegen direkt daneben. Der
Quellhash wird aus dem gebundenen Dokument übernommen. Das ist kein
Reproduzierbarkeits- oder Authenticode-Nachweis.

```powershell
py -3 -B tests/package-acceptance/acceptance.py --direct C:\Kandidat\Magnolie-Organizer-Windows-2.0.35-provenance.json --sha256 $env:MO_DIRECT_SHA256 --out C:\Nachweise\Direct-01 --isolated --install-upgrade --guided
```

* Ohne `--isolated` werden nur die Identitäten und der ZIP-Inhalt geprüft.
  Die Portable-Dateien werden in einen frischen Ordner entpackt und rückgelesen.
* #891 verlangt den echten Aufruf von `Magnolie Organizer.exe --self-test`
  aus genau diesem Ordner, Exit 0, deutsche Wortprobe und Schlussmeldung.
  Bei fehlendem Wörterbuch bleibt die Abnahme gesperrt. Kein Hosted-Transport,
  kein separater Wörterbuchlauf als Ersatz.
* #884 startet denselben entpackten Organizer über den vorhandenen GUI-Vorprüfer
  mit `--ui-self-test`. Dieser Weg wird nach Upgrade und Wiederinstallation
  mit den installierten Dateien wiederholt. Pro Aufruf werden zwölf unterschiedliche
  UI-Marken geprüft, darunter die Reihenfolge im Tray, das verborgene Fenster,
  der Wechsel von Über auf Allgemein, das Telefonlayout und beide Handbuchseiten.
* Nur `--install-upgrade` startet NSIS mit `/S`. Vorher müssen Ziel, Profil
  und Installerregistrierung fehlen und die Telefon-Dateisystemlaufzeit bereits
  verfügbar sein. Keine VM-Abschaltung und kein Löschen fremder Installationen.
  Der Vorgänger `Magnolie-Organizer-Windows-2.0.34-Setup-x64.exe` muss neben dem
  neuen Setup liegen. Der feste Hash stammt aus
  [#884](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7434238267).
  Folge für 2.0.35: Vorgänger installieren, Testnotiz anlegen, Upgrade,
  vollständiger Dateivergleich mit ZIP ohne PDB, UI, Deinstallation mit
  unbekannter Testdatei, Wiederinstallation über den geschützten Rest, UI und
  zweite Deinstallation. Die Testdatei und der geschützte Rest bleiben erhalten.
  Bei späteren Versionen zuerst den verifizierten Vorgänger anpassen.
* `--guided` verlangt Bedienbeobachtungen im Terminal. Den jeweils
  ausgegebenen Pfad regulär starten. Nur synthetische Daten verwenden.
  Manuell prüfen, ob der echte Tray-Klick mit und ohne verbundenes Telefon
  funktioniert, die Sperre hält, das Handbuch korrekt dargestellt wird und
  das Programm regulär endet. Die alte Notiz nach Upgrade und Wiederinstallation
  prüfen. Der gewöhnliche Portable-Start kommt zuletzt, weil er das Profil
  anlegen kann. Ohne diese Beobachtungen bleibt der Lauf offen.

## Store

Separates Testkonto mit der bereits aus dem Store installierten Ausgabe,
Windows PowerShell und Windows SDK SignTool im Suchpfad verwenden.
`$env:MO_STORE_SHA256` ist der unabhängig bestätigte Hash des tatsächlich
von Microsoft signierten x64-MSIX. Ein Einreichungspaket allein reicht nicht.

```powershell
py -3 -B tests/package-acceptance/acceptance.py --store C:\Kandidat\Store.msix --sha256 $env:MO_STORE_SHA256 --out C:\Nachweise\Store-01 --isolated --guided
```

Erforderlich sind die MSIX-Identität `Magnolie.MagnolieOrganizer`, 2.0.35.0,
x64, eine erfolgreiche SignTool-Prüfung, Windows-Registrierung mit
`SignatureKind=Store`, `Status=Ok` und deaktiviertem Entwicklungsmodus.
Der Läufer vergleicht die Dateien einschließlich Signatur, BlockMap und
Handbuch mit der Installation, ausgenommen die Containerdatei
`[Content_Types].xml`. Fehlende Leserechte nicht durch geänderte ACLs umgehen.
Der Start aus dem Startmenü und die Bedienung sind geführt und manuell.
Hier gibt es keine Direct-Installation und keine Anrechnung der Direct-Selbsttests.

## Auswertung

`summary.json` enthält den Kanal, die geforderten Schritte, ihren Stand,
Beobachtungen und die Prozessdaten. Ein abgebrochener Lauf bleibt unvollständig.
Je Prozess liegen Aufruf, PID, Arbeitsverzeichnis, beobachteter äußerer Exit,
Zeitpunkte für stdout und stderr einschließlich EOF und Dateischluss in
`process.json`. Neben den Rohprotokollen liegen beim UI-Lauf `gui.json` und
die separate Zeitspur `trace.txt`. Diese protokolliert Kind-Exit und Freigabe,
Bericht- und stdout-Flush, Freigabe des Berichts und Rückkehr des Befehls.
Die letzte stdout-Meldung muss mit der Berichtsdatei übereinstimmen.

Nach 600 Sekunden ohne Prozessende wird nur der direkt gestartete Prozess
beendet. Der erzwungene Exit zählt ausschließlich als Bereinigung. Die
parallelen Leser erhalten gemeinsam höchstens zehn Sekunden Nachlauf.
Ein fehlender Exit oder offener Ausgabekanal verhindert den Erfolg, auch bei
Kind-Exit 0. Bei Wiederauftreten den isolierten Gast auf verbliebene Prozesse
prüfen und #884 mit den bereinigten neuen Belegen wieder öffnen.

| Exit | Bedeutung |
| --- | --- |
| 0 | FUNCTIONAL_PASS für den gewählten Kanal und dokumentierten Umfang |
| 1 | FAIL bei Widerspruch, Testfehler oder unvollständigem Prozessende |
| 2 | BLOCKED bei fehlenden Voraussetzungen oder offenen Pflichtprüfungen |

Nur vollständige Läufe mit neuem Ausgabeverzeichnis auswerten. Kein Ergebnis
erteilt eine Freigabe. Der bestehende VM-Test, die separate Signaturabnahme
für Direct und die weiteren Paketprüfungen bleiben eigenständig.
