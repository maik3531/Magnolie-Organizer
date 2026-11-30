# SFTP-Kapazitätsprüfung – #873

## Aussage und Geltungsbereich

Kapazität wird ausschließlich durch eine Antwort auf dem authentifizierten
SFTP-Kanal für den konkret freigegebenen Pfad belegt. Ein lokales
`statvfs`, `disk_usage` oder `DriveInfo` am SSHFS-/WinFsp-Mount ist kein
solcher Beleg. SSHFS 3.7.3 erzeugt ohne ausgehandelte Kapazitätserweiterung
selbst 1.073.741.824.000 Byte Gesamt/Frei/Verfügbar. Derselbe Zahlenwert
aus einer gültigen Serverantwort bleibt dagegen zulässig.

Der Prüfer ermittelt das entfernte Dateisystem des angebotenen Pfades.
Er leitet daraus weder die physische Telefon-Gesamtgröße noch die Zuordnung
zu internem Speicher, SD-Karte, App-Daten oder einem SAF-Anbieter ab.
`storage_kind` bleibt deshalb `unknown`. Mehrere Pfade werden nicht summiert:
Sie können dasselbe Dateisystem betreffen. `f_fsid`, Pfadnamen und Anzeigenamen
ersetzen keinen authentifizierten Android-Volume-Nachweis.

Der Patch erweitert das Ergebnis des direkten Dateisystem-Öffnungsaufrufs um
`capacity`. Er verändert keine Kapazitätsanzeige von Nemo, Explorer, SSHFS oder
WinFsp. Die vorhandene Weboberfläche wertet diese neuen Felder noch nicht aus.
Eine native Anzeige benötigt einen eigenen geprüften Integrationsschritt.

## Protokoll und Zahlen

Die eigene SFTP-v3-Subsystemsitzung sendet zuerst `SSH_FXP_INIT` und wertet
`SSH_FXP_VERSION` vollständig aus. Abfragen erfolgen nur nach Aushandlung:

| Erweiterung | Voraussetzung | Rechnung / unbekannte Werte |
| --- | --- | --- |
| `statvfs@openssh.com` | Direkte Ankündigung der Version `2`; mehrere angebotene Versionen sind zulässig | `total = blocks × frsize`, `free = bfree × frsize`, `available = bavail × frsize`, `used = (blocks − bfree) × frsize`. Null freie/verfügbare Blöcke sind gültig. |
| `space-available` | Request-Name in der binären Liste `supported` oder `supported2` | Vier uint64 und ein uint32. Jedes Nullfeld bedeutet unbekannt. Positive freie Benutzerbytes werden erhalten; die gesamte Benutzerquote ist keine Datenträgergröße. |

Bei Apache MINA SSHD 2.20.1 füllt `SpaceAvailableExtensionInfo(FileStore)`
Gesamtgröße und freien Gerätespeicher; die übrigen Felder bleiben absichtlich
unbekannt. Das ergibt beispielsweise `partial`, nicht fälschlich null
verfügbare Bytes. Ein vollständig unbekannter Satz bleibt `unknown`.

`f_bsize` ist nicht die Recheneinheit. Reservierte Blöcke gehören nicht zur
Belegung: `total - available` wäre als Belegungswert falsch. Widersprüchliche
Werte und Multiplikationen oberhalb uint64 werden verworfen. Es gibt weder
eine Schätzung noch ein stilles Begrenzen ungültiger Zahlen.

Die Abfrage verwendet nur konkret angebotene Pfade unterhalb der vorhandenen
Mountwurzel. Ohne `multiPaths` darf ein konkreter einzelner `path` abgefragt
werden. Die virtuelle Wurzel `/` wird niemals ersatzweise gemessen. Doppelte
Pfade werden einmal abgefragt; Eltern, Geschwister und nicht kanonische
Pfade werden nicht substituiert. Ein Serverfehler bleibt dem betroffenen Pfad
zugeordnet. Nur `SSH_FX_OP_UNSUPPORTED` erlaubt den Wechsel zur ebenfalls
angekündigten anderen Kapazitätserweiterung für genau denselben Pfad.

