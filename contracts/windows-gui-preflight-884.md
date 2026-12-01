# Windows-GUI-Vorprüfung – Issue #884

## Auftrag und Basis

Patchvorschlag zur späteren Übernahme durch Codex, kein neuer Installer und
keine Freigabe des installierten Pakets. Arbeitsbasis ist
`862de4bbd3f7077e529c3262e3b623b5aa2cf246`; der vorbereitete Quellzweig heißt
`work/issue-884-gui-preflight`. Der Nutzer hat die Veröffentlichung dieses
separaten Arbeitszweigs, den Windows-CI-Lauf und die Patchübergabe in #884 am
01.12.2026 ausdrücklich freigegeben. Die vorherige Veröffentlichungssperre
ist damit geklärt. Die spätere Übernahme in `main` und die installierte
Paketabnahme sind weiterhin eigene Schritte.

Der [native Ausgangsbefund](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7288727904)
belegt im nicht interaktiven Windows-Batchdesktop eine Auflösung von
1024 × 768 und eine maximale Fenstergröße von 1044 × 788. Eine unangezeigte
WinForms-Form mit 1440 × 890 gewünschter Clientgröße hat nach HWND-Erzeugung
nur 1028 × 749 Clientpixel. Die bestehende UI-Prüfung verlangt 1200 × 700.
Im [späteren installierten Teiltest](https://github.com/maik3531/Magnolie-Organizer/issues/884#issuecomment-7294355662)
scheitert zusätzlich `Form.Show(owner)` für das Handbuch an der fehlenden
Interaktivität. Die dort bestandenen Organizer-Teilprüfungen bleiben eigene
Nachweise; Handbuch, regulärer Fensterschluss und Authenticode sind dadurch
nicht abgenommen.

## Umsetzung

`magnolie-organizer-windows/tests/gui-preflight/GuiPreflight.csproj` baut einen
eigenständigen .NET-8-WinForms-Konsolenprüfer für Windows x64. Er lädt keine
Magnolie-Assembly und erzeugt kein Produktprofil. Das Produktprojekt und der
portable CoreTests-Lauf nehmen seine Quellen nicht in ihre Assembly auf.
Die Paketbytes eines bereits installierten Kandidaten werden nicht verändert.

1. `Environment.UserInteractive`, `SystemInformation.UserInteractive` und
   Prozesssitzung werden ermittelt. Fehlende Messwerte sind ein Fehler;
   fehlende Interaktivität und Session 0 erlauben keinen vollständigen GUI-Lauf.
2. Eine normale, unsichtbare Form erhält dieselben anfänglichen Größen wie
   MainForm: `CenterScreen`, Minimum 980 × 640, Clientanforderung 1440 × 890.
   Der Prozess verwendet wie das Produkt `PerMonitorV2`. Die Form wird nie
   angezeigt oder aktiviert und nach der Messung entsorgt.
3. Die Clientfläche wird vor und nach der tatsächlichen HWND-Erzeugung
   protokolliert. Der unveränderte Mindestwert 1200 × 700 muss danach erfüllt
   sein. Zusätzlich muss diese Mindestfläche mit dem gemessenen Fensterrahmen
   in die Arbeitsfläche des vom Probe-HWND ausgewählten Monitors passen.
   Monitorflächen werden nicht addiert, Rahmenhöhen nicht pauschal geschätzt.
4. Ein optionaler `--run`-Aufruf startet das ausdrücklich angegebene
   Prüfprogramm nur nach `READY`, im geerbten Konto, Desktop und Prozesskontext.
   Argumentgrenzen bleiben erhalten; kein Shellaufruf oder Rechtewechsel wird
   hinzugefügt. Der Wrapper wartet auf den Prozess und reicht dessen Exitcode
   weiter. Schreibfehler im Vorprüfbericht ergeben stattdessen Exitcode 1.

Die ursprüngliche Größenassertion in `UiSelfTest.cs` bleibt unverändert. Falls
die unabhängige Form besteht und MainForm anschließend zu klein ist, ist das
weiterhin ein fehlgeschlagener Produkttest. Die Vorprüfung darf diesen Fehler
nicht nachträglich als Umgebungsblockierung umdeuten.

`build/Build.ps1` verwendet den Wrapper vor seinem vorhandenen
`--ui-self-test`. Allgemeiner Selbsttest, Packaging-Selbsttest und CrossCompile-
Grenzen bleiben erhalten. Die bestehenden VM-Medien und deren Einstiegsskripte
sind nicht umgestellt; ein externer Prüfer kann direkt mit `--run` vorgeschaltet
werden. Ein alleiniger alter VM-Aufruf besitzt dadurch noch keine Vorprüfung.

## Ergebnisvertrag

| Status | Vorprüfungs-Exitcode | Aussage |
| --- | ---: | --- |
| `READY` | 0 | Die hier geprüften Voraussetzungen sind erfüllt. |
| `BLOCKED` | 2 | Der Desktopkontext genügt nicht; kein GUI-Teststart. |
| `ERROR` | 1 | Messung, Aufruf oder Protokollierung ist fehlgeschlagen. |

Bei einem gestarteten Kindprozess sind `childStarted`, `childExitCode`,
`phase` und `exitCode` maßgeblich. Eine 2 aus dem Kindprozess ist keine
Vorprüfungsblockierung. Ein Schreibfehler nach dem Start beendet das Warten
auf den Kindprozess nicht. Jede Ergebnisvariante behält
`guiAcceptance: "not-assessed"`, auch ein gestarteter Test mit Exitcode 0.

Der JSON-Bericht trägt Schema `magnolie.windows-gui-preflight.v1`, Zeitpunkt,
Sitzungs- und Interaktivitätswerte, Betriebssystem, .NET-/WinForms-Version,
Architektur, DPI, Monitor-/Arbeitsfläche, MaxWindowTrackSize sowie die
angeforderten und tatsächlich gemessenen Client-/Außenmaße. Alle festgestellten
Gründe werden gemeinsam ausgegeben. Ein neuer Bericht überschreibt keine
vorhandene Datei. Die vollständigen JSON-Zustände erscheinen zusätzlich mit
Präfix `MAGNOLIE_GUI_PREFLIGHT` im Konsolenprotokoll, das die Aufräumphase des
Releasebaus übersteht.

`READY` belegt keinen entsperrten Bildschirm, keine dauerhaft verbundene
RDP-Sitzung, WebView2-Funktion, Bedienbarkeit oder Paketidentität. Nach einem
Wechsel der Sitzung oder Anzeige ist eine neue Messung im tatsächlichen
Prüfkontext nötig. Die .NET-Laufzeit des separaten Prüfers ist im Bericht
ausgewiesen; ein eigenständig ausgeliefertes Magnolie-Paket kann eine andere
.NET-8-Patchversion enthalten und wird weiterhin selbst geprüft.

## Wiederholung

Aus `magnolie-organizer-windows`, unter Windows mit .NET-8-SDK und einem
bereits vorhandenen eigenen Berichtsordner; für jeden Lauf einen neuen
Berichtsnamen wählen:

```powershell
dotnet run --project tests/gui-preflight/GuiPreflight.csproj -c Release -- --report C:\Magnolie-Test\environment-01.json
dotnet run --project tests/gui-preflight/GuiPreflight.csproj -c Release -- --report C:\Magnolie-Test\ui-01.json --run "C:\Magnolie-Test\Magnolie Organizer.exe" --ui-self-test
```

Für den vorhandenen paketexternen Organizer-/Handbuchprüfer dessen absoluten
EXE-Pfad und Argumente hinter `--run` verwenden. Eine Vorprüfung in einer
anderen Sitzung ist keine Startberechtigung für den späteren Lauf. Keine
Auflösungsänderung, Desktopumschaltung, RDP-Neuverbindung, Kontoeinrichtung oder
Profilaktion wird vom Werkzeug vorgenommen.

Die Hostprüfung läuft auch unter Linux mit .NET 8:

```text
dotnet run --project tests/gui-preflight/policy-tests/GuiPreflightPolicyTests.csproj -c Release
```

## Prüfnachweis und offene Abnahme

- 66 synthetische Hostfälle, 220 Prüfaussagen: bestanden im Checkout und in
  einer minimalen eigenständigen Windows-Quelllayout-Fixture. Die echten
  Entscheidungs-/CLI-Quellen werden eingebunden, kein kopierter Entscheider.
  Enthalten sind #884, einzelne Grenzpixel, DPI/Rahmen, mehrere Monitore,
  Messfehler, Argumentgrenzen, kein Kindstart bei Blockierung, Exitcodeweitergabe,
  Berichterhalt und gleichzeitig ausgefallene Ausgabeströme nach Prozessstart.
- Windows-Zielbau mit .NET SDK 8.0.419 unter Linux: bestanden, keine Warnungen
  oder Fehler. Das ist ein Kompiliernachweis, kein nativer WinForms-Lauf.
- MSBuild-Quellmengenauswertung: keine Vorprüferquelle in der Produktassembly
  oder im CoreTests-Runner. Der bestehende Release-Audit 2.0.30 besteht.
- Der native Windows-CI-Job `gui-preflight` auf Quellcommit
  `9972c30913c72d14e582b2f775600209fb2d2de4` ist
  [bestanden](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46576618689/job/142400587560).
  Unter Windows Server 2022, .NET 8.0.34 x64, PerMonitorV2 und 96 DPI
  bestehen erneut alle 66 Hostfälle/220 Prüfaussagen und der native Bau ohne
  Warnungen/Fehler. Die tatsächliche HWND-Messung liefert folgende Werte:

  | Messwert | Ergebnis |
  | --- | ---: |
  | Sitzung / Interaktivität | Session 2, beide Flags wahr |
  | Client vor HWND-Erzeugung | 1440 × 890 |
  | Client nach HWND-Erzeugung | 1028 × 749 |
  | Fensteraußenmaß / MaxWindowTrackSize | 1044 × 788 |
  | Monitor / Arbeitsfläche | 1024 × 768 / 1024 × 728 |
  | Befund / Exitcode | `BLOCKED` / 2 |

  Sowohl die reine Vorprüfung als auch der Aufruf mit angefordertem
  Testkindprozess werden blockiert. Der zweite Bericht belegt
  `childRequested=true`, `childStarted=false`, `childExitCode=null`.
  Die Gründe lauten `CLIENT_AREA_TOO_SMALL` und `WORK_AREA_TOO_SMALL`;
  die interaktive Sitzung wird korrekt nicht als nicht interaktiv eingestuft.
  Damit sind native Größenablehnung und Verhinderung des Kindstarts belegt.
  Ein echter `READY`-Kindstart mit Exitcode 17 wurde auf diesem zu kleinen
  Desktop nicht ausgeführt und bleibt als native Gegenprobe offen.

  Die acht unveränderten Dateien des CI-Artefakts stehen in
  [`pruefnachweise/windows-gui-preflight-884/ci-46576618689`](../pruefnachweise/windows-gui-preflight-884/ci-46576618689).
  `provenance.json` bindet Quelle, Job, Artefakt und sämtliche Dateihashes.
  Das heruntergeladene Original-ZIP stimmt mit dem GitHub-SHA-256
  `f7876ecc3795e18a036df4f5f6b2973e280518f3bc58bcda9cf5424bdb3f4e79`
  überein. Dieser Nachweis gehört ausschließlich zum separaten Vorprüferjob;
  ein Ergebnis des vollständigen Releasebaus wird daraus nicht abgeleitet.

Der nächste Schritt zur installierten GUI-Abnahme bleibt ein freigegebener,
interaktiver, ausreichend großer Windows-Desktop. Dort die Vorprüfung und den
unveränderten, identitätsgeprüften Kandidaten im selben Kontext ausführen,
einschließlich separatem Handbuch und regulärem Fensterschluss. Issue #884
bleibt bis zu diesem tatsächlichen Nachweis offen; #113 und die separate
Authenticode-Prüfung werden nicht durch diesen Patch abgeschlossen.

## API-Grundlagen

- [Microsoft: Form.Show(IWin32Window)](https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.form.show)
- [Microsoft: Environment.UserInteractive](https://learn.microsoft.com/en-us/dotnet/api/system.environment.userinteractive)
- [Microsoft: Application.SetHighDpiMode](https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.application.sethighdpimode)
- [Microsoft: Screen.WorkingArea](https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.screen.workingarea)
