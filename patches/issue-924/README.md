# Prüfpatch Windows #924

[Issue #924](https://github.com/maik3531/Magnolie-Organizer/issues/924)
· [Prüfbericht](../../pruefnachweise/windows-media-grants-924/README.md)
· [Anwendbarer Patch](windows-media-grants-924.patch)

## Quelle und Umfang

- Ausgangsbasis: `9655e347355384fc30429ccccb41bded9f43ddbd`.
- Getrennt nachgewiesener Teststand ohne Fix: `d4891725053af52f92d780d8523f3f848f27ad6e`.
- Geprüfter Quellkandidat mit Fix: `49874443f48313da49cfda4fd22a2a3ac9118df3`.
- Arbeitszweig: `codex/issue-924-media-isolation`.

Das Patchfile enthält sechs Dateien: die eng begrenzte Änderung in
`DeviceFileConnectionMetadata.cs`, die neue Regressionstestsuite, deren
Registrierung, die optionale Stream-Fehlerprobe der bestehenden Testfixture,
Prüfanleitung und gezielte CI. Der vollständige Arbeitszweig enthält zusätzlich
die Nachweise und den aktualisierten Arbeitsstand. Produktiv geändert wird nur
die Metadaten-Äquivalenz des bereits ausgehandelten Original-Medienlesers.

Die betroffene ursprüngliche Produktdatei ist bytegleich mit `v2.0.34`:
Git-Blob `86cd2126ffe9f1980669848efd332200f6440fbb`.

## Anwenden und prüfen

Im Repository-Stamm auf der angegebenen Ausgangsbasis:

```sh
git apply --check windows-media-grants-924.patch
git apply windows-media-grants-924.patch
dotnet restore magnolie-organizer-windows/tests/CoreTests.csproj --locked-mode
dotnet build magnolie-organizer-windows/tests/CoreTests.csproj -c Release --no-restore -p:MagnoliePrivateMediaSettings=true
dotnet run --project magnolie-organizer-windows/tests/CoreTests.csproj -c Release --no-build -- "Media grant isolation /"
```

Der Dateipfad des heruntergeladenen Patchfiles ist gegebenenfalls anzupassen.
Im benannten Arbeitszweig sind die Änderungen bereits enthalten.

`git apply --check` und tatsächliches Anwenden wurden in einer getrennten Kopie
der sechs Ausgangsdateien geprüft. Jede erzeugte Datei stimmt bytegenau mit dem
Quellkandidaten überein. [Prüfsumme und Anwendbarkeitsnachweis](patch-application.json).

Die Suite erwartet unter Linux 14 neue Gruppen, unter Windows 22. Die zusätzliche
CI führt die bestehenden ACK-/Dateirechte-/Transportgrenzen und unter Windows
Foto-/Video-Saved-Recovery aus. Der [Prüfbericht](../../pruefnachweise/windows-media-grants-924/README.md)
nennt die tatsächlich abgeschlossenen Läufe und ihre Grenzen. Das Patchfile
enthält keine Installationspakete oder Releasefreigabe.