## Ergebnisvertrag

`capacity` und jeder Eintrag in `capacity.paths` enthalten:

| Feld | Bedeutung |
| --- | --- |
| `state` | `known`: alle vier Größen bekannt; `partial`: nur belegte Teilwerte; `unknown`: keine verwertbaren Größen. |
| `reason` | `null` bei vollständiger Antwort; sonst ein maschinenlesbarer Grund, z. B. `extension_unsupported`, `partial_values`, `virtual_root`, `source_changed`, `timeout`, `invalid_values`, `invalid_response` oder `authenticated_transport_unavailable`. |
| `scope` | `mounted_path` für das übergeordnete Ergebnis; `advertised_path` für einen einzelnen angebotenen Pfad. |
| `path` | Exakt angefragter bzw. eingebundener Pfad. Bei Größenbegrenzung ausdrücklich `null`. |
| `source` | Die tatsächlich benutzte Erweiterung; ohne Antwortquelle `null`. |
| `total_bytes`, `free_bytes`, `available_bytes`, `used_bytes` | Exakte nichtnegative Dezimalstrings oder `null`; keine JSON-Fließkommazahlen und kein Ersatz durch `0`. |
| `storage_kind` | Derzeit immer `unknown`; keine erfundene physische Zuordnung. |
| `paths` | Nur im übergeordneten Ergebnis: getrennte Ergebnisse der angebotenen Pfade. |

Bei einer virtuellen Mountwurzel bleibt das übergeordnete Ergebnis
`unknown / virtual_root`, auch wenn konkrete Unterpfade gültige Einzelwerte
liefern. Ein globaler Protokollfehler, Quellenwechsel oder Zeitablauf verwirft
alle bereits gelesenen Teilwerte dieses Laufs. Ein neuer Öffnungsaufruf misst
neu; es gibt keinen persistenten oder über einen Fehlversuch geretteten Cache.

Die vollständige Kapazitätsantwort hat ein Budget von 32.768 JSON-Bytes.
Damit bleibt die bisherige 64-KiB-IPC-Grenze unangetastet. Bei Überschreitung
wird das gesamte Kapazitätsergebnis zu `unknown / result_too_large`,
`path: null`, `paths: []`; `omitted_paths` nennt die Zahl ausgelassener
Pfadergebnisse. Der erfolgreiche Dateisystem-Öffnungsaufruf bleibt erfolgreich.

## Bindung und Laufzeit

Linux kann einen zusätzlichen SFTP-Subsystemkanal auf dem bereits
hostkey-geprüften SSH-Master des eigenen Mounts öffnen. Ein eigener privater
`ControlPath`, `ControlMaster=auto` und `ControlPersist=no` werden nur ergänzt,
wenn ein lokaler Unix-Socket vorab tatsächlich angelegt werden konnte und die
Pfadlänge geeignet ist. Bei fehlendem Werkzeug oder gesperrtem Socket bleibt
der bisherige Mountaufruf erhalten; Kapazität ist unbekannt.

Der zusätzliche Kanal benutzt keine Zugangsdaten. Ohne den vorhandenen Master
verhindern `ProxyCommand=false`, deaktivierte Authentifizierung und eine leere
SSH-Konfiguration den Rückfall auf eine neue Verbindung. Pfad, Port, Benutzer,
geprüfter Hostkey und ursprüngliche Sitzung bleiben an denselben Mount
gebunden. Während des Lesens werden Freigabe, Prozess, eigenes Verzeichnis,
Kernel-Mount-ID und Socket-Identität erneut geprüft. Die Abfrage pollt kein
entferntes `lstat`/`ismount`; sie verwendet die vorhandene nicht synchronisierende
Kernel-Identitätsabfrage. Nur der eigene zusätzliche Prozess wird beendet.

Maximal 64 unterschiedliche Pfade, 128 Erweiterungseinträge und 65.536 Byte
pro SFTP-Paket sind zugelassen. Die produktive I/O-Abfrage erhält ein globales
Fünfsekundenlimit und kurze Widerrufsprüfungen. Prozessbereinigung ist separat
begrenzt. Unbegrenzte Fremdstreams gehören nicht zum Linux-Transportadapter.
Servermeldungen, Passwörter und lokale Control-Pfade werden nicht als
Kapazitätsdiagnose ausgegeben.

