# Windows: KDE-Connect-Eingabepartner erneut prüfen — #153

Stand: 7. Dezember 2026. Zugeordnet zu
[Issue #153](https://github.com/maik3531/Magnolie-Organizer/issues/153).

Der Windows-C#-Produktpfad hat beide vermuteten Fehler im ausgeführten Test
bestätigt: Ein automatisch gewählter Partner blieb nach Hinzukommen einer
zweiten berechtigten Verbindung bis zum Watch-Zyklus handlungsfähig. Außerdem
blieb nach einem intern abgewiesenen Paket der separate Backend-Besitzer stehen.
Der vollständige Patch korrigiert Auswahl und Besitzerzustand gemeinsam.

## Dateien und Übernahme

- [153-windows-input-owner.patch](153-windows-input-owner.patch): vollständiger
  Patch mit Produktkorrektur, kontrolliertem Eingabeempfänger und registrierten
  Regressionstests; sechs Quell-/Testdateien.
- [PRUEFPROTOKOLL.txt](PRUEFPROTOKOLL.txt): tatsächliche Bau- und Testausgaben
  einschließlich Ausgangsstand, unvollständiger Korrektur und vollständigem Fix.
  Nur lokale Pfadpräfixe sind durch Platzhalter ersetzt.
- Arbeitszweig: `work/issue-153-windows-input-owner`.

Basis ist `main` bei `e002438e3594f0102c76f7ca9370ab6602b55584`.
Die drei betroffenen Produktdateien und der bestehende `KdeInputTests.cs` sind
mit Release `v2.0.34` bei `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`
bytegleich. Die vollständige Patchdatei ließ sich auf beiden Git-Bäumen
anwenden und wieder entfernen; der jeweils ursprüngliche Baum wurde exakt
wiederhergestellt. Das Testprogramm wurde auf der genannten `main`-Basis gebaut.

Patch-SHA-256:

```text
ea8b2d55c10b8093f1c17c1294565af3aa96ea6ba1efaccbfe97eb0696941947
```

Auf einem sauberen Basischeckout lässt sich die heruntergeladene Patchdatei
wie folgt übernehmen. Im Arbeitszweig sind diese Quelländerungen bereits vorhanden.

```sh
git apply --check /pfad/153-windows-input-owner.patch
git apply /pfad/153-windows-input-owner.patch
cd magnolie-organizer-windows
dotnet restore tests/CoreTests.csproj --locked-mode
dotnet build tests/CoreTests.csproj -c Release --no-restore
dotnet run --project tests/CoreTests.csproj -c Release --no-build -- "KDE input"
dotnet run --project tests/CoreTests.csproj -c Release --no-build -- "KDE Connect"
```

## Bestätigte Ursache und Korrektur

### Aktuelle Auswahl auch beim Paket prüfen

Der Watch berücksichtigte bei automatischer Auswahl alle berechtigten
Verbindungen und aktivierte nur genau eine. Der Freigaberückruf am aktivierten
Eingabeziel prüfte dagegen ausschließlich Verbindungen mit der Geräte-ID des
bisherigen Besitzers. Ein zweiter berechtigter Partner wurde so bis zur nächsten
Watch-Ausführung übersehen.

`SelectedInputConnection()` führt die Auswahl nun zentral aus. Sowohl Watch als
auch Paketfreigabe verwenden die aktuelle automatische oder ausdrückliche
Gerätewahl, die vorhandenen Pairing-/Zertifikat-/Fähigkeitsfilter, die
GUI-Erlaubnis und die Verfügbarkeit des Eingabeempfängers. Der Paketpfad verlangt
weiterhin dieselbe konkrete Verbindungsinstanz. Eine gleiche Geräte-ID allein
überträgt keinen Besitz auf eine neue Verbindung.

### Beide Besitzerzustände gemeinsam zurücksetzen

`KdeInputTarget.Accept()` kann bei weggefallener Freigabe intern disarmen und
`false` zurückgeben. Die alte Paketbehandlung ignorierte diesen Rückgabewert.
Dadurch blieb `inputOwner` gesetzt, obwohl das Ziel bereits gesperrt war.
Verschwand der zweite Partner noch vor dem nächsten Watch-Zyklus, schien der
erste Partner dem Backend weiter aktiviert; der notwendige erneute Arm-Aufruf
unterblieb.

`HandleInputPacket()` entfernt jetzt nach `Accept(false)` auch den passenden
Backend-Besitzer und erzeugt unmittelbar dessen `keyboardstate=false`-Paket.
Das geschieht nur für den bisherigen Besitzer. Ein abgewiesenes Paket eines
fremden oder ersetzten Partners kann eine gültige Auswahl nicht aufheben.

### Kontrollierbarer Produktpfad

Der Watch ruft für einen Durchlauf die private Methode `RefreshInput()` auf.
Sein 250-ms-Intervall, die Sperre und die Fehlerbehandlung bleiben erhalten.
`IKdeInputSink` umfasst die bereits benötigte Verfügbarkeit; der interne
Backendkonstruktor nimmt optional einen kontrollierten Sink entgegen. Reguläre
Aufrufer erhalten weiterhin `KdeWindowsInput`.

Die neue Testdatei ergänzt ausschließlich im CoreTests-Projekt einen
`partial`-Fixturezugriff. Sie verwendet den tatsächlichen Backendkonstruktor,
die echte Pin-Ablage, echte Zertifikate, die Produktfilter, Paketbehandlung,
Zielverwaltung und Statusprojektion. Der Eingabeempfänger zeichnet Aktionen auf;
der kontrollierte Transport erfasst die vom Produkt kodierten Bereitschaftspakete.
Alle Ereignisse eines Szenarios erfolgen synchron unter `inputGate`.
Ein zufälliger Watch-Zeitpunkt kann das kritische Fenster deshalb nicht verdecken.

## Tatsächlich ausgeführte Prüfungen

Umgebung: Debian 13, Linux x64; .NET SDK **8.0.428**, .NET-Laufzeit **8.0.34**.
Der SDK-Download wurde gegen die offizielle Microsoft-SHA-512 geprüft.
`restore --locked-mode` und alle aufgeführten Release-Bauten gelangen;
der abschließende Bau meldete **0 Warnungen, 0 Fehler**.

| Prüfstand | Ergebnis | Aussage |
|---|---:|---|
| Unverändertes `main`, vorhandene Eingabegruppe | 1/1 | Die bisherigen Ziel-/Protokolltests erfassten den Backendfehler nicht. |
| Unverändertes `main`, vorhandene KDE-Connect-Integration | 1/1 | Ausgangsintegration bestanden. |
| Alte Besitzerlogik mit neuen Tests | 6/10 Gruppen | Altes Partnerpaket wurde angenommen; Besitzer-/Statusfehler reproduziert. |
| Nur die Auswahlregel korrigiert | 6/10 Gruppen | Paket blockiert und gehaltene Eingabe freigegeben; Besitzerstatus und Wiederaufnahme weiterhin fehlerhaft. |
| Vollständiger Fix | **10/10 Gruppen** | Neun neue Gruppen mit allen 19 Szenarien und die bestehende Eingabegruppe bestanden. |
| Vorhandene KDE-Connect-Integration nach Fix | **1/1** | Codec, P-256-Ablage, Pinning und Integration bestanden. |
| Patch auf `main` und `v2.0.34` | **beide bestanden** | Anwendung und Rücknahme mit identischem ursprünglichem Git-Baum. |

Für die erste Rotprobe wurde der unveränderte Watch-Block nur in
`RefreshInput()` verschoben. Der Block wurde nach Entfernung der Einrückung
textgleich mit der Basis verglichen; `HandleInputPacket()` war bytegleich.
Die Testdatei blieb zwischen Rotprobe, Teilkorrektur und vollständigem Fix
unverändert. Der Teilkorrekturlauf verwendete bereits `SelectedInputConnection()`,
aber noch die alte Paketbehandlung, die den Rückgabewert ignoriert.

### Neue Regressionen

| Gruppe | Szenarien | Geprüftes Verhalten |
|---|---:|---|
| Automatische Auswahl wird mehrdeutig | 1 | Nächstes A-Paket blockiert, sofortige Freigabe, beide Besitzer leer, Status meldet keine Bereitschaft; B bleibt ebenfalls gesperrt. |
| Zweiter Partner verschwindet sofort wieder | 1 | A wird beim nächsten Watch erneut aktiviert; tatsächliche Eingabe und `true → false → true` bestätigt. |
| Widerruf ohne weiteres Paket | 1 | Watch gibt gehaltene Eingabe frei und aktiviert nach Wegfall von B wieder A. |
| Ausdrückliche Gerätewahl | 1 | A bleibt trotz B nutzbar; gültige und ungültige Fremdpakete stören A nicht. |
| Ausschluss ungeeigneter Partner | 5 | Ungepaart, unbekannt, falscher Zertifikatspin, fehlende Eingabefähigkeit, geschlossen. |
| Ersatz mit gleicher Geräte-ID | 1 | Alte Instanz gesperrt, neue erst regulär aktiviert; verspätete alte Pakete stören sie nicht. |
| Laufender Widerruf | 5 | GUI-Erlaubnis, Fehler im Freigabeprüfer, Sink-Verfügbarkeit, Pairing und Zertifikatspin; jeweils Wiederaufnahme. |
| Konfigurationswechsel | 2 | Eingabe pausieren/fortsetzen und ausdrücklich auf B wechseln. |
| Fehler und Wiederaufnahme | 2 | Parserfehler sowie Fehler des Eingabeempfängers geben das Ziel frei. |

## Einordnung und nächster Schritt

Der Nachweis gilt für die ausgeführten Windows-C#-Produktmethoden mit
kontrolliertem Eingabeempfänger und Transport. Die neue Regression prüft keine
TLS-Authentifizierung und keine echte Windows-`SendInput`-Zustellung. Die separat
ausgeführte bestehende KDE-Connect-Testgruppe enthält ihre bisherigen
Transport-/Integrationsprüfungen. Eine installierte Windows-Paketabnahme mit
isoliertem Eingabefenster steht weiterhin aus.

Die Korrektur prüft die aktuelle Verbindungsmenge unmittelbar vor der
Paketannahme. Der Test belegt den Ablauf „B ist bereits eingetragen, danach
kommt das A-Paket“; er misst keine native Latenz und behauptet keine atomare
Sperre gegen einen erst nach dieser Prüfung gleichzeitig eintreffenden Partner.

Der [vorhandene Linux-Teilpatch](https://github.com/maik3531/Magnolie-Organizer/issues/153#issuecomment-7471787302)
bleibt separat dokumentiert. Die Übernahme dieses Windows-Patches und die native
Windows-Abnahme sind die nächsten Schritte. Der übergeordnete Umfang von #153
enthält weiterhin Presenter-/Runcommand-Arbeit; diese Teilkorrektur schließt
das Gesamtissue nicht.
