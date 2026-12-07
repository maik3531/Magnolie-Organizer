# #721 — Anschluss an den vorhandenen privaten Mac-Paketweg

`private-transfer-sdk.patch` ergänzt den bestehenden Transferzweig
`work/810-macos-private-transfer` auf der geprüften Basis
`b1e0b98f57ab96248fe4bc85d49b832c046c6c42`. Er betrifft ausschließlich
`.github/scripts/private-macos-package.sh` und
`.github/workflows/ports-2.0.30.yml` dieses Zweigs.

## Voraussetzungen

Das übertragene **Produktquellarchiv muss zusätzlich den Hauptpatch zu #721
enthalten**, insbesondere `tools/prepare_airplay_sdk.py`, die aktualisierte
Paketprüfung und den SDK-Anschluss in `tools/build_dev.py`. Der Transferpatch
allein ergänzt diese Produktdateien nicht.

Für jede Architektur muss ein vollständiges vorbereitetes SDK-Archiv mit
`sdk.json`, Bibliotheken, Headern, Plugins, zugehörigen Quellen und Lizenztexten
vorliegen. Sein tatsächlicher SHA-256 wird als Repository- oder bestehende
Environment-Variable hinterlegt:

| Architektur | Variable |
| --- | --- |
| Apple Silicon (`arm64`) | `MACOS_AIRPLAY_SDK_ARM64_SHA256` |
| Intel (`x86_64`) | `MACOS_AIRPLAY_SDK_X86_64_SHA256` |

Die Auswahl verwendet den passenden Variablennamen direkt. Ein leerer ARM-Wert
fällt nicht auf den Intel-Wert zurück. Leere oder ungültige Werte blockieren
Fetch und Bau vor Downloads bzw. Bauänderungen.

Das Archiv wird über den **unveränderten bestehenden privaten Registrykanal**
abgerufen. Sein relativer Paketpfad ist
`macos-airplay-sdk/<SHA-256>/<Architektur>.tar.xz`.
Der vorhandene `registry()`-Aufruf und die bestehenden Zugangsdaten bleiben
zuständig. Dieser Patch erstellt keine neue Registry, keine Secrets, Runner,
Trigger oder Berechtigungen und ändert die Parallelität nicht.

## Ablauf

Der Treiber lädt das zur Architektur und Prüfsumme gehörende SDK und vergleicht
die tatsächlichen Bytes vor dem Bau mit SHA-256. Im Bauabschnitt ruft er den
Produktprüfer mit `stage --archive … --sha256 … --output … --architecture …`
auf. Das entstandene `sdk-stage.json` geht als `airplay-sdk-stage.json` in den
vorhandenen privaten Belegsatz. `build_dev.py` erhält anschließend ausdrücklich
`--airplay-sdk` mit diesem geprüften SDK-Verzeichnis.

Falls die Bauwerkzeuge fehlen, ergänzt der vorhandene Homebrew-Schritt CMake
und `pkgconf` für `pkg-config`. Die Empfangsbibliotheken stammen vollständig
aus dem gebundenen SDK. Die bisherigen DMG-Prüfungen laufen unverändert weiter.
Der abschließende Transfer kann weiterhin Fehlerbelege zurückgeben, auch wenn
die SDK-Eingabe ungültig war; deshalb liegt die neue SHA-Prüfung ausschließlich
in Fetch und Bau.

## Anwenden und prüfen

In einem sauberen Checkout der genannten Transferbasis:

```sh
test "$(git rev-parse HEAD)" = b1e0b98f57ab96248fe4bc85d49b832c046c6c42
test -z "$(git status --porcelain=v1)"
git apply --check /absoluter/pfad/private-transfer-sdk.patch
git apply /absoluter/pfad/private-transfer-sdk.patch
bash -n .github/scripts/private-macos-package.sh
```

Ist der Zweig inzwischen weitergelaufen, muss sein aktueller Stand abgeglichen
und erhalten werden. Der historische Lauf `47492485294` war auf einer älteren
Basis; er ist kein Prüfbeleg für diesen Anschluss.

Tatsächlich geprüft am 7. Dezember 2026:

- Beide Ausgangsdateien gegen die Git-Blobs und Dateimodi der angegebenen Basis
  geprüft (`bdbbd324e56865416728b8ac263758cb9091776c` bzw.
  `741ea65678347efde1a966e139e0cfca743f5ac4`, jeweils `100644`).
- `git apply --check`, Anwendung und bytegleicher Rückvergleich der beiden
  Ergebnisdateien in einem isolierten Prüfcheckout bestanden.
- `bash -n` bestanden.
- Fehlende und ungültige SDK-Prüfsummen wurden vor dem Download abgewiesen.
- Ein lokal simulierter Download mit falschen SDK-Bytes scheiterte an der echten
  SHA-256-Prüfung. Der verlangte Registry-Unterpfad enthielt exakt den Digest
  und die Zielarchitektur; kein Paketerfolgsmarker wurde angelegt.
- Der Transfer ohne vorhandene Belege blieb bei ungültiger SDK-Eingabe nutzbar.

Die Ablaufprüfungen liefen unter Linux mit lokal ersetztem Netzwerktransport
und simulierten Mac-/Git-Metadaten. Kein privater Download, nativer Mac-Bau,
SDK-Erzeugung, Workflowstart oder iPhone-Test wurde damit ausgeführt. Die
vollständigen SDK-Archive müssen real erstellt und auf beiden Architekturen
abgenommen werden, bevor der Paketweg erfolgreich durchlaufen kann.