Windows enthält denselben ausgeführten Protokollkern, aber noch keinen nativ
belegten zusätzlichen authentifizierten SFTP-Kanal. Der vorhandene Mount und
seine Argumente bleiben unverändert. `CapacityAsync` liefert deshalb
`unknown / authenticated_transport_unavailable`. Ein unbekanntes Ergebnis
führt keine zusätzliche WinFsp-Dateisystemabfrage aus. Ein künftiger positiver
Windows-Abfrageweg muss die native Handle-Identität vor und nach dem Austausch
prüfen. Gewöhnliches OpenSSH-Multiplexing darf wegen der dokumentierten
Cygwin-Descriptor-Passing-Grenze nicht ungeprüft übernommen werden.

## Primärquellen

- [SSHFS 3.7.3, `sshfs.c`](https://github.com/libfuse/sshfs/blob/sshfs-3.7.3/sshfs.c): Aushandlung, `sshfs_statfs`, Ersatzwerte und unterstützte SSH-Optionen; geprüfter Blob `5513266de7e758390e095158a546c34a894dfe52`.
- [OpenSSH PROTOCOL §§4.2/4.4](https://github.com/openssh/openssh-portable/blob/master/PROTOCOL): Erweiterungsversionen und elf uint64 der `statvfs`-Antwort.
- [SFTP-Entwurf 09 §9.2](https://www.ietf.org/archive/id/draft-ietf-secsh-filexfer-09.txt): `space-available`, Nullwert- und Quotensemantik. Dies ist ein historischer Protokollentwurf, kein behaupteter aktueller RFC.
- [SFTP-Entwurf 13 §5.4](https://www.ietf.org/archive/id/draft-ietf-secsh-filexfer-13.txt): binäre `supported2`-Struktur.
- [MINA SSHD 2.20.1, SpaceAvailableExtensionInfo](https://github.com/apache/mina-sshd/blob/sshd-2.20.1/sshd-sftp/src/main/java/org/apache/sshd/sftp/common/extensions/SpaceAvailableExtensionInfo.java): tatsächlich befüllte Dateisystemfelder; Blob `ef79e2921e4c145e0a206ec29e177766c3910e52`.
- [KDE-SAF-Provider](https://github.com/KDE/kdeconnect-android/blob/master/src/main/java/org/kde/kdeconnect/plugins/sftp/saf/SafFileSystemProvider.kt): `getFileStore` liefert im untersuchten Quellstand `null`; dies ist kein Nachweis für ein konkretes Telefon oder eine installierte KDE-Version.
- [Cygwin-Maintainerauskunft vom 28.03.2025](https://sourceware.org/pipermail/cygwin/2025-March/257745.html): fehlendes Descriptor-Passing beim gewöhnlichen SSH-Multiplexing. Die konkrete installierte Windows-Version bleibt separat zu prüfen.

## Verbleibende Abnahmen in #873

1. Vollständigen Linux-Multiplex-Test und echten FUSE-Mount in einer Umgebung
   mit erlaubten Unix-Sockets ausführen; Start, Wiederverwendung und Aushängen
   müssen neben der Abfrage weiterhin funktionieren.
2. Ein echtes Android-Gerät mit konkreter KDE-Version prüfen: angebotene
   Pfade, Erweiterungen, Antwortwerte, SAF und gegebenenfalls SD-Karte.
3. Den Windows-Transport mit vorhandener Hostkey- und Freigabebindung nativ
   nachweisen; anschließend denselben Protokollkern anbinden.
4. Die tatsächliche Nemo-/Explorer-Anzeige gesondert integrieren und prüfen.
   Der Prüfer überschreibt die vom Mounttreiber gemeldeten Ersatzwerte nicht.

Die gemeinsamen künstlichen Wire-Daten liegen in
`kde-sftp-capacity-v1-vectors.json`; sie sind ausdrücklich kein Gerätebeleg.
