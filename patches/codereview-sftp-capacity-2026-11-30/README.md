# #873 – Quellpatch für die SFTP-Kapazitätsprüfung

**Stand: 30.11.2026. Patchvorschlag für Codex; kein Merge in `main`, keine Paketfreigabe.**

Basis: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`. Arbeitszweig: `review/873-capacity-20261130`.

- [Übernehmbarer Quellpatch](capacity-873.patch)
- [Maschinenlesbarer Prüfbericht mit Quellhashes](results.json)
- [Protokollvertrag, Datenmodell, Primärquellen und Abnahmegrenzen](../../contracts/kde-sftp-capacity.md)
- [Gemeinsame Python-/C#-Wire-Vektoren](../../contracts/kde-sftp-capacity-v1-vectors.json)

Patch-SHA256: `597932625a02f01e87914b2a10d06deb772b358dbca16246618781993dc8a490`

Patchgröße: 234657 Byte; 23 Quell-, Test- und Dokumentationsdateien.

## Was dieser Patch leistet

Der direkte Dateisystem-Öffnungsaufruf liefert ein zusätzliches `capacity`-Objekt.
Der Prüfer unterscheidet echte, pfadgebundene SFTP-Antworten von fehlender,
unvollständiger oder ungültiger Kapazitätsauskunft. Er verwendet keinen lokalen
SSHFS-/WinFsp-Kapazitätswert als Telefonmessung. Der bekannte Ersatzwert von
1.000 GiB wird daher nicht versehentlich als belegte Telefonkapazität übernommen.
Ein identischer Zahlenwert aus einer gültigen Remoteantwort bleibt zulässig.

Implementiert sind `statvfs@openssh.com` Version 2 und die MINA-relevante
Erweiterung `space-available` aus `supported`/`supported2`. Die Rechnung verwendet
`f_frsize`. Belegt, frei und für den Benutzer verfügbar bleiben getrennt;
reservierte Blöcke werden nicht zu Belegung erklärt. Die Nullwertsemantik der
beiden Protokolle bleibt verschieden. Bytewerte werden verlustfrei als
Dezimalstrings übertragen.

Nur konkret freigegebene Pfade werden abgefragt. Die virtuelle Gesamtwurzel
bleibt unbekannt; mehrere Pfade ergeben keine erfundene Telefongesamtgröße.
App-Daten, SAF, interner Speicher und SD-Karte werden nicht anhand von Namen
oder `f_fsid` geraten. Die physische Volume-Zuordnung bleibt getrennt offen.

Linux öffnet die optionale Abfrage auf dem privaten, bereits authentifizierten
SSH-Master des eigenen Mounts. Sie benötigt weder Passwort noch neuen Login.
Ein fehlender Master darf keine Ersatzverbindung erzeugen. Prozess, Freigabe,
Mount und Socket werden vor/während/nach der Prüfung gebunden gehalten. Ein
neuer Öffnungsaufruf misst frisch; alte Werte überleben keinen Fehlversuch.

Windows enthält denselben getesteten Protokollkern. Der produktive Browser
meldet bis zum sicheren nativen Transportnachweis ausdrücklich unbekannte
Kapazität. Seine bestehenden SSHFS-Win-Argumente bleiben unverändert. Ein
unbekanntes Ergebnis verursacht keine zusätzliche WinFsp-Dateisystemabfrage.

**Dieser Patch korrigiert noch keine native Kapazitätsanzeige in Nemo oder
Explorer.** Er überschreibt auch keine Ersatzwerte des Mounttreibers. Die
bestehende Weboberfläche wertet das neue `capacity`-Objekt noch nicht aus.
Diese Begrenzung ist Teil des Übergabevertrags, kein abgeschlossener Gerätebeleg.

## Geprüft

| Prüfung | Ergebnis und Aussage |
| --- | --- |
| Python-Produkt-, Bindungs-, Altregressions- und Paketlistenprüfungen | **91 bestanden**, zusätzlich **36 Unterfälle**; 2 Umgebungsskips und 1 ausdrücklich ausgeklammerter bestehender Unix-IPC-Fall. |
| C#-Kapazitätsprüfer | **71/71 Fälle**: 50 eigene Fälle plus 21 gemeinsame Wire-Vektoren. Echte Produktdateien kompiliert und ausgeführt. |
| Vollständiges `CoreTests.csproj` | **Bau bestanden, 0 Warnungen, 0 Fehler**, .NET SDK 8.0.428. |
| Bestehende KDE-Dateisystemgruppe | **1/1 bestanden**, einschließlich echter lokaler TLS-Verbindung, Quellbindung und der neuen unbekannten Kapazitätsantwort. |
| Neue Kapazitätsgruppe im regulären CoreTests-Läufer | **1/1 bestanden**, einschließlich des tatsächlich abgelaufenen Zeitlimits. |
| Gemeinsame Wire-Daten | Python und C# stimmen für **21 Datensätze** sowohl im vollständigen JSON als auch in den exakten gesendeten Request-Bytes mit dem gemeinsamen Soll überein. |
| Linux-Paketlisten | Debian, RPM, AppImage und Flatpak nehmen den neuen Produkt-Helfer auf; beide Feature-Konfigurationen bestanden. |
| Patch-Übernahme | `git apply --check` auf der Basis und Rückprüfung; angewendeter Indexbaum bytegenau gleich dem geprüften Quellbaum. Rückwärtsanwendung ergibt wieder den Basisbaum. |

Die echten lokalen OpenSSH/SFTP-Prüfungen verwenden einen ausschließlich an
Loopback gebundenen Paramiko-Testserver mit frisch erzeugten Schlüsseln und
künstlichen Speicherantworten. Nachgewiesen sind insbesondere falscher Hostkey
vor jeder Authentifizierung, getrennte Pfade, exakte Bytes, fehlende Erweiterung
ohne Kapazitätsrequest, MINA-Teilwerte, Zeitlimit und Quellenwechsel. **Das sind
Transportprüfungen mit Testdaten, keine Telefonmessungen.**

Während des unabhängigen Reviews wurden außerdem konkrete Fehlerfälle beseitigt:

- Große gültige Pfadlisten konnten die vorhandene 64-KiB-IPC-Antwortgrenze
  überschreiten. Das Kapazitätsergebnis hat jetzt ein eigenes 32-KiB-Budget;
  eine Überschreitung liefert eine kleine unbekannte Antwort mit `omitted_paths`.
- Wiederholtes `ismount/lstat` im Abfragepoll konnte das Zeitlimit durch einen
  entfernten FUSE-Zugriff unterlaufen. Die Abfrage nutzt jetzt die vorhandene
  nicht synchronisierende Kernel-Mount-ID.
- Widerruf während einer „nicht unterstützt“-Antwort verhindert auch den
  anschließenden Ausweichrequest in C#.
- Ungültige UTF-16-Pfade, uint64-Überläufe, Prozessende während der Bereinigung
  und veraltete Werte beim Wiederöffnen sind abgefangen und geprüft.

## Ehrlich abgegrenzte Umgebungsgrenzen

Diese Ausführungsumgebung verweigert Unix-Sockets mit
`Operation not permitted`. Deshalb wurden **genau zwei native
ControlMaster-Prüfungen übersprungen**. Der vollständige Test bleibt im Patch
und läuft auf einer geeigneten Linux-Umgebung. Es wurde keine Sperre umgangen.

Ein bereits vorhandener Linux-IPC-Test benötigt ebenfalls einen Unix-Socket.
Sein erster unveränderter Lauf scheiterte hier beim Socket-Anlegen; nur diese
Parametrisierung wurde im abschließenden Lauf ausgeklammert. Die reine
direkte Backend-Variante und die Größenprüfung am tatsächlichen IPC-Serializer
wurden ausgeführt. Die bestehenden Tests wurden dafür nicht verändert.

Kein `/dev/fuse`, kein Telefon und kein nativer Windows-Desktop standen für
neue Abnahmen zur Verfügung. Offen bleiben daher der vollständige Abfrageweg
am echten FUSE-Mount, konkrete Android-/SAF-/SD-Werte, ein sicherer nativer
Windows-Kanal und die tatsächliche Nemo-/Explorer-Anzeige. Cygwin-Multiplexing
wurde nicht als funktionierend vorausgesetzt; die Primärquellen und die
Anforderung an einen künftigen Windows-Kanal stehen im Protokollvertrag.

## Übernahme durch Codex

Vor der Übernahme aktuelle Issue-Kommentare, Bearbeitungsvermerke,
`ARBEITSSTAND.md` und die entfernte Standardbasis prüfen. Der bisherige
Metadatenpatch sowie die übernommenen Nemo-/Windows-Identitätsänderungen sind
bereits in `8b319a8fa90a59f3124554b5275a3b340b1cdc62` enthalten und dürfen nicht nochmals eingespielt werden.

Der Einzelpatch enthält nur die 23 Produkt-, Test- und Vertragsänderungen,
nicht diese Ablage oder ihre Ergebnisprotokolle. In einer sauberen Arbeitskopie
auf der angegebenen Basis:

```bash
git apply --check /pfad/zur/capacity-873.patch
git apply /pfad/zur/capacity-873.patch
```

Bei fortgeschrittener Basis zuerst Konflikte und inzwischen vorhandene Lösungen
prüfen; keine forcierte Übernahme. Der alternative vollständige Quellstand liegt
im benannten Reviewzweig. Die folgenden Prüfungen verwenden diese Produktdateien.

### Python

Testabhängigkeiten des ausgeführten Laufs: Python 3.12.14, pytest 9.2.0,
Paramiko 5.1.0, cryptography 50.0.2. Paramiko ist ausschließlich eine
Testabhängigkeit und wird nicht dem Produkt hinzugefügt.

```bash
python -m pytest -q \
  magnolie-organizer/pruefungen/test_kde_capacity_fixture.py \
  magnolie-organizer/pruefungen/test_kde_capacity_protocol.py \
  magnolie-organizer/pruefungen/test_kde_capacity_native.py \
  magnolie-organizer/pruefungen/test_kde_filesystem_capacity_binding.py \
  magnolie-organizer/pruefungen/test_kde_filesystem.py \
  magnolie-organizer/pruefungen/test_kde_filesystem_mount_label.py \
  magnolie-organizer/pruefungen/test_kde_filesystem_storage_paths.py \
  magnolie-organizer/pruefungen/test_feature_packaging.py::test_all_four_explicit_runtime_lists_match_current_source
