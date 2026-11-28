# #395: native Laufzeitvorprüfung – blockiert

Quellbasis: `71f526dcbaafd43bb9752f820bc8f2dcf83a44bd`. Es wurden keine Produktdateien verändert.

31 Pakete aus den signaturgeprüften offiziellen Debian-13-Quellen `trixie/main` und `trixie-security/main` wurden ausschließlich in ein eigenes Testverzeichnis entpackt. Keine systemweite Paketinstallation. Die Paketnamen, Versionen und SHA-256 stehen in `package-manifest.json`; Debian-Binärpakete gehören nicht in den Reviewzweig.

Tatsächlich geprüfte Importe: Python 3.13.5, GTK 3.24.49, WebKitGTK 2.54.3 und AyatanaAppIndicator3 0.1 sowie OpenSSL, phonenumbers, qrcode, zeroconf, enchant, cairo, gi, PIL und cryptography. Versionsfunktionen der nativen GTK-/WebKit-Bibliotheken wurden aufgerufen. Dies ist kein gestarteter WebView-/Produktnachweis.

Der private native Display-Vorlauf scheiterte vor der WebView-Erzeugung an D-Bus: `Failed to open socket: Operation not permitted`. Eine eng begrenzte unabhängige Diagnose bestätigt, dass schon das Erzeugen des regulären lokalen Unix-Sockets verweigert wird, noch vor einem möglichen Dateipfad-Bind:

```sh
/usr/bin/python3 -c 'import socket; socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)'
```

Ergebnis: `PermissionError: [Errno 1] Operation not permitted`. Damit fehlt die für den normalen nativen D-Bus-/GUI-/WebKit-Betrieb erforderliche IPC-Möglichkeit. Es wurde keine Sandbox deaktiviert, keine Netzfreigabe erweitert und kein anderer Ausführungskanal zur Umgehung verwendet. Weitere native Startversuche wurden beendet.

**native_start=false; duration_seconds=0; sample_count=0.** Es wurde kein Magnolie-Produktpilot und kein 30-Tage-Lauf gestartet. Alle hierfür gestarteten Ausführungssitzungen sind beendet; die Abschlusskontrolle beobachtete keine verbliebenen eigenen Xvfb-/D-Bus-/bubblewrap-Prüfprozesse.

Für die tatsächliche Abnahme wird ein separat verfügbarer, autorisierter, dauerhaft laufender nativer Linux-Testhost benötigt, der reguläre Unix-IPC erlaubt. Der bereitgestellte rootlose Wrapper ist in dieser Umgebung nur bis zum Import geprüft; seine komplette GUI-Ausführung ist ausdrücklich nicht als bestanden anzusehen. Auch ein späterer Start in einer geeigneten Umgebung ist erst nach eigenem Laufnachweis ein Ergebnis.