```

Auf einem normalen Linux-Prüfhost alle Fälle ausführen. Ausschließlich zur
Reproduktion der hier dokumentierten Unix-Socket-Sperre wurde an obigen Befehl
angehängt:

```text
--deselect=magnolie-organizer/pruefungen/test_kde_filesystem.py::test_explicit_encrypted_request_and_source_bound_reply_over_private_ipc[True]
```

### C#

```bash
dotnet run --project magnolie-organizer-windows/tests/kde-capacity-probe/KdeCapacityProbe.csproj -c Release
dotnet build magnolie-organizer-windows/tests/CoreTests.csproj -c Release
dotnet magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll 'KDE filesystem'
dotnet magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll 'KDE SFTP capacity'
```

Der kleine Prüfläufer verknüpft die tatsächlichen Produktdateien und benötigt
keine zusätzlichen NuGet-Pakete. Die beiden regulären Testgruppen sind ebenfalls
im bestehenden CoreTests-Projekt eingetragen. Die Ausführung dieser C#-Prüfungen
unter Linux ersetzt keine native Windows-/WinFsp-Abnahme.

## Nächster Arbeitsstand

Der Kapazitätsprüfer ist als Quellpatch prüfbar und reproduzierbar hinterlegt.
#873 bleibt für die genannten nativen Transport-, Volume- und Anzeigeschritte
offen. Vor einer Paketfreigabe sind sie entsprechend ihrem tatsächlichen Umfang
zu erledigen; die vorhandene Anzeige darf bis dahin keine ungeprüften Werte als
Telefonkapazität darstellen.
