# Aktueller Arbeitsstand

## Einzeldatei vom Desktop an Notes (#1411)

[Korrekturpatch](patches/1411/magnolie-1411-android.patch) auf `ff0e0eb622c9236e580f2804b07b19f26b386679` und [Nachweise](pruefnachweise/1411/android-und-desktop.md). [Getesteter Notes-Stand](https://github.com/maik3531/Magnolie-Organizer/commit/a4c1cc6d39b28c38f106a0bf219ce91bb53cd5e5) mit 36 Android-Tests, 10 Linux-Regressionen, Protokollabgleich auf Linux und Windows sowie Datentest über getrennte Testprozesse mit jeweils 65.540 Byte. Die [Patchprüfung](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53118448639/job/164488001587) bestätigt denselben Notes-Quellbaum. Der frühere Diagnosebefund unten beschreibt die Ausgangsbasis.

Installierte Pakete 2.0.34 zeigten beim Dateiaufruf unter Linux eine unbekannte Option und unter Windows die Einrichtung. Weiter offen sind der tatsächliche Dateimanager-Einstieg, die vom Album unabhängige Aushandlung der Dateifreigabe und die Abnahme mit regulären Programmen, Einzelkopplung, Android-Zielwahl und Rücklesen am Gerät. Keine Freigabe und keine Übernahme nach main.

## Notes – Diagnose des Einzeldateiangebots (#1411)

Auf diesem Prüfzweig bestätigt der [Actions-Lauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/53115088900/job/164477432705)
für den [Testcommit](https://github.com/maik3531/Magnolie-Organizer/commit/7f5d2feb3bfdda3ad9b77b7f4c77d32cc40ef329)
die Antwort `rejected / unsupported` auf `file_transfer.offer` beim ersten
Versuch und bei der Wiederholung derselben Nachricht. Robolectric API 35
mit verschlüsselter lokaler TCP-Testverbindung, 1 Android-Test und 10
Linux-Protokolltests bestanden. [Testpatch](patches/1411/magnolie-1411-diagnose.patch)
und [Prüfprotokoll](pruefnachweise/1411/notes-diagnose.txt) liegen auf diesem Zweig.

Offen bleibt die Zuordnung zum tatsächlichen Dateimanager-Aufruf. Dort
Nachrichtentyp und Antwortzuordnung vor der Zeitüberschreitung prüfen.
Keine Abnahme mit installiertem Programm, realem Telefon oder Explorer.
Keine Änderung am Produkt oder an seiner Freigabe.

## Windows-Installer: externes NSIS-Verzeichnis prüfen (#113)

Die Paketvorprüfung folgt beim Auflösen von `makensis` jetzt der Reihenfolge
von `Build.ps1` und prüft `Include/MUI2.nsh` im konfigurierten `NSISDIR`.
Zuvor meldete sie trotz vollständiger Werkzeuge zwei Fehler, sobald der
alte temporäre Installationspfad fehlte. 18 Prüfungen bestanden; der
Abgleich mit der Bauumgebung beseitigte genau diese beiden Fehlmeldungen.
Das ist kein Bau- oder Startnachweis des Installers.

## Linux-Paketprüfung für den Gesamtkandidaten (#113)

Die Vorprüfung vergleicht DEB, RPM, AppImage und Flatpak jetzt mit der
Standardauswahl des Paketbaus. Bisher wurden bewusst optionale Module
als fehlend gemeldet. Die vier Listen stimmen mit der vorgesehenen
Auswahl überein. Fehlende Pflichtmodule und unerwartete Zusätze sperren
weiterhin. 13 gezielte Tests bestanden. Keine Änderung der Paketinhalte;
Bau, Installation und Startprüfung bleiben getrennte Schritte.

## Release-Prüfung: veröffentlichte Ausgangsversion (#711)

Die CI prüft die beiden echten Kopien der veröffentlichten `update.xml`
gemeinsam mit Versionsbindung, SHA-256 und öffentlicher Signatur. Die
bisherigen Pakettests erzeugen ihre beiden Kopien aus derselben Datei und
können deshalb eine Abweichung im Repository nicht erkennen.

Ausgangspunkt ist die bereits veröffentlichte 2.0.34, kein neues Angebot.
Der gemeinsame Feed muss auch für ältere Installationen lesbar bleiben.
Der Registry-Übergang und die native Update-Abnahme sind weiter offen.

## Windows: Bridge schon bei der Laufzeitwahl einbeziehen (#272)

Bei der Suche nach einem passenden Thunderbird zählen jetzt neben Profil,
TbSync und EAS auch Mindestversion und optionale Obergrenze der mitgelieferten
Bridge. Fehlt ihr Manifest oder gibt es keine gemeinsame Version, startet
kein Reparaturdownload. Die Prüfung vor der Änderung des Profils bleibt
erhalten. Eine lokal passende Installation hat weiterhin Vorrang.

Windows-CI: 48 Eingabeprüfungen einschließlich 14 neuer synthetischer
Bridge-Fälle bestanden. Kein Nachweis eines laufenden Providers oder
der automatischen gemeinsamen Übernahme einer neuen Version.

## Windows: Anbieterbereitschaft nach dem Start prüfen (#272)

Die isolierte Abnahme verlangt beim ersten Start und nach dem Warmstart
die positive Rückmeldung des verwalteten Helfers und seines Anbieters.
Eine passende Protokollnummer allein belegt nicht, dass der Anbieter bei
der anschließenden Statusabfrage noch verbunden ist.

Windows-CI: zwei gültige und 25 fehlende, falsch typisierte oder negative
Antwortkombinationen synthetisch geprüft. Der tatsächliche Versionswechsel
mit laufendem Anbieter ist damit noch nicht nachgewiesen.

## macOS: manuelle und automatische Feldabgleiche getrennt freigeben (#786)

Die Automatik für Kalender, Kontakte und Erinnerungen ist eine eigene,
anfangs abgewählte Option im nativen Dialog. Alte Freigaben bleiben manuell.
Ein leerer Erststart legt kein Kontojournal an. Automatische Läufe verwenden
nur die freigegebenen Quellen des geöffneten, entsperrten Buchs. Vor einer
verzögerten Speicherung prüft der Host die Transaktion und die Freigabe erneut.

Die gesonderte Auswahl für den Widerruf funktioniert auch ohne verfügbare
Quelle. Sie ist an das aktuelle Buch gebunden und startet keinen Abgleich.
Neun UI-Szenarien prüfen abgelehnten Zugriff, fehlende Quellen und
Anbieterfehler. Sechs native Journaltests prüfen unter anderem die Trennung
zweier Bücher mit derselben Quellkennung und den Erhalt ungeklärter Vorgänge.

Geprüft mit künstlichen Daten: 19 Journal- und fünf Speicherprüfungen auf
Intel, je drei AppKit-Dialogentscheidungen in 20 Sprachen einschließlich
des Hinweises auf gleichzeitiges Löschen in EventKit sowie zwei identische
UI-Projektionen auf Linux. Der ARM64-Bau wurde auf Intel verlinkt, nicht
auf Apple Silicon ausgeführt. Die installierte Prüfung mit freigegebenen
Testkonten, Systemrechten und unabhängiger Rücklesung steht aus. Kein
Hintergrunddienst, kein Rückabgleich mit Apple Notizen und keine Paketfreigabe.

## Windows: identische Konto-Bauquellen beim Checkout (#272)

Git liefert die vier Adapter- und vier Thunderbird-Bridge-Dateien auch auf
Windows mit LF aus. Vor dem Paketbau vergleicht die Windows-CI die echten
Dateibytes mit dem jeweiligen Git-Objekt. Der Baubericht und die Prüfung
der vollständigen XPI-Prüfsummen bleiben unverändert.

Ein isolierter Git-Checkout mit automatischer CRLF-Umsetzung reproduzierte
beide abweichenden Windows-Prüfsummen. Mit den acht Regeln lieferten beide
Checkout-Modi wieder identische Erweiterungen. Die Prüfung lehnte eine
nachträgliche CRLF-Umsetzung jeder der acht Dateien einzeln ab. Kein
Nachweis für ein installiertes Update oder einen Anbieterstart.

## Windows: Start und Beenden des Kontohelfers koordinieren (#272)

Beim Beenden werden laufende und bereits wartende Starts abgebrochen.
Während der Bereinigung wird kein weiterer Start zugelassen. Erst nach
Freigabe durch den bisherigen Besitzer darf der Stop auf dessen Prozess
zugreifen. Ein regulärer Zwischenstopp erlaubt einen neuen Start; beim
Programmende oder nach Überschreiten der Gesamtfrist bleibt der Zugang
geschlossen. Die Prüfung von Profil und Prozess vor dem Herunterfahren
bleibt erhalten.

Windows-CI: Anwendung und Testprojekt kompiliert, Testgruppe für isolierte
Kontoprofile einschließlich konkurrierender Starts, Abbruch, Wiederstart,
Zeitgrenze und fehlerhafter Abbruchrückmeldung bestanden. Kein Nachweis
für die Bereitschaft des echten Anbieters nach einem Versionswechsel.

## Windows: Thunderbird-Bridge im Baubericht prüfen (#272)

Der Windows-Paketbau vergleicht die vier ausgelieferten Bridge-Dateien
vor der Vorbereitung der Konto-Laufzeit mit der Bauquelle. Auch bei
unveränderter Versionsangabe dürfen sich die Inhalte nicht unterscheiden.
Vor Ausgabe des Bauberichts prüft er den Paketstand erneut. Der Bericht
enthält Version, Kompatibilitätsangaben, Größen und SHA-256-Werte.
Weder runtime.json noch das Updateformat oder Kontoprofile ändern sich.

Je 73 Werkzeugprüfungen unter Windows und Ubuntu bestanden, darunter
19 Bridge-Fälle. Der PowerShell-Aufruf wurde geparst, nicht ausgeführt.
Kein Nachweis einer erfolgreichen Aktualisierung oder Anbieterbereitschaft.

## Notes: Beim Warten auf WLAN leere Wecker nicht ständig abbestellen

Wartet die optionale Zeiterfassung auf WLAN, wurden bei jedem Minutentakt
und Scanereignis selbst ohne laufenden Eintrag beide Alarme storniert.
Nach erfolgreicher Stornierung überspringt derselbe Dienstauftrag das
bei unverändertem Leerstand für höchstens fünf Minuten. Eine anderweitige
Weckerplanung, ein neuer Auftrag, ein Fehler oder eine Abweichung zwischen
Uhrzeit und Laufzeit erzwingt die erneute Prüfung. Laufende Zeiten, aktive
Wecker, Benachrichtigungen und die WLAN-Erkennung bleiben unverändert.

14 Gradle-Tests bestanden, einschließlich simulierter Android-Wecker für
Pause und Feierabend nach einer zwischenzeitlichen Wiederherstellung.
Keine Messung der tatsächlichen Akkulaufzeit.

## Android-Tablet: Lesezugriff für Kalender und Kontakte (#791)

Fehlt der Lesezugriff, erklärt die jeweilige Zeile in allen 20 Sprachen,
wie man ihn über „Zugriff erlauben“ anfordert und was zu tun ist, wenn
Android nach einer Ablehnung nicht erneut fragt. Der Hinweis ist der
Schaltfläche zugeordnet. Ein nicht erreichbarer Anbieter wird weiterhin
als nicht verfügbar gemeldet. Keine neue Berechtigung, automatische
Anfrage, Einstellungsöffnung oder Speicherung.

Öffentliche Webprojektion: 67 Prüfungen mit simulierten Quellen und
Speicherantworten bestanden, darunter sieben neue Zustandsprüfungen.
Keine Abnahme des Android-Systemdialogs oder eines installierten Pakets.

## Notes: WLAN für die Automatik erst bei Fälligkeit abfragen

Der Empfangsdienst bearbeitet das Postfach weiterhin alle 30 Sekunden.
Für die automatische Synchronisation fragt er Android erst nach dem WLAN,
wenn die Automatik aktiv, der Dienst gestartet, das Sechs-Stunden-Intervall
abgelaufen und ein bestätigter, vertrauter Partner sowie die LAN-Freigabe
vorhanden sind. Vor dem Start werden Zustand und Freigaben erneut geprüft.

13 Tests bestanden, darunter 720 Takte vor der Fälligkeit ohne WLAN-Abfrage
für die Automatik, Dienststopp und Widerruf während der Abfrage sowie zwei
synthetische Partner ohne Transportweg. Keine Akku- oder Geräte-Messung.

## Windows: Konto-Erweiterungen vor dem Austausch prüfen (#272)

Der Paketbau liest die beiden fertigen XPI-Dateien vor dem Austausch
zurück. Fehlt eine eindeutige ID, die integrierte Version oder der passende
Kompatibilitätsbereich, bricht er ab. Bei Lesefehlern bleiben vorhandene
Dateien und der Laufzeitmarker erhalten. Das Format von runtime.json bleibt
unverändert. Der Baubericht enthält Thunderbird-Version und Build-ID sowie
die Versionen, Kompatibilitätsgrenzen und SHA-256-Werte beider Erweiterungen.

Je 54 Tests unter Windows und Ubuntu, einschließlich Erstbau und bestehendem
Paket. Kein automatischer Kontowechsel und kein Nachweis eines Anbieterstarts.

## Notes: F-Droid-Folgeversion nach fester Referenz (#1326, #1127)

Der neue Regressionstest verwendet lokale Git-Repositories und echte
F-Droid-Werkzeuge. Build 22 behält seine feste URL. Der simulierte Build
25 und sein automatisch erzeugter Nachfolger 26 verwenden jeweils die
passende Versionsadresse. Frühere Rezepte bleiben unverändert.

Der separate Test zur Änderung öffentlicher Tags prüft seine simulierte
Erfolgsmeldung intern, statt sie als scheinbare Signaturbestätigung ins
CI-Protokoll zu schreiben. Beide Tests bestanden mit fdroidserver 2.4.6
und dem Quellstand e9dcaa11. Keine signierte APK oder Katalogfreigabe.

## Notes: geänderte Diagnose-Testdaten berücksichtigen (#899)

Der reguläre JVM-Test erfasst die beiden möglichen Orte der gemeinsamen
Diagnose-Testdatei getrennt. Bei Änderung, Entfernung oder Rückkehr der
vorrangigen Datei läuft der Test erneut, auch wenn am anderen Ort dieselben
Bytes liegen. Unveränderte Eingaben bleiben wiederverwendbar.

14 Prüfschritte am öffentlichen Quellstand mit Gradle und dem tatsächlichen
DiagnoseMaskierungTest: vorher fälschlich UP-TO-DATE, danach erneute
Ausführung, erwarteter Fehler ohne beide Dateien und erfolgreiche Fortsetzung
nach Wiederherstellung. Keine Änderung der APK-Laufzeit oder Installation.

## Windows: gleiche Konto-Erweiterungen auf beiden Baurechnern (#272)

Die ZIP-Erzeugerkennung der integrierten Erweiterungen entspricht jetzt auch
beim Bauen unter Windows dem Direct-Paket 2.0.34. Damit unterscheidet sich
eine unveränderte Erweiterung nicht mehr allein wegen des Betriebssystems.

40 Python-Tests und ein isolierter Windows-Test mit den Lieferdateien aus
2.0.34 bestanden. Der Test prüft den Wechsel von TbSync und Bridge, das
unveränderte EAS und die Ablehnung einer inkompatiblen Laufzeit. Er startet
Thunderbird nicht. Automatische Aktualisierung und Anbieterstart bleiben offen.

## Notes: Hinweis zur Android-Freigabe fürs lokale Netz (#691)

Während Android um die Berechtigung fragt, verweist Notes nicht mehr
vorzeitig auf die App-Einstellungen. Bei sichtbarer Ablehnung oder wenn
der Dialog nicht starten kann, bleibt der Hinweis erhalten. Eine Antwort
startet keine zuvor gewählte Aktion und löst keine weitere Anfrage aus.

Geprüft mit einem simulierten Berechtigungsdialog und dem Java-Test für
den Anfrageablauf. Die native Abnahme steht noch aus. Die Änderung betrifft
den Prüfstand für Android-Ziel 37. Das Produktziel bleibt 35.

## Windows: Laufzeit vor dem Paketieren der Konto-Erweiterungen prüfen

Bei einer frisch entpackten oder bereits vorbereiteten Thunderbird-Laufzeit
prüft der Paketbau die Anwendungskennung, den Namen, die vorgesehene Version
und das Format der Build-ID direkt in der application.ini. Ein früherer
Vorbereitungsbeleg allein reicht nicht aus. Stimmen die Angaben nicht,
bleiben die vorhandenen Erweiterungen unverändert. Das ist eine Prüfung
des Paketbaus, kein Nachweis eines laufenden Konten-Upgrades.

## Windows: Konto-Erweiterungen und Handbuchversion

Vor der Profilaktualisierung weist der Organizer Erweiterungsmanifeste mit
ungültigen UTF-8-Bytes ab. So kann beim Lesen der Version kein Ersatzzeichen
unbemerkt in den Vergleich gelangen. Ein UTF-8-BOM bleibt zulässig.

Der Oberflächentest vergleicht die Version des mitgelieferten Handbuchs und
den angezeigten Setup-Dateinamen mit der Version des laufenden Organizers.
Die Prüfung im installierten Paket und der echte Konto-Upgrade-Test stehen
noch aus.

## macOS: Handbuch im Direktdownload prüfen

Die DMG-Prüfung vergleicht das Handbuch der kopierten App mit allen
Quelldateien und den 20 frisch erzeugten Sprachkatalogen. Der bestehende
WebKit-Test muss die englische und die deutsche Überschrift aus dieser
Kopie anzeigen. Fehlende Kataloge, geänderte Dateien oder ein ausgefallener
Test verhindern den Erfolgsbeleg. Gatekeeper und die Notarisierung werden
weiterhin getrennt ausgewiesen. Diese Änderung ist keine Paketabnahme.

## Notes-Wecker und gebündelte Oberflächenprüfungen

Bei Aufgaben, Pause und Feierabend führt ein bewusster Tipp zur Android-
Freigabe für genaue Wecker. Nach der Rückkehr wird der Zustand neu gelesen.
Ist die Systemseite gesperrt oder nicht vorhanden, erscheint ein Hinweis.
Für den Feierabendwecker gibt es auch die Hilfe zum Benachrichtigungskanal.
Keine neue Berechtigung und keine Änderung an der Alarmplanung.

Der Monatsdrucktest prüft die aktive WLAN-Sitzung. Der Windows-UI-Selbsttest
prüft den Tray-Wechsel von „Über“ zu „Allgemein“ sowie die Hinweise zum
Microsoft Store im Handbuch. Die installierte Abnahme steht noch aus.

## Prüfungen für Notes-Drucker und macOS-Systemkonten (#322, #786)

Der Druckertest stellt auch nach Fehlern den ursprünglichen Zustand der
WLAN-Druckereinstellung wieder her. Ein vorher fehlender Eintrag bleibt
fehlend. Der macOS-Projektionstest prüft beide aktuellen Funktionssignaturen
einzeln und verlangt bei Abweichungen die jeweils passende Fehlermeldung.
Keine Änderung an der Druckersuche oder der Kontensynchronisation.

## macOS: Kalenderanhänge und ältere DAV-Vergleichsstände (#682, #683)

Direkte HTTPS-Anhänge mit zwei bytegleichen Zielfeldern dürfen wie im
Formular bis zu 2048 UTF-16-Einheiten lang sein. Bei fehlenden Einträgen
im Kalenderabgleich reicht ein alter Vergleichswert, der die Farbe nicht
erfasst, nicht mehr zum Entfernen der lokalen Zeile. Der Planer behält
Zeile und Vergleichsstand getrennt von bestätigten Änderungen bei.

Intel-Mac: die Ursachen mit Testdaten nachgestellt. Nach Ergänzung der
fehlenden Zeitzonendateien im Kontrolllauf bestanden am öffentlichen
Kandidaten 47/47 Tests in UTC und 30/30 Planertests in Europe/Berlin.
Keine OS-Übergabe, Server- oder Paketabnahme.

## Tablet: laufende Importe abbrechen (#791)

Der separate Android-14-Test prüft den Abbruch im WebView für Kontakte
und Kalender mit einem blockierenden Testanbieter im App-Prozess. Auf
dem ursprünglichen Testzweig erreichten alle vier Signale den Anbieter
in 2–5 ms. Die Hostprüfung kontrolliert jetzt vor dem Start den Runner
und das Ziel im Test-APK. Keine Aussage zu Binder, erfolgreichem
Importspeichern oder Wiederöffnung auf dem Gerät.

## Notes: Freigabe für die WLAN-Erkennung (#1410)

Fehlt bei aktivem WLAN-Autostart der Zeiterfassung der genaue Standortzugriff,
kann man die Freigabe auf derselben Seite anfordern. Bei einer Sperre führt
„App-Berechtigungen“ zur eigenen App. Die reine Rechtekorrektur startet
keine Suche und schaltet den Autostart nicht selbst ein.

19 JVM-Fälle auf dem öffentlichen Quellstand bestanden, davon einer nach
einem Fehler beim SDK-Abruf separat auf API 28. Keine Geräte- oder
Verbrauchsmessung. Die installierte Oberfläche bleibt Teil von #306.

## Android: Freigabe für Erinnerungen (#1409)

Notes zeigt bei offenen Aufgaben mit Erinnerung, beim eingeschalteten
Pausenwecker und in den Einstellungen, wenn Benachrichtigungen fehlen.
Auf dem Tablet steht die Frage im Benachrichtigungsdialog. Ab Android 13
kann man die Freigabe direkt anfordern. Bei einer Systemsperre führt eine
bewusste Auswahl zur passenden App- oder Kanaleinstellung. Eine Ablehnung
öffnet nicht von sich aus die Einstellungen. Exakte Wecker bleiben getrennt.

Auf dem öffentlichen Quellstand bestanden 14 Notes- und 8 Tablet-Prüfungen
zu Freigaben, Ersteinrichtung und Dialogzustand. Die echten Systemdialoge
und die Rückkehr aus den Einstellungen sind am installierten Paket noch
zu prüfen (#113). Keine Änderung der Manifestrechte.

## Handbuch: Sprachwechsel bei vergrößerter Abbildung (#923)

Beim Sprachwechsel blieb die vergrößerte Abbildung mit dem alten Titel
über der bereits übersetzten Seite stehen. Das Handbuch schließt jetzt
die Vergrößerung, entfernt Bildquelle und Titel und setzt den Fokus auf
„Inhalt“, ohne die Buchseite zu wechseln. Die Abbildung lässt sich danach
in der neuen Sprache öffnen. Die gleiche Sprache erneut zu setzen lässt
eine offene Vergrößerung unberührt.

Im DOM-Test mit dem Wochenbeispiel und 20 Sprachen blieb der alte Dialog
vorher bei allen 40 Wechseln sichtbar, danach bei keinem. Geprüft wurden
Einzel- und Doppelseiten sowie Maus- und Tastaturbedienung. Das ist kein
Nachweis einer installierten Ausgabe oder eines PDF-Drucks.

## Tablet: Grafikdiagnose im Testprotokoll (#458)

Im abgebrochenen Android-Lauf standen zwischen den Zeitmeldungen
`capture.begin` und `capture.end` drei zusätzliche Grafikmeldungen.
Mit genau diesem Ausschnitt wies der bisherige Leser auch einen
ansonsten gültigen synthetischen Testbericht zurück.

Der Leser akzeptiert jetzt die drei beobachteten Zeilen genau einmal,
in der festgestellten Reihenfolge und nur zwischen diesen beiden
vollständigen Statusmeldungen. Alle fünf Hosttests zum Zeichenablauf
bestanden. Eine Gegenprobe mit 295 fehlerhaften Varianten und der
tatsächlich fehlgeschlagene Lauf wurden weiterhin abgewiesen.

Die Änderung betrifft nur die Auswertung. Der Nachweis von Eingabefokus,
unverändertem Modell, Bitmapmaßen, PNG und RGBA sowie der Wiederöffnung
des gespeicherten Buchs im Emulator steht weiterhin aus.

## Tablet: Startfenster vor der Zeichenblattprüfung (#458)

Der erste Android-14-Lauf brach vor der Zeichengeste ab. Das aktive Fenster
gehörte Android, nicht dem Organizer. Zuvor meldete der Systemstarter einen
Hänger wegen fehlenden Eingabefokus. Das belegt weder einen Rasterfehler
noch einen Hänger der App.

Mit `67325249f` prüft der Testablauf `domains` auf API 34 vor dem Entsperren
und nach der Installation, ob die Systemmeldungen abgearbeitet sind und
zweimal hintereinander dasselbe Startfenster den Eingabefokus hat.
Beide Prüfungen teilen sich die bisherige Startfrist. Die App muss vor
der Geste weiterhin selbst den Fokus besitzen.

Die beiden neuen Hosttests scheiterten vor der Änderung. Danach bestanden
sie zusammen mit der Abgrenzung zu anderen Android-Versionen und Testsuiten.
Als Nächstes folgt der erneute Lauf mit den unveränderten Debug-APKs in
einem frischen Emulator. Modell, PNG, RGBA-Kanäle und Buchinhalt nach
Wiederöffnung sind noch nicht bestätigt.

## Notes: ein Ziel für den gesamten Installationstest (#899)

Ab `4385e1a7f` lehnt das Prüfskript mehrdeutige Zielangaben ab, bevor es
Testpakete signiert oder einen Emulator startet. Ein Komma ist dabei
besonders wichtig: `adb -s` erhält eine einzelne Angabe, der von Gradle
verwendete Android-Geräteanbieter trennt `ANDROID_SERIAL` dagegen am Komma.
Die Bestätigung für externe Geräte bleibt Pflicht.

Die isolierte Auswahl ließ vorher 73 fehlerhafte Eingaben durch. Nach
der Korrektur bestanden alle 56 Hosttests. Die [Gradle-Probe](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52665925636)
zeigte bei `--serial` eine unveränderliche Liste. Sie lief ohne Android-Plugin.
Der reguläre Aufruf verwendet weiter `ANDROID_SERIAL`. Die Auswahl am echten
Testgerät und der Wiederanlauf ohne Neusignierung sind noch zu prüfen.

## Tablet: Reihenfolge der Druckereignisse prüfen (#922)

Ab `04d9eecba` prüft der Testläufer die aufgezeichnete Reihenfolge der
Adapter-Aufrufe und ihre Zeitstempel gemeinsam. Meldet der Adapter nach
der Freigabe noch einen Schreibaufruf, muss unmittelbar darauf dessen
Ablehnung folgen. Ein später Abschluss ohne weiteren Schreibaufruf bleibt
ein gültiger Abschlussbeleg, ist aber kein Nachweis für einen späten
Schreibaufruf.

Sechs gezielte Hosttests bestanden. In einer getrennten Simulation wurden
zuvor 1.199 von 2.284 fehlerhaften Verläufen akzeptiert, jetzt keiner.
Alle 78 gültigen Verläufe blieben gültig. Die tatsächlichen Android-Rückrufe
und der PDF-Druck mit Rücklesen am signierten Paket stehen noch aus.

## Notes: Gerätestart vor dem Installationstest (#899)

Ab `02a3151ed` muss die Abfrage von `sys.boot_completed` erfolgreich
enden und genau `1` liefern, wahlweise mit LF oder CRLF. Zuvor konnte
eine fehlgeschlagene Abfrage mit der Ausgabe `1` den Test freigeben.
Die abschließende Bestätigung bleibt auch nach einer positiven ersten
Antwort Pflicht.

Mit simulierten Antworten zeigten sich vorher zehn Abweichungen. Nach
der Korrektur bestanden alle 53 Tests des Smoke-Prüfskripts. Ein echter
Android-Start und der Wiederanlauf ohne erneutes Bauen und Signieren
stehen noch aus.

## Notes: Einzelmeldungen bei der Upgrade-Prüfung (#899)

Der Testläufer meldet ab `8cee16488` den Start und das Ergebnis jedes
Tests. Der direkte Berichtsleser für beide Upgrade-Wege prüft jetzt alle
neun Paare, sobald Einzelmeldungen vorliegen. Eine korrekte Summe kann
dann keine fehlende oder doppelte Meldung mehr verdecken. Ältere Berichte
ohne Einzelmeldungen bleiben als reine Summenberichte lesbar.

Mit synthetischen Eingaben bestanden 49 Tests. Eine separate Gegenprobe
aus aufgezeichneten JVM-Testmeldungen zeigte: Der alte Leser akzeptierte
72 beschädigte Folgen, der korrigierte keine. Der vollständige Bericht
und der reine Summenbericht blieben gültig. Das belegt weder einen Lauf
auf Android noch die Weitergabe der Einzelmeldungen durch Gradle.
Der Wiederanlauf ohne erneuten APK-Bau und ohne erneute Signierung steht
noch aus.

## Handbuch: Übersetzungen und Listennummern im Druck (#923)

Der Druck verteilt vollständige Textblöcke zwischen den letzten beiden
Blättern einer Quellseite, wenn das letzte Blatt sehr kurz ist. Bei
geteilten Listen setzt er die Nummerierung auch nach Aufzählungen fort.
Ergänzt wurden unter anderem die KDE-Einrichtung, die Vorschau unbetitelter
Notizen, die Zeichenwerkzeuge, die eigene Kontaktkarte und die Unterschiede
zwischen den Bezugsquellen von Notes.

Das Buchstabenregister steht neben der Kontaktkarte, nicht neben der
Namensliste. Bis `ca88e1fe6` wurden die Anleitung zum Anlegen eines
Kontakts und das Suchkapitel in allen 20 Sprachen korrigiert. Die arabische
Fassung benennt auch in der Bildunterschrift und der Auswahlvorschau die
Bedienelemente, statt eine feste Bildschirmseite vorauszusetzen.

Der [Handbuchtest mit PDF-Druck](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52651541263/job/162937743717)
erkannte die alte Ortsangabe vor der Korrektur. Danach änderten sich in
den vier Varianten genau die erwarteten 164 von 13.840 Kapiteltexten.
Reihenfolge, Titel, Buchansicht, Suche und Verweisziele wurden geprüft.
Alle 20 Fassungen wurden neu gedruckt: Auf 3.516 Bögen stimmten alle
5.340 Listenziffern mit den Quellen überein. Nur die deutsche Ausgabe
brauchte gegenüber dem vorigen Stand einen zusätzlichen Bogen.

Noch offen sind der vollständige redaktionelle Abgleich der Bedienwege
und Abbildungen sowie die Prüfung der ausgelieferten Handbücher. Die
PDF-Prüfung allein bestätigt weder die Übersetzungsqualität noch die
Darstellung in installierten Paketen.

## Französische Ferien und Feiertage (#860)

Bas-Rhin, Haut-Rhin und Moselle sind einzeln wählbar. Eine Schulzone
allein aktiviert keine örtlichen Feiertage. Bei unvollständigen
Ferienjahren bleibt der bisherige Bestand erhalten. Die
[Quellenübersicht](contracts/holiday-country-sources.md) nennt die
geprüften Zeiträume und die abweichenden Angaben für einzelne Gebiete.
Die Anwendung erfindet keine Ersatztermine.

Geprüft bis `b96154a6c`: 262 Cachefälle und 90 Fälle zu Anzeige,
Speichern, Wiederöffnung und Export. Die Python- und C#-Leser lieferten
unter Linux übereinstimmende Ergebnisse für 39 Jahresantworten mit
266 Zeilen. Die Mac- und Tablet-Projektionen enthalten die geprüfte
Kalenderlogik. Das ist keine Abnahme installierter Pakete.

## Persönliche Aufgaben (#1351)

`7f2e119fc` schützt reine Aufgabenläufe vor einer unbemerkten
Wiederanlage und erhält bestehende Löschvorschläge für Notes mit
Version 1. Geprüft: 112 Windows- und 107 Linux-Webfälle. Noch offen:
der Nachweis, welche Aufgabenrevision beide Geräte gespeichert haben.
Eine leere Antwort reicht dafür nicht aus.

## Linux: Python 3.9 und Fotoempfang (#336, #338)

Die Telefonmodule laden auch mit Python 3.9. Getestet wurden die vier
Kombinationen mit und ohne Foto- und Kamerafunktion sowie der Aufruf
`--version` mit GTK und WebKit. Das ersetzt keine installierte Startprobe.

Bei mehreren empfangenen Dateien prüft Linux vor der ersten Ausgabe
alle Inhalte gegen das Angebot. Im Test mit zwei GIFs und einer falschen
zweiten Prüfsumme blieben beide Ziele frei, auch nach Wiederaufnahme.
Spätere Fehler bei der Ausgabe lassen sich damit nicht zurücknehmen.
Vor einem GIF-Umzug werden außerdem ungültige Steuerblöcke und
unpassende Farbtabellen abgewiesen.

## Linux: GIF nach bestätigtem Umzug erneut senden (#336)

Seit `797d22e87` prüft der PC beim erneuten Versand den bestätigten
Zielort und behält die ursprüngliche Zuordnung zum Telefon. Eine bloße
Vormerkung genügt nicht. Bei einem Konflikt mit dem alten Namen hält
der Versand an, statt die dort abgelegte Datei zu verwenden.

Im Test mit simulierter Gegenstelle übertrug der Linux-Worker die
bearbeitete Datei einmal. Der Folgelauf übersprang sie nach Rücklesung,
Sicherung und Archivierung. STOP, Widerruf, ein neu belegter alter Name
und eine Rückverschiebung verhinderten am geprüften Übergabepunkt die
Ausgabe des Datenblocks. Das ist keine Abnahme mit einem echten Telefon
oder eine Freigabe für automatische Bestandsumzüge.

## Linux: Rückkehr zu einer früheren Fotofassung (#338)

Wenn das Telefon von B zu A zurückkehrte, konnte der frühere Treffer A
eine unabhängige PC-Bearbeitung von B verdecken. Seit `13a368c8a` prüft
der Albumabgleich beide Fassungen. Er meldet den Konflikt und erhält
die Dateien. Fehlt die letzte Fassung, gilt das nicht als Löschauftrag.

Vorher meldeten sieben von elf neuen Fällen fälschlich einen vollständigen
Abgleich. Danach bestanden alle elf und 175 weitere Tests. Vier gesonderte
Fälle prüften die Rückkehr nach einem GIF-Umzug und erneuter Verbindung.
Die Tests simulieren das Telefon. Die beiden Dateiprüfungen sind keine
gleichzeitige Momentaufnahme und erlauben weder Überschreiben noch Löschen.

## Windows: Fotoänderungen beim erneuten Abgleich (#338)

Vier native Testgruppen bestanden. Der neue Fall in `339fd63bd` prüft
zwei gleich große Bilder über fünf Durchläufe. Ohne Zustimmung bleibt
der Ersatz gesperrt. Mit aktiviertem Papierkorb im Testbuch bleiben
die vorherigen Dateien dort erhalten. Eine spätere PC-Bearbeitung mit
dem alten Zeitstempel bleibt bestehen. Kehrt das Telefon zum ersten
Bild zurück, meldet Windows einen Konflikt statt zu überschreiben.

Die simulierte Gegenstelle liefert einen ausdrücklichen Identitätsbeleg.
Das ist kein Nachweis für ein echtes Telefon oder den Rückweg auf Android.

## Notes: geändertes Foto bei unveränderten Metadaten (#338)

Der Albumtest in `5a936ce27` liest dasselbe Bild dreimal neu ein.
Trotz gleicher Größe, Zeit und Kennung erkennt der zweite Scan den
geänderten Inhalt. Der dritte bestätigt diesen Stand. Die zuerst
gesicherte Fassung bleibt auch nach der Bearbeitung lesbar.

Sieben JVM-Tests bestanden. Die beiden neuen Fälle nutzen Robolectric
mit simulierten Android-APIs 29 und 35 und einem Testanbieter. Sie
belegen weder die automatische Erkennung auf einem echten Telefon
noch eine Schreibfreigabe für den Rückweg.

## Linux: Fotoablage während des PC-Versands (#336)

Eine geänderte Ordnerwahl konnte einem bereits vorbereiteten Foto
die Sendefreigabe entziehen. Seit `d081ead06` stellt die Verbindung
sicher, dass kein Versand mehr ansteht, bevor sie die Ordnerwahl
ändert oder einen bestätigten GIF-Umzug vormerkt. Beginnt der Versand
erst nach der Vorschau, gilt die frühere Bestätigung nicht mehr.

In sechs Linux-Testsuiten bestanden 140 Fälle mit synthetischen Daten.
Der native Dialogtest prüfte auch den Versand derselben GIF-Datei
zwischen Vorschau und Umzug. Die vollständige Umsortierung vorhandener
Bestände und der Ablauf mit einem echten Telefon sind noch offen.

## Linux: gleich große Fotoänderungen im Einwegabgleich (#338)

Der Test in `3a27d2e6b` überträgt zwei unterschiedliche Bilder mit
demselben Namen und derselben Dateigröße an den Linux-Empfänger.
Er legt die Änderung als eigene Version ab und erhält das Original.
Der nächste Scan fordert keine Bilddaten mehr an. Eine spätere
PC-Bearbeitung bleibt auch bei einer weiteren Änderung auf dem
simulierten Handy erhalten. Beide Speicherquittungen und Zuordnungen
wurden erneut geprüft.

Die Testdateien haben identische Änderungszeiten. Das Übertragungsmanifest
enthält keine Zeit, sondern den jeweiligen Dateihash. Die Erkennung auf
einem echten Handy und ein sicherer Rückweg sind damit nicht belegt.
Es wurden keine Produktrechte oder Einstellungen verändert.

## Windows: Konto-Erweiterungen und fehlende Statusantworten (#272, #275)

Seit `5222471f1` vermeidet Magnolie beim Austausch der Erweiterungen
Zeitstempel, die Gecko bereits für diese Erweiterung im Profil kennt.
In der Dateiprobe mit den Vergleichsmethoden aus Gecko führte vorher
keiner der sechs Änderungsfälle zur Metadatenaktualisierung, danach
alle sechs. Drei aktuelle Dateien blieben unverändert. Das ist kein
Nachweis, dass Thunderbird nach jedem Upgrade erfolgreich startet.

Eine fehlgeschlagene Übermittlung oder Folgeabfrage führt nicht mehr
zu einer zweiten, gegenteiligen Antwort auf dieselbe Kontoaktion.
Fehlt nach bestätigter Entfernung der neue Kontenstand, bietet die
Oberfläche nach 75 Sekunden eine Leseabfrage an. Sie wiederholt die
Entfernung nicht. Die Handler- und Oberflächentests verwendeten
simulierte Anbieter und Nachrichten. Die Zustellung an eine echte
WebView und die Wiederverbindung mit dem Anbieter bleiben zu prüfen.

## Notes: GIF-Erkennung in der Fotoübertragung (#336)

Seit `9afc134e2` prüft Notes die GIF-Struktur an denselben Daten,
aus denen es den Dateihash berechnet. Ein Wechsel zu einem gleich langen
anderen Bild zwischen zwei Lesedurchläufen kann so keine falsche
Animationsmeldung mehr auslösen. Auch wenn der Parser früh abbricht,
prüft Notes den Rest der Datei. Unklare Bilddaten bleiben im Fotobereich.

Zwölf Parser- und sechs Galerietests mit synthetischen Daten bestanden
auf der JVM. Die Prüfung umfasst auch spätere Bildrahmen außerhalb der
Bildfläche, fehlende Farbtabellen und widerrufene Lesefreigaben. Sie
ersetzt weder einen vollständigen GIF-Decoder noch einen Android-Gerätetest
oder die Abnahme von Bestandsumzügen.

## Linux: Datenbanksperren beim GIF-Umzug (#336)

Eine belegte Datenbank hält die bestätigte Auswahl seit `85db988ef`
an. Die Anwendung wiederholt den Umzug nicht. Fehlt nach dem Verschieben
die Ergebnisquittung, bleibt die Datei im Ziel. Das erneute Öffnen zeigt
den vorgefundenen Stand und erlaubt keine weitere Änderung.

Der native Dialogtest mit Testdateien und einer zweiten SQLite-Verbindung
deckte drei Zeitpunkte ab: vor dem Vormerken, vor dem Verschiebeversuch und
nach dem Verschieben. In sieben Linux-Testsuiten bestanden 157 Fälle.
Das prüft diesen Aufrufweg, nicht die vollständige Migration installierter
Bestände oder das Verhalten bei Stromausfall.

## Windows: Bestätigung beim Entfernen eines Kontos (#275)

Ersetzt eine Statusmeldung die Kontenliste während der Rückfrage,
sendet ein Ja zur alten Zeile seit `4a4b08460` keinen Befehl mehr.
Das gilt auch für eine gleichlautende Konto-ID und nach einem
Buchwechsel. Die aktuelle Zeile kann erneut ausgewählt werden.

In der Browserprüfung mit simuliertem Empfang sank die Zahl der
unbeabsichtigten Befehle bei Google und Microsoft von acht auf null.
Aktuelle Bestätigungen und Abbrüche funktionierten weiterhin. Die
Prüfung endet beim Versand an die native Anwendung. Sie sagt nichts
über einen späteren Kontowechsel oder einen Serverzugriff aus.

## Windows: Lokale Google-Quellen beim Entfernen eines Kontos (#275)

Thunderbird kann beim Abmelden eines Kalenders sofort andere Komponenten
benachrichtigen. Ändert sich dabei etwa die Zuordnung eines weiteren
Kalenders oder Adressbuchs, darf die Bridge nicht die zuvor gelesene
Liste weiter abarbeiten. Mit `f77dc2b23` prüft die Bridge 1.2.10 nach
jedem Aufruf, ob der verbleibende Bestand noch zur Auswahl passt.
Bei Abweichungen stoppt sie und meldet einen Fehler. Sie wiederholt
keinen Schritt und macht erfolgte Abmeldungen nicht automatisch rückgängig.

43 Bridge-Fälle bestanden. In einer getrennten Prüfung mit Funktionen
aus Thunderbird 158.0.1 und simulierten Quellen stoppten alle acht
geänderten Auswahlen nach der ersten Abmeldung. Beide Kontrollfälle
liefen vollständig durch. Ein bereits begonnener Thunderbird-Aufruf
ist nicht rückholbar. Die Prüfung umfasst weder echte Konten noch
die Bestätigung durch einen Server oder den Upgrade-Start aus #272.

## Windows: Konto-Erweiterungen und Google-Verbindungsstatus (#272, #275)

Seit `193a4aa56` behandelt Magnolie etwa `158.0.1esr` als Obergrenze
einer Erweiterung nicht mehr wie `158.0.1`. Gecko unterscheidet diese
Werte. Unterstützt sind hier numerische Grenzen und die bisherigen
Platzhalter für Obergrenzen. Die Auswertung von ESR- und Buildangaben
der Laufzeit und des Profils bleibt unverändert.

In der isolierten Dateiprobe ließen zwölf ungeeignete Kombinationen
(vier Angaben je Erweiterung) die drei vorhandenen Pakete unverändert.
Alle 15 passenden Kombinationen wurden übernommen. Die Windows-Tests
prüften zusätzlich beide Grenzen und die getrennte Laufzeitauswertung.
Der vorzeitige Abbruch beim tatsächlichen Helferstart bleibt offen.

Ein automatisch erkanntes Google-Adressbuch oder ein Kalender allein
bestätigt keine Serververbindung. Ohne Bestätigung zeigt die Kontenliste
den Verbindungsstatus als „Unbekannt“ statt „Verbunden“. Ein ausdrücklich
gemeldeter Offlinezustand und Fehler bleiben sichtbar. Die Browserprüfung
und die Tests mit simulierten Quellen in 20 Sprachen liefen ohne echtes
Google-Konto. Die Rückmeldung des Anbieters steht noch aus.

## Windows: Lokale Google-Quellen bei der Einrichtung (#275)

Mit `462bb8384` prüft die Bridge 1.2.9 beim Einrichten und Bearbeiten
getrennt, welche Adressbücher und Kalender tatsächlich dem gewählten
Konto zugeordnet sind. Eine bereits belegte URL reicht dafür nicht.
Fehlt eine der beiden Quellenarten, meldet die Bridge den Fehler und
behält vorhandene Einträge. Doppelte Treffer werden nicht mehrfach
angelegt. Nach einem synchronen Rückruf prüft die Bridge vor dem
nächsten Schreibzugriff erneut, ob Ziel und Zuordnung noch stimmen.

40 Einrichtungsfälle und 25 Fälle mit synchronen Rückrufen bestanden
in der isolierten Bridge-Prüfung. Bei der Dateivorbereitung im Testprofil
wechselte nur die Bridge von 1.2.8 auf 1.2.9; beide Anbieter blieben
unverändert. Kein Test griff auf ein echtes Google-Konto zu. Die lokale
Registrierung bestätigt weder eine Anmeldung noch den ersten Datenabruf.
Die Start- und Wiederanlaufprüfung aus #272 bleibt offen.

## Windows: Kompatibilität der Konto-Erweiterungen (#272)

`50b1d23f2` prüft vor der Profiländerung, ob die geöffneten
TbSync- und EAS-Dateien die ausgewählte Thunderbird-Version unterstützen.
Die Vorauswahl allein genügt nicht: Die Paketdateien können sich bis
zur Profilvorbereitung geändert haben.

Im Windows-Test verhinderten sechs ungeeignete Kombinationen jeweils
die Anlage eines neuen Profils und die Änderung der geprüften Dateien
im vorhandenen Testprofil. Der anschließende Versuch mit passenden
Erweiterungen gelang. Die Tests starteten keinen Anbieter.

Seit `6b6ae473b` akzeptiert der Bereichsparser vor `.*` nur noch
Zahlen aus ASCII-Ziffern, getrennt durch Punkte. Vorher konnten dort
Nullzeichen unbemerkt bleiben. Drei solche Grenzen wurden in der
Zusatzprobe nun schon bei der Auswahl und erneut vor dem Schreiben
abgewiesen. Vier gültige Wildcard-Formen blieben zulässig.

Seit `c560a255a` prüft Magnolie auch die Versionsgrenzen der
geöffneten Bridge, bevor es das Kontenprofil ändert. Zuvor konnten
beide Anbieter passen und trotzdem eine inkompatible Bridge zusammen
mit ihnen ins Profil gelangen.

Im isolierten Windows-Test verhinderten 16 ungeeignete Angaben jeweils
die Profilanlage und ließen im bestehenden Profil Dateien, Einträge
und Schreibzeiten unverändert. Fünf gültige Kombinationen je Profilart
gelangen, darunter der erneute Versuch mit korrigierter Bridge.
Das prüft die Dateivorbereitung, nicht den Start von Thunderbird.

Der vorzeitige Thunderbird-Shutdown beim Anbieterwechsel und die
Wiederaufnahme nach einem abgebrochenen Update bleiben offen.

## Windows: Buildnummern der Kontenhilfe (#272)

`219fed6eb` behebt einen zweiten Abbruch der Laufzeitsuche. Enthielt
die Buildnummer in `application.ini` eine nicht unterstützte Ziffer,
brach die Auswahl zuvor mit `FormatException` ab. Im Windows-Test
blieb danach die geprüfte Paketlaufzeit verfügbar. Eine fehlerhafte
Buildnummer im Profil blockiert den Start, ohne dass
Magnolie das Profil verändert.

Der separate Startfehler beim Wechsel von TbSync 5.3.8.10 auf .11
ist damit nicht behoben.

## Windows: Beschädigte Einträge im Laufzeitcache (#272)

Seit `f048e13c5` kann die Kontenhilfe gültige Laufzeitverzeichnisse
auch dann finden, wenn ein anderer Eintrag zum Beispiel ein doppeltes
JSON-Feld enthält. Die Prüfung verändert keine Dateien.

Im Test brach die Suche vorher ab. Danach blieben auf Windows von
36 Testeinträgen genau die drei gültigen sichtbar, darunter einer mit
der Buildnummer null. Das ist ein Nachweis für die Vorauswahl, nicht
für den Start einer Laufzeit oder die Aktualisierung eines Profils.

## macOS: Kalenderauswahl bei wechselnden Quellen (#121, #1408)

Seit `989777c7d` ändert ein Klick nur den gewählten Kalender.
Die Reihenfolge und der bisherige Hauptkalender bleiben erhalten,
solange dieser ausgewählt ist. Auch zeitweise fehlende Quellen lassen
sich abwählen. Eine ausdrücklich geleerte Liste bleibt leer.

Im lokalen Vergleich bestanden vor der Änderung 8 von 26 Fällen,
danach alle 26. Für die geprüfte Vorlage `28b921727` belegt der
GitHub-Actions-Lauf 52225841042 auf Intel und Apple Silicon jeweils
14 Speicherungen mit Wiederöffnung in einer neuen WKWebView. Die
Kalenderquellen waren simuliert, die lokalen Testdateien unverschlüsselt.
Das ersetzt keine Abnahme mit echten Systemkalendern im installierten Paket.

## Windows: Ausbleibende Antwort auf eine Kontostatusabfrage (#275)

Seit `4c7107a2a` erscheint nach 75 Sekunden ohne Antwort auf eine
abgeschickte Folgeabfrage „Erneut versuchen“. Die Schaltfläche liest
nur den Status. Sie wiederholt weder die Anmeldung noch eine Kontoänderung.
Eine verspätete Antwort bleibt gültig, bis eine neue Abfrage sie ablöst.
Eingaben und gespeicherte Konten bleiben erhalten.

Die Browserprüfung mit simuliertem Zeitablauf bestand in 24 von 24 Fällen.
Die Windows-Prüfung mit synthetischen Konten erfasste auch verspätete
Antworten und eine überholte Abfrage vor der Anzeige eines Abbruchs.
Damit ist weder eine erfolgreiche Anmeldung beim Anbieter noch die
Zustellung jeder Meldung in einer installierten WebView nachgewiesen.

## Windows: Kontenaufträge während einer Wiederherstellung (#275)

Seit `5d940c01e` meldet die Windows-Warteschlange zurück, wenn sie einen
Kontenauftrag wegen einer Wiederherstellung oder eines Quellenwechsels
nicht startet. Die Kontenansicht bekommt dabei weder eine Erfolgsmeldung
noch eine Aufforderung zur erneuten Anmeldung.

Die Prüfung mit dem echten Parser und Warteschlangencode sowie simulierten
Endpunkten ergab vor der Korrektur bei 18 Ablehnungen keinen Antwortversuch,
danach jeweils einen. Darunter waren sechs Fälle mit absichtlich gestörtem
Antwortversand. In zwölf weiteren Fällen startete die Verarbeitung genau
einmal. Die Prüfung belegt keine Zustellung in der WebView und keinen
Anmelde- oder Synchronisationserfolg beim Anbieter.

## Windows: GIF-Vorschau im Medienpapierkorb (#336)

Seit `90394d5a4` zeigt die Windows-Vorschau bei einem unterstützten GIF
das erste Bild als Standbild. Das Original bleibt unverändert. Die Prüfung
begrenzt die Datei auf 4 MiB, jede Seite auf 4096 Pixel, die Bildfläche
auf vier Millionen Pixel und die gesamte Folge auf 48 Bilder und
16 Millionen Pixel.

Mit synthetischen Bilddaten auf Windows scheiterte die bisherige
Programmversion bereits an einem gültigen GIF. Mit der neuen Programm-DLL
bestanden die Vorschautests für beide Größen sowie die Dateitypprüfung.
Geprüft wurden auch beschädigte Container und der Entzug der Freigabe
nach dem Dekodieren. Diese Änderung betrifft weder die Auswahl der
Fotoziele noch den Umzug vorhandener Dateien.

## Linux: Animationsvergleich nach dem Speichern (#336)

Nach einem ausdrücklich bestätigten und vollständig abgeschlossenen
Umzug kann der Vergleich eine Animation auch nach einem gewöhnlichen
Buch-Speichervorgang wiedererkennen. `accd71db9` erteilt dafür keine
neue Schreibfreigabe. Bereits vorhandene Dateien werden nicht von
selbst umbenannt oder verschoben.

Die Prüfung mit synthetischen Daten und der echten Speicherwarteschlange
zeigte zuerst, dass schon das erneute Setzen unveränderter Dateirechte den
Vergleich verhinderte. Zusätzlich konnte eine ausgetauschte oder nach dem
Schreiben veränderte Buchdatei die Zuordnung übernehmen. Jetzt werden die
geschriebenen Bytes und die Dateikennung geprüft. Bei fehlendem Nachweis
bleibt die abgeleitete Medienrichtlinie gesperrt.

Auf der Zwischenfassung bestanden 163 Tests aus sieben Linux-Suiten.
Nach dem zusätzlichen Inhaltsvergleich bestanden 20 gezielte Prüfungen
zu Speicherweg, Dateiaustausch, Wiederherstellung und Verbindungswechsel.
Der vollständige Bestandsumzug auf installierten Systemen und die
Windows-Abnahme stehen noch aus.

## Windows: Status nach einer Anmeldung erneut abfragen (#275)

Seit `2044b21c8` versucht die Kontenansicht nach einem abgewiesenen
Versand der Statusabfrage nach zehn Sekunden noch einmal, den Status
zu lesen. Scheitert auch dieser Versand, lässt sich die Abfrage über
„Erneut versuchen“ auslösen. Die Anmeldung selbst wird nicht wiederholt.

In der Browserprüfung blieb zuvor die Meldung zur Vorbereitung der
Anmeldung stehen. Jetzt bestanden alle 20 Fälle, darunter eine verspätete
Antwort und ein Fehler unmittelbar nach einer zugestellten Antwort.
Die Tests verwendeten eine simulierte Verbindung. Eine angenommene
Abfrage ohne Antwort und die Wiederverbindung mit dem Anbieter sind
damit nicht geprüft.

## Windows: Kontostatus und Startdiagnose (#275, #272)

Seit `e1cf2713b` überschreibt eine verspätete erste Statusantwort
aus den Einstellungen keine laufende Anmeldung. Meldet der verwaltete
Thunderbird ausdrücklich den Offlinemodus, zeigt die Kontenliste bei
sonst verfügbaren Konten „Offline“ statt „Verbunden“. Ein Fehler bei
der Namensauflösung oder beim Anbieter gilt nicht als Offlinebeleg.

Die isolierte Startdiagnose vergleicht die Versionen der geladenen
Erweiterungen mit den Dateien in Paket und Profil. Mit Testdaten wurden
18 widersprüchliche Meldungen und eine abweichende Profildatei abgewiesen.
Unter Windows wurden außerdem konkurrierende Prozesse beim Einrichten
von Profil und Laufzeitspeicher geprüft.

Die Prüfungen liefen mit synthetischen Konten, Dateien und Antworten.
Ein echter Thunderbird-Start mit Aktualisierung und eine Wiederverbindung
beim Anbieter ohne erneute Anmeldung stehen noch aus.

## Windows: ältere Kontolaufzeiten behalten (#272)

Seit `5fa0f24c7` löscht die Vorbereitung einer neuen Kontolaufzeit
keine früheren Versionen mehr nach ihrem Erstellungsdatum. Bei 31
Verzeichnissen im Suchbereich stoppt die Vorbereitung, damit neben dem
mitgelieferten Paket alle bisherigen Einträge berücksichtigt werden können.
Auch unbekannte Verzeichnisse mit dem Präfix `tb-` zählen mit.

Im Test der bisherigen Löschschleife blieben nur zwei von 29 vorhandenen
Verzeichnissen erhalten. Mit der Änderung blieben alle 29 erhalten.
Unter Windows wurden außerdem die volle Belegung, eine belegte
Reservierung und ein Abbruch mit temporären Testdaten geprüft. Die Wahl
einer nachweislich funktionierenden Version nach einem fehlgeschlagenen
Start und die Wiederherstellung des Profils bleiben offen.

## Windows: Kontoerweiterungen und abgebrochene Microsoft-Anmeldung (#272, #275)

Seit `ace4e7f26` stellt der Paketbau die Laufzeit erst bereit, wenn beide
integrierten Erweiterungen und die Lizenzhinweise fertig sind. Beim
Aktualisieren einer vorhandenen Bauausgabe sichert er die alten Dateien
vor dem Ersetzen. Bei unklarer Rücknahme bleiben die Sicherungen zur
Prüfung liegen. Das ist keine absturzsichere Mehrdatei-Transaktion.

Die Paketprüfungen bestanden in 21 Fällen. Beim Offline-Bau mit Thunderbird
158.0.1 änderte sich gegenüber der vorherigen Integration nur die TbSync-XPI
auf 5.3.8.11. EAS bleibt auf 5.3.11.2.

Die Einstellungen melden einen bestätigten Microsoft-Anmeldeabbruch
einmalig beim zugehörigen Versuch. Zwei Abbrüche mit einem Abschluss
dazwischen wurden mit den integrierten Modulen und simulierten Fenstern
geprüft. Ein geschlossenes Fenster allein gilt nicht als Erfolg. Die
Web- und Windows-Tests verwendeten keine echten Konten. Offlinebetrieb,
erneute Anmeldung und Datenabgleich bleiben gesondert zu prüfen.

## Windows: Lesefehler beim Übernehmen von Kontoerweiterungen (#272)

Seit `5317da4c7` kann der Organizer eine Erweiterung auch dann zurücksetzen,
wenn das Lesen der Quelle mitten im Kopieren scheitert. Er prüft die bereits
geschriebenen Bytes vor der Rücknahme und direkt vor dem Zurückschreiben.
Bei abweichendem Inhalt lässt er die Datei unangetastet.

In den Windows-Tests mit kurzzeitig angelegten Profilen bestanden sieben
Fälle: drei verschiedene Abbruchzeitpunkte, zwei nachträgliche Änderungen
und zwei Abbrüche bei einer neuen Datei. Ein Neustart nach einem Prozessabbruch
oder Stromausfall ist damit nicht abgesichert. Auch bei unklarem Schreib-
oder Flush-Ergebnis bleibt die Wiederherstellung offen.

## Windows: Laufzeitwahl und Anzeige der Internetkonten (#272, #275)

Seit `22f7c8725` bricht die Laufzeitwahl bei ungültigen Profilpfaden,
einem Verzeichnis statt `compatibility.ini`, doppeltem Anbieter-Manifest
oder fehlender Erweiterungsversion ab. Ein noch nicht angelegtes Profil
bleibt zulässig.

Die Kontenanzeige erhält nur die benötigten Felder statt der gesamten
Anbieterantwort. Microsoft-Konten erscheinen bei fehlender oder
widersprüchlicher Bereitschaft nicht als verbunden. Die Kontoreihenfolge
und die bisherige MCP-Revision bleiben erhalten.

Geprüft mit synthetischen Konten und Profilen: 18 Eingabefälle unter
Windows, zwei zusätzliche Linkfälle auf dem Linux-Host, 13 Prüfungen der
Anzeigeantwort und vier Zustandswechsel in der Windows-Weboberfläche.
Das belegt weder eine erfolgreiche Anmeldung noch einen Serverabgleich.

## Windows: fehlgeschlagene Übernahme der Kontoeinstellungen (#272)

Wenn sich `user.js` am Ende der Profilvorbereitung nicht ersetzen ließ,
blieben bereits aktualisierte Erweiterungen im Profil. Seit `f566d16ef`
sichert der Organizer geänderte Originale vorab im Speicher und kann
fertig geschriebene Erweiterungen über die noch offenen Dateien zurücksetzen.
Dabei stellt er auch Zeitstempel wieder her und lässt bestehende
Profilmarker unverändert.

Unter Windows blieb die vorherige Kombination in drei Testprofilen
erhalten: mit vorhandenen Erweiterungen, mit einer bereits aktuellen
und zum Lesen geöffneten Erweiterung sowie bei ursprünglich fehlender
erster Erweiterung. Nach Freigabe der Einstellungen gelang jeder
erneute Versuch.

Der Schutz gilt nur im laufenden Prozess. Ein Abbruch mitten im Schreiben,
ein Stromausfall oder ein Fehler beim Zurücksetzen erfordern weiterhin
eine gesonderte Wiederherstellung.

## Windows: Kontoliste nach Umbenennen oder Entfernen prüfen (#275)

Seit `79a96b09d` prüft der Organizer vor der Änderung und beim
anschließenden Lesen, ob der betreffende Anbieter die nötigen
Kontodaten geliefert hat. Ein fehlender Google-Anzeigename oder eine
nicht bereite Microsoft-Anbindung kann keinen Erfolg mehr vortäuschen.
Auch die übrigen angezeigten Konten müssen erhalten bleiben.

Mit simulierten Anbieterantworten erfüllte der Vorgänger sechs von
40 Erwartungen. Die neue Fassung erfüllte alle 40, auch bei geänderter
Reihenfolge und wechselndem Fehlerstatus. Bei unklarer Rückmeldung
wird die Änderung weder wiederholt noch automatisch zurückgenommen.

Dies prüft die lokale Kontoverwaltung, keine erneute Anmeldung und
keinen Abgleich von Kontakten oder Terminen mit dem Server.

## Windows: gleichzeitige Vorbereitung eines Kontoprofils (#272)

Seit `d2f7638b6` reserviert der Organizer den Start für das jeweilige
Profil schon vor der ersten Helferanfrage. Ein zweiter Prozess kann
dasselbe Profil währenddessen nicht vorbereiten. Eine liegen gebliebene
Sperrdatei allein verhindert keinen Neustart.

Unter Windows prüften getrennte Prozesse die Vorbereitung bei Erstanlage,
bei bestehendem Profil und mit belegter Thunderbird-Sperre. In allen
drei Fällen blieb das betroffene Testprofil geschützt und ein anderes
benutzbar. Nach der Freigabe gelang die Aktualisierung der Testdateien.

Die Prüfung startete keinen echten Anbieter. Die Reservierung schützt
nicht die gesamte Laufzeit eines separaten Downloadauftrags und ersetzt
keine Wiederherstellung nach Schreibabbruch.

## Windows: Kontowechsel bei der Microsoft-Ordnerwahl (#292)

Bislang konnte die Ordnerprüfung den alten Kontostand mit der
Ordnerliste nach einer Kontoänderung kombinieren. Seit `0957cca80`
laufen diese beiden Abfragen gemeinsam in der Speicherwarteschlange
von TbSync. Die Anbieteraufrufe selbst bleiben außerhalb.

In 60 synthetischen Fällen mit den Originalmodulen von TbSync sanken
veraltete Bestätigungen von 24 auf null und vorzeitige Aktivierungen
von acht auf null. Bei einer Änderung erst nach der Aktivierung
verweigert der Adapter die Bestätigung, nimmt aber keinen bereits
erfolgten Aufruf zurück. Weitere 20 Fälle prüften unter anderem
Wartezeiten, Uhrwechsel und Lesefehler.

Die Ordnerwahl bestätigt weder die Übertragung von Kontakten oder
Terminen noch eine Schreibberechtigung auf dem Server.

## Windows: Erweiterungen für verwaltete Konten (#272)

Bei direktem Aufruf der Profilvorbereitung konnte die erste Erweiterung
schon ersetzt sein, wenn eine spätere ungültig oder gesperrt war.
Seit `ca17a1dd8` prüft `PrepareProfile` alle drei Manifeste und
reserviert die vorhandenen Änderungsziele vor dem ersten Schreibzugriff.
Eine bereits aktuelle Erweiterung darf zum Lesen geöffnet bleiben.
Die separate Laufzeitauswahl prüft die beiden Provider schon vorher.

Die Prüfgruppe mit temporären Profilen bestand auch direkt unter
Windows. Sie umfasst fünf Manifestfälle und vier Sperrfälle, darunter
ein fehlendes erstes Ziel. Nach Freigabe der Sperre funktionierte
der neue Versuch. Es wurden keine persönlichen Konten verwendet.

Das ist keine Rücknahme nach einem abgebrochenen Schreibvorgang.
Die Wiederherstellung, die gemeinsame automatische Aktualisierung
mit der Laufzeit und der echte Anbieterstart bleiben offen.

## Windows: Änderungen an einem früher gelesenen Microsoft-Ordner (#292)

Während die Kennungen für den letzten Ordner berechnet wurden,
konnte sich ein bereits gelesener Ordner oder ein anderes Konto ändern.
Seit `1bf845a6f` vergleicht der Adapter deshalb die gesamte Liste
einschließlich der aktivierten EAS-Konten ohne angezeigte Ordner.

In 72 synthetischen Fällen mit den Originalmodulen von TbSync sank die
Zahl veralteter Bestätigungen von 56 auf null. Alle zwölf stabilen Fälle
bestanden. Weitere 21 Prüfungen mit 256 Einträgen deckten Schreibzugriffe
und Lesefehler ab. Zwei Paketierungen von TbSync 5.3.8.9 waren bytegleich.

Nach dem letzten Lesen kann sich die Quelle erneut ändern. Die Liste
bestätigt weder einen Datenabgleich noch eine Schreibberechtigung.

## Windows: Microsoft-Ordner eindeutig bestätigen (#292)

Seit `98d04775c` verwirft der Windows-Client Antworten, in denen
Auswahl, lokales Ziel und Revision einander widersprechen. Eine neue
Einzelabfrage darf eine tatsächliche Änderung mit neuer Revision melden.

Vorher akzeptierte der Client fünf widersprüchliche Antworten. Nach
der Korrektur bestanden die drei Prüfgruppen für EAS, Konten und die
Thunderbird-Bridge. Die EAS-Gruppe bestand auch direkt unter Windows.
Die Tests verwendeten synthetische Quellen. Die vorbereitete Prüfung
eines lokalen Lesezugriffs ist noch nicht mit einem Datenleser verbunden.

Eine separate Offline-Probe mit dem Thunderbird-Konverter zeigte,
dass bei Konvertierungsfehlern selbst drei vorhandene Kontakte als
leere Liste erscheinen können. Daraus darf keine Löschung folgen.
Der tatsächliche Abgleich mit Microsoft bleibt offen.

## Windows: Änderungen während der Microsoft-Ordnerwahl (#292)

Während der Adapter die Quellenkennung und Revision berechnet, kann
sich der Ordner ändern. Seit `7f6921837` liest er Konto und Ordner
danach erneut und prüft unmittelbar vor der Auswahl auch die Frist.

In 184 isolierten Fällen mit der mitgelieferten TbSync-Ordnerverwaltung
und simuliertem Anbieter gab es vorher 20 Aufrufe trotz zwischenzeitlicher
Änderung und 24 falsche Bestätigungen nach einer bereits begonnenen
Auswahl. Nach der Korrektur blieben beide Fehler aus. Die 48 Fälle mit
unveränderter Quelle oder reiner Zeitstempelaktualisierung bestanden
weiterhin. Eine begonnene Aktion wird weder wiederholt noch rückgängig
gemacht. Die Prüfung betrifft die Einrichtung, nicht den Abgleich von
Kontakt- oder Kalenderdaten mit Microsoft.

## Windows: Microsoft-Ordner nach einer erneuten Einrichtung (#292)

TbSync kann einen Ordner unter derselben Kennung neu verbinden. Seit
`247062e39` prüft der Adapter deshalb auch die interne Bindung und
die Rechte des Ordners. Ein altes Auswahlticket gilt dann nicht mehr,
selbst wenn das lokale Ziel wieder gleich heißt. Die öffentliche
Quellenkennung bleibt unverändert.

Die isolierte Prüfung nutzte die Ordnerverwaltung und den Auswahlhandler
der mitgelieferten TbSync-Basis mit simuliertem Speicher und Anbieter.
Von 26 Fällen für Kontakte und Kalender ergaben vorher 20 eine falsche
Bestätigung, danach keiner. Die sechs regulären Fälle blieben erfolgreich.
Zwei Paketierungen ergaben bytegleiche Erweiterungen für TbSync 5.3.8.7
und EAS 5.3.11.2. Das ist keine Prüfung eines echten Kontos. Eine bereits
begonnene Anbieteraktion wird nicht zurückgenommen. Die dauerhafte
Quellenwahl und der Abgleich der Inhalte sind noch offen.

## Windows: Zeitlimit für die Microsoft-Ordnerwahl (#292, #934)

Seit `3f721686e` misst der verwaltete TbSync-Adapter die 25 Sekunden
für die einmalige Auswahl ab Ausgabe mit einer lokalen monotonen Uhr.
Ein Sprung der Systemuhr verkürzt oder verlängert diese Frist nicht mehr.
Die Frist gilt bis zur Übergabe an den Anbieter. Ist die Wirkung unklar,
kann der Zustand weiterhin abgefragt werden.

Im isolierten Test mit Dispatcher, Adapter und synthetischen Konten
traten vorher sieben Abweichungen in neun Zeitfällen auf, danach keine.
Die Prüfungen zur Konto- und Ordnerauswahl bestanden. Zwei Paketierungen
ergaben bytegleiche Erweiterungen für TbSync 5.3.8.6 und EAS 5.3.11.2.
Das prüft die Einrichtung, nicht den Abgleich echter Kontaktdaten oder
Kalendereinträge und auch nicht die Übertragung zwischen Geräten.

## Windows: Microsoft-Ordnerwahl bei laufender Kontoänderung (#292)

Seit `29daf9ec6` reserviert der verwaltete TbSync-Adapter die
Kontoänderung vor der ersten asynchronen Abfrage. Ist die Antwortfrist
der Bridge abgelaufen, kann die Kontoänderung beim Anbieter noch laufen.
Die Ordnerwahl wird dann abgelehnt und nicht später nachgeholt. Auch
ein dabei abgewiesenes Einmalticket ist verbraucht.

Mit dem regulären Dispatcher, dem Adapter und synthetischen Konten
ließen sich vier Überschneidungen und eine erneute Ticketverwendung
reproduzieren. Nach der Korrektur blieben alle fünf aus. Die Konto- und
Ordnerprüfungen bestanden. Zwei getrennte Paketierungen ergaben je
bytegleiche Erweiterungen für TbSync 5.3.8.5 und EAS 5.3.11.2.

Das betrifft die Einrichtung. Noch offen sind die dauerhafte Zuordnung
der ausgewählten Quellen und die Prüfung tatsächlicher Kontakt- und
Kalenderdaten mit unabhängiger Rücklesung auf Windows und Linux.

## Kalenderauswahl und Thunderbird-Profilkanal (#1408, #273)

Seit `acc6ced1e` ändert ein Klick auf Linux und Windows nur noch
die gewählte Kalenderquelle. Fehlt ein anderer Kalender vorübergehend
in der Liste, bleiben seine Auswahl und gegebenenfalls seine Rolle als
primärer Kalender erhalten. Die ausdrückliche Abwahl bleibt möglich.

Im isolierten Vergleich stieg das Ergebnis je Oberfläche von 5/12
auf 12/12. Im gemeinsamen DOM-Lauf bestanden 26 Regressionen sowie
zehn Speicher- und Wiederöffnungszyklen mit simulierter Bestätigung.
Die Linux-/Windows-Vertragsprüfung einschließlich Neugenerierung bestand.

Die Windows-Bridge verwirft seit `07fb0d160` Quelllisten, die nicht
zum angefragten persönlichen oder verwalteten Profilkanal passen.
Vorher wurden sechs falsche Kombinationen angenommen. Danach bestanden
drei .NET-Prüfgruppen und der native Windows-Pipetest. Das sind keine
Tests mit echten Konten oder installierten Paketen. Die gesonderte
Importwahl für dauerhafte Synchronisierung ist damit nicht umgesetzt.

## Linux: Getrennte Medienbestätigungen (#937, #930)

Seit `290162d8b` gilt die Bestätigung für Bildstapel nicht mehr als
Bestätigung für gemeinsame Medieneinstellungen. Das betrifft sowohl den
direkten Zugriff auf die Einstellungen als auch den Aufbau des Transports.
Beide Fälle ließen sich mit einem synthetischen Telefon über eine echte
Socket-Verbindung reproduzieren. Nach der Korrektur bestanden alle 86
Prüfungen zur Aushandlung, zum Transport und zu den Einstellungen.

Die Änderung erteilt keine Dateirechte und aktiviert keine neuen
Übertragungswege. Die automatische Übernahme neuer Fotos und der
ursprüngliche SQLite-Konflikt sind damit noch nicht abschließend geprüft.

## Linux: Zeitplan für Medienhinweise (#937)

Der Zeitplan ordnet Bestandshinweise seit `e124d8d7a` der konkreten
Empfangsvereinbarung zu. Wird sie neu ausgehandelt, gelten alte Hinweise
auch bei gleichen Einstellungen nicht weiter. Eine laufende Übertragung
behält ihren Platz bis zum tatsächlichen Ende.

Sieben Fehler bei verschachtelten Rückrufen und ungültigen Rückgabewerten
ließen sich im ersten Entwurf reproduzieren. Nach der Korrektur bestanden
25 Zeitplan- und 13 Empfangstests. Das reguläre Prüfintervall bleibt bei
60 Sekunden. Der Zeitplan allein beobachtet noch keine neuen Fotos.
Die Anbindung an Notes und der Test mit Offline-Aufnahmen stehen aus.

## Windows: Thunderbird-Cache in der Ersteinrichtung (#1407)

Nach Wahl von Thunderbird sucht der Assistent seit `2aa27e7d4` wie
der reguläre Import nach `local.sqlite` und `cache.sqlite`. Das betrifft
die einmalige Vorschau, nicht die dauerhafte Quellenbindung.

Der native Windows-Test mit einem künstlichen Profil reproduzierte
zunächst den fehlenden Cache-Kalender (Job 161234069297). Mit der
Korrektur bestanden beide Gruppen (Job 161235085892): lokaler Kalender,
Cache mit und ohne Adressbuch sowie Thunderbird-Schema 23. Drei weitere
.NET-Hostgruppen einschließlich der Ersteinrichtung bestanden. Die
Quellauswahl für das Windows-Archiv enthielt alle sechs geprüften Dateien.
Die sichtbare Vorschau im installierten Paket ist separat zu prüfen.

## Linux: Schreibkonflikt vor dem ersten Bilderauftrag (#930)

Belegt ist ein enger Fall: Ein zweiter Schreiber belegt die SQLite-Datenbank
beim ersten `BEGIN IMMEDIATE` der automatischen Bilderausgabe. Nur wenn noch
keine Stufe angelegt und nichts versandt wurde, darf derselbe Worker nach
vollständigem Abbau und einem neuen Signal die Aufnahme einmal erneut prüfen.
Das Signal allein ist keine Freigabe. Buch, Quelle, WLAN-Wahl, Zuordnungen,
Rechte und ursprüngliche Frist müssen weiterhin passen.

Ohne SQLite-Konstante oder vollständige Fehlerangaben bleibt es beim
ursprünglichen Fehler. Alle 15 Prüfungen dieser Unterscheidung mit
simulierten Schnittstellen und die echte SQLite-Sitzung bestanden.

94 unterschiedliche Linux-Fälle und neun synthetische Sitzungsfälle wurden
auf den Teilständen geprüft. Nach Verbindung mit der Foto-Stopp-Korrektur
blockierte STOP unter der Dateisperre vor und nach der erneuten Prüfung.
Eine bytegleiche Ersatzdatei wurde abgewiesen. Ohne Unterbrechung wurde ein
Bild bis zur Rücklesung und Archivierung übertragen. Kein Wiederholen nach
Versiegelung oder Versand. Die Ursache des damaligen gemischten Gerätelaufs
ist damit nicht bewiesen.

## Foto-Stopp unter Linux und KDE-Status (#914, #930, #192)

Der erste lokale Foto-Stopp wartet nicht mehr auf den Dateileser.
Gleichzeitige Zugriffe teilen eine Sitzung. Nach dem Schließen bleibt eine
bereits veröffentlichte Sitzung für Status und Abschluss erreichbar, nimmt
aber keine weiteren Aktionen an. Im isolierten Linux-Lauf bestanden 109
Fälle aus fünf Modulen einschließlich gleichzeitiger Erzeugung und Schließen.
Das ist kein Nachweis eines dauerhaften Widerrufs oder einer installierten
automatischen Foto- und Videoübertragung.

Der MCP-Vertrag unterscheidet die Fähigkeit der KDE-Integration von den
aktuellen Empfangseinstellungen und einer tatsächlichen Bestätigung.
Je zehn isolierte Statusfälle auf beiden Oberflächen und beiden Quellständen
(vor dieser Änderung und 2.0.34) bestanden. Keine neue Geräteaktion.

## Windows: Quellarchiv, Prüfdauer und Wörterbuch (#891, #899)

Der unsignierte CI-Transport prüft ein frisch erzeugtes Archiv vollständig
im Paketkontext. Eine zweite, unabhängige Extraktion prüft die automatische
Quellenauswahl mit eigener Test-DLL und einem unmarkierten Anwendungsbau.
Die regulären Standalone- und Releaseprüfungen bleiben vollständig.
Die Auswahl `--only` kennzeichnet Teilläufe ausdrücklich als `TARGETED`.
Die Zielordnerfrist beträgt weiterhin 60 Sekunden.

Windows-Lauf 52118896004: 664/664 Core-Gruppen und 173/173 Webprogramme,
zusätzlich 12/12 Gruppen und 15/15 Programme im Standalone-Kontext.
Beide Linux-Paritätsprüfungen liefen aus dem Archiv. Der Android-Codec
und die Linux-Providerprüfung waren dort nicht anwendbar.
Transport: 4552 s; die beiden Prüfschritte in Lauf 52108514398
benötigten zusammen 7988 s. Unterschiedliche Runner, keine Zeitgarantie.

Wörterbuchprüfung im Checkout und aus dem Archiv: Exitcodes 2, 2.
Nur im unsignierten Transport darf eine fehlende Sprache (2) den Bau
fortsetzen. Der Anwendungsselbsttest aus dem endgültigen ZIP und die
native GUI-Abnahme sind damit nicht bestanden.

## Linux: Abbruch der gemeinsamen Foto- und Video-Vorabfrage (#931, #934)

Bei verlorenem lokalem Nachweis konnte die Vorabfrage den wartenden
Aufrufer bis zum Fristende warten lassen. Nach einem Lesefehler konnte
dieselbe Anfrage sogar wieder gültig werden. `4c020f6f8` beendet sie
jetzt dauerhaft und weckt den Aufrufer. Eine einzelne unpassende Antwort
verwirft dagegen nicht die noch gültige Anfrage. Auch nach einer lokalen
Prüfung muss die Frist weiterhin gelten.

Vor der Korrektur scheiterten sechs der 26 Linux-Fälle, danach bestanden
alle 26 einschließlich der isolierten Verbindungsprobe. Die Zehnsekundenfrist,
die Nachrichtenformate und die gespeicherten Freigaben bleiben unverändert.
Dieser Befund ist vom Uhrversatz der Geräte zu unterscheiden. Der installierte
Originaltransfer und sein Wiederanlauf stehen noch aus.

## SMS-Verlauf und Planung lesen (#192)

`organizer_data_read` liest auf Linux und Windows bereits gespeicherte
Einträge aus `smsVerlauf` und `smsPlanung`. Die Übersicht in `54b15c192`
unterscheidet das von der Abfrage am Telefon, dem Senden und dem Ändern
einer Planung. Ein Eintrag bestätigt keine Zustellung.

Die vorhandenen Prüfbelege für Seitenwechsel, Kennungen, Feldauswahl
und gesperrte Bücher wurden mit beiden Desktop-Quellen abgeglichen.
Die Linux-Probe las 14 Abfragen vor und nach vier bestätigten
Speicherungen mit gesperrtem Transport. Die Lesefunktionen sind
unverändert. Empfangsvorgaben und weitere Geräteaktionen bleiben offen.

## Status ausgehender SMS (#192)

Eine Rückmeldung vom falschen Versandweg konnte eine noch wartende
KDE-SMS im Verlauf als zugestellt markieren. Seit `f6e4225c9` prüfen
beide Desktop-Oberflächen die Auftragskennung und, wenn vorhanden,
die Gerätekennung. Widersprüchliche Kennungen bleiben auch nach dem
erneuten Öffnen ohne Wirkung. Verspätete Fehler nehmen eine bestätigte
Übergabe nicht zurück.

Die Dialogtests mit synthetischen Nachrichten prüfen auch gelöschte
Pläne, geleerten Verlauf und einen inzwischen bearbeiteten Entwurf.
Ein Plan ohne Verlauf enthält keine Versandgerätekennung. Die Übergabe
an den Versanddienst belegt keine Zustellung beim Empfänger.

## Tablet-Webprojektion nach der Startabgleich-Änderung (#1402)

Nach `be42a34cb` brach die Ableitung der Tablet-Oberfläche am alten
Funktionskopf von `starteSync` ab. Seit `b5e97ef9c` verlangt sie genau
die neue Signatur. Die alte und eine doppelte Signatur werden abgewiesen.
Die Tablet-Sperre für den noch nicht unterstützten Abgleich bleibt vor dem
Desktop-Code aktiv. Kontoeinrichtung und Quellenauswahl bleiben nutzbar.

Geprüft: reproduzierbare Webprojektion, vier Metadatenfälle und
272 Webprüfungen einschließlich des Kalenderexports mit der bisherigen
Referenz. Keine Android-Laufzeit- oder Paketabnahme.

## Ausgehende KDE-SMS im Verlauf (#192)

Gleiche Nummer, gleicher Text und zwei Minuten Abstand reichen nicht aus,
um einen Telefonverlauf einem Sendeauftrag zuzuordnen. In der Gegenprobe
blieb von vier unterschiedlichen Nachrichten nur eine erhalten. Seit
`d3ce82ee6` bleiben die Geräte-, Gesprächs- und Nachrichtenkennungen
getrennt. Eine erneute Übermittlung derselben Kennung erzeugt keine
weitere Zeile. Eine Statusantwort erreicht weiterhin ihren Auftrag.

Die Dialogtests mit synthetischen Nachrichten liefen auf beiden
Desktop-Oberflächen. Ohne gemeinsame Auftragskennung können Auftrag und
Telefonverlauf beide sichtbar sein. Keiner der Tests belegt eine Zustellung.

## Hinweise und Warnungen im Hindi-Handbuch (#923)

Auf vier Seiten zu Notes hatten Hinweise und Warnungen andere
Hervorhebungen als im englischen Ausgangstext. Seit `e71f07c2a`
stimmen Art und Reihenfolge der Kästen beim Teilen, im Posteingang,
beim persönlichen Abgleich und bei Konflikten überein. Die Prüfung
vergleicht die übersetzten Texte und die sichtbaren Seiten in allen
20 Sprachen für Linux, Windows, macOS und Tablet. Die 19 übersetzten
Kataloge und die Windows-Webkopie wurden aus den Quellen abgeglichen.
Eine vollständige redaktionelle und gedruckte Abnahme bleibt offen.

## Linux-Anrufaudio (#1405)

Auf `be15f9d94` scheiterten fünf der sechs gezielt geprüften Fälle.
Seit `8000f61f9` verwenden die Tests pro Sitzung ein eigenes Kanalobjekt
und unterscheiden die Gerätebestätigung durch Kopplung von der Wahl des
Audiowegs. Alle 84 pytest-Fälle bestanden. Die gespeicherte Abwahl blieb
nach erneutem Lesen erhalten, die lokalen und entfernten Rechte unverändert.
Die Prüfung vergleicht auch die Modullisten für DEB, RPM, Flatpak und
AppImage mit und ohne optionale Medienfunktionen. Sie ersetzt weder eine
Paketinstallation noch ein Gespräch über ein echtes Bluetooth-Gerät.

## Anrufe nach Verbindungswechsel unter Linux (#1404, #192)

Auf `677548e39` brach der Test beim Aufräumen des alten Kanals ab.
Der benachbarte Fall für einen Anruf während des Verbindungsaufbaus bestand.
Seit `fe80b2341` zeichnet der Test den Aufräumaufruf auf und prüft,
dass er genau einmal den alten Kanal betrifft. Der gezielte pytest-Nachlauf
bestand: Die alte Aktion ist ungültig, erst ein neu beobachteter Anruf
lässt sich wieder bedienen. Nur der Test wurde geändert. Die Freigabe
echter Dateiressourcen, ein Gespräch am Telefon und die installierten
Desktop-Pakete sind damit nicht geprüft. Die Geräteabnahme bleibt bei #192.

## Dateiimport auf dem Mac und Windows-Prüfnachlauf (#917, #1165, #1403)

Die Mac-Oberfläche ließ sich mit den geänderten Start- und Importfunktionen
nicht mehr erzeugen. Seit `f64acd8d9` berücksichtigt die Projektion auch den
Besitzer des jeweiligen Auftrags. Die Tests erzeugen eine passende
Updateanfrage über eine lokale Testbrücke, statt eine unaufgeforderte
Antwort einzuspielen. Die Mac-Beta erhält dadurch keinen eigenen Updater.

Im [Mac-Prüflauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52084221645)
bestanden auf Intel und Apple Silicon jeweils alle 18 Tests. Zwei davon
nutzten WKWebView mit temporären Testbüchern. Geprüft wurden unter anderem
VCF und LDIF mit verzögerten Antworten, Speicherquittung und erneutem
Öffnen. Die Dateien waren vorgegeben. Die Auswahl im installierten Paket
und die Sammelentscheidung über mehrere Seiten sind noch zu prüfen.

Der [Windows-Nachlauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52071528694)
auf `fbb1d7388` bestand im Quellarchiv und beim Bau des Transportpakets
jeweils 664/664 Core-Gruppen und 173/173 Webprogramme. Der installierte
Windows-Kandidat muss den Lotus-Import mit vertauschten Titel- und
Textgrenzen noch über den Dateidialog und einen Prozessneustart nachweisen.

## GTK-Test für aufeinanderfolgende Erinnerungen (#1178)

Der Test plant den Schließklick erst, wenn GTK das erste Fenster gemeldet
hat, und prüft, dass der Klick tatsächlich ausgeführt wurde. Damit kann
die Probe den Zeitgeber des ersten Fensters unabhängig vom Aufbau des
zweiten prüfen. Neun von neun GTK-Fällen bestanden unter Xvfb. `f172dc074`
ändert nur den Test, nicht die Anzeige oder die Dauer der Erinnerungen.

## Verspätete Antworten der Updateprüfung (#1399)

Nach einem Buchwechsel konnte das Ergebnis der alten Prüfung im neuen
Buch erscheinen und dort einen Speicherauftrag auslösen. Linux und Windows
ordnen die Antwort jetzt über eine Auftragskennung zu. Die Oberfläche
übernimmt sie nur einmal und nur für das Buch und die Wiederherstellungsepoche,
in denen die Prüfung begann. Auch eine erneute Öffnung mit identischem Inhalt
ist ein Buchwechsel.

Ein früher Abgleich in derselben Epoche lässt den noch ausstehenden
Starttermin und den Handbuchhinweis bestehen. Er übernimmt aber keine
laufende Prüfung für das neu aufgebaute Buch. Ein erneuter manueller
Auftrag erhält eine eigene Kennung. Ältere Oberflächen können den nativen
Aufruf weiterhin ohne Kennung nutzen.

Geprüft mit beiden Desktop-Oberflächen im DOM-Test, Linux-Threads und
einem isolierten Windows-Prüfhost mit lokalem Manifest. Die Proben belegen
keine Änderung einer echten Nutzerdatei, keinen Paketstart und keine
Installation. Eine laufende native Prüfung wird nicht zurückgenommen.

## Windows-Speicherphasen im ASR-Prüfhost (#1398)

Der Prüfer suchte in `SaveAsync` noch nach einem entfernten Quelltextanker
und erreichte deshalb den Build nicht. Jetzt übernimmt er den aktuellen
Speicherweg. Nur im negativen Kontrollfall fehlt der Vergleich der
gespeicherten Wiederherstellungsepoche. Dort überschreibt die alte Fassung
das synthetische Buch. Der unveränderte Speicherweg verweigert dieselbe
Änderung auch nach dem Wiederöffnen.

66/66 Fälle im isolierten .NET-Host auf Linux: 62 bisherige Phasen- und
Reparaturfälle, die Epochenprobe und drei GUI-Aufträge mit Kennung, darunter
die Archivvorschau vor dem Import. Echte Testdateien, SQLite und
Verschlüsselung, keine Windows-Oberfläche oder echten Telefonübertragungen.

## Wiederherstellung und gleichzeitige MCP-Schreibaufträge (#1394)

Nach dem Bestätigen eines Journalstands konnte eine MCP-Notiz noch einen
Speicherauftrag für das bisherige Buch auslösen, solange die native Antwort
fehlte. Der Fehler war in beiden Desktop-Oberflächen reproduzierbar. Die
Probe simulierte die Speicherquittung; sie belegt keinen Datenverlust.

Journal, Sicherung und Gesamtarchiv reservieren jetzt den Auftrag vor der
Übergabe. Nur die zugehörige Antwort darf den Vorgang abschließen. Ein
eindeutiger Abbruch gibt Schreibzugriffe wieder frei, ein fehlender oder
unklarer Abschluss nicht. Die Windows-Archivvorschau bleibt von der
eigentlichen Übernahme getrennt. Die Mac-Projektion behält ihren eigenen
Übergabe- und Speicherweg.

Die Gegenprobe meldet bei geschlossenem Dialog `native_busy` ohne weiteren
Speicherauftrag. Vor dem Versuch und nach der negativen Antwort funktioniert
die Kontrollnotiz. Geprüft wurden außerdem die Linux-Wiederherstellungslogik,
15 Archivfälle im isolierten Windows-Prüfhost, beide Weboberflächen unter
WebKitGTK sowie die Mac-Webprojektion in jsdom. Das ersetzt keine Abnahme
installierter Pakete. Die ältere Windows-Speicherphasenprobe wird unter
#1398 getrennt behandelt.

## Schulferienprüfungen für Linux, Tablet und Mac (#1396, #1397, #860)

Die Prüfer vergleichen jetzt alle 60 Ferienperioden aus acht gespeicherten
Abrufen für Belgien und die Niederlande einzeln nach ID. Datum und Titel
allein sind nicht eindeutig. Der bisherige Swift-Prüfer brach deshalb auf
Intel mit einem doppelten Schlüssel ab. Unter Linux fehlten außerdem drei
Hilfsfunktionen im Prüfer.

Auf Tablet und Mac prüfen die Tests die amtlichen Schulferienquellen für
Masowien und beide Prager Teilgebiete getrennt von der Abdeckung öffentlicher
Feiertage. Ohne Region wird keine Schulabdeckung angenommen. Die bisherigen
Grenzfälle für OpenHolidays bleiben mit einer leeren Quellenliste geprüft.

Offline-Ergebnisse: Linux 90/90 Gruppenfälle und 22/22 Quellenfälle,
Tablet-JVM 139/139, Swift auf macOS 15.8.3 (Intel) 126/126. Der ARM-Job
erhielt keinen Runner. Keine Änderung an Produktlogik oder Katalogen,
keine Abnahme installierter Pakete.

## Windows – Schulferien mit gleichen Anzeigenamen (#1395, #860)

Der Test vergleicht jede Ferienperiode einmal anhand ihrer Quell-ID.
Belgien liefert 16 unterschiedliche Perioden, aber nur 13 Kombinationen
aus Anfang, Ende und englischem Titel. Die Produktlogik blieb unverändert.

Alle 60 Ausgaben aus acht gespeicherten BE-/NL-Abrufen stimmen einzeln
mit ihren Quellen überein. Mit dem korrigierten Test bestanden 90/90
Gruppenfälle statt 89/90. Die benachbarte Abdeckungsprüfung bestand
mit unveränderten Eingängen (149/149). Die separate Gegenprobe akzeptierte
eine umgekehrte Reihenfolge und lehnte 13 fehlerhafte Varianten ab.
Das sind .NET-Hosttests mit simuliertem HTTP, keine Live-Providerprüfung.
Die verwandten Prüfungen für Linux, Mac und Tablet verfolgt #1396.

## Linux – Thunderbird-Adressbuch ohne Kalenderdatenbank (#1392)

Der leere Tabellenleser akzeptiert jetzt dieselben drei Argumente wie
der SQLite-Leser. Ein fehlender Kalender verhindert den Import vorhandener
Adressbücher nicht mehr. Die fehlende Cache-Datei wird nicht angelegt.

Der synthetische Import scheiterte auf `4df937dd3` mit `TypeError`.
Mit `62899d324` bestanden 119 unterschiedliche Setup- und Importfälle
auf Ubuntu 24.04 ([CI](https://github.com/maik3531/Magnolie-Organizer/actions/runs/52022521692)).
Acht zusätzliche Prüfungen mit fehlenden, unbekannten oder beschädigten
lokalen und Cache-Datenbanken bestätigten leere Ergebnisse und unveränderte
Quellen. Der aktualisierte Linux-Quellhash stimmt mit der neu erzeugten
Windows-Vertragsdatei überein. Das ist keine installierte Paketprüfung.

## Windows – Statusabfrage während der Kontoanmeldung (#275, #963)

Schlägt eine Statusabfrage fehl, bleiben die laufende Anmeldung oder die
Vorbereitung der Kontokomponenten aktiv. Nur der Status wird erneut abgefragt,
nicht die Anmeldung oder die Kontoentfernung. Eine ausdrückliche Ablehnung
beendet den Vorgang weiterhin.

Auf `7d85c4755` bestanden ohne die Korrektur 4 von 17 neuen Fällen, mit ihr
alle 17. Kontoverwaltung, Microsoft-Anmeldedialog und Sync-Einstellungen
bestanden ebenfalls. Die Weboberflächen liefen mit simulierten nativen
Antworten und Zeitgebern. Echte Provideranmeldung und Paketprüfung bleiben
in [#275](https://github.com/maik3531/Magnolie-Organizer/issues/275) offen.
[Testfälle und Grenzen](contracts/windows-account-status-retry-275.md).

## Gespeicherte ICS-Ausnahmen mit getrennten lokalen IDs (#1333/#465)

Beim Laden bleiben getrennt gespeicherte ICS-Ausnahmen mit verschiedenen
lokalen IDs erhalten, auch wenn sie dieselbe externe Ausnahme bezeichnen.
Damit bleiben bis zu einer ausdrücklich bestätigten Reparatur beide
Datensätze einschließlich Aufgabenverweisen und unbekannter Felder erhalten.
Ein erneuter Import mit mehrdeutigem Ziel lässt das Paar unverändert.
Beim erneuten Import eines eindeutig zugeordneten Vorkommens bleiben dessen
lokale Aufgaben- und Kontaktverweise erhalten. Eine abweichende Wiederholungs-ID
unter derselben gespeicherten UID überschreibt das Vorkommen nicht.
Unabhängige Termine lassen sich weiterhin importieren.

Kalender, Übersicht und Druck zeigen zwei bis auf die lokale ID identische,
qualifizierte Ausnahmen einmal. Abweichende Ausnahmedaten, Quellen, Aufgaben,
Alarme oder andere Felder bleiben getrennt sichtbar.

Geprüft sind die Save-/Neuöffnungswege beider Desktop-Weboberflächen und der
erzeugten Mac-/Tablet-Oberflächen mit synthetischen Speicherbestätigungen.
Linux plant für exakt gleiche Alarme solcher Ausnahmen eine Meldung pro
Alarmart und tatsächlichem Zeitpunkt und erkennt einen vorhandenen Beleg
unter jeder der lokalen IDs an. Der geschützte Weckerauszug enthält dafür nur
einen Hash. Geprüft sind persistente Belege, die Rücknahme nach fehlgeschlagener
Zustellung, getrennte START-/END-Alarme und verschiedene Instanzen in der
Herbststunde. Unter Linux liest der Wecker Buch und Belege unter derselben
Sperre und erkennt auch eine ersetzte Datei mit gleicher Größe und
Änderungszeit. Die Mac-Oberfläche bindet die fällige Ausnahme an den
bestätigten Buchstand. Der native Pfad prüft den gespeicherten Stand und
reserviert getrennte Belege für Alarmart und tatsächlichen Zeitpunkt vor der
Übergabe an macOS. Der Beleg berücksichtigt beide exakt übereinstimmenden
lokalen IDs. Schulferien behalten ihre eigene Belegdatei und Freigabe.
Mac und Tablet verwenden für relative Alarme dieselbe
ICS-Zeitberechnung; gleichzeitig fällige Standard- und END-Meldungen sowie
die beiden Vorkommen der Herbststunde bleiben unabhängig. Der Windows-Planer
fasst exakt gleiche absolute, Standard-, START- und END-Meldungen zusammen
und behält beide lokalen Quittungen in der Zustandsdatei. Geprüft sind
direkter Planer, Laufzeit- und
Hintergrundprojektion in einem begrenzten Hosttest. Der Tablet-Vault hält
die zwei Buchzeilen unverändert und bündelt exakt gleiche absolute,
Standard-, START- und END-Alarme erst beim Speichern. Ein alter Beleg unter
einer der lokalen IDs gilt für absolute Alarme weiter;
bei Wegfall einer Kopie bleibt der Beleg für dieselbe gespeicherte Ausnahme
wirksam. Für eine gebündelte Meldung schreibt der Android-Empfänger den
Beleg vor dem Aufruf der Systembenachrichtigung, damit ein Neustart im
unbestätigten Zeitfenster die Meldung nicht wiederholt. Verschiedene Ausnahmen
bleiben auch bei gleichem Alarmzeitpunkt getrennt. DATE-Termine behalten ihr
Kalenderdatum; bei zeitgebundenen
Ausnahmen bleiben beide Vorkommen der Herbststunde und bewusst gleichzeitig
fällige Alarmarten getrennt. Geprüft sind die Web-Save-Brücke und der
verschlüsselte Vault im JVM-Hosttest. Auf dem Tablet kann die bestehende
native Bestätigung auch ein nachgewiesenes Paar mit derselben gespeicherten
UID reparieren. Vor dem Schreiben bleibt das exakte verschlüsselte Original
erhalten. Eindeutige Aufgabenverknüpfungen und Alarmbelege bleiben gültig;
unbekannte Verweise oder widersprüchliche Daten unterbinden das Angebot.
Der vorbereitete Tablet-Dialogtest prüft Abbruch und Zustimmung, verschlüsseltes
Original, Aufgabenverweis und unbekanntes Feld nach einem echten Prozesswechsel.
Unter Linux kann der native Dialog beim sichtbaren Start oder Entsperren ein
exakt nachgewiesenes Paar zur Reparatur anbieten. Ein Start im Tray öffnet keinen
Reparaturdialog. Die Zustimmung gilt für denselben
gespeicherten Buchstand. Der Speicher-Worker prüft die exakte Sicherung, erhält
eindeutige Aufgabenverweise und übernimmt passende Alarmbelege. Ein unterbrochener
Belegwechsel wird am tatsächlichen Primärstand erkannt. Geprüft sind Abbruch
und Zustimmung im GTK-Dialog, Entsperren in einem neuen Prozess und Fehler
vor und nach dem Schreiben. Windows bietet die Reparatur beim sichtbaren
Öffnen oder Entsperren an und prüft nach Zustimmung noch einmal die exakten
Primärbytes. Der eigene Wiederherstellungsstand und passende Alarmbelege
bleiben auch nach einem unterbrochenen Schreibvorgang auswertbar. Im
Windows-Quell-Hosttest liefen Speicher-, Archiv- und Weckerpfad mit
synthetischer Dialogantwort. Für Mac ist die Reparatur eines nachgewiesenen
Paares beim sichtbaren Öffnen oder Entsperren im Quellpfad vorbereitet.
Der Dialog folgt auf die Prüfung des vorgeschlagenen Buchstands durch dieselbe
Normalisierung wie beim Öffnen. Die Reparatur sichert das Primäroriginal,
übernimmt belegte Links und bindet Alarmbelege an den exakten Primärwechsel.
Swift-Kompilierung, der echte Mac-Dialog samt Kaltstart, die installierte
Windows- und Tablet-Abnahme und die Paketprüfungen stehen noch aus.

## Notes und Tablet prüfen maskierten Unicode beim Telefonrahmenlesen (#1337)

Der gemeinsame Rahmenleser weist einzeln maskierte Surrogate in Schlüsseln
und Stringwerten beim Lesen ab, bevor sie etwa als Name einer Einladung
weitergegeben werden. Gültige maskierte Supplementzeichen und getrennte
Unicode-Schreibweisen bleiben erhalten. Die Kotlin-Hostprobe prüft den
Rahmenleser und den Einladungsvertrag mit synthetischen Eingaben.
Die native Abnahme bleibt offen.

## Tablet-Kontakte erst nach verschlüsselter Sicherung entfernen (#1215)

Vor der lokalen Löschung einer Kontaktkarte erstellt das Tablet eine eigene
verschlüsselte Kopie des aktuellen Buchs. Die Karte bleibt bis zur passenden
Bestätigung für diese Sitzung und Revision erhalten. Der Papierkorb kann
die Karte und einen noch verfügbaren Aufgabenverweis wiederherstellen.
Der installierte Ablauf ist getrennt zu prüfen.

## Versionsprüfung in isolierten Paketprüfungen (#1186/#810)

Der Notes-Webcam-Paketprüfer lädt die gemeinsame Versionsprüfung aus
dem jeweils geprüften Quellbaum und lehnt ein fehlendes Modul ab.
Die synthetischen Release-Belege enthalten die einheitlichen
Versionsangaben und prüfen damit weiterhin die ursprünglichen
Ablehnungsfälle an der tatsächlichen Freigabegrenze.

## Windows-Quellprüfung für den lesbaren SMS-Ausschnitt (#892)

Die Windows-Handbuchprüfung erwartet den erneuerten SMS-Ausschnitt mit
seiner exakten Prüfsumme. Die Prüfwerte für die anderen Bilder, die
geschützten Seiten und ihre Container gelten weiterhin unverändert.

## Lesbare Abbildungen im Handbuch (#892)

Das SMS-Beispiel zeigt den geschriebenen Text mit der roten
Rechtschreibmarkierung als Ausschnitt. Abbildungen lassen sich im Buch
antippen oder per Tastatur öffnen und in Originalgröße betrachten.
Das deutsche Beispiel wurde in GTK/WebKit bei 1280 × 892 geprüft.
Die installierte Paketabnahme bleibt offen.

## Kopplungsschlüssel und Freigaben im Handbuch (#1330/#923)

Das Kopplungskapitel beschreibt den geprüften Schlüssel pro gekoppeltem
Notes-Telefon. Die alte Ein-Telefon-Grenze passt nicht zum Kontaktabruf
mit mehreren eigenen Telefonen. Der Abschnitt unterscheidet weiterhin
Notes-Kopplung, Magnolienbaum und KDE Connect und erklärt, welche Freigaben
einzeln gewählt werden. Einführung und Vertiefung sind in allen 20
Handbuchsprachen verfügbar und in den vier Editionsvarianten geprüft.

## KDE Connect – Dateiempfang (#756/#916)

Vollständig geprüfte Angebote für Einzeldateien und Dateilisten bleiben nach
Ende des Kontrollkanals auswählbar, solange Paarung, Empfangsfreigabe und Frist
gelten. Unvollständige Sammlungen bleiben an ihren Kontrollkanal gebunden.
Windows prüft beim Wiederöffnen aus dem Tray noch gültige Angebote.

Auf Basis von `317ae4831` bestanden unter Linux vor der Korrektur 18 von 24
lokalen TLS-Fällen, danach alle 24. Weitere 192 Prüfungen decken den Prüfläufer,
das KDE-Backend, den Hintergrunddienst und die Stifteingabe ab. Die sieben
betroffenen Windows-Dateien stimmen bytegleich mit der geprüften Vorbereitung
überein. Paketprüfung und Abnahme mit der echten Telefon-App einschließlich
nativer Zielwahl und Dateisystemzugriff bleiben offen.

## Telefonkontaktindex bei geänderter Kopplung (#1324)

Unmittelbar vor dem ersten automatischen Kontaktindexabruf prüfen Linux und
Windows erneut die aktuelle Quelle und Freigabe. Ein Schlüsselwechsel während
der lokalen Prüfsummenberechnung verhindert schon den Abrufauftrag. Dies ist in
beiden Desktop-Weboberflächen mit synthetischer Gegenstelle geprüft; der
installierte Providerabgleich bleibt in #276 offen.

## Automatischer Kontaktabruf mit mehreren eigenen Telefonen (#276/#1322)

Linux und Windows entscheiden beim automatischen Abruf unter den aktuell
leseberechtigten Notes-Telefonen, für deren Kopplung die Automatik
eingeschaltet ist. Ein zweites lesbares Telefon mit ausgeschalteter
Automatik blockiert das freigegebene Telefon nicht mehr. Die manuelle
Auswahl und die bestehende KDE-Ersatzentscheidung bleiben erhalten.
Auf Basis von `317ae4831` in beiden Desktop-Weboberflächen reproduziert
und nach der Korrektur mit Kontaktfoto-Abruf, Importvorschau und
Kontaktwerttransport geprüft. Der Abgleich mit echten Android-Kontakten und
das Ausweichen zwischen Internetkonto und WLAN bleiben in #276 offen.

## Gemeinsame Organizer-Version vor Paketbau prüfen (#1186/#810)

Die regelmäßigen Paketprüfungen gleichen die sichtbare Organizer-Version
zwischen Linux, Windows, macOS, Tablet und Handbuch ab. Die macOS-Buildnummer
und der Android-Versionscode bleiben eigene Upgrade-Werte. Die gemeinsame
Quellversion `2.0.30` ist keine Freigabenummer; die Produktionsvorläufe
weisen die bereits veröffentlichte Version und den alten Mac-Build zurück.
Geprüft sind die Linux-Paket- und Versionsfälle, der Tablet-Quellbeleg und
Produktionsvorlauf sowie die Mac-Projektion. Signierte Pakete und native
Vorgänger-Upgrades bleiben getrennte Abnahmeschritte.

## Reguläre Mac- und Tablet-Quellordner (#1186)

Die Mac- und Tablet-Quellen liegen unter
`magnolie-organizer-macos` und `magnolie-organizer-android-tablet`.
Neuere Kalender-, Kontaktfoto- und Sperrbildschirmdateien ziehen unverändert
mit um. Die registrierten App- und Paketidentitäten, Versionsnummern und das
verschlüsselte Tablet-Format bleiben erhalten. Der Mac-Build verwendet den
regulären App- und Executable-Namen. Signierte Pakete und die native
Vorgänger-Abnahme folgen getrennt in #810.
Beim ursprünglich geprüften reinen Ordnerwechsel auf `317ae4831` blieben
die Tablet-Webausgaben bytegleich; auf dem Mac änderte sich nur das
Eingabeverzeichnis des Importhelfers im Manifest. Die Übernahme auf die
Basis nach #1328 erhält auch die aktuellen Desktop-Quellen zum Kontaktabruf
und den regionalen Kalendertest.

## Linux-Videotest: Ziel-Tooltip und gemeinsamer Start (#1318)

Der gezielte Browser-Test prüft den gewählten Zielpfad im Tooltip der
Ordneraktion und die gemeinsame Aktion für ausgewählte Foto- und Videoalben.
Leere Videoalben lassen einen Fotoabgleich zu; ohne Alben bleibt der Start
gesperrt. Vier Linux-/Windows-Sprachfälle und 19 erzeugte Kataloge sind geprüft.
Produktverhalten und installierte Medienabnahme sind davon getrennt.

## Hinweise zum persönlichen Notes-Abgleich (#1238)

In Linux und Windows erklärt der Hinweis, dass nur das Gerät nachfragt,
das seine Kopie einer Notiz oder Aufgabe verlieren würde. Die Erfolgsmeldung
bestätigt den persönlichen Abgleich. Beide Meldungen sind in allen 20
Oberflächensprachen geprüft; mit der Kalenderkorrektur bestehen zwölf
Desktop-Webfälle. Abgleich und installierte Geräteabnahme bleiben separat.

## Regionale OpenHolidays-Hosttests laden die Periodenhelfer (#1327)

Die Testprobe lädt die echten Helfer für Schulferien-ID und Datumsbereich
zusammen mit der OpenHolidays-Auswertung. So laufen die vorhandenen
regionalen Antwort-Fixtures auch mit der Periodenprüfung aus #161.
Die Auswahl älterer Quellen für Vergleichstests bleibt möglich.

## Kalender: Wetter nur bei vorhandener Vorhersage (#1316)

Linux und Windows zeigen bei einem fehlgeschlagenen Abruf, ohne brauchbare
Vorhersage oder ohne freigegebenen Standort keinen Wetterkasten im Kalender.
Der Abruffehler wird mit Grund nativ protokolliert. Die automatische
Wiederholung und die Anzeige erfolgreicher Abrufe bleiben erhalten.
Der Wetterabschnitt des Handbuchs erklärt die ausbleibende Anzeige in
allen 20 Sprachen.
Geprüft sind die Desktop-Webtests, der Linux-Wetterabruf und die Mac-/Tablet-
Webprojektionen. Zwei nicht mehr verwendete Wettertexte sind in beiden
Desktop-Übersetzungen als obsolet erhalten. Die Windows-Vollständigkeitsprüfung
der Kataloge besteht mit den neu erzeugten Dateien; das vollständige
Windows-Paket-Gate und die native Port-Abnahme stehen separat aus.

## Kontaktabgleich und lokaler Papierkorb (#276)

Die Automatik ist pro gekoppeltem Telefon standardmäßig ausgeschaltet.
Eine einmalige Importvorschau zeigt Zuordnungen und Konflikte; Übernehmen
oder Abbrechen ändert die Einstellung für die Automatik nicht.

Lokale Karten können mit ihren Verweisen wiederhergestellt werden. Ist die
Option „nur vor endgültigem Löschen nachfragen“ aktiv, bleiben ohne Nachfrage
verschobene Karten bis zum manuellen Leeren erhalten. Ausstehende
Provider-Löschungen bleiben an ihre genaue Herkunft gebunden. Eine alte,
mehrdeutige UID allein berechtigt nicht zur Löschung einer anderen Karte.

Geprüft sind die Browseroberflächen von Linux und Windows, die Linux-
Abgleichsfälle und zwei gezielte CoreTests auf Windows x64. Der echte
Telefonanbieter und der separate native Tablet-Checkpoint (#1215) bleiben
offen.

## Windows-Archivtest: Kontaktgeburtstage (#964, PR #966)

Auf Basis `5251c8319` misst der Test Digest-Aufrufe, synthetische
Speicherbestätigungen und MCP-Antworten. Im regulären Fünfsekundenbudget
müssen Operation und letzte Transportpumpe rechtzeitig abschließen.
Der Vergleichsmodus `legacy` bleibt bei 100 Pumpen ohne Wiederholung.

Unter Linux x64 mit Node 22.23.2 und Bun 1.4.4 bestand der PR zunächst
je 20 Vertragsfälle. Der zusätzliche Grenzfall zeigte auf beiden Engines:
Bei 50 ms Budget akzeptierte der Test eine nach 51 ms zurückkehrende Pumpe.
Mit dem Reviewfix bestanden je 21 Fälle. Vor und nach der Integration
bestanden je 321 fachliche Prüfungen über beide Desktop-Webquellen.

Der [Windows-Messlauf](contracts/windows-contact-copy-measurements-964.md)
vom Dezember gehört zum früheren PR-Stand. Die Ursache des sporadischen
Archivabbruchs bleibt offen. Nächster Schritt: den integrierten Stand im
Windows-Archivjob prüfen und bei einem Abbruch die Operationsdaten auswerten.

## Windows: stabiler Ablaufzeitpunkt in der Medienprüfung (#1222)

Die Testanfrage berechnet beide Zeitstempel aus derselben Uhrablesung. Sie ist
damit schon abgelaufen, hat aber exakt die erlaubte Dauer von 60 Sekunden.
Der gezielte Windows-x64-Test auf dem vorab geprüften Quellstand war 1/1 grün.
Der quellgleiche Testpatch ist Bestandteil des gebündelten Windows-Prüfstands.

## Windows: native Test-DLL im Webtest wiederverwenden (#1311)

Quellarchiv und Transport übergeben ihren bereits gebauten Release-CoreTests
an die Webtests derselben entpackten Kopie. Die nativen Prüfbefehle laufen
weiterhin; der zusätzliche Debug-Build entfällt. Die PowerShell-Proben
bestätigen den quellgebundenen Pfad und die Wiederherstellung der Umgebung
bei Erfolg und Fehler. Der gemeinsame Windows-Lauf steht aus.

## Windows: Schreibfehler beim Kennwortwechsel (#1385)

Scheitert das Einrichten, Ändern oder Entfernen des Kennworts, prüft
der Organizer die Hauptdatei ohne Rückgriff auf die Sicherungskopie.
Ist die Datei verändert oder ihr bisheriger Stand nicht mehr belegbar,
bleibt die Sitzung bis zum Neustart gesperrt. Das gilt auch für wartende
Speichervorgänge und nachträglich eintreffende Erinnerungseinstellungen.

Auf Basis von `54558ef68` bestanden 93 Windows-Webtests unter Node sowie
die Prüfung des gesperrten Starts in 20 Sprachen. Im C#-Testhost unter
Linux bestanden außerdem 21 Unterbrechungsfälle, die gewöhnliche
Speicherung und zwei Gesamtarchivgruppen. Die native Windows-Prüfung
und die getrennte Linux-Journalprüfung stehen noch aus.

## Windows: GUI-Testdaten für Notes-Wiederherstellung wiederverwenden (#1309)

Die CoreTests erzeugen die acht Vektoren jeder tatsächlich benötigten
GUI-Variante einmal pro Prozess. Jede Testgruppe erhält eine eigene JSON-Kopie.
Die Hostprobe mit echten Linux- und Windows-Webquellen reduzierte 13
Generatorstarts auf drei (18,09 auf 3,94 Sekunden für diese Testvorbereitung).
Getrennte Quellen, unvollständige Vektoren und der bisherige Pfad für explizite
native Vektoren sind geprüft. Der gemeinsame Windows-Lauf steht aus.

## Windows: geprüftes Quellarchiv im CI-Lauf wiederverwenden (#1308)

Der Standalone-Archivlauf verwendet bereits die Windows-Kataloge aus derselben
Vorbereitung wie der anschließende Transportbau. Die Archivprüfung akzeptiert
danach weiterhin nur den exakten Dateibestand und identische Bytes.
Hostnachweis: Die bisherige Reihenfolge machte die archivierte POT-Datei
veraltet; nach der gemeinsamen Vorbereitung bleibt das geprüfte Archiv gültig.
Eine echte Quelländerung wird weiter abgewiesen.

## Handbuch: SMS und WhatsApp-Nachrichten planen (#1307)

Direkt nach „SMS mit KDE Connect“ erklärt eine gemeinsame Seite die SMS-Planung
in Magnolie und die separate Planung in der WhatsApp-App auf Android oder iPhone.
Sie nennt 10 Minuten bis 14 Tage, die Abhängigkeit von App-Version und
Freischaltung und die aktuelle Grenze bei WhatsApp Web und Whatsie. Alle
20 Sprachen einschließlich der Windows-Handbuchquelle wurden geprüft.

## Eindeutige Kontaktpersonen und Windows-Quellarchiv (#1214, #1213, #1260)

Linux und Windows vergleichen Kontaktpersonen anhand strukturierter Felder.
Ein Trennzeichen in einem Namen, einer Kontakt-ID oder im Status kann keine
verschiedenen Einträge mehr zusammenführen; echte Dubletten bleiben gefiltert.
Die Kontakteditoren prüfen auch den Speicherauftrag und das Wiederladen.
Im Standalone-Layout bestanden 34 Prüfungen zu Kontaktpersonen und
28 Prüfungen zum Namensabgleich beider Desktop-Ausgaben. Das Windows-Archiv
prüft dafür seine eingebettete Linux-Webquelle und die eigene Windows-Quelle.

## Dänische Gemeindeschulferien (#860, PR #1156)

Der Katalog ergänzt 115 Ferienzeiträume für Hjørring, Svendborg, Kolding,
Varde, Holstebro und Sønderborg. Alle 131 bisherigen dänischen Einträge
und die Daten der übrigen 35 Länder bleiben erhalten. Bei Gemeindewahl
liefert der Linux-Offlineabruf genau die zugehörigen Zeiträume. Ohne Wahl
bleiben regionale Hinweise als solche gekennzeichnet. Die Einträge belegen
keine vollständigen Schuljahre. Die Abwahl der Schulferien lässt gesetzliche
Feiertage und Abrufbereiche unverändert.

Geprüft: 119 Python-Kalendertests, alle 115 Intervalle im Einzelabgleich
und zehn Generatorausgaben für Linux, Windows, macOS und Android-Tablet.
Grundlage sind die im PR dokumentierten Quellenstände, kein neuer Abruf.
Die installierten Pakete wurden damit noch nicht geprüft.

## Schulferien: Einmalalarm und Windows-Katalogabgleich (#161)

Der vorhandene Einmalalarm-Quellstand ist mit der aktuellen öffentlichen
Basis zusammengeführt. Schulferien bleiben standardmäßig stumm und sichtbar;
der optionale Alarm verwendet die belegte Quellen- und Periodenidentität.
Die Android-Integration erhält sowohl die Prüfung der Zustellbelege als auch
das exakte verschlüsselte Buchabbild für die Kontaktsicherung.

Die Windows-Kataloge verwenden die vorhandenen Übersetzungen der
Quellwahltexte. Katalogprüfung und Web-Smoke sind grün. Linux: 245 Tests;
beide Desktop-Oberflächen: 22 Einmalalarm-Szenarien mit 266 Prüfungen und
22 Quellwahl-Szenarien mit 468 Prüfungen; Mac-Projektion: 104 Prüfungen.
Die native Prüfung und die Quellarchivprüfung bleiben getrennte Nachweise.

## macOS-Hinweise in den Einstellungen (#1301)

Zeitzonenverwaltung und Sicherheit nennen die reguläre macOS-Ausgabe.
Der Hinweis zur regionalen Zeitzonenauswahl und die Angaben zum
Verschlüsselungsumfang bleiben erhalten. Die erzeugte Oberfläche bestand
844 Hostprüfungen einschließlich beider sichtbarer Hinweise.

## Tablet: regulärer Dateivorschlag für verschlüsselte Sicherungen (#1296)

Der Android-Speicherdialog schlägt bei neuen verschlüsselten JSON-Sicherungen
den regulären Tablet-Dateinamen vor. Das verschlüsselte Format bleibt
kompatibel. 13 Quellen- und sechs JVM-Prüfungen bestanden.

## macOS: Name in verbleibenden Hinweisen vereinheitlicht (#1289)

Passwort-, Sicherungs-, Anhang- und einfache Kalenderexportmeldungen
verwenden die reguläre Bezeichnung. Die beschriebenen Funktionsgrenzen
gelten weiter. Elf Hostprüfungen bestanden.

## macOS: reguläre Produktkennung für neue Kalenderexporte (#1293)

Beide Mac-Encoder schreiben in neuen ICS-Dateien den regulären
Produktnamen in `PRODID`. Beide Encoder entsprechen danach bytegenau
der kanonischen Quelle. Drei Hostprüfungen bestanden.

## macOS: reguläre Bezeichnung in nativen Meldungen (#1289)

Die Profil-, Wiederanlauf- und Fehlermeldungen verwenden nun den regulären
Produktnamen. Bundle-ID, interner Programmname, Profil und Sicherungen bleiben
kompatibel. Elf Hostprüfungen bestanden; die native Paketabnahme bleibt offen.

## Tablet: reguläre Produktkennung für neue Kalenderexporte (#1290)

Neu erzeugte ICS-Dateien für Termine, Aufgaben und Jahrestage nennen die
reguläre Tablet-Ausgabe im Feld `PRODID`. Die bestehenden Export- und
Reimportvektoren blieben erhalten: 17 Export- und 15 Importtests bestanden.

## Tablet: Netzstatus-Berechtigung im Produktionsprüfer berücksichtigen (#1283)

Der Prüfer verlangt beim neuen APK die im Produktmanifest vorhandene
Netzstatus-Berechtigung. Beim bereits freigegebenen Vorgänger bleibt
das frühere Berechtigungsinventar zulässig. 63 Hostprüfungen und der
Abgleich mit dem aus Tablet 1.0.1/2 extrahierten Manifest bestanden.

## Notes: Verbindung bei nicht lesbarer lokaler Telefonidentität schließen (#121)

Schlägt das Lesen der lokalen Identität beim Verbindungsaufbau fehl,
schließt Notes die bereits geöffnete Verbindung und meldet den
ursprünglichen Fehler. Der gepaarte Organizer bleibt gespeichert.
Beide TCP-Hostprüfungen zum Sitzungsaufbau bestanden.

## Notes: gespeicherten WLAN-Sitzungsaufbau zeitlich begrenzen (#121)

Notes wartet bei WLAN wie bei Bluetooth höchstens 15 Sekunden auf das
geprüfte FS1-Ready. Die Frist endet mit der erfolgreichen Bestätigung;
ein stiller Testendpunkt wird geschlossen. Sieben Hostprüfungen decken
auch verspätetes Ready, unveränderte Paarungsdaten und einen regulären
Wiederanlauf mit erhaltenen Einstellungen ab.

## Notes: WLAN-Auflösungen innerhalb eines Suchlaufs serialisieren (#121)

Erkennt Android mehrere WLAN-Dienste gleichzeitig, geht die bereits
gekoppelte Gegenstelle bei einer belegten Auflösung nicht mehr verloren.
Zurückgezogene Dienste werden übersprungen. Drei gezielte Discovery-Fälle
auf der Standardbasis bestanden.

## Notes: beim Wiederverbinden das gefundene WLAN verwenden (#121, #938)

Notes behält den zur Adresse gefundenen Android-Netzwerkbezug bis zum
Socket. Verlustmeldungen verwerfen alte Treffer und verspätete
Auflösungen. Sechs Release-JVM-Fälle und der Einladungsvertrag bestanden.
Geräteabnahme und Adresswiederfinden auf Tablet API 26 bis 32 sind offen.

## Notes: geänderte Wiederholung einer Löschentscheidung ablehnen (#1188)

Notes vergleicht wiederholte Löschentscheidungen mit dem gespeicherten
Nachrichtenrahmen. Eine Änderung von „Löschen“ zu „Wiederherstellen“
unter derselben Nachrichten-ID meldet Konflikt. Das unveränderte
Original erhält weiterhin seine Quittung. Die Release-JVM-Probe hat
den Vorherfehler und den korrigierten Ablauf einschließlich unveränderter
verschlüsselter Buchbytes bestätigt.

## Tablet: PDF-Inhalt nach SAF-Rücklesen prüfen (#1280, #922)

Die optionale API-35-Stufe prüft nach Druckabbruch und erneutem Druck den
Termintitel in der zurückgelesenen PDF-Textschicht. Nach Back, frischer
Activity und SaveACK vergleicht sie den vollständigen normalisierten Termin.
Der Runner speichert nur den quell- und laufgebundenen Prüfbeleg mit PDF-Hash,
Größe und Laufzeitversionen.

97 Runner- und 29 Quellen-/Workflow-Hostprüfungen sowie die Kotlin-/Java-
Instrumentationskompilierung bestanden. Der native Lauf am exakten Debug-Paar
und die separate Abnahme des signierten Pakets stehen aus.

## Tablet: lokale Bilddateiauswahl mit gebundenen Prüfbelegen (#1275, #1218, #1219)

Die optionalen Tests prüfen die Android-Dateiauswahl auf der Kontaktkarte
und in Kontakt- und Profilentwürfen. Der Runner speichert nur an Quelle und
Lauf gebundene Prüfergebnisse: bei der Karte den Hash des verschlüsselten
Vorstands, bei den Entwürfen den Hash der gespeicherten Fotos.

95 Runner- und 29 Quellen-/Workflow-Hostprüfungen, die Karten-DOM-Fixture,
die WebKit-Entwurfsprobe und Kotlin-/Java-Instrumentation bestanden. Die
Android-Dateiauswahl und Kaltöffnung am exakten App-/Testpaar stehen aus.

## Tablet: Dublettenabnahme mit gebundenem Runner-Beleg (#1274, #1216)

Die optionale Suite prüft beide Notizen, Aufgabenbeziehung, archivierte
Dublette, verschlüsselten Merge-Vorstand und Kaltöffnung. Der Runner speichert
nur an Quelle und Lauf gebundene Prüfergebnisse und die verifizierte
Sicherungs-Prüfsumme, auch bei Fehlern ohne Rohberichte.

94 Runner- und 29 Quellen-/Workflow-Hostprüfungen, die Dubletten-Fixture
der öffentlichen Tablet-Projektion und Kotlin-/Java-Instrumentation
bestanden. Die native Abnahme steht aus.

## Tablet: Kalender-Metadaten nach SaveACK und Kaltstart (#919, #1212, #1272)

Auf Basis `5251c8319` prüft die optionale Suite `calendar-metadata-reopen`
drei synthetische Termine vor und nach einer Titeländerung. Der vollständige
Beleg bleibt verschlüsselt in der privaten App-Ablage. Nach normalem Schließen
muss ein anderer Prozess das Buch vor dem WebView-Start unverändert lesen.
Der Runner bindet beide Ergebnisse an Quelle, APK-Paar, Testdaten und Lauf
und speichert nur Prüfmetadaten.

Bestanden: 110 Runner- und 13 BuildWiring-Hosttests, Projektionsabgleich,
je vier Metadatenfälle auf Linux-, Windows- und Tablet-Webquellen sowie
die Kotlin- und Java-Kompilierung der App und der Android-Instrumentierung.
Der reine Testnachtrag `54558ef68` ändert keine dieser Eingaben.
Offen sind der native SaveACK-/Kaltstartversuch mit dem exakten Debug-APK-Paar
und die getrennte Produktpaketabnahme für #919.

## Tablet: Kalenderpaar-Reparatur mit quellgebundenem Prüfbeleg (#1276, #465)

Die optionale Stufe prüft Ablehnung und Zustimmung im Android-Dialog,
den bytegleichen verschlüsselten Vorstand, den Aufgabenbezug und die
Wiederöffnung nach SaveACK. Der Runner speichert nur das an Quelle und Lauf
gebundene Resultat und den Sicherungs-Hash; Rohberichte werden nicht erzeugt.

93 Runner- und 29 Quellen-/Workflow-Hostprüfungen sowie die Kotlin-/Java-
Instrumentationskompilierung bestanden. Die native Abnahme steht aus.

## Tablet: nur gebundene Belege für verspätete Druckcallbacks (#1268, #922)

Die optionale Stufe `print-late-finish` prüft den realen Druckdialog, den
gespeicherten Kalendereintrag und die Reihenfolge bis zum verspäteten
Finish-Aufruf nach Freigabe und Abbruch. Der Runner speichert nur das
quellgebundene Prüfergebnis und feste Callback-Ereignisse mit monotonen
Zeiten. Auch bei Fehlern werden keine Rohbilder oder UI-/Gerätedumps erfasst.

92 Runner- und 29 Quellen-/Workflow-Hostprüfungen sowie die Kotlin-/Java-
Instrumentationskompilierung bestanden. Der native Lauf steht aus.

## Tablet: Kontaktfoto-Abnahme mit gebundenen Runner-Belegen (#1263, #1221)

Die optionale Suite prüft Auswahl, Sicherung und Wiederöffnung einer
Kontaktfotovarianten in zwei getrennten Android-Prozessen. Der Runner speichert
pro Stufe nur das an Quelle und Lauf gebundene Ergebnis mit Prüfanzahl und
Sicherungs-Hash oder Fehlerzeile. Der verschlüsselte Wiederöffnungsbeleg bleibt
im privaten App-Verzeichnis. Die isolierte Sperrbildschirmprüfung bleibt
weiterhin verfügbar.

90 Runner-, 29 Quellen-/Workflow-, 18 Web- und 16 JVM-Hostprüfungen bestanden;
die Kotlin-/Java-Instrumentierung kompiliert. Der native Lauf mit dem exakten
App-/Testpaar steht aus.

## Notes: Kontaktfreigaben pro Kopplung ausdrücklich wählen (#276)

Kontaktlesen und -schreiben bleiben aus, bis für den gekoppelten Rechner
und seinen Schlüssel eine Freigabe gespeichert ist. Beim Laden alter
Kopplungen entfernt Notes implizite Kontaktfreigaben und erhöht die
Freigaberevisionen einmal. Ausdrückliche Entscheidungen sowie die Freigaben
für Notizen und Aufgaben bleiben erhalten.

51 Notes-Hosttests und 11 Transporttests mit Linux- und Windows-Testhosts
bestanden. Die Prüfung mit einem echten Android-Kontaktanbieter und
gekoppelten Geräten sowie die Organizer-Importvorschau und der Papierkorb
bleiben offen.

## Tablet: verspätete Druckcallbacks im Debug-Build untersuchen (#922)

Der Druckadapter protokolliert nur im Debug-Build eine zufällige Jobkennung,
das Callback-Ereignis und eine monotone Zeit. Damit sind Freigabe und später
eintreffende Schreib-/Finish-Callbacks auseinanderzuhalten, ohne Druckinhalt
oder Seiteneinstellungen auszugeben. App- und Instrumentations-Kotlin
kompiliert; der reale Android-Drucklauf und die Paketabnahme bleiben offen.

## Tablet: eindeutig identifizierte alte ICS-Doppelpaare reparieren (#465)

Das Tablet bietet eine Reparatur nur für ein eindeutig identifiziertes altes
ICS-Ausnahmepaar an. Erst nach ausdrücklicher Bestätigung sichert es den exakten
verschlüsselten Vorstand getrennt von Kontakt- und Fotovorständen. Die Reparatur
erhält den ursprünglichen Termineintrag, bestätigte Aufgabenbezüge und die
geprüften Erinnerungen. Abbruch lässt das Buch unverändert.

249 Web- und 44 JVM-Hostprüfungen einschließlich Alarm-, ICS- und
Vault-Gegenfällen bestanden. Der native Startdialog und die Wiederöffnung
des installierten Pakets bleiben offen.

## Tablet: Fotoauswahl in Kontakt- und Profilentwürfen (#1219)

Beide Entwürfe verwenden den typisierten Android-Bildauswahldialog. Die
Vorschau kann das Bild anzeigen und wieder entfernen, ohne das Buch zu
ändern. Gespeichert wird das Foto erst beim normalen Speichern des Entwurfs.

246 Webprüfungen bestanden. Eine GTK/WebKit-Hostprobe mit simulierter
Dateiauswahl hat ein 1600 × 900 großes Bild für die Vorschau auf
480 × 270 skaliert und mit dem neuen Kontakt gespeichert.
Der native Tablet-Auswahldialog bleibt separat zu prüfen.

## Tablet: lokale Datei im Kontaktfoto-Dialog auswählen (#1218)

Der Kontaktfoto-Dialog öffnet die native Android-Dateiauswahl für JPEG,
PNG, WebP und GIF mit vorübergehendem Leserecht. Die Antwort muss zur
aktuellen Sitzung und Revision gehören; Abbruch, Defekt und veraltete
Antworten ändern die Karte nicht. Eine gültige Bilddatei wird wie bisher
skaliert und erst nach erfolgreicher verschlüsselter Sicherung gespeichert.

242 Web- und 31 JVM-Hostprüfungen bestanden. Der native Auswahldialog
und die Wiederöffnung des installierten Pakets bleiben offen.

## Tablet: Sicherung vor der Wahl einer vorhandenen Kontaktfoto-Variante (#1217)

Vor der direkten Wahl einer vorhandenen Variante sichert das Tablet die
aktuelle verschlüsselte Buchrevision getrennt vom Dublettenabgleich.
Ein fehlgeschlagener Sicherungs-ACK erhält das aktuelle Foto. Nach
erfolgreichem Speichern bleiben die gewählte Variante und die frühere
Alternative erhalten, ohne Papierkorbeintrag oder Provider-Schreibaktion.

241 Web- und 21 Vault-Hostprüfungen bestanden. Native Auswahl und
Kaltstart bleiben separat zu prüfen.

## Tablet: Sicherung vor bestätigtem Dublettenabgleich (#1216)

Vor dem Zusammenführen sichert das Tablet die aktuelle verschlüsselte
Buchrevision und liest die Sicherung zurück. Eine fehlgeschlagene oder
veraltete Bestätigung lässt beide Karten erhalten. Nach erfolgreicher
Sicherung speichert der vorhandene Dialog die Zusammenführung mit Notizen,
Aufgabenbezug und Papierkorbeintrag.

237 Web- und 21 Vault-Hostprüfungen einschließlich Fehler, Wiederholung
und erneutem Öffnen bestanden. Die native Abnahme bleibt offen.

## Tablet: Sperrbildschirmprüfung ohne Klartextartefakte (#1258)

Der API-35-Test prüft auf Basis `9f769f37…` weiterhin die echte SystemUI,
die sichere Sperre und dieselbe Erinnerung nach normaler PIN-Entsperrung.
Der Runner sammelt nur den quellgebundenen Ergebnisbeleg mit Prüfwerten,
Bildmaßen und SHA-256. Accessibility-Texte und Bilddaten bleiben im Speicher.
Bei Fehlern sammelt diese Stufe keine Fensterdumps oder Gerätelogs.

Offline bestanden die vollständige Kotlin-/Java-Instrumentationskompilierung,
78 Runner- und 29 Quellen-/Workflowtests. Die native Abnahme auf einem
ausdrücklich freigegebenen API-35-Debug-Paar bleibt in #680/#1240 offen.

## Notes: lokale Telefonverbindung an Android-WLAN binden (#938)

Lokale Einladungen und Wiederverbindungen verwenden das passende
WLAN-Netzwerk. Geht dessen direkter Weg verloren, schließt Notes die
Verbindung. Beim erneuten Paarungsabschluss bleibt die Prüfung des
Gültigkeitsfensters vor der Verbindung und vor dem Senden erhalten.

## Tablet: eigener nativer Sperrbildschirmtest (#680, #1240)

Die neue Stufe `lockscreen-notifications` prüft eine echte Erinnerung über
ICS-Import, Speichern, AlarmManager und ReminderReceiver. Sie verlangt den
Paketnamen in der öffentlichen Benachrichtigung, einen tatsächlich sicher
gesperrten Bildschirm mit sichtbarer SystemUI-Benachrichtigung ohne privaten
Erinnerungstext sowie denselben sichtbaren Text nach der PIN-Entsperrung.
Temporäre Sperreinstellungen, Test-PIN und Testbenachrichtigung werden auch
bei Fehlern aufgeräumt. Produktcode, Kanal und Android-Berechtigungen bleiben
unverändert.

Der vorhandene Workflow hat dafür den manuellen Einstieg
`tablet-lockscreen-notifications`: API 35/google_apis, vorhandener Debug-Bau,
Quell-/APK-Bindung und unveränderte Owner-/Ressourcen-/120-Sekunden-Grenzen.
28 Quellbindungs-/Workflowtests und 77 Emulatorsteuerungsprüfungen bestanden
auf dem Linux-Host; auch die YAML- und Shellsyntaxprüfung besteht.
Der neue Sperrbildschirm-Helfer wurde zusätzlich isoliert mit Kotlin 2.4.21
gegen die echten Android-37.2-APIs für JVM 17 kompiliert. Das ist ein Typcheck
des Helfers, kein vollständiger Gradle-/APK-Bau oder Android-Lauf.
Der vollständige APK-Bau und der native Durchlauf sind hier noch offen:
Die reguläre Bauvorprüfung meldet ein fehlendes vollständiges JDK 21; SDK,
Emulator und KVM stehen auf diesem Host ebenfalls nicht bereit.

Nächster Schritt ist der neue Workflow-Einstieg auf genau dem gesicherten
Quellstand. Ein bestandener Debuglauf ersetzt weder die Anzeigeprobe der
exakten signierten Produktions-APK noch die optionale Fehlerbenachrichtigung,
Ton-/TalkBack-Abnahme oder die übrigen offenen Teile von #680.

## Notes: WLAN-Wiederverbindung zum ausgewählten Organizer (#938)

Die automatische Wiederverbindung sucht nur den gespeicherten Organizer,
den der Nutzer ausgewählt hat. Ein anderer gespeicherter Organizer wird
weiterhin ausdrücklich ausgewählt. Die bestehende Schlüsselprüfung bleibt
Teil des Verbindungsaufbaus.

## KDE-Kopplung: Digitizer-Wiederverbindung unter Linux (#168)

Der vorhandene Teilpatch aus `a53178b1febe3a0b366d7916bacfeeb2fa7f8e70`
ist unverändert in Produktquelle und Regressionstest übernommen. Das
Linux-Direct-Backend akzeptiert nach authentifizierter Verbindung auch ein
bestätigt gekoppeltes Gerät, das ausschließlich beide ausgehenden
Digitizer-Fähigkeiten anbietet. Einzelfähigkeiten, falsche Paketrichtung und
unbestätigte Paarungen erhalten dadurch keine zusätzliche Freigabe.
Der neue Test läuft in den vorhandenen DEB-, RPM- und Release-Testlisten mit
und wird von der bestehenden Quellpaketauswahl aufgenommen.

Auf Standardbasis `e0835363c9c6325875036b63164db57b3147d5f6` scheiterten vor
der Produktkorrektur genau die beiden Digitizer-Wiederverbindungsfälle
(20/22 bestanden). Danach bestanden am vollständigen Produktmodul alle
135 gezielten Hosttests: 22 Wiederverbindungs-, 97 KDE-Connect- und
16 Digitizer-Fälle. Python-Syntax, Release-Shellsyntax, Diffprüfung und
Rücknahmeprüfung des Originalpatches sind bestanden.

Die tatsächliche Erstkopplung mit Linux-System-KDE/Direct gegenüber Windows,
der Android-Pluginzustand und die installierte Geräteabnahme bleiben unter
#168 offen. Nächster Schritt ist deren native Prüfung; dieser Quellstand
enthält keine neue Paketfreigabe.

## macOS: Buchbereich ohne veraltete Beta-Funktionsliste (#1253)

Der Bereich behält Paketname, Version, Status und Importknopf. Abgewiesene
Aktionen verwenden den Namen der Edition und melden weiterhin, dass nichts
geändert wurde. Der projizierte Hosttest prüft beide Wege.

## Notes: Gradle-Launcher vor dem Releasebau prüfen (#1251)

Der Eingabecheck verlangt den unveränderten, ausführbaren Gradle-Launcher.
Änderungen an dieser Datei lösen die Prüfung in CI aus. Die eingecheckten
Launcher- und Wrapper-Dateien bleiben unverändert.

## macOS: Name in Erinnerungshinweisen (#1249)

Die Erinnerungs- und Fehlermeldungen nennen macOS ohne Beta-Zusatz.
Der Hinweis auf die geöffnete, entsperrte Sitzung und die ausdrückliche
Einwilligung bleibt erhalten. Der Quelltest prüft alle drei Meldungen.

## macOS: Handbuchkataloge vor der Projektion prüfen (#1228, #1231)

Die Projektion verlangt alle 20 relativen Kataloge, einschließlich der
passenden Sprachregistrierung und einer nichtleeren Meldungstabelle.
Fehlerhafte Eingaben werden vor der ersten Ausgabe abgewiesen. Vollständige
Kataloge bleiben bytegleich. Die Prüfung der signierten Folgerelease-DMGs
bleibt separat in #1202 und #810.

## Notes: F-Droid-Vorabprüfung und öffentlicher Tagbeleg (#1127)

Der Prüfer kontrolliert die genehmigten Gradle-Eingaben ohne Build.
Vor dem öffentlichen Tag prüft er die geplante Version und das nächste
automatische F-Droid-Rezept. Danach prüft er den öffentlichen Tag erneut.
Beide Läufe verlangen die genehmigte Prüfsumme der signierten Referenz-APK.
Die Einreichung von 1.0.22 bleibt offen, solange die versionierte Referenz fehlt.
Fehlende `scandelete`-Pfade weist der Prüfer mit beiden abgesicherten
F-Droid-Werkzeugständen ab (#1247).

## Notes: persönlichen Bericht nur anzeigen, wenn er vorliegt (#1239)

Ohne Bericht erscheint im persönlichen Bereich kein veralteter Hinweis
zum Löschabgleich. Vorhandene Berichte und der separate Medienhinweis
bleiben erhalten.

## Tablet: verwendete Gradle-Wrapper-Dateien im Quellbeleg (#1237)

Der Tablet-Quellcheck verlangt neben den Wrapper-Properties auch den
Launcher und die Wrapper-JAR. Fehlt eine Datei im geprüften Commit,
nennt der Check ihren Pfad. Die Git-Bindung und die vorhandenen
Wrapper-Dateien bleiben erhalten.

## macOS: natives Über-Fenster aus dem App-Bundle (#1242)

Der Eintrag im Anwendungsmenü öffnet das AppKit-Standardfenster mit Name
und Version des laufenden Bundles. Die Quellprüfung bestätigt den Aufruf
und die vorhandenen Versionsangaben. Die sichtbare Anzeige im nächsten
signierten Paket bleibt Teil der nativen Abnahme.

## Tablet: Paketname in Erinnerungsbenachrichtigungen (#1240)

Die öffentliche Sperrbildschirm-Ansicht und die Fehlerbenachrichtigung
verwenden den von Android gelieferten Namen des installierten Pakets.
Der gezielte Quelltest besteht auch auf der öffentlichen Standardbasis.
Die Produktions-Kompilierung und der Manifest-Merge wurden mit bytegleichen
Receiver- und Manifest-Eingaben im Folgerelease-Stand geprüft. Die Anzeige
auf dem Gerät bleibt Teil der nativen Benachrichtigungsabnahme.

## Kontaktabgleich – Namensmodell im Windows-Gate (#1213)

Der vorhandene Korrekturstand `4fb74a1d8053a63bf736a0b2000324f769fbce86`
auf Standardbasis `551e5f64c35245d341fbef74cc0d1a7e71abe2c5` ist mit
unveränderten Desktopquellen, Modell- und Dialogtest übernommen.
`magnolie-organizer-windows/tests/run.js` führt
`contact-duplicate-name-keys.js` jetzt vor dem zugehörigen Dialogtest aus.
Der Modelltest erhält keine Versions-/Installerargumente, weil sein optionales
erstes Argument einen ausdrücklich gewählten Produktquellpfad bezeichnet.
Fehler bleiben Teil der regulären Ergebnisliste und des Gate-Exitstatus.
Der bestehende Windows-Workflow und die Quellarchivaufnahme decken den Test ab.

Unter Node 24.24.0 und der CI-Laufzeit Bun 1.4.4 bestanden jeweils 28/28
Modellfälle für die Linux-/Windows-Webquellen sowie der bestehende Dialogtest
mit jsdom 26.1.0 nach der regulären Zeitzonenerzeugung. Acht gezielte
Runnerprüfungen führten den tatsächlichen Modellprozess und die unveränderte
Fehlerweitergabe aus: je Laufzeit 28/28 im Checkout und 14/14 im isolierten,
aus ZIP entpackten Windows-Testlayout. Der exakte alte Windows-Produktblob
liefert jeweils nur 7/14 und Kind-/Gate-Exit 1; eine fehlende Testdatei liefert
ebenfalls Kind-/Gate-Exit 1. Jeder Aufruf enthält ausschließlich den Testpfad.
Die übrigen Testprogramme waren in diesen gezielten Runnerproben ausdrücklich
ausgeschlossen und sind dadurch nicht als bestanden nachgewiesen.
Syntax- und Diffprüfung sind bestanden; der vorhandene Produktpatch blieb
bytegleich. Diese Prüfungen liefen auf dem Linux-Host und ersetzen keinen
vollständigen Windows-Quellarchiv- oder installierten Paketlauf.

Der vollständige Windows-Lauf dieses Integrationsstands steht noch aus.
Im rückgelesenen bisherigen Lauf
[49188614586](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49188614586)
auf dem ursprünglichen Korrekturstand bestand der Dialogtest; die Gesamtprüfung
blieb wegen der beiden bereits bekannten Katalogfehler unter #161 bei 155/157.
Native Paketabnahme und die übrigen offenen Plattformprüfungen bleiben separat.

## Downloadhinweis zur Handbuchsprache in macOS 1.0.1 (#1202)

Die Downloadseite kennzeichnet die beiden betroffenen Mac-DMGs in allen
20 Sprachen mit „inkl. Handbuch (überwiegend auf Englisch)“. Der Hinweis
ist an die geprüften Dateinamen und ihre Veröffentlichung gebunden.
Die Links und die übrigen Handbuchkennzeichen sind unverändert; eine
synthetische Folgeversion übernimmt den Hinweis nicht.

## Mac-Handbuch zeigt die geladene Handbuchversion im Titel (#1204)

Der Fenstertitel verwendet die validierte Version aus dem eingebetteten
Handbuch. Die schon gemeinsame Titelzeile ist jetzt auch im
Standardquellstand vorhanden. Der Hosttest weist den früheren festen
Titel zurück und besteht mit der übernommenen Zeile.

## Mac-Handbuch übernimmt geänderte Sprache beim Öffnen (#1203)

Bei gleicher Sprache bleiben das Fenster und die aufgeschlagene Seite
erhalten. Nach einem Sprachwechsel lädt dasselbe Fenster den Reader neu.
Intel und Apple Silicon bestätigten mit AppKit und WKWebView den
Sprachwechsel Deutsch/Englisch auch nach dem Schließen des Fensters.
Die zusätzlichen Katalogprüfungen sind grün; die signierten
Nachfolgepakete werden separat abgenommen (#1202).

## Kontenhelfer: Besitzerprüfung beim Beenden ohne Providerstart (#1195)

Die Windows-Besitzerprüfung beim Beenden fragt nur Profil und Prozess-ID ab.
Der normale Startpfad prüft die Bereitschaft weiterhin. Auf isoliertem
Windows beendet sich der Helfer sowohl beim Providerstart als auch nach
Bereitschaft sauber. Synthetische Google- und Microsoft-Konten bestanden
die Offline-Prüfung mit Neustart. Die installierte Store-Ausgabe bleibt
unverändert; die Paketfreigabe wird separat geprüft.

## Downloadseite für ein notarisiertes macOS-Paketpaar vorbereitet (#1196)

Die Website kann die Produktivnamen beider Mac-DMGs ohne
`-not-notarized` erzeugen, sobald die Release-Metadaten die geprüfte
Notarisierung ausdrücklich bestätigen. Die bisherige Ausgabe zeigt
weiterhin dieselben Links und Hinweise. Eine synthetische Folgeversion
und sieben widersprüchliche Eingaben wurden in der statischen Erzeugung
geprüft; die tatsächliche macOS-Freigabe bleibt separat.

## Handbuchhinweise direkt am Download (#1194)

Alle 20 Website-Sprachen kennzeichnen das enthaltene Handbuch beim AppImage,
beim portablen Windows-ZIP, im Microsoft Store und bei beiden Mac-DMGs.
Beim Windows-Setup steht der Hinweis auf die optionale Installation; das
Handbuch-DEB ist ein eigenständiger Linux-Download. Die vorhandenen Links
sind erhalten. In der installierten Store-signierten Ausgabe 2.0.34.0
stimmen alle 69 Handbuchdateien samt 20 Sprachkatalogen bytegenau mit der
zertifizierten Einreichung überein. Paketinhalt und sichtbare Website-Hinweise
sind geprüft; der native Handbuchstart wird separat verfolgt (#901).

## Linux-Handbuchkataloge folgen der gemeinsamen Version (#1193)

Die Katalogwerkzeuge verwenden dieselbe Version wie die POT-Erzeugung.
Die Standardprüfung akzeptiert die mit der vorhandenen Versionsroutine
gestempelte synthetische Folgeversion und weist alte POT- und PO-Köpfe
zurück. Die 19 vorhandenen Kataloge bleiben unverändert.

## Schnellere Suche im Handbuch (#1192)

Der Reader verwendet normalisierte Kapiteltexte bei mehreren Suchanfragen
erneut. Auf dieser Standardbasis benötigten 22 identische Suchen nur
noch 168 statt 5.001 HTML-Aufbereitungen. Treffer und Reihenfolge sind
gleich; geänderter Kapiteltext und ein Sprachwechsel wurden im Reader
geprüft.

## Lotus-Import: Titel und Text von Notizen getrennt vergleichen (#917)

Auf Basis von `5251c8319` unterscheidet der Import `A|B`/`C` von `A`/`B|C`
und überspringt echte Duplikate. Die Linux- und Windows-Webtests mit
synthetischen Profilen bestanden in beiden Reihenfolgen, auch mit vorhandener
Notiz. Sie prüfen außerdem Anhänge, simulierte Speicherbestätigung und
Wiederöffnen. Die Mac-Webprojektion bestand mit den echten Parsern 206
Dateiimportprüfungen und 22 Kontaktfälle. Live-Parität und der Vertrag
mit 158 Befehlen und 98 Rückrufen sind geprüft. Die Abnahme im installierten
Windows-Paket mit nativer Dateiauswahl, dauerhafter Speicherung und Neustart
steht aus.

## macOS: ausgewählte Thunderbird-Kalenderdatei importieren (#785)

Der Kalenderimport liest `local.sqlite` (Schema 23/24) samt WAL aus einer
privaten Kopie. Er übernimmt Termine, Jahrestage und Aufgaben über die
vorhandene Zusammenführung und Speicherquittung. Termine verschiedener
Kalender bleiben trotz gleicher Quell-UID unterscheidbar. Ein Netzcache
benötigt eine eigene Kalenderfreigabe.

183 projizierte Importprüfungen in 20 Sprachen und 174 Prüfungen des
projizierten Dateipfads sind grün. Dazu gehören die zweite Zeit im Herbst-
Zeitzonenwechsel, ganztägige Daten, ein absichtlicher Alarm, SaveACK,
duplikatfreier Wiederimport und ein während der Verarbeitung erhaltener
lokaler Edit. Je 20 native Tests bestanden auf Intel und Apple Silicon,
einschließlich typisierter WAL-Zeilen, unveränderter Originaldateien und
Ablehnung einer Cache-Auswahl oder eines Fremdschemas. MacBeta kompilierte
auf beiden Architekturen. Die installierte Picker-Abnahme bleibt offen.

## Handbuch – vollständige Linux-Paketkatalogprüfung (#923)

Nachtrag zu #1191 auf `5251c8319`: Die Paketprüfung verlangt genau 20
reguläre JS-Kataloge. Das Quellarchiv wird in einem Durchgang geprüft,
einschließlich der Katalogquellen, der Prüfer und der geschützten Bilder.
Die 173 Seiten-IDs müssen in Quelle und Paket in der geprüften Reihenfolge
vorliegen. Der RPM-Bau prüft das neu erzeugte Paket gegen sein SRPM, bevor
beide in das Ausgabeverzeichnis gelangen.

54 Katalog- und Quellarchivtests bestanden, ebenso der Abgleich der 173
Seiten-IDs. Für die unveränderten RPM-Prüfeingaben bestehen elf Tests,
darunter sieben echte synthetische Paketpaare. Die sechs Profiltests
simulieren den Paketbauer. Das ersetzt keine Abnahme neu gebauter oder
installierter Distributionspakete.

Der bestehende DEB-Pakettest prüft unmittelbar nach dem Entpacken zusätzlich
alle 20 JavaScript-Kataloge der Buchansicht. Die 19 nativen MO-Kataloge bleiben
verbindlich. Beide Formate werden gegen frisch aus den PO-Dateien erzeugte
Ausgaben von `msgfmt` beziehungsweise dem unveränderten `po_zu_js.py` verglichen.
Englisch wird aus `po/english/protected.po` erzeugt und benötigt keine `en.mo`.
Bereits erzeugte Kataloge im Quellverzeichnis dienen nicht als Referenz.

Der gemeinsame Prüfer `werkzeuge/paket_kataloge.js` kontrolliert auch die
installierten Dateien `index.html`, `i18n.js` und `i18n-start.js`. Die bestehende
Quellarchivprüfung bindet Sprachliste, alle PO-Dateien, Generator und neuen
Prüfer samt Regressionstest bytegenau; ihr Lesepuffer berücksichtigt die
vollständigen PO-Dateien oberhalb von einem Megabyte. Die neuen Tests sind in
die bestehenden Debian- und RPM-Testaufrufe eingebunden. Die beiden speziellen
DEB-Archivfälle benötigen `dpkg-deb`; die übrigen Prüfungen funktionieren auch
auf einem RPM-Bauhost.

Geprüft auf der Standardbasis `2e3496d32a699a601193ee808e307561930ba3ee`:
15 neue Regressionstests bestanden; gemeinsam mit den bisherigen Asset- und
Quellarchivtests bestanden 25 Tests ohne übersprungene Fälle. Die Gegenproben
weisen fehlende und veraltete JS-Dateien für jede der 20 Sprachen sowie fehlende
und veränderte MO-Dateien für alle 19 Übersetzungen ab. Weitere Fälle prüfen
fehlende Übersetzungsschlüssel, falsche Sprachregistrierung, den chinesischen
Paketdateinamen, MO-/JS-Abweichungen, unveränderte Quellen und die Sprachladung.
Ein echtes synthetisches DEB-Archiv bestand die Katalogprüfung; der vollständige
DEB-Prüfeinstieg wies den fehlenden englischen JS-Katalog vor unabhängigen
PDF-/Inhaltsprüfungen ab.

Ein zusätzlicher Lauf mit den tatsächlichen 19 PO-Dateien und der englischen
Sonderquelle bestand für alle 20 JS- und 19 MO-Dateien. Die 25 Eingabedateien
blieben dabei unverändert. JavaScript-Syntax und Diffprüfung sind bestanden.
Die nachgelagerte Quellarchivbindung ist im Code geprüft; der vollständige
Pakettest einschließlich PDF-Laufzeit und Quelltar wurde hier nicht ausgeführt.
Dies ist keine Abnahme veröffentlichter oder installierter DEB-/RPM-Pakete.

Die Übernahme auf `4cecda9c74b4613a4c4bb198427840e60b37df3a` erhält die
zwischenzeitlichen Thunderbird-Änderungen. Handbuchquellen und Prüfeingaben
sind zwischen den beiden Standardständen unverändert.

## macOS: ausgewähltes Thunderbird-Adressbuch übernehmen (#785)

Der Import liest die gewählte SQLite-Datei samt WAL aus einer stabilen,
privaten Kopie. Die gemeinsame Thunderbird-Feldumwandlung liefert die
vorhandene Kontaktvorschau und übernimmt erst nach Bestätigung und
Speicherquittung. Externe Fotopfade werden nicht geöffnet.

181 projizierte Importfälle, 118 Gerätefälle und 22 Kontaktvorschau-/
Speicherfälle mit synthetischem Transport sind auf der Standardbasis
grün. Auf Intel und Apple Silicon bestanden jeweils 18 native Tests,
darunter WAL-Lesen ohne Änderung der Originaldateien, Journal-/Link-
Ablehnung und Prüfung des SQLite-Schemas. Der Mac-Host kompilierte auf
beiden Architekturen. Die installierte Picker-Abnahme bleibt offen.

## Gerätewerte beim Plattformwechsel (#1387)

Beim Import von einer anderen Plattform ersetzen die lokalen Einstellungen
für Tray, Sicherungsordner und Synchronisation die fremden Werte. Fehlt der
lokale Eintrag oder ist er `null`, wird der fremde Wert entfernt. Vorhandene
Werte wie `false`, ein leerer Ordnername oder ein leeres Sync-Objekt bleiben
erhalten. Die übrigen Buchdaten und der Löschschutz nach einer
Wiederherstellung werden getrennt geprüft.

Der Linux-Test prüft alle 27 Kombinationen aus fehlenden, nullwertigen und
vorhandenen Einstellungen sowie die bisherige Wiederherstellung auf derselben
Plattform. Die Windows-Tests prüfen die gespeicherte JSON-Ausgabe. Für die
vier betroffenen Swift-Dateien bestanden die Tests auf Intel und Apple Silicon.
Die Wiederherstellung im installierten Paket steht noch aus.

## macOS-Gesamtarchiv: Unicode im Importhelfer (#785)

Der Python-Helfer erzeugt die kanonische Buchdarstellung in begrenzten
Abschnitten statt in vielen einzelnen Zeichenfragmenten. Die ausgegebenen
Bytes ändern sich nicht. Bei vielen Emojis entstehen deutlich weniger
Fragmente; einzelne Sonderzeichen in langen ASCII-Texten können dagegen
mehr Zeit kosten.

Geprüft unter Linux: 49 Tests zu Buchdarstellung, Archivinhalt und Helfer,
alle Unicode-Skalarwerte im Vergleich zur bisherigen Darstellung und die
Ablehnung aller einzelnen Surrogate. Die Prüfung des installierten Helfers
und der vollständige Import auf Intel- und Apple-Silicon-Macs bleiben offen.

## macOS-Gesamtarchiv: nativer Auswahl- und Wiederherstellungspfad (#785)

Der Import wartet auf die Speicherquittung des offenen Buchs. Die native
Vorschau zeigt Quelle, Zeit, Einträge, Fotos und Anhänge vor der ausdrücklichen
vollständigen Ersetzung. Der Restore bindet Archiv und aktuelles Profil an
erneute Byteprüfung, lokale Einstellungen, Recovery, neue Epoche und die
bestätigte UI-Übernahme.

Die selektive Übernahme auf der Standardbasis bestand 179 projizierte
Importfälle und 118 Gerätefälle mit synthetischem Transport. Die native
Restore-Serie vor Ergänzung der Vorschau bestand je 12 Fälle auf Intel und
Apple Silicon. Der anschließende native Vorschau- und Recovery-Test mit
Linux-/Windows-Testarchiven bestand auf beiden Architekturen; der Mac-Host
kompilierte aus denselben geprüften Dateien. Die installierte
Picker-/Passwort-/Wiederöffnungsabnahme bleibt offen.

## macOS-Quellprüfung folgt der Paketidentität (#1186)

Zwei Hostprüfungen erwarteten noch fest `1.0.0`, obwohl die eingecheckte
macOS-Identität `1.0.1` trägt. Sie vergleichen nun Versionsformat,
Paketmetadaten und den erzeugten Web-Versionsstempel. Beide Prüfungen
bestanden; keine Produktversionsangabe geändert.

## Buch-Normalisierer: Zusatzprüfungen außerhalb des Kalenders (#919, #1349)

Der Test aus `9c8fdcfa3` ist auf `5251c8319` in den aktuellen Windows-Runner
eingetragen. Unter Node und Bun bestanden je drei Fälle pro Desktop für
Aufgaben, Kontakte und Notizen. Bun bestand alle sechs auch mit der
eingebetteten Linux-Quelle unter `shared/` ohne benachbarten Linux-Checkout.
Der Test ändert ein Modellfeld und prüft Sonderfelder, Sicherheitsfilter,
Speicherauftrag, veraltete und passende Quittung sowie das erneute Laden
in einem frischen JS-Kontext. Er ersetzt weder die Formularbedienung noch
die native Speicher- und Kaltstartabnahme der Kalenderdaten aus #919.

## Kontaktimport – Sammelentscheidung über Vorschauseiten (#1168)

Der vorhandene Sammelpatch aus #566 ist unverändert in beide Desktopquellen
und den regulären Kontaktimporttest übernommen. Die Option „Auf die verbleibenden
Konflikte anwenden“ verwendet die bereits getroffene Entscheidung auch dann,
wenn deren Zeile auf einer früheren Vorschauseite liegt. Einzelentscheidungen,
eindeutige Zusammenführungsziele und die Snapshot-/Speicherlogik bleiben erhalten.

Auf Standardbasis `e5e3f9e712a44e17b6e95f73346ba3abb4f3556c` bestanden vor
der Produktänderung 12/14 Host-DOM-Fälle; ausschließlich die beiden
seitenübergreifenden Fälle schlugen fehl. Nach Anwendung bestanden 14/14,
je sieben für die Linux- und Windows-Webquelle mit jsdom 26.1.0.
Syntaxprüfung, Diffprüfung und Rücknahmeprüfung des unveränderten Originalpatches
sind bestanden. Der Test ist bereits in den regulären Windows-Quellarchivtest
eingebunden; zusätzliche Workflowänderungen sind nicht erforderlich.

Der erneute Integrationslauf am 13.12.2026 bestätigte für den unveränderten
Sammelpatch alle 14 Fälle, die Syntax beider Webquellen und des Tests sowie
die exakte Rücknahme des Originalpatches. Die entfernte Standardbasis war
weiterhin unverändert.

Die macOS-Projektion verwendet dieselbe korrigierte Linux-Webquelle. Ein neuer
Mac-Dateiimport-Hostlauf ist hier nicht bestätigt; dem Prüfhost fehlt gettext
für die generierten Sprachkataloge. Die Bedienung installierter Pakete
einschließlich nativer Speicherung und erneutem Öffnen bleibt separat offen.

## Contributor-Branding für Tablet und macOS (#1182)

Explizit konfigurierte Tablet- und Mac-Builds zeigen dasselbe kosmetische
Organizer-Branding und dasselbe Eingabefeld unter „Über“. Der jeweilige native
Port prüft nur lokal; im Buch wird wie am Desktop ausschließlich die erfolgte
Freischaltung gespeichert. Unkonfigurierte Builds zeigen kein Branding. Andere
Funktionen und Freigaben sind unabhängig davon.

Mit synthetischen Testdaten sind Tablet-Kotlin/JVM, die projizierten
Weboberflächen einschließlich Speichern und erneutem Öffnen sowie der
Linux-Webtest geprüft. Die gebauten nativen Programmpakete stehen zur Abnahme
noch aus.

## Plattformgerechte Aktionen und Tastenkürzel (#1146–#1148)

Der Mac verwendet Command für Reiter, Suche, Einstellungen, Druckauswahl und
Textformatierung. Der Fokusrahmen lässt sich mit Command-Umschalt-H einschalten,
ohne Control-Option für VoiceOver abzufangen. Mac und Tablet zeigen keine
Desktop-ODS-/Fax-Aktionen an. Die Rechtschreib-Einstellungen enthalten keinen
pauschalen APT-Befehl. Windows behält seinen Hinweis auf die Windows-Sprachoptionen.
Der Linux-Webtest prüft die englische Vorschau, die Wörterbuchwahl und das
Fehlen eines pauschalen APT-Befehls getrennt (#1161).
Die Prüfung der Importübersicht unterscheidet den Kalender- vom
Schulferien-Dateiimport und prüft die vorhandenen Aktionen einzeln (#1166).
Mit beiden Korrekturen bestand der vollständige Linux-Webtest.

Android öffnet Kontakt-E-Mail und HTTPS-Webseiten über die entsprechenden
Systemaktionen. Unter „Über“ zeigt Android das geschützte gebündelte QR-Bild an.
Die Projektionen, Mac-Tastatur-/Einstellungsprüfungen, 222 Tablet-Webprüfungen
und das authentifizierte Lesen des QR-Bilds im Speicher wurden geprüft.
Im Android-API-34-Emulator war der QR auf der vollständigen „Über“-Seite
sichtbar und ließ sich per Antippen in der eingebauten Anzeige dekodieren.
Die Aufnahme mit einem synthetischen Buch wurde privat abgelegt (#1147).
Externe Systemdialoge bleiben ein eigener Prüfschritt (#1146).

## Tablet: Programminformation und kompaktes Buch (#1158, #1143, #1144)

„Über“ zeigt die gemeinsame Programmspalte mit Ausgabename, Version,
Beschreibung, Autor, Lizenz und geschütztem Kaffee-QR. Die projektierten
Beta- und Produktionsoberflächen bestanden je 229 Webprüfungen. Die
Desktop-Programmseite behält beide Spalten und ihre eigenen Aktionen.

Einzeilige Einstellungsreiter und die Zeichenwerkzeuge sind seitlich scrollbar,
ohne die Auswahl zu ändern. Im Android-Emulator wurden beide Wischrichtungen
sowie die Eingabe mit der Systemtastatur und der Erhalt von Editor, Fokus und
Schreibposition bestätigt.

Die Werkzeugzeile am Buchblatt verwendet wie im vergrößerten Zeichenblatt
48 CSS-Pixel pro Werkzeug (#1163). Die Android-Tap-Flächen bei 160 und 220 dpi
werden separat geprüft.

Die Buchansicht folgt standardmäßig der Ausrichtung: Hochformat zeigt
Kompakt mit einer Seite unter den beschrifteten Reitern, Querformat zeigt
Normal als Doppelseite. Die Automatik lässt sich unter „Allgemein“
ausschalten; dann lässt sich Normal oder Kompakt direkt in den Einstellungen
oder über das Buchsymbol rechts unten auswählen.
Die gewählte manuelle Ansicht bleibt beim Drehen erhalten. In Kompakt ist
die andere Seite durch seitliches Wischen oder eine Pfeiltaste erreichbar.
Android behält beim Drehen auch dann dasselbe Buch geöffnet, wenn sich
die Bildschirmkonfiguration ändert (#1164). Der Android-API-34-Emulator
bestätigt beide Drehrichtungen mit Automatik, die feste Kompaktansicht und
das erneute Einschalten der Automatik am unveränderten Aufgabenblatt.
Ein Tipp auf einen Kontakt, eine Notiz oder eine Aufgabe öffnet deren
rechte Seite. Beim Zurückblättern bleibt der Eintrag ausgewählt.
Auch einzeln lässt jedes Blatt seine sieben Lochpunkte am inneren Rand
sichtbar, mit Abstand zum Seiteninhalt. Mittelsteg und Tastaturansicht
bleiben wie bisher. Die Lochleisten wurden in GTK-WebKit geprüft (#1180).
Die oberen Buchreiter stehen in höchstens zwei Zeilen mit bis zu vier Reitern.
Bei fünf Reitern sind es 2+3, bei sechs 3+3, bei sieben 3+4 und bei acht 4+4.
Durch langes Drücken und Ziehen lässt sich ihre Reihenfolge ändern; das Tablet
merkt sie sich. Host-WebKit bestätigt die Aufteilungen, die manuelle Wahl und
die erreichbaren Fußaktionen in fünf Fenstergrößen bis 390×795 CSS-Pixel.
Bei geringer Höhe rollen die Monate im Jahresplaner, statt sich zu überlagern.

## Mac- und Tablet-Oberfläche (#1137–#1144)

macOS verwendet Apple Karten und stellt Synchronisation, Schulferienoptionen
und den gebündelten QR-Code im WebKit-Fenster dar. Der native Menüleisteneintrag
lässt sich bewusst zuschalten. Intel-Kompilierung, 14 Kommunikationstests und
die WebKit-Sichtprüfung mit Beispielbuch sind bestanden. Die Bedienung des
installierten Menüleisteneintrags und Dienste bei beendeter App bleiben offen.

Android bündelt Import, Export und Benachrichtigungen in den Einstellungen.
Freigegebene Android-Kontaktquellen lassen sich in einer Übernahme kopieren;
vorhandene Kontaktanschriften können übernommen und an die Android-Karten-App
übergeben werden. 52 Prüfungen mit synthetischen Kontakten und die Android-
Laufzeitprüfung der Karten-URI waren erfolgreich. Reale Adressbücher und externe
Karten-Apps sind eigene Abnahmeschritte.

Die Tablet-Ansicht zeigt bei ausreichender Breite eine Buchdoppelseite mit
kompakten Reitern. Im engen Fenster sind die Reiter in einer scrollbaren Leiste
erreichbar. Einstellungen und die Leiste unter dem Buch behalten größere
Schaltflächen. Das Zeichenblatt lässt sich aus dem Buch heraus vergrößern. Beim
Schreiben bringt die Android-Tastatur die vorhandene Notizfläche ins Sichtfeld;
beim Schließen der Tastatur erscheint die Buchansicht wieder. Die Geometrie
und der Erhalt von Schreibposition und Zeichnung wurden in sechs Fenstergrößen
mit Host-WebKit geprüft.

## Zeichenblatt: Rückgängig nach Blattdrehung (#954, PR #965)

Auf Basis `5251c8319` nimmt Rückgängig nach dem Zurückdrehen den letzten
Strich aus dem wiederhergestellten Blatt. Wiederholen setzt genau diesen
Strich einmal ein. Die Hostprüfungen bestanden mit 44 Verlaufsgruppen und
20 Speicher- und Wiederöffnungsfällen für Linux und Windows. Die erzeugten
Mac- und Tablet-Webprojektionen bestanden je elf Verlaufsgruppen und die
Zeichenprüfungen für zehn Werkzeuge. Native Stift-, Pixel- und Speicherprüfungen
am installierten Programm bleiben offen.

## Android-Tablet – Startmeldung vor dem Dateiimport (#1075)

Der Erinnerungsabgleich wartet beim Start auf die passende native
Bereitschaftsquittung. Mehrere frühe Aufrufe werden zu einem Abgleich des
gespeicherten Zustands zusammengefasst. Echte Fehler bleiben sichtbar.
Im Android-API-34-Prüfkandidaten trat die irreführende Fehlermeldung
in drei geprüften Starts vor dem Dateipicker nicht mehr auf. Auf der
Standardbasis bestanden 229 Webprüfungen, darunter sieben für diese Korrektur.

## Festtagsmotive – Mac-Hosttest zur Kalenderlandwahl (#872)

Der vorhandene Test wählt das Kalenderland über die normale Einstellung. Er
prüft, dass Anschrift oder Sprache allein kein regionales Motiv aktivieren.
Ohne Kalenderland bleibt das allgemeine Nikolausmotiv sichtbar; regionale
Adventskerzen erscheinen dann nicht. Die erzeugte Mac-Oberfläche bestand
834 Hostprüfungen, darunter 102 Fälle nationaler Motive in zwölf Ländern.
Produktlogik und native Paketabnahme sind davon getrennt.

## Festtagsmotive – Weihnachten, Fasching und Totensonntag (#920, #1155)

Auf dem Stand von #1156 (`0885358a`) zeigt das gemeinsame Motivmodell für
Deutschland am 24. Dezember den Weihnachtsmann und am 25. und 26. den
Weihnachtsbaum. Rosenmontag und Aschermittwoch erhalten Luftschlangen,
Faschingsdienstag eine Maske und Totensonntag einen Grabstein. Die
Ländergrenzen und der unabhängige Schalter für Festtagsmotive (#1184)
bleiben erhalten.

Der Quellvergleich bestätigt identische Motivmodelle für Linux und Windows.
Die Generatorprüfung bestand für 36 Länder, 3.143 Einträge und zehn
Ausgabedateien einschließlich der dänischen Daten. Bestanden sind 40
Desktop-Ansichten, 110 Motivfälle und je 63 Pakjesavond-Prüfungen auf
Linux und Windows. Die erzeugten Oberflächen bestanden 1.125 Mac- und
259 Tablet-Hostprüfungen. Die native Abnahme der installierten Pakete
bleibt in #920 offen.

## Linux – KDE-Download- und Paketdarstellungstest aktualisiert (#1133)

Der Quelltest liest die öffentliche Version aus `CHANGELOG.md` und prüft
Release-Tag, DEB- und RPM-Link in beiden READMEs. Der zweite Test prüft die
bestehende Zusatzpaket-Beschreibung, die Pflichtabhängigkeit von der
Hauptanwendung und die unveränderten Upgrade-Beziehungen.

Beide Quelltests bestanden. Gegenproben mit altem DEB-Link, Link auf das
Übergangspaket und fehlender Pflichtabhängigkeit wurden jeweils abgewiesen.
Veröffentlichte Downloadlinks und Paketmetadaten wurden nicht geändert.

## Linux – aktuelle KDE-Connect-Eingabegegenstelle prüfen (#153)

Der Linux-Teilpatch prüft die Eindeutigkeit der automatischen Gegenstellenwahl
bei jedem Eingabepaket. Kommt eine zweite berechtigte Verbindung hinzu, wird
die Eingabe des bisherigen Besitzers bereits vor dem nächsten Watch-Zyklus
gesperrt und die gehaltene Eingabe freigegeben. Die ausdrückliche Gerätewahl
sowie Pairing-, Pin- und Fähigkeitsprüfung bleiben wirksam.

Im vollständigen Backend-Quelltest mit simuliertem Eingabeempfänger war auf
Basis `723105b966cdceacd5f3eaa7e22fe5c73b4ef18e` ohne Patch einer von sechs
neuen Fällen rot; mit Patch bestanden alle 38 Eingabetests. Zwei bereits auf
dieser Basis rote Paketdarstellungstests sind separat in
[#1133](https://github.com/maik3531/Magnolie-Organizer/issues/1133) erfasst.
Native Eingabe und installierte Pakete sind hier nicht geprüft; Windows
([#951](https://github.com/maik3531/Magnolie-Organizer/pull/951)),
Presenter und Runcommand bleiben getrennte Aufgaben unter #153.

## Windows – Paketprüfung des Notizenimports entwickelt (#917)

Abgleich von #1132 mit `5251c8319`: Alle 16 Prüf-, Vertrags- und
Workflowdateien sind bytegleich zum geprüften PR-Kopf `a63bbdd9b`.
Der [Prüflauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49016781963)
bestand mit 91 Hostfällen und drei nativen Windows-Prozessfällen. Der
damalige separate Archivlauf scheiterte an zwei Schulferien-Katalogtests;
die aktuelle Integration muss den Archivlauf erneut bestehen. Der Prüfer
ersetzt weder die Importkorrektur noch die installierte Abnahme.

Der Arbeitszweig `work/917-notes-package-check` ergänzt eine eng begrenzte
Prüfung der installierten Windows-App. Vier isolierte Testbücher prüfen beide
CSV-Reihenfolgen, echte Duplikate und bestehende Notiz-IDs. Jede Importphase
verlangt den eigenen nativen Dateidialog, die echte Parserantwort und einen
dauerhaften, an Request und Dateibytes gebundenen SaveACK. Nach regulärem
Fensterschluss liest ein neuer Prozess dieselben Notizen und IDs zurück.

Der externe Owner bindet den vorgesehenen Kandidaten, alle installierten
Coredateien und die Registrierung. Er startet keine alte EXE ohne belegten
isolierten Prüfmodus. Eigene Windows-Jobs begrenzen Laufzeit und Kindprozesse.
Der vorhandene #912-Importpatch bleibt Voraussetzung; er wird weder neu
implementiert noch durch den Prüfer in ein Paket geschrieben.

88 gezielte synthetische Hosttests und der lokale Windows-Zielbau mit .NET
8.0.428 ohne Warnungen/Fehler bestehen. Im
[gezielten CI-Lauf 49015353809](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49015353809)
bestanden zusätzlich der Windows-Quellbau ohne Warnungen/Fehler, erneut alle
88 Hosttests sowie drei echte Windows-Prozessprüfungen in 9,910 Sekunden ohne
Skips: Exitcode/Unicode/PID/Startzeit, Timeout und eigenes Kind. Die
Prozessprüfungen verwenden ein eigenes Konsolenprogramm. Dieser Lauf ist keine
GUI- oder Paketabnahme.

Der anschließende [Lauf 49015753322](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49015753322)
zeigte bei unveränderten Prüfquellen eine zu frühe Kindprozess-Abschlussprüfung:
Ein einmaliger Handle-Poll löste vor abgeschlossener Signalisierung einen
zweiten Beendigungsversuch aus, der Fehler 5 lieferte. Die native Assertion
wartet jetzt nach PID-/Erstellungszeitbindung höchstens fünf Sekunden passiv
auf genau dieses Handle. Ein Fristablauf bleibt auch bei erfolgreicher
anschließender Bereinigung ein Fehler. Die Jobsteuerung ist unverändert.
Drei gezielte Host-Gegenproben sichern Nachlauf, echtes Zeitlimit und
Fehlerdiagnose ab. Der jeweils aktuelle native Nachweis steht im Prüf-PR.

[Entwurfs-PR #1132](https://github.com/maik3531/Magnolie-Organizer/pull/1132)
enthält den Prüfzweig. Der zwischenzeitliche Arbeitsstand-Konflikt wurde unter
Erhalt der neuen #1044-/#973-Einträge aufgelöst. Die vollständige installierte
Dateidialog-/SaveACK-/Neustartmatrix bleibt unter #917 offen. Prüfvertrag,
Aufruf und Abnahmegrenzen stehen in
[der Paketprüfung](contracts/windows-note-import-package-check-917.md).

## Windows – begrenzte Wartebedingung im Notes-Actor-Kapazitätstest (#1044)

Der geprüfte Testpatch ist auf Basis
`304641b138a326bf132756a2a06a7af5f801fc3d` übernommen. Der Kapazitätstest
wartet mit einer monotonen Fünf-Sekunden-Grenze und zehn Millisekunden
Pause auf die tatsächlichen Bridge-Aufrufe. Frühe fehlgeschlagene oder
abgebrochene Operationen liefern unmittelbar einen Fehler mit Phasen-
und Zählerdiagnose. Vier Creates, vier Cancels, null Starts, vier Saves,
das unveränderte Buch und die fünfte Ablehnung mit `native_busy` bleiben
zwingende Prüfungen. Die Produktlogik und ihre Fristen ändern sich nicht.

Die rückgelesenen Originaljobs [Windows Node](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48949831680/job/150554157798)
und [Windows Bun](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48949831680/job/150554158013)
bestanden jeweils alle 172 Actor-Fälle sowie je acht gezielte positive
Fälle und zwei erwartete rote Kontrollen. Test, Harness, beide Webwurzeln,
Zeitzoneneingaben und Testabhängigkeiten sind gegenüber dieser Testbasis
unverändert. Der Originalpatch `cfc383ca9ef78bc32b65fe1197ccf7c154250166`
lässt sich exakt anwenden und zurücknehmen; Syntax- und Diff-Prüfung
auf der aktuellen Basis sind bestanden. Der zusätzliche Reviewworkflow
wird nicht übernommen.

Der reguläre [Windows-Archivlauf 49012355671](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49012355671)
auf `5660b18d6470968b2fc7680e01ae985723596f59` ist gestartet; sein vollständiges
Ergebnis steht noch aus. GUI-Vorprüfung, Windows-Updateprüfung und
Release-Speicherschutz sind bestanden. Die Quellübernahme stützt sich auf
die vorhandenen Windows-Actor-Nachweise mit identischen Eingaben und die
geprüfte Anwendung des unveränderten Einzelpatches.

Der [vorherige Archivjob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48999684482/job/150713168510)
bestand 603 C#-Testgruppen und 172 Actor-Fälle, aber nur 155 von 157
Webprogrammen. Die beiden Katalogprüfungen `localization-completeness.js`
und `web-smoke.js` scheiterten bereits dort an den fehlenden
Schulferien-Quelltexten; dieser separate Befund bleibt unter
[#161](https://github.com/maik3531/Magnolie-Organizer/issues/161) offen.
Das ist kein vorweggenommenes Ergebnis des neuen Laufs.

Die kontrollierte Digest-Verzögerung belegt die unzureichende alte
Testwartebedingung, nicht die genaue Ursache des historischen sporadischen
CI-Abbruchs. Native Telefon-/Paketabnahme und Veröffentlichung bleiben getrennt.

## Windows – Leerlaufwartung der Mediensicherungen (#392)

Nach Review 5058661364 wird die Wartungsfreigabe auch während des
Hashens zwischen den Leseblöcken geprüft. Auf `e8b4a8257` bestanden
beide Windows-Wartungsläufe mit je 58/58 Fällen einschließlich
Abbruch, Handlefreigabe und unveränderter Wiederherstellung. Die
Kombinationsprüfung mit #953 ist davon getrennt.

Abgleich #952: Auf `5251c8319` sind die Änderungen an allen 27 Pfaden
außerhalb dieses Arbeitsstands übernommen. Die neuen Testregistrierungen
ergänzen den aktuellen Runner. Die folgenden Ergebnisse betreffen den
ursprünglichen Stand; der neue Wartungs- und Archivlauf und die gemeinsame
Prüfung mit der Ereignisanbindung aus #953 stehen noch aus.

Arbeitszweig `work/windows-392-backup-maintenance-20261207`, Basis
`e002438e3594f0102c76f7ca9370ab6602b55584`. Die vorhandene native
Leerlauf-/CPU-/RAM-Prüfung ist mit dem gespeicherten Buch, historischen
Backup-Orten und einem eigenen niedrig priorisierten Wartungsthread verbunden.
Der Lauf bearbeitet höchstens ein Objekt; Benutzeraktivität, Buchwechsel,
Medienarbeit oder Beenden widerrufen ihn. Ein gemeinsamer nativer Prozesshalter
schließt parallelen Medienabgleich, Sicherung und Wiederherstellung aus.

Der Windows-Katalog unterstützt eine begrenzte verlustfreie Brotli-Darstellung
mit vollständiger Größen-/SHA-Rückleseprüfung, dauerhaft vorregistrierter
Dateiidentität und mindestens zehn Prozent tatsächlicher Gesamtersparnis.
Unrentable Versuche werden gespeichert; Unterbrechungen bleiben wiederaufnehmbar.
Vorhandene Rohkataloge, Versionsreferenzen und die lokale Wiederherstellung
bleiben lesbar. PC-Quellreferenzen und ausstehende Saved-Zuordnungen halten ihre
gemeinsam genutzten Originale fest.

Am Quellstand `f03bd8fafefb63d2684d6e6cd5501d90b965f218` bestanden unter
Windows 2022 alle **57/57 Backup-Prüfgruppen**, einschließlich Prozessabbruch,
unterbrochener Katalogwechsel, späterer PC-Quellreferenz und tatsächlicher
Coordinator-Komprimierung mit bytegleicher lokaler Wiederherstellung.
CoreTests und die tatsächliche private Windows-Medienkomposition kompilierten
mit SDK 8.0.408 jeweils ohne Warnungen und Fehler.
[Nativer Prüflauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47826193316),
[Patch in PR #952](https://github.com/maik3531/Magnolie-Organizer/pull/952).
Zuvor bestanden auch 16 portable Backup-Prüfgruppen sowie die Standardkomposition.
Die physische Desktop-/Paketabnahme bleibt offen.
Details, Dateiformat und Prüfgrenzen stehen in
[`BACKUP-MAINTENANCE-392.md`](magnolie-organizer-windows/tests/BACKUP-MAINTENANCE-392.md).
Dieser Arbeitszweig ist ein Patch zu [#392](https://github.com/maik3531/Magnolie-Organizer/issues/392),
keine Paketfreigabe. Automatische Versionsbereinigung/GC und die übrigen
offenen Arbeitspunkte von #392 werden dadurch nicht als erledigt markiert.

## Linux – ein Komprimierungsversuch je Sicherungswartung (#392)

Die beiden geprüften Patches aus `9fa38d495ec5cfb6edb1e780422483f114e6c3b9`
sind unverändert in Produktquelle und reguläre Regressionstests übernommen.
Auch ein fehlgeschlagener Komprimierungsversuch verbraucht das Budget des
Wartungsdurchlaufs. Der nächste Durchlauf kann den nächsten Katalog bearbeiten;
die bestehenden Aktivitäts-, Zeit- und Freigabeprüfungen bleiben wirksam.

Der neue Test verwendet zwei echte geschützte Standard-/historische Kataloge
und einen gezielt injizierten partiellen Kandidatenschreibfehler. Er prüft
einen einzigen Versuch im ersten Durchlauf, den Erhalt beider Originale und
ihre bytegleiche Wiederherstellung sowie die erfolgreiche XZ-Komprimierung
und Wiederherstellung des anderen Katalogs im nächsten Durchlauf.

Am 12.12.2026 bestanden auf Integrationscommit
`27525e8ee3bd41e048d44fb79dc920888fd78806`, basierend auf
`304641b138a326bf132756a2a06a7af5f801fc3d`, erneut **121 Tests in 406,92 Sekunden**.
[Integrationslauf und Originalprotokoll](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49012141262/job/150753716696).
Die beiden Dateistände sind vollständig bytegleich mit den angewandten
Originalpatches; Syntaxprüfung, Diffcheck und Rücknahmeprüfung bestanden.
Auch beide Jobs des
[Release-Speicherschutzes](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49012141159)
sind erfolgreich. Der ursprüngliche Rot/Grün-Nachweis bleibt im
[Reviewlauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48971359405/job/150622709755)
nachvollziehbar.

Der Integrationsworkflow bleibt ausschließlich auf dem Prüfzweig. Windows
[#952](https://github.com/maik3531/Magnolie-Organizer/pull/952), automatische
Versionsablauf-/GC-Bereinigung und der Rückweg PC→Telefon sind getrennt offen.
GTK-/installierte Paket-/Geräteabnahme und eine gemessene CPU-Ersparnis sind
mit dieser Quellintegration nicht nachgewiesen.

## Notes – Druckersuche nach vorübergehendem Fehler erneut versuchen (#956)

Notes versucht die mDNS-Auflösung nach einem vorübergehenden Fehler erneut.
Eine verspätete Antwort auf eine alte Ankündigung gilt nach Verlust und
Wiederauftauchen des Dienstes nicht für die neue Ankündigung.

Im strikten Offline-Lauf von `:app:testReleaseUnitTest` bestanden alle 20
Druckersuche- und drei Druckereinstellungstests. Die beiden Kernregressionen
scheiterten am Originalcode gezielt.
[Prüfbeschreibung](magnolie-notes/werkzeuge/DRUCKER-RETRY-TESTS.md) ·
[JUnit-Ergebnisnachweis](magnolie-notes/werkzeuge/DRUCKER-RETRY-ERGEBNIS.json).
Native mDNS- und IPP-/PDF-Abnahme bleiben unter
[#322](https://github.com/maik3531/Magnolie-Organizer/issues/322) getrennt.

## Notes – Prüfpatch für die F-Droid-Updateautomatik (#955)

`release-gate.sh --fdroid-updates` bindet die Eingaben an den öffentlichen
Notes-Tag und seinen Commit, prüft Versionscodes gegenüber veröffentlichten
Vorgängern und führt mit F-Droid Proben für die aktuelle und eine synthetische
Folgeversion sowie für die unveränderte Wiederholung aus. Falsche Tags, fehlende
Builds, alte Referenzen und nicht steigende Codes werden abgewiesen. Die
tatsächliche Referenz-APK wird auf Signatur und Manifestidentität geprüft.

Je 26 Testgruppen bestanden mit fdroidserver 2.4.6 und dem geprüften Quellstand
`e9dcaa11bccec6c0376563055756f7d96eb45ce5`, einschließlich echter APK-Signaturprüfung.
[Quellen, Prüfausgaben und Grenzen](pruefnachweise/issue-955-fdroid-updates/README.md).
Der derzeitige Build 22 in !60603 verwendet die feste signierte Referenz und
`AutoUpdateMode: None`. Das Gate meldet die fehlende automatische Folgeversion.
Reproduzierbarer F-Droid-Bau, installiertes Upgrade und Katalogaufnahme bleiben
getrennte Prüfungen.

## Tablet – sichere SAF-Zielprüfung für WebDAV-Downloads (#973)

Die Downloadvorbereitung prüft den exakt freigegebenen nativen Baum vor und
nach jeder Zieloperation. Pflichtspalten, typisierte Metadaten und vollständige
Cursorantworten werden auch auf nicht ausgewählten Zeilen geprüft; späte
Lade-, Fehler- oder Informationskennzeichen liefern keinen Abwesenheitsbeleg.
Ein Dateitreffer benötigt übereinstimmende Einzelmetadaten vor/nach vollständigem
Byte-Readback und eine erneute Namensprüfung. Der bestehende Namensschutz
nach früherem lesendem Treffer bleibt erhalten.

104/104 gezielte JVM-Fälle bestanden, darunter 27 neue SAF-Regressionen.
33 Quell-/Testdateien wurden mit Kotlin 2.4.21 gegen SDK 37.2 kompiliert.
Zusätzlich bestanden 8/8 getrennte Framework-Java-Hostproben mit echtem
Android-API-34-`Bundle`/`MatrixCursor`; die geprüften Quellhashes sind unverändert.
Dies ist kein regulärer Gradle-Gesamtbau und keine installierte Providerabnahme.

Alle Prüfergebnisse tragen eine ausdrückliche Publikationssperre. Ein leerer
Name und gewöhnliche SAF-Create-/Write-/Rename-Flags beweisen weiterhin keine
atomare No-Replace-Operation. Native Zielpublikation und Downloadjobs bleiben
unter [#973](https://github.com/maik3531/Magnolie-Organizer/issues/973) offen.
[Prüfvertrag und Nachweis](magnolie-organizer-android-tablet/SAF-TARGET-CHECK.md).

## Tablet – geschützter Zielname nach lesendem WebDAV-Treffer (#1122, #973)

Der Quellstand `ebbcacbe87ce60fb8f67da4a0800a79a00c2278d` hält eine
vollständig bytegeprüfte Übereinstimmung getrennt von einer Veröffentlichung
fest. Fehlt der zuvor vorgefundene Name später, bleibt er auch nach einem
Serverversionswechsel oder erneuter Öffnung im selben Konto und unter
derselben Freigabe gehalten. Ein fehlender Beleg nach gespeicherter Absicht
ist ebenfalls ein Konflikt.

Vier gezielte Offline-Android-Debug-JVM-Fälle bestanden, einschließlich
TLS-Versionswechsel, Wiederöffnung, getrennt geprüfter Freigabe und
fehlendem geschützten Beleg. Native SAF-Veröffentlichung und Jobs bleiben
separat unter [#973](https://github.com/maik3531/Magnolie-Organizer/issues/973).

## Tablet – geschützter Durchlauf für WebDAV-Downloads (#1120, #973)

Der Quellstand `a6a2f3502fa78341ecff33630376b88791c8bd16` verwendet
je Durchlauf nur die aktuelle gespeicherte Foto- oder Video-Downloadfreigabe.
Aus einem typisierten DAV-Inventar liest er die Originale in die verschlüsselte
Vorbereitung, prüft den vollständigen SHA-256 und untersucht den gewählten
Ordner lesend. Ein einzelner Dateikonflikt hält die anderen nur dann nicht
auf, wenn Freigabe und Ordneridentität weiterhin gültig sind.

Der Offline-Android-Debug-Lauf bestand 74 JVM-Fälle aus den drei betroffenen
DAV-, Konto- und Staging-Suiten. Der neue TLS-Fall prüft eine verschwundene
Datei, die vollständigen Bytes des nächsten Originals und das Ende des
Zugriffs nach Widerruf. Native SAF-Veröffentlichung, Jobeinbindung und
installierte Abnahme bleiben unter [#973](https://github.com/maik3531/Magnolie-Organizer/issues/973) offen.

## Tablet – native ICS-Dateiprüfung abgeschlossen (#947)

Der kumulative #947-Schutz für komplexe Jahrestage und abgetrennte
Serieninstanzen ist mit dem aktuellen Main-Stand `721f8915e4d7a1b129694dba5cd081fdfed4d9e8`
zusammengeführt. Der reguläre [native Dateilauf 48975549340](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48975549340)
auf `b6e3f5addac7287e513f1d3b3602e7e1ab06796e` ist vollständig bestanden:
449 JVM-Fälle (434 bestehende plus 15 neue), 24 Quellbelegtests,
77 Runnertests, 219 Webprüfungen und vier kalte native Dateistufen
mit insgesamt 13 Fachchecks. App- und Instrumentierungs-APK wurden gebaut
und auf Android API 34 mit dem synthetischen DocumentsProvider ausgeführt.

Die drei neuen Stufen bestätigen sechs Marker-/Reihenfolgevarianten,
drei echte ICS-Imports, zwei tatsächliche ICS-Exports und das erneut
geladene native Buch. Beide Exporte enthalten 18 Events in sechs Serien,
zwölf RECURRENCE-IDs und zwölf EXDATEs. Die jeweils tatsächlich geschriebenen
Dateibytes werden im nächsten Import verwendet; die gesamte Vorgängerkette
ist an Quellhash und frischen Lauftoken gebunden. Vor jeder Phase sind die
leeren Kalenderbestände live und auf Disk bestätigt. Alle drei Original-
Restores über JSON-SAF und die Entfernung der eigenen Providerdateien
bestehen. Der strikte Vergleich erlaubt in Phase 1 ausschließlich die
13 fehlenden Aufgaben- und zwei Jahrestagsdefaults der Legacy-Kontrolle;
in Phase 2 und 3 sind Original, Erwartung und tatsächliche Sammlungen gleich.

Die Grenzen bleiben 180 Sekunden Boot, 120 Sekunden je Stufe und
600 Sekunden Gesamtlauf. Der native Owner endet einschließlich Cleanup
nach 435,465 Sekunden mit Exit 0; alle 84 Kindprozesse sind beendet.
639 Quellmanifest-Eingaben und die 606 Projektions-Eingaben sind an den
geprüften Stand gebunden. Die abschließende Übernahme ergänzt nur Arbeitsstand
und Belege außerhalb dieser Eingaben. Frühere Fehlversuche bleiben im Bericht
mit ihrem tatsächlichen Ergebnis dokumentiert.

Die allgemeine Statusanzeige enthält bereits vor allen drei Imports den
Text „Failed“. Die Dateikette und gespeicherten Daten bestehen unabhängig
davon; die Ursache dieses vorbestehenden Status ist nicht nachgewiesen und
wird separat in [#1075](https://github.com/maik3531/Magnolie-Organizer/issues/1075)
verfolgt. Dieser Komponentenlauf ist keine vollständige Tablet-/GUI-Abnahme
und keine Freigabe signierter Produktionspakete oder externer Provider.

[Prüfbericht und Originalbelege](patches/review-947-native-20261212/README.md) ·
[Prüfvertrag](contracts/android-tablet-ics-native-947.md).

## macOS – Bestätigtes Download-Ziel bei späterem Vorgängeredit behalten (#1064)

Vor der Bestätigung liest die App die neue Datei und den zurückgehaltenen
Vorgänger vollständig zurück. Ist der Austausch bestätigt, prüft die
Wiederöffnung die aktuelle Zieldatei. Änderungen, die später über einen
bereits geöffneten Dateideskriptor am alten Inode eintreffen, bleiben in
der Vorgängerdatei erhalten und lösen keinen weiteren Austausch aus.

[142 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48974140894/job/150631521141)
sind grün. Die Prüfung an echter Nextcloud und generischem WebDAV sowie
mit installierter macOS-App läuft separat unter [#1069](https://github.com/maik3531/Magnolie-Organizer/issues/1069).

## macOS – Konflikt und Unterbrechung beim Download-Austausch prüfen (#1064)

Der native Test setzt eine unabhängige Datei nach dem letzten
Namensvergleich ein. Beide Bytefolgen bleiben erhalten, die fremde Datei
kehrt unter ihren Endnamen zurück, und der Versuch wird nicht wiederholt.
Nach einer Unterbrechung direkt nach dem Austausch prüft die Wiederöffnung
die vorhandenen End- und Vorgängerdateien ohne zweiten Austausch.

[142 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48973368271/job/150629069319)
sind grün. Echtserver und installierte Abnahme bleiben getrennt offen.

## macOS – Bestätigte eigene WebDAV-Downloads aktualisieren (#1064)

Eine neue Serverversion ersetzt nur einen eigenen, lokal unveränderten
Vorgänger. Der native Austausch hält die vorherigen Bytes privat zurück.
Erst der vollständige Readback beider Dateien bestätigt den Nachfolger.
Lokal eigenständig geänderte Dateien bleiben stehen; ein verschwundener
eigener Name wird auch für eine neue Serverversion nicht neu angelegt.

[141 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48972400421/job/150625972781)
sind grün. Getestet wurden ein einseitiges Update, unabhängige lokale
Änderungen, die zurückgehaltenen Vorgängerbytes und lesendes Wiederöffnen.
Gezielt erzwungene Konkurrenz direkt vor dem Austausch, echte Server
und installierte Abnahme bleiben offen.

## macOS – Bestätigte eigene WebDAV-Downloads belegen (#1064)

Nach bestätigter nativer Publikation und vollständigem Rücklesen hält die
App den ersten eigenen Download als möglichen Vorgänger im Schlüsselbund
fest. Der Beleg gehört zum Profil, zur Ordnerfreigabe, zur Richtung und
zum exakten Namen. Bereits vorhandene bytegleiche Fremddateien erhalten
keinen solchen Beleg.

[141 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48971230115/job/150622289760)
sind grün. Getestet wurden eigene und fremde Ziele, abgebrochene
Übertragungen sowie die Trennung nach Ordnerfreigabe. Der Austausch
eigener Vorgängerversionen, echte Server und installierte Abnahme
bleiben offen.

## macOS – Bestätigte Nextcloud-Originale löschen und wiedereinstellen (#973)

Der ausdrückliche native Löschauftrag benötigt eine gespeicherte Freigabe,
die nachgewiesene lokale Abwesenheit und den starken eigenen
Versionsbeleg. Er sendet einmalig ein bedingtes DELETE. Erst dessen
204-Antwort und ein getrenntes HEAD 404 erlauben später einen Upload zum
wieder freien Endnamen mit neuer Stage-Kennung.

[140 unveränderte Intel-Prüfungen](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48969258090/job/150616063372)
und [der korrigierte Lösch-/Wiederaufnahmefall mit AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48970367441/job/150619550657)
sind grün. Getestet wurden unter anderem der Verlust der DELETE-Antwort,
eine veraltete Ordnerrevision und die erneute Anlage mit frischer Kennung.
Der echte TLS-Test wurde kompiliert und bewusst übersprungen.
Echte Server und installierte Abnahme bleiben offen.

## macOS – Bestätigte Nextcloud-Originale bedingt ersetzen (#973)

Eine bearbeitete Datei erhält nur bei einem eigenen bestätigten
Vorgänger eine getrennte ausstehende Version. Der Durchlauf prüft den
Vorgänger vollständig und bindet den einmaligen MOVE an die starken
ETags von Stage und Vorgänger. Erst der passende 204-ACK und der
vollständige Readback machen die neue Version zur aktuellen. Nach einer
späten 412 wird der Schreibvorgang nicht wiederholt.

[140 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48968417553/job/150613419628)
sind grün. Getestet wurden beide ETag-Bedingungen, abweichende
Vorgängerbytes, 204, verspätete 412 und lesendes Wiederöffnen. Löschen,
Wiedereinstellen, echte TLS-Server und installierte Abnahme bleiben offen.

## macOS – Vorhandene Nextcloud-Originale lesend abgleichen (#973)

Bei einem bereits belegten Endnamen kann der Durchlauf ein Original erst
nach vollständiger Byteprüfung als gleich erkennen. Der gespeicherte
Abgleich bleibt lesend und verleiht keine Rechte zum Überschreiben oder
Löschen. Verschwindet der passende Endname, wird er nicht neu angelegt.

[138 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48967463836/job/150610420115)
sind grün. Getestet wurden fremde, gleiche und nachträglich verschwundene
Originale neben einem unabhängigen Upload. Bedingte Ersetzung, echte
Nextcloud-TLS-Strecke und installierte Abnahme bleiben offen.

## macOS – Gespeicherte Nextcloud-Uploadfreigaben im Dateidurchlauf (#973)

Der native Durchlauf nutzt für Nextcloud die im aktiven Buch gespeicherten
Foto- und Video-Uploadfreigaben. Ein belegter Konflikt hält das betroffene
Original zurück; andere freigegebene Originale laufen weiter. Bei der
Wiederöffnung bestätigter Originale wird nur rückgelesen.

[138 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48966319286/job/150606790177)
sind grün. Getrennte Prüfungen für Nextcloud und generisches WebDAV decken
Konflikte neben einer zulässigen Übertragung ab. Gleichheitsabgleich
bereits belegter Nextcloud-Namen, echte TLS-Server und installierte
Abnahme bleiben offen.

## macOS – Neue Nextcloud-Originalnamen abschließend prüfen (#973)

Nach bestätigter Zusammenfügung und einer erneuten Prüfung des lokalen
Originals verschiebt der Upload die geprüfte `.stage` einmalig und
bedingt zum freien Endnamen. Ein unabhängiger vollständiger GET prüft den
SHA des Endziels. Nur ein tatsächlich empfangener MOVE-ACK mit passendem
starkem ETag zeichnet eine eigene Version für spätere Änderungen auf.
Nach einer verlorenen Antwort ist der Abgleich rein lesend.

[137 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48965618713/job/150604615331)
sind grün. Getestet wurden Antwortverlust ohne zweiten End-MOVE und
abweichende Endbytes bei unverändertem ETag. Automatischer Durchlauf,
echte Nextcloud-TLS-Strecke und installierte Abnahme bleiben offen.

## macOS – Bestätigte Nextcloud-Teile im Zwischenziel prüfen (#973)

Nach vollständigem Teilabgleich fügt die App die bestätigten Originalteile
in einer privaten `.stage` zusammen. Der native Zwischenstand wird nur nach
einem bestätigten MOVE und unabhängigem Voll-Lesevergleich zum nächsten
Schritt zugelassen. Nach einer verlorenen Antwort ist nur der Lesevergleich
möglich; der MOVE wird nicht wiederholt.

[136 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48964743638/job/150601846679)
sind grün. Getestet wurden die erneute Leseprüfung nach Antwortverlust sowie
die Ablehnung abweichender Bytes bei gleicher Länge und gleichem ETag.
Die Endveröffentlichung, echte Nextcloud-TLS-Strecke und installierte Abnahme
bleiben offen.

## macOS – Fortsetzbare Nextcloud-Teile für WebDAV-Originale (#973)

Der native Teil-Upload bindet die Sammlung an das gespeicherte Nextcloud-Konto,
den freigegebenen Dateiordner und das geprüfte Original. Nach einem Abbruch
werden nur nachweislich fehlende 8-MiB-Teile erneut gesendet. Sichtbare Teile
ohne passende gespeicherte PUT-Quittung und unabhängige ETag-Bestätigung
halten den betreffenden Upload zurück.

[135 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48963913936/job/150599230159)
sind grün. Getestet wurden unter anderem 64-Bit-Teilgrenzen über 4 GiB,
der Verlust einer MKCOL-Antwort und die Wiederaufnahme nach fehlendem
Teil-Readback. Zusammenfügung, Endveröffentlichung, echte Nextcloud-TLS-Strecke
und installierte Abnahme bleiben offen.

## macOS – Gespeicherte WebDAV-Dateiordner im laufenden Buch (#973)

Die macOS-App nutzt gespeicherte Dateiordner-Freigaben des aktuellen Buchs
für die unterstützten Original-Durchläufe. Der nächste automatische Versuch
ist frühestens fünf monotone Minuten nach Ende des letzten Durchlaufs fällig.
Bei Suspendierung, Restore oder Verlust des Buchkontexts endet die bisherige
Zulassung. Eine verspätete Ordnerantwort kann dann keine Datei mehr anlegen.

[131 native Intel-DAV-Tests und der AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48963101623/job/150596628857)
sind grün, einschließlich Suspendierung während einer laufenden Ordnerabfrage.
Die installierte Zeitsteuerung und die Abnahme gegen echte Server bleiben offen.

## macOS – Native WebDAV-Dateifreigaben nach dem Buchstart (#1052)

Nach normalem Öffnen oder Entsperren bestätigt die aktive Oberfläche die
Kennung ihrer Initialisierung. Die native Dateiordner-Zulassung prüft die
gespeicherten Profilbytes und öffnet nur für dieses Konto-/Profilverzeichnis.
Ein noch nicht gespeichertes Buch bleibt bis zum ersten bestätigten Speichern
geschlossen. Die Zulassung umfasst nur WebDAV-Dateiordner.

Vier gezielte Hostprüfungen der erzeugten Oberfläche und
[130 native Intel-DAV-Tests mit AppKit-Link](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48961929418/job/150592895133)
bestanden. Darunter sind falsche Initialisierungskennungen, veränderte
Profilbytes, verschlüsseltes Buch und abgelehnte DAV-Leases außerhalb
der Dateiordner. Installierte AppKit-Abnahme und Zeitsteuerung bleiben offen.

## macOS – native Regionalantwortprüfung (#258)

Der Arbeitszweig `work/258-native-regional-response` ergänzt auf Basis
`1e015f5c` den bisherigen kumulativen Regionalpatch um eine verpflichtende
Anfragekennung, native Erfolgs-/Fehlerantworten aus dem produktiven
Speicherdienst und strikte Zuordnung im Formular. Ohne passenden ACK warten
auch normale Folgespeicherungen und das Beenden, damit eine alte UI-Zone
keinen bereits nativen Regionalcommit überschreibt. Nach dem ACK werden
zwischenzeitliche Änderungen mit den bestätigten Regionalwerten gespeichert.

84 gezielte Antwortprüfungen und 86 bestehende Hostprüfungen sowie die
Vorlagendriftprüfung bestehen auch nach dem Main-Nachzug bis `dad55cdf`.
Sie reproduzierten zuvor die unkorrelierte Sperrfreigabe und das
Zurückschreiben der alten Zone.

Der [native Integrationslauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48958525368)
auf `0e6e068c57ec4651088fa2a8290a7ada8966afc1` besteht unter macOS 15.8.3
auf Intel und ARM jeweils sieben Swift-Fälle und zwei echte
WKWebView-/AtomicStore-Fälle, ohne Fehler oder Skips. Auch Ergebnisgate,
Projektionsnachprüfung und Bindung an die unveränderten Quellbytes bestehen.
Die inzwischen übernommene Archiv-/Verschlüsselungsänderung ist darin enthalten.

[PR #1054](https://github.com/maik3531/Magnolie-Organizer/pull/1054) enthält
den vollständigen bisherigen Regionalpatch samt Antwortprüfung. Der letzte
Nachtrag ändert nur Arbeitsstand und Prüfbericht; Programm, Tests und
Workflow entsprechen dem nativ geprüften Commit. Prüfvertrag, Originalprotokolle
und Grenzen stehen in [der Antwortprüfung](contracts/macos-regional-response-258.md).
Die angeforderte native Antwortprüfung ist abgeschlossen. Als gesonderte
Schritte bleiben installierte Paketabnahme und der übrige Umfang von #258 offen.

## macOS – Integration der 14 Archivpatches (#785)

Die vollständige Archivserie aus `14610a2b5b97ab6925e22272265f4e9533f01b31`
ist unverändert in den Produktquellen übernommen. Alle 14 Originalblobs,
Anwendung, vollständige Rücknahme und erneute Anwendung auf der Prüfbasis
`1e015f5cb9d02a2902d8873c2d406e9e813ad2e9` sind bestätigt.

[Intel und ARM](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48957476146)
bestehen jeweils 25 Archiv- und 48 angrenzende Tests, ohne Fehler oder Skips;
ein gemeinsamer Fall ergibt 72 unterschiedliche Tests je Architektur.
Der [Hostlauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48957195555)
besteht 22 Archiv-, 20 Helper-/Projektionsfälle und drei echte Stdio-Archivprüfungen.
Die ursprünglichen 26 Archivtreffer enthielten eine zusätzliche Prüflaufdiagnose.

Die zwischenzeitlichen drei Main-Commits bis `a03c9413` sind erhalten.
Nur die beiden Arbeitsstand-Einträge benötigten eine Zusammenführung; die
Archivpfade und verwendeten Restore-Schnittstellen blieben unverändert.
Prüfquellen, Nachzug und die Grenzen dieser Übertragung sind in der
[Integrationsdokumentation](contracts/macos-archive-main-785.md) festgehalten.

Produktiver Archiv-Restore, Recovery-/Epoch-/SaveACK-Anbindung, lokale
Quellenautorität und installierte Abnahme bleiben in #785 offen.
Nächster Schritt ist der vollständige native Restore-Anschluss; die
Quellübernahme aktiviert die bisher nicht verfügbare Archivaktion nicht.

## macOS – Nativer WebDAV-Upload-Durchlauf (#973)

Der serielle Durchlauf verwendet gespeicherte Foto- und Video-Sendefreigaben
des generischen DAV-Kontos und den geschützten Einzelauftrag. Ein Konflikt hält
das betroffene Original zurück. Andere Originalsendeaufträge bleiben möglich.

[120 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48956440176)
bestanden auf `a3b70d7e`: Fremdes gleich langes Foto gehalten, danach ein
Foto mit genau einem PUT/MOVE veröffentlicht und ein bytegleiches Video nur
gelesen. Der getrennte Download-Durchlauf bestand ebenfalls. Normaler
App-Start ([#1052](https://github.com/maik3531/Magnolie-Organizer/issues/1052)),
Terminierung, Nextcloud-Upload und installierte Abnahme bleiben offen.

## macOS – Auftragswahl beim WebDAV-Upload (#973)

Der native Einzelauftrag liest seine geschützte Historie. Eine Aktualisierung
braucht eine passende Vorgängerquittung mit starkem ETag. Eine erneute Anlage
braucht eine bestätigte eigene Löschung und die weiterhin aktive Löschfreigabe.
Bytegleichheit, ein späterer fremder ETag und ein verlorenes DELETE-ACK
verleihen diese Berechtigungen nicht.

[119 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48955422234/job/150572158927)
bestanden auf `c04038bf`, einschließlich der Auftragswahl bei bestätigtem,
fehlendem oder abweichendem MOVE-ETag und nach bestätigter oder unbeantworteter
Löschung. Zeitsteuerung, echter Server und Paketabnahme bleiben offen.

## macOS – Nativer WebDAV-Download-Durchlauf (#973)

Der serielle Durchlauf liest die gespeicherten Foto- und Video-Empfangsfreigaben
des aktuellen Buchs und Kontos. Ein Konflikt oder Lesefehler hält das betroffene
Original zurück. Weitere Originale bleiben bearbeitbar. Der Durchlauf verwendet
die vorhandene geschützte Download-Wiederaufnahme und Zielprüfung.

[119 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48954596151)
bestanden auf `a655e8f3`. Nach einem belegten Namen und einem GET-Timeout
wurden ein weiteres Bild und ein Video bytegleich gespeichert; die fremde
Datei blieb unverändert. Zeitsteuerung, Serverlauf und Paketabnahme sind offen.

## macOS – Bytegleiches vorhandenes WebDAV-Uploadziel (#973)

Der native Neuauftrag kann bei einem bereits belegten Namen die Bytes des
lokalen Originals mit einem bedingten Voll-GET am endgültigen Ziel vergleichen.
Gleichheit wird im Zwischenstand festgehalten. Sie verleiht keine Berechtigung
zum Schreiben, Ersetzen oder Löschen. Wird ein so geprüftes Ziel später
entfernt, legt derselbe Auftrag es nicht automatisch neu an.

[118 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48953741335/job/150566768963)
bestanden auf `73a5f75c`; der neue Test prüfte denselben Namen zweimal
lesend, die spätere Abwesenheit und die verweigerte Schreibreservierung.
Native Terminierung, reale Server und Paketabnahme bleiben offen.

## macOS – Wiederaufnahme eines WebDAV-Downloads (#973)

Der native Einzelauftrag setzt ein geprüftes Präfix nur nach starkem
HEAD/206 fort. Der letzte Block zählt erst nach bestätigtem Streamende.
Bei einem vollständigen Zwischenstand ohne starken ETag prüft ein
erneuter Voll-GET die aktuellen Bytes vor der Übernahme.
Ein bereits bytegleiches Ziel bleibt ein Gleichheitsbefund; dieser
erlaubt keine automatische Wiederanlage nach manueller Entfernung.

[117 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48952925601)
bestanden auf `1404c7fb`, einschließlich Abbruch am letzten vollen Block,
Voll-GET bei gleich langen, geänderten Bytes und geschütztem Gleichheitsbefund.
Native Terminierung, echte Server und Paketabnahme bleiben offen.

## macOS – Beständige Zwischenstände für WebDAV-Downloads (#973)

Die Download-Kennung bindet Profil, Ordnerfreigabe, Richtung, Originalpfad,
Länge und starken ETag, sofern vorhanden. Die Abfrage bleibt lesend. Bei der
ersten Anlage muss vor dem GET die atomare Keychain-Reservierung gelingen.
Fehlt das Verzeichnis einer bereits reservierten Kennung, erstellt eine alte
Abfrage weder einen neuen Zwischenstand noch einen GET. Eine Antwort mit
abweichendem ETag hinterlässt keine Dateiblöcke.

[117 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48952164515/job/150561708236)
bestanden auf `725314be`, einschließlich unveränderter Präfixbytes bei
exaktem HEAD/206, falschem ETag und veralteter Reservierungsabfrage.
Automatischer Auftrag, echter Serverlauf und Paketabnahme bleiben offen.

## macOS – Wiederaufnahme eines WebDAV-Uploads (#973)

Der native Einzelauftrag verwendet die bereits geschützte Zwischenablage
eines Originals. Ist der PUT bereits begonnen, prüft er die Bytes derselben
Server-Zwischendatei. Nach begonnenem MOVE liest er das endgültige Ziel zurück.
Ein verlorener MOVE mit gleicher Datei am Ziel ergibt einen Gleichheitsbefund
ohne Besitzquittung.

[117 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48950164780/job/150555199729)
bestanden auf `240b9df9`. Der neue Test verlor nacheinander PUT- und
MOVE-Antwort und bestätigte je einen Schreibversuch sowie die passenden
bedingten Leseprüfungen. Terminierung, realer Serverlauf und Paketabnahme
bleiben offen.

## macOS – Löschfreigabe in den WebDAV-Ordner-Einstellungen (#973)

Die bestehenden Kontoeinstellungen zeigen je Foto-/Videorichtung eine eigene,
standardmäßig ausgeschaltete Löschfreigabe. Die Umschaltung ist an das aktuelle
Buch, Konto, die Seite und die gespeicherte Ordnerfreigabe gebunden. Eine alte
Antwort ändert die aktuelle Auswahl nicht. Das Ausschalten bleibt möglich,
wenn der lokale Ordner gerade nicht erreichbar ist.

Zwei Hosttests der erzeugten Einstellungsseite und
[116 native Intel-DAV-Tests](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48949177115/job/150552043756)
bestanden auf dem Produktstand `fbe0076e1`; die AppKit-Brücke wurde gelinkt.
Die Umschaltung startet keine Synchronisierung. Automatische Ausführung,
Serverprüfung der Löschaktualisierung und installierte Abnahme bleiben offen.

## Kalender – genaue Einzelaktion für alte Mehrfach-Uhrzeiten (#382)

Linux- und Windows-Desktop können ein belegtes strukturiertes Serienvorkommen
über Startdatum und Uhrzeit einzeln entfernen und aus dem Papierkorb gezielt
zurücknehmen. Andere Uhrzeiten und spätere Vorkommen bleiben erhalten; optionale
Ersatztermine behalten ihre eigene Identität. Der bisher separate Projektionspatch
ist integriert. Übernacht-Zusätze bleiben am Folgetag auswählbar, und die
Zusatzdauer folgt der eigenen Kalenderzeitzone.

Die native Erinnerungs-/Exportanbindung berücksichtigt die genauen Ausnahmen.
Monatsende, Schaltjahr, ordinale Intervalle, leere Zusatzzeiten und Ganztag wurden
mit tatsächlichem ICS-Export und Wiedereinlesen geprüft. Auf dem ursprünglichen
Stand von #1010 bestanden 96 neue duale Bedienfälle, 26 bestehende Lösch- und
28 Ersatzfälle, 118 Desktop-Zustandsregressionen, 184 Python-Tests sowie sieben
kompilierte C#-Remindergruppen und die bestehende Exchange-Gruppe. Details,
Quellbasis, Prüfsummen und die wiederholbaren Kommandos stehen im
[Quell- und Prüfnachweis](contracts/calendar-legacy-single-action-382.md).

Auf `5251c8319` fehlte dem eigenständigen Windows-Quellarchiv der neu
registrierte Bedienungstest. Der Archivbau nimmt ihn jetzt mit auf und
die Archivprüfung verlangt ihn ausdrücklich. Bestanden: 48 Bedienfälle je
Desktop, 25 Python-Fälle, die PowerShell-Paketfixtures unter Linux sowie
Live-Parität und 158 Befehls-/98 Rückrufverträge. Der integrierte Windows-
Archivlauf einschließlich der C#-Fälle steht noch aus.

Geänderte Provider-Mappingmetadaten verhindern die Rücknahme. Die konkrete
Gegenstelle des Ursprungsfalls und die installierte Paket-/Providerabnahme
bleiben unter #382 offen. Keine Änderung persönlicher Kalender.

## Kalender – native EDS-Providerprüfungen (#156)

Auf Basis `5e26fde4` sind die drei bereits geprüften ECal-Schreibquittungs-
korrekturen und die acht integrierten Quittungstests übernommen. Die bisherigen
72 Kalender-/Adressbuchregressionen bestehen erneut. Ergänzt sind eine
rein lesende Inventur tatsächlicher Systemquellen und ein isolierter nativer
Prüflauf mit 18 festen Prüfgruppen für echte lokale EDS-Quellen, Schreibschutz,
regulären Sync, Quellenisolierung, Dateirücklesen und vollständiges Aufräumen.
Der native Diagnoselauf bestätigte, dass EDS 3.52 trotz Readonly einen
Cache-Schreibauftrag quittieren kann, ohne die Datei zu ändern. Vier
ECal-Schreibwege prüfen deshalb jetzt die nativen Inhaltsrechte vor dem
Aufruf. Auf `77bbd78c` bestehen 158 Hostfälle ohne Fehler/Skips und alle
18 nativen EDS-Prüfgruppen einschließlich unveränderter Readonly-Baselines,
Cursor-/Löschmarkenerhalt und bestätigtem Quellen-/Prozess-Cleanup.
Der [native CI-Lauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48870804067)
und seine Originalbelege sind im Prüfvertrag gebunden. Die Hostumgebung hat
weder EDS-Bindings noch einen startbaren privaten D-Bus; die nativen Belege
stammen aus dem isolierten Linux-CI-Lauf.
Echte Internetanbieter, unabhängiger Server-Rückabgleich und installierte
Pakete bleiben separat abzunehmen. Aufbau und Grenzen stehen im
[Prüfvertrag](contracts/eds-native-provider-156.md).

## Linux – passive Desktop-Vorprüfung für ScreenCast (#915)

Auf Basis `5e26fde491e6b5efdcd1f961379e42376b857628` ergänzt der Zweig
`work/915-desktop-preflight` den ausdrücklichen Aufruf
`magnolie-organizer --desktop-screen-preflight [--json] [--mode monitor|window]`.
Der Launcher prüft vor Profil-/GTK-Initialisierung das tatsächlich angebotene
ScreenCast-Interface. Fehlender Bus, fehlendes Portal/Interface, Version,
Quellmodus, Abfragefehler und Ownerwechsel werden getrennt gemeldet.
Screenshot oder ein Desktopname begründen keine ScreenCast-Unterstützung.

Lokal bestanden 20 Portaltests und sieben CLI-Subprozessfälle. Anschließend
bestand [CI-Lauf 48869269472](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48869269472)
auf Quelle `2731cd224d30d2b500bfed80e083be99498e30e4` alle **37 Tests ohne
Skips**, einschließlich zehn Fällen auf einem echten isolierten D-Bus.
Die vier Linux-Paketlisten enthalten das neue Modul. [PR #1008](https://github.com/maik3531/Magnolie-Organizer/pull/1008)
sichert die Quelle; [Aufruf, Prüfumfang und Grenzen](magnolie-organizer/pruefungen/desktop-screen-preflight-915.md)
sind dokumentiert. Die private Sender-UI wird nicht aktiviert. Echte
Desktop-/Notes-Portalwahl, sichtbare Übertragung, STOP/Drain und der
KWin-Zusatzmonitor bleiben in #915 offen; keine Paketfreigabe.

## Notes – lesende Webcam-Paketprüfung (#994)

Der [Paketprüfer](tools/notes_webcam_package_check.py) bindet vorhandene
Notes-Artefakte an die kanonische Bauprovenienz, das Produktionszertifikat
und die beiden Webcam-Regressionen von #993. Linux, Windows Direct und
Windows Store benötigen getrennte Paket- und Laufbelege. Der Prüfer liest
tatsächliche Original-/Readback-Dateien und korreliert Angebot, Annahme,
SAVED sowie vorhandene Notes-Quell-END-Nachrichten mit den Produktparsern.
Geänderte Pakete, unvollständige Dateien und fremde Auftragsbelege werden
abgewiesen; die CI prüft dieses Verhalten mit synthetischen Negativfällen.
Die 52 gezielten Prüfertests sind bestanden. Die externen SDK-Antworten
werden darin simuliert; ein neuer signierter Paketlauf ist damit nicht belegt.

Die [Abnahmeanleitung](docs/NOTES-WEBCAM-PAKETPRUEFUNG-994.md) hält die
noch erforderliche native Erfassung fest. Die vorhandenen Diagnosen belegen
die ursprüngliche Intent-/Reader-Identität vor und nach Webcam-ACK sowie
Duplikat und echten Widerruf nicht vollständig. Auch bei konsistenten
Offline-Belegen bleibt die native Paketabnahme deshalb blockiert (Exit 3).
#994 bleibt offen. Der nächste Schritt ist die native Erfassung auf einem
ausdrücklich dafür freigegebenen, passenden Paketstand; Quellprüfung,
Paketinstallation und Veröffentlichung bleiben getrennt.

## macOS – Datei-WebDAV-Konto und Serverordner (#973)

Die bestehende Kontoprüfung erkennt den konfigurierten HTTPS-Dateiordner,
wenn CalDAV und CardDAV fehlen. Die Prüfung unterscheidet den Nextcloud-
Dateiroot und den generischen WebDAV-Ordner, folgt keiner Weiterleitung und
verwirft Antworten für eine überholte Kontorevision. Ein konkret gewählter
Serverordner wird mit `PROPFIND` und `Depth: 0` am selben gespeicherten
Konto bestätigt. Die Prüfung deckt beide Providertypen, abweichende
Pfadbytes und einen Kontowechsel während der Antwort ab.
In den bestehenden Kontoeinstellungen öffnet die App den nativen Ordnerdialog
einmal nach erfolgreicher Serverprüfung. Ein Konto-, Dokument- oder Seitenwechsel
verwirft das Auswahlergebnis. Der geöffnete Ordner wird ohne Symlink-Verfolgung
geprüft: Upload benötigt Lese- und Durchgangsrecht, Download zusätzlich Schreibrecht.
Für Fotos und Videos speichert der Quellstand je eine getrennte Upload- und
Downloadfreigabe in der Keychain. Lesen erzeugt keine Freigabe. Ein Widerruf
verwirft ältere Auswahlergebnisse, und ein Kennwortwechsel bindet neue
Freigaben an einen neuen Keychain-Stand. Auch beim Wechsel A→B→A bleibt
eine alte Freigabe inaktiv.
[53 Tests auf Intel-macOS](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48904999695/job/150405500431)
sind bestanden und die AppKit-Brücke wurde gelinkt. Der gezielte Webtest
prüft die vier Richtungen in den erzeugten Kontoeinstellungen. Im gesteuerten
Auswahltest verhindert ein Widerruf während der Serverprüfung einen weiteren
Dialogaufruf. Der sichtbare Dialog im installierten Paket und die
Originaltransfers bleiben offen.

Mit einer aktuellen Downloadfreigabe kann der Quellstand die unmittelbaren
Foto- oder Videodateien im gewählten Serverordner auflisten. Buch, Konto,
Freigabe und lokaler Ordner werden rund um die Antwort geprüft. Mehrdeutige
oder fremde Pfade werden abgewiesen. Fehlende Einträge erteilen keine
Löschrechte; schwache oder fehlende ETags reichen für eine Fortsetzung nicht.
Ein bedingtes HTTPS-HEAD kann die Serverversion für eine spätere Fortsetzung
bestätigen: dieselbe unmittelbare Datei, dieselbe vollständige Länge und
dasselbe starke ETag. Beim Widerruf während der Anfrage wird der Nachweis
verworfen. Der vollständige Abruf liest nach der Antwortprüfung in begrenzten
Blöcken. Die Freigabe wird auch zwischen den Blöcken geprüft. Erst ein
vollständiges Ende mit der erwarteten Bytezahl liefert einen SHA-256-Nachweis.
Ein privater Zwischenstand speichert vollständige Blöcke verschlüsselt und
bestätigt den fertigen Abruf erst nach einem unabhängigen SHA-256-Rücklesen.
Unbestätigte Blöcke zählen beim Wiederöffnen nicht als Fortschritt.
Ein nachgewiesenes Präfix wird erst nach frischem HEAD und passender
HTTP-206-Teilantwort fortgeschrieben. Ein Voll-200, anderer ETag oder
beschädigter Präfixblock gibt den Zwischenstand nicht zum Schreiben frei.
Die lesende Zielprüfung unterscheidet einen freien Namen, eine bytegleiche
vorhandene Datei und ein belegtes Ziel. Ein Treffer erzeugt keine Rechte an
der vorhandenen Datei. Symlinks und während der Prüfung ersetzte Dateien
gelten nicht als Treffer.
Für die Zielvorbereitung speichert der Quellstand zuerst einen geschützten
Eintrag und legt dann eine private Datei exklusiv im freigegebenen Ordner
an. Die vorbereitete Datei wird vollständig rückgelesen; der Endname
bleibt frei. Nach einer Unterbrechung wird die Anlage nicht wiederholt.
Ein protokollierter Versuch übernimmt die verifizierte Datei atomar unter
dem Endnamen, ohne eine vorhandene Datei zu ersetzen. Nach einer
Unterbrechung wird nur die endgültige Datei anhand ihrer nativen Identität
und des vollständigen SHA-256 geprüft.
Fehlt ein starkes ETag, beginnt ein unterbrochener Abruf mit einem
vollständigen GET bei Byte null. Der geschützte Zwischenstand trennt alte
und neue Blöcke; eine unterbrochene Bereinigung meldet null Fortschritt
und gibt den Writer erst nach Abschluss wieder frei.
[107 Intel-XCTest-Fälle](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48917571944/job/150448305979)
sind bestanden, darunter Voll-GET mit geänderten Bytes gleicher Länge,
Ablehnung alter verschlüsselter Blöcke und Wiederöffnen nach Abbruch.
Am [Apache-WebDAV-Testserver über TLS 1.2](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48918595448/job/150451786277)
stimmten beide Originale mit je 8.388.731 Byte am Ziel bytegenau überein.
Mit starkem ETag wurde ab Byte 1.048.576 per HTTP 206 fortgesetzt. Ohne
ETag wurde das gleich große geänderte Original vollständig per HTTP 200
abgerufen. XCTest und Serverprotokoll bestätigten die Übertragungen vor
dem Zeitlimit beim Abbau der Testumgebung. Die installierte Abnahme und
der separate macOS-Test mit Nextcloud Docker/TLS bleiben offen.

Für die Uploadrichtung werden direkte Originale im nativen Foto- oder
Videoordner getrennt erfasst und blockweise gelesen. Die Prüfung bindet
die konkrete Datei und die aktuelle Freigabe. Ein neuer Inhalt bei
unverändertem Namen, Inode, Umfang und mtime erfordert eine neue Erfassung;
ein Widerruf unterbricht das Lesen. Ein separater, verschlüsselter
Upload-Zwischenstand bindet Quelle, Freigabe und Sammlung. Der Upload-Stand
wird erst nach vollständigem Rücklesen bestätigt; Downloadblöcke lassen sich
darin nicht als Uploadblöcke verwenden. Für generisches WebDAV speichert
der Zwischenstand nach einem exakten HEAD 404 die Kennung und Bindung der
privaten `.part`-Adresse. Beim Wiederöffnen bleibt dieselbe Kennung erhalten.
Vor der Übergabe an den Transport prüft der Quellstand den Endnamen
erneut und hält den Beginn des bedingten PUT dauerhaft fest. Ein
fehlender ACK öffnet denselben Body nicht erneut; ein beschädigter
letzter Block wird zurückgehalten. Nach unterbrochener Bestätigung prüft
der Quellstand nur die gebundene `.part`-Datei. Ein starker ETag und der
vollständige Vergleich per bedingtem GET belegen deren Inhalt; ein
HEAD 404 bleibt eine Abwesenheitsbeobachtung. Der [native Apache-TLS-Test](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48930152973/job/150490159356)
bestätigt genau einen bedingten PUT und bytegleiches Rücklesen von 8.388.731
Byte. Der URLSession-Fortschrittszähler dient der Inaktivitätsprüfung;
die Dateibytes werden unabhängig vom HTTP-201-Beleg geprüft.
Die [Endübernahme über Apache TLS](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48932200845/job/150496937454)
legt das Original einmal mit `Overwrite: F` unter dem Endnamen an und
bestätigt alle 8.388.731 Byte beim Rücklesen. Ein erst nach dem letzten
HEAD belegtes Ziel blieb bei HTTP 412 unverändert. Ohne ETag im MOVE-ACK
entstehen keine Rechte zum späteren Ersetzen oder Löschen. Alle 112
Intel-XCTest-Fälle sind bestanden. Die installierte Abnahme bleibt offen.

Die [dauerhafte Upload-Reservierung](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48933321213/job/150500613140)
ordnet einem freigegebenen Dateinamen einen verschlüsselten Zwischenstand zu.
Beim Wiederöffnen bleibt dessen Kennung erhalten. Fehlt der Zwischenstand
oder wurde die Quelle geändert, bleibt der Vorgang ohne Serverzugriff
zurückgestellt. Ein anderer Dateiname bleibt unabhängig. Der native
Schlüsselbundtest und die übrigen 111 Intel-XCTest-Fälle sind bestanden.

Die [generischen Serveroperationen](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48934264356/job/150503666858)
öffnen nur den für den Namen gespeicherten Zwischenstand. Ein separat
gespeichertes Original mit denselben Bytes führte ohne Namensreservierung zu
keinem DAV-Request. Die registrierte Stage wurde nach verlorener MOVE-Antwort
über den Endnamen zurückgelesen, ohne den MOVE zu wiederholen. Alle 112
Intel-XCTest-Fälle sind bestanden.

Der [Vorgängerbeleg im nativen Schlüsselbund](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48935223149/job/150506804121)
entsteht erst, wenn der starke ETag aus der MOVE-Antwort zum vollständigen
Rücklesen der Enddatei passt. Der Beleg hält Ziel, Zwischenstand, Länge
und SHA-256 fest; ein fehlender oder abweichender ETag erzeugt keinen
Beleg. Der native Test und die übrigen 112 Intel-XCTest-Fälle sind
bestanden. Das tatsächliche Ersetzen und Löschen bleiben separat.

Für eine geänderte lokale Datei reserviert der [native Schlüsselbund](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48936235886/job/150510122385)
bei bestätigtem Vorgänger genau einen separaten Zwischenstand. Dessen
Kennung bleibt beim Wiederöffnen erhalten; eine weitere Änderung wartet.
Der Vorgängerbeleg bleibt unverändert. Ohne passenden Beleg entsteht kein
zweiter Zwischenstand. Alle 113 Intel-XCTest-Fälle sind bestanden.

Der [PUT der ausstehenden Version](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48936948930/job/150512449414)
prüft vor dem Senden den quittierten ETag und die Länge des Vorgängers
am Endnamen. Bei einem fremden ETag startet kein PUT. Bei verlorener
Antwort wird nur die exakt reservierte private `.part` rückgelesen.
Der [Update-MOVE im nativen Intel-Test](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48938182125/job/150516482677)
prüft Quelle, `.part` und Vorgänger vollständig und bindet beide DAV-Pfade
an ihre starken ETags. Das Testtransport-Fixture bestätigt den einmaligen
MOVE mit HTTP 204, gefolgt von vollständigem End-Rücklesen. Beim
Wiederöffnen wird der MOVE nicht wiederholt. Alle 114 Intel-XCTest-Fälle
sind bestanden; ein echter Serverlauf mit starkem MOVE-ACK und die
installierte Abnahme bleiben offen.

Der [native Vorgängerwechsel](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48939164346/job/150519691435)
setzt den aktuellen Schlüsselbund-Eintrag erst nach passendem starkem
MOVE-ACK und vollständigem Rücklesen auf die neue Version. Der nächste
Upload verwendet deren ETag. Der Intel-Test bestätigte zwei aufeinanderfolgende
Wechsel, unveränderte alte Belege und reines Rücklesen beim Wiederöffnen.

Die [separate native Löschfreigabe](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48940251104/job/150523205171)
ist für jeden freigegebenen Ordner und jede Richtung zunächst aus. Die
Änderung behält die Freigabe-ID und weist veraltete Einstellungsstände
zurück. Ein anderer Ordner übernimmt die Zustimmung nicht; Ausschalten
ist auch bei nicht verfügbarem Ordner möglich. Alle 114 Intel-XCTest-Fälle
sind bestanden. Die Bedienoberfläche und die eigentliche Löschung folgen
separat.

Der [native Abwesenheitstest](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48941178285/job/150526262063)
prüft im freigegebenen Ordner sowohl den ursprünglichen Namen als auch
die Dateiidentität. Eine umbenannte Originaldatei oder eine andere Datei
am ursprünglichen Namen verhindert den Abwesenheitsnachweis. Alte
MOVE-Belege erhalten nachträglich keinen lokalen Dateizeugen. Alle 115
Intel-XCTest-Fälle sind bestanden.

Das [Löschjournal im nativen Schlüsselbund](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48941973263/job/150528851182)
reserviert einen Versuch exklusiv gegenüber einem ausstehenden Update.
Eine Wiederöffnung erlaubt keinen zweiten Versuch. Eine bestätigte
Antwort mit anschließender Abwesenheit und eine unbekannte Antwort mit
beobachteter Abwesenheit bleiben getrennt.

Der [bedingte DELETE im nativen Intel-Test](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48942924133/job/150531935347)
prüft Freigabe, vollständige lokale Abwesenheit und den aktuellen
Voll-SHA-Beleg, bevor es genau einen DELETE mit `If-Match` sendet. Der
Testtransport bestätigte `204` und den getrennten `HEAD 404`. Bei verlorener
Antwort wurde nur der Endname geprüft und keine Löschung als quittiert
gewertet.

Die [erneute Anlage im nativen Intel-Test](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48943794205/job/150534733642)
benötigt eine bestätigte eigene Löschung und einen freien Endnamen.
Sie verwendet eine frische Kennung und `Overwrite: F`. Nach verlorener
Löschantwort wird keine neue Stage angelegt, und ein alter Löschauftrag
greift nicht auf die neue Version über. Alle 116 Intel-XCTest-Fälle
sind bestanden. Echter Serverlauf, Bedienoberfläche und installierte
Abnahme bleiben offen.

## Notes – Webcam-Verfügbarkeit und Medienabgleich (#991)

Das Ein- und Ausschalten der Webcam-Verfügbarkeit hält auf derselben
authentifizierten WLAN-Verbindung eine schon vereinbarte Medienfreigabe und
deren laufenden Auftrag aufrecht. Der verschlüsselte Release-Test bestätigt
dies vor und nach der Quittung, beim Webcam-Stop und nach Wiederholung einer
alten Meldung. Ein tatsächlicher Rechteentzug wirkt weiterhin vor der Quittung.
Die installierte Abnahme mit Linux und Windows bleibt offen.

## Windows – Datei-WebDAV-Kontoprüfung (#973)

Die bestehende Kontoprüfung kann einen reinen Datei-WebDAV-Endpunkt erkennen,
wenn CalDAV und CardDAV dort fehlen. Der Nextcloud-Dateiroot und der
konfigurierte generische Dateiordner werden getrennt geprüft. Die Hostprüfung
bestätigt die genaue HTTPS-Ordnerantwort und verwirft unter anderem falsche
Ressourcen, Weiterleitungen und Ergebnisse einer überholten Kontorevision.
Im Windows-Kontobereich lässt sich ein relativer Serverordner einschließlich
des Stammordners lesend prüfen (#1006). Die Prüfung verwendet das gespeicherte
Konto und verlangt eine passende Depth-0-Antwort für genau eine Collection.
Sie speichert keine Freigabe. Auf Basis von `5251c8319` bestanden mit simulierten
Antworten die Webtests für Ordnerwechsel, Kontorevision, Kennwortentwurf und
Antwortzuordnung sowie Lokalisierung und Web-Smoke. Die native Prüfung des
integrierten Stands in der Windows-CI steht aus.
Native Ordnerfreigaben, Originaltransfer und installierte Abnahme bleiben offen.

## Linux und Windows – Übergabe des nativen Gerätestatus (#934)

Windows hält die lokal monotone Frist des bereits angenommenen Gerätestatus
auch bei einem Wanduhrsprung ein. Die Zeitzonenauswahl kann eine aktuelle, mit
dem eigenen Telefon korrelierte native Antwort innerhalb der lokalen Frist
übernehmen. Linux- und Windows-Webansicht prüfen die Antwortzuordnung und das
zulässige Zeitintervall; die native Brücke prüft den Ablauf beim Abgeben der
Antwort. Gemeldete UTC-Werte bleiben erhalten. Der Austausch mit abweichender
Telefonuhr und die installierte Abnahme bleiben getrennte Prüfpunkte.

Die Kennungsanzeige in Linux und Windows bleibt an die ursprüngliche lokale
Anfragefrist gebunden. Ein Wanduhrsprung blendet gültige Kennungen weder vorzeitig
aus noch verlängert er ihre Anzeige. Windows nutzt für neue bestätigte
Paarungsabschlüsse die lokale Zehn-Minuten-Frist des ursprünglichen
Systemstarts. Ist der Systemstart nicht feststellbar, ist die Wiederaufnahme
auf denselben Prozess begrenzt. Der Ablauf eines Abschlussbelegs hebt eine
bereits bestätigte Paarung nicht auf.

## Linux – bereits empfangener Gerätestatus (#934)

Der native Statuspfad hält ab Annahme der korrelierten Antwort dieselbe lokal
monotone Restfrist bis zum Abruf. Die UTC-Angaben im Bericht bleiben erhalten.
Die Hostprobe prüft Sprünge von −1 h und +1 h zwischen Antwort und Weitergabe
für allgemeinen Status und die Zeitzone des eigenen Telefons. Die Prüfung
betrifft diese Übergabe; Uhrabweichungen beim Anfrage-/Antwortaustausch und
die Abnahme installierter Pakete stehen getrennt aus.

Die Zeitzonenerkennung in Linux übernimmt die korrelierte native Antwort des
eigenen Telefons innerhalb der lokalen Erkennungsfrist auch bei ±1 Stunde
Uhrabweichung. Die gemeldete IANA-Zone und ihre Zeitangabe bleiben erhalten;
die Vorschau ändert vor der Buchverankerung keine Einstellungen. Andere
Quellen behalten ihre bisherige Frischeprüfung.

Nach bestätigtem Paarungsdialog bleibt die zehnminütige Frist für `pair_finish`
auch beim Neustart des Linux-Dienstes innerhalb desselben Systemstarts unabhängig
von Wanduhränderungen. Die Bluetooth-Wiederaufnahme nutzt dieselbe Frist.
Unvollständige Versuche aus einem anderen Systemstart werden verworfen. Ein
bereits gekoppeltes Gerät bleibt davon unberührt.

Notes hält die Frist für einen bestätigten, noch unvollständigen
Paarungsabschluss auf der monotonen Uhr desselben Systemstarts. Ohne
Systemstartnachweis bleibt sie auf denselben Prozess begrenzt. Zwei
Release-Unitfälle, eine gekoppelte Bluetooth-Wiederaufnahme und der
WLAN-Loopback-Fall bestanden; installierte Geräte bleiben separat zu prüfen.

Die Linux-Steuerung für Notes → Organizer berechnet die lokale Restfrist
einer zulässigen Bildschirmprobe am Empfangszeitpunkt. Ein Wanduhrsprung
zwischen Prüfung und Fristberechnung ändert das Zeitfenster nicht. 17
Hostfälle prüfen die Steuerung einschließlich dieses Fristrands. Abweichende
Uhren bereits beim Austausch und die sichtbare Paketabnahme bleiben offen.

Eine zu alte oder vorausdatierte Webcam-Steuernachricht wird auf Linux
einzeln abgelehnt. Die authentifizierte Verbindung bleibt für andere Dienste
verfügbar. Der verschlüsselte Hosttest weist dies bei ±1 Stunde nach; der
uhrunabhängige Webcam-Austausch und die Geräteabnahme bleiben offen.

## Linux – gespeicherter Paarungsinitialzustand (#983)

Nach bestätigtem Paarungsdialog lässt sich das lokale Gegenstellenprofil auch
vor der ersten Grant-Nachricht wieder laden. Revision null ist ausschließlich
als vollständig verweigernder lokaler Ausgangszustand lesbar. Das Protokoll
verlangt weiter eine positive Revision; der Ausgangszustand erteilt keine
Rechte.

## Windows-Quellarchiv – MCP-Synchronisationsprüfung (#948)

Nach dem SaveACK wartet der Test mit einer lokalen Frist auf den tatsächlichen
Phasenwechsel. Eine gezielt verzögerte Web-Crypto-Prüfsumme reproduzierte den
fehlenden Commit im alten Test. Die korrigierte Prüfung bestand mit derselben
Verzögerung in `app/web` und `shared/magnolie-organizer/web`, einschließlich
Commit-Bestätigung und Negativfällen, auf den betroffenen und aktuellen Quellen.
Der Nachweis gilt für den Test; der vollständige Windows-Paketlauf ist separat.

## Schulferien – Einmalalarm umgesetzt, native Quellprüfung folgt (#161, 10.12.2026)

Der optionale Einmalalarm ist auf Basis `63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e`
im Arbeitszweig `work/issue-161-holiday-once` umgesetzt. Der stumme Standard
aus #961 bleibt bestehen. Neue Identitäten binden native Anbieterperioden,
mehrtägige importierte UID-Termine und bewusst zugeordnete Tagesgruppen an
dauerhafte Zustellbelege. Die tatsächlichen Quellen- und Serienbeziehungen
werden erhalten; Titel- oder Nachbarschaftsheuristiken werden nicht verwendet.

Geprüft: Linux **245 Tests und acht Untertests**, darin 55 neue Einmalalarmfälle.
Windows **7/7 Remindergruppen**, darin **235 Einmalalarm-Assertions**; Produktbau
mit SDK 8.0.408 ohne Warnungen/Fehler. Beide tatsächlichen Desktopskripte:
**22 Szenarien/266 Assertions** für Einmalalarme; bestehende Quellen-UI
**22 Szenarien/468 Assertions plus 89 Vertragsvektoren**. Mac-Projektion:
**104 Checks**; Tablet-Projektion: **89 Quellenfälle und 30 Editor-Matrixfälle**.
Die Kataloggenerierung ist reproduzierbar; beide Übersetzungssätze sind geprüft.
Der unabhängige Review korrigierte private Serienausnahmen sowie den nächsten
Wecktermin unbegrenzter RFC-Serien; die genannten Linux-Ergebnisse enthalten
diese Korrekturen. Native Swift-/Android-Quellprüfungen folgen auf einem
getrennten, quellgebundenen Reviewzweig.

[Vertrag, Bedienung und Grenzen](contracts/school-holiday-once-161.md).
Dieser Stand ist ein Entwicklungscheckpoint und keine Paketfreigabe.

## Thunderbird – Alarmübernahme geprüft (#75)

Der geprüfte Quellenstand und die Nachweise sind in
[PR #962](https://github.com/maik3531/Magnolie-Organizer/pull/962)
zusammengefasst.

Die im Windows-Kontenbau vorgesehene Thunderbird-Version 158.0.1 bietet über
ihre vorhandenen Alarmbeobachter keine selektive, flüchtige Übergabe vor der
Standardanzeige. Der native Lauf in einer getrennten Linux-Prüflaufzeit
bestand neun Vertragsszenarien: Rückgabewerte, offene Promises und Exceptions
verhindern die synchrone Annahme durch den Originalmonitor nicht. Erledigen
und Schlummern ändern dagegen den gespeicherten Erinnerungszustand. Die
Originalmodule stimmen bytegenau mit dem offiziellen Release-Quellstand
überein; die getesteten Laufzeitkopien blieben unverändert.

Die [wiederholbare native Probe](tools/thunderbird-alarm-probe/README.md) und
der [Befund mit Prüfnachweis](contracts/thunderbird-alarm-handoff-75.md)
sind gesichert. Geprüft wurde die Monitorannahme, nicht die sichtbare
Betriebssystemzustellung oder ein installiertes Windows-Paket. Die aktuelle
Magnolie-Brücke bietet außerdem nur Anfrage/Antwort; die Zuordnung zwischen
lokaler Importquelle und lebendem Thunderbird-Profil ist für eine
Alarmübernahme noch nicht belegt. #75 bleibt offen. Eine Unterdrückungsoption
oder ein Eingriff in persönliche Kalender wurde nicht umgesetzt.

## Schulferien – importierte Quellen ohne tägliche Alarme (#161)

Der Quellenpatch bindet die stumme Ferienregel an die ausdrücklich gewählte
Kalenderquelle. Der neue Schulferien-Dateiimport übernimmt Termine und
Quellenentscheidung gemeinsam vor dem ersten Speichern. Bereits importierte
reine Ferienkalender können unter Erinnerungen ausgewählt werden. Titel,
Kategorien und gleich aussehende Kennungen anderer Quellen erteilen keine
Stummschaltung. Die ursprünglichen Termine und Alarme bleiben gespeichert;
auch private gleichnamige Termine erinnern weiter.

Der Linux-Gegenlauf am unveränderten Stand `e002438e` lieferte Ferien- und
Privatalarm; der korrigierte Stand nur den Privatalarm. Bestanden sind 159
Linux-Prüfungen, sechs Windows-Reminder-Testgruppen und der Windows-Quellbau
ohne Warnungen oder Fehler. Die neue Desktop-UI-Prüfung besteht mit 22
Szenarien und 468 Assertions, auch im isolierten Windows-Quellenlayout.
Die abschließenden macOS-/Tablet-Projektions-, Import-, Alias- und
Alarmprüfungen sowie die 19 kompilierten Übersetzungen sind im
[Quell- und Prüfnachweis](contracts/school-holiday-reminder-sources-161.md)
dokumentiert. Der unabhängige Abschlussreview hat keine offenen Blocker.

Dies ist ein geprüfter Quellenstand ohne Paketveröffentlichung. Native
Installation und Betriebssystemzustellung bleiben abzunehmen. Der optionale
Einmalalarm pro Ferienzeitraum bleibt in
[#161](https://github.com/maik3531/Magnolie-Organizer/issues/161) offen; dafür
sind eine belegte Periodenidentität und dauerhafte Zustellregeln erforderlich.

## Linux – leere DAV-Kontaktfreigabe im Hosttest (#972)

Der Leerfall verwendet den echten nativen Kontospeicher und prüft, dass weder
Buch noch Zugangsdaten gelesen oder eine Kontodatei angelegt werden. Eine getrennte
Negativprobe erhält die Ablehnung fremder Kontotypen. 27 gezielte DAV-Tests
bestanden ohne installierte Sprachkataloge. Der Produktcode bleibt unverändert.

Die separate Statusprüfung für einen gesperrten Schlüsselbund erwartet unter
[#976](https://github.com/maik3531/Magnolie-Organizer/issues/976) den Wartetext
des geladenen Katalogs und den unveränderten Fehlercode. Geprüft mit deutschem
Katalog und mit englischem Ausgangstext ohne installierten Katalog.

## Linux – gespeichertes Videoziel und aktuelle Verfügbarkeit (#969)

Der Hosttest prüft getrennt, dass ein Ersatzverzeichnis abgewiesen wird, der
gespeicherte Zielnachweis erhalten bleibt und die aktuelle Verfügbarkeit
erlischt. Ausschalten bleibt möglich; ein anschließender Zielwechsel verlangt
weiterhin eine ausdrückliche Zuordnung.

## Linux – Hosttest für den Albumabbruch (#968)

Der Reader im Test steht ausdrücklich vor dem Capability-Austausch. Der Test
erreicht dadurch wieder den realen Abbruch: Der Worker wartet auf das Ende des
laufenden Blocks, schließt den Empfang, veröffentlicht nichts und behält die
reservierte Quota bis zur Wiederaufnahme.

## Windows – KDE-Eingabepartner und Besitzerzustand (#153)

Abgleich von #951 mit `5251c8319`: Der ursprüngliche Patch ergibt auf
dieser Basis genau den integrierten Windows-Quellbaum. Seine Rücknahme
stellt die Ausgangsbasis wieder her. Alle neueren Testregistrierungen
bleiben erhalten. Die nachfolgenden Laufergebnisse gehören zur genannten
früheren Basis, nicht zum neuen Windows-Archivlauf.

Der Prüfzweig `work/issue-153-windows-input-owner` enthält auf Basis von
`e002438e3594f0102c76f7ca9370ab6602b55584` den
[Windows-Prüfpatch samt Protokoll](patches/issue-153-windows-input-owner/README.md).
Watch und Paketfreigabe verwenden dieselbe aktuelle Geräteauswahl. Ein zweiter
berechtigter Partner sperrt damit auch vor dem nächsten Watch-Zyklus die
automatische Eingabe. Nach internem Widerruf werden Ziel und Backend-Besitzer
gemeinsam zurückgesetzt, sodass die verbleibende Verbindung wieder anlaufen kann.

Die ausgeführten C#-Produktmethoden bestätigten beide Fehler: alte Logik und
reine Auswahlkorrektur jeweils 6/10 Gruppen, vollständiger Fix 10/10 Gruppen.
Alle 19 neuen Szenarien sowie die bestehende Eingabegruppe und die separate
KDE-Connect-Integration bestanden. Release-Bau mit .NET SDK 8.0.428 auf Linux:
0 Warnungen, 0 Fehler. Patch-Anwendung und Rücknahme auf `main` und `v2.0.34`
stellten jeweils den ursprünglichen Git-Baum exakt wieder her.

Die neue Prüfung verwendet kontrollierte Eingabeempfänger und Transportpakete.
Die Übernahme des Patches, native Windows-Eingabe-/Paketabnahme und der weitere
Presenter-/Runcommand-Umfang bleiben in [#153](https://github.com/maik3531/Magnolie-Organizer/issues/153).

## Windows – Ereignisanbindung der Medienautomatik (#937)

Auf `8a96246d8` bestanden 16/20 Windows-Ereignisgruppen. Alle vier
Zeitüberschreitungen traten nach Annahme der Änderung während der
Fotosicherung auf. Ein getrennter Diagnosehost bestand 20/20; darin
entfielen 41,8 Prozent der gemessenen Eigenzeiten auf Dateizugriffe.
`5c20368d2` prüft die vier häufig gelesenen Dateien bei jedem Zugriff
an einem frisch geöffneten Handle. Das 20-Sekunden-Budget bleibt gleich.
Der portable Build und beide plattformunabhängigen Ereignisgruppen
bestanden. Die Laufzeitwirkung auf Windows ist noch nicht bestätigt.

Auf `00dae786b` bestanden unter Windows 18/19 Ereignisprüfungen. Im
Mischlauf nahm der Dienst den Folgeauftrag 227 ms nach dem bestätigten
Videoende an. Allein die Fotosicherung dauerte 14.958 ms. Beim Ablauf der
20 Sekunden war der Versand noch in Vorbereitung. Für den automatischen
Export wird die Normalisierung der Register jetzt pro Lauf nur bei exakt
gleichem authentifiziertem Datensatz und gleicher Bindung wiederverwendet.
Jede Prüfung liest die Einstellungen erneut. Die Änderung ist statisch
geprüft; C#-Tests und erneute Windows-Zeitmessung stehen aus.

Auf `a8840b2f2` bestanden in der CI 13/13 portable und 15/19 native
Ereignisprüfungen. In vier Windows-Fällen fehlte beim Leser das rechtzeitige
Folgeangebot. Auch die erfolgreichen STOP- und OFF-Fälle dauerten länger
als im früheren Lauf. Der Testhost protokolliert für den nächsten Lauf
begrenzte Zeitmarken von der Änderungsmeldung bis zum Angebot. Die
20-Sekunden-Grenze bleibt bestehen. Mit der Diagnose bestanden die
13 portablen Prüfungen im C#-Host ohne Buildwarnungen. Der Windows-Lauf
und die Ursachenklärung stehen aus.

Abgleich #953: Auf `5251c8319` sind alle 22 fachlichen Pfade mit den
aktuellen Coordinator- und Testregistrierungen zusammengeführt. Die
nachfolgenden Laufzeiten sind historische Ergebnisse. Der erneute
Ereignis- und Archivlauf sowie die Kombination mit #952 stehen noch aus.

Arbeitszweig `codex/issue-937-windows-media-events`, [PR #953](https://github.com/maik3531/Magnolie-Organizer/pull/953),
Ausgangsbasis `e002438e3594f0102c76f7ca9370ab6602b55584`.
Geprüfter Quellteststand `b480f0ad7ab4e9136188b865243f9c768fa32959`.
Der produktive Automatikdienst
erhält native Änderungsmeldungen aus den ausdrücklich gewählten Quellordnern.
Die vorhandene 30-Sekunden-Ersatzprüfung bleibt bestehen. Hinweise werden
zusammengefasst und erst nach dem tatsächlichen Ende der zugelassenen Runde
als Folgearbeit verwendet. Die native Schlussprüfung unterscheidet neue,
noch unfertige Mitglieder von den unverändert geschützten Originalen.

Der private C#-Quelltesthost kompiliert mit .NET 8.0.408 ohne Warnungen oder
Fehler. Im [exakten CI-Lauf](https://github.com/maik3531/Magnolie-Organizer/actions/runs/47827373307)
bestanden unter Windows alle 49 Gruppen (19 neue Ereignisgruppen und 30
Regressionen), unter Ubuntu alle 13 portablen Gruppen. Tatsächliche
Folgeangebote kamen nach 11.458–13.847 ms innerhalb der unveränderten
20-Sekunden-Testgrenze vor dem 30-Sekunden-Intervall. Die aktiven Foto-/Video-
Fälle messen ab dem vollständigen ursprünglichen END. STOP, OFF, Buchwechsel,
unveränderter Bestand und Video-HOLD sind nativ geprüft.
[Umfang und vollständiger Prüfnachweis](contracts/windows-media-events-937.md).
Die Notes-Watch-/Wire-Anbindung, der vollständige Offline-/Reconnect-
Ereignislauf und die Abnahme installierter Direct-/Store-Paketpaare bleiben
die nächsten getrennten Schritte in
[#937](https://github.com/maik3531/Magnolie-Organizer/issues/937).

## Linux – Quellenstufe bei SQLite-Schreibkonflikt (#932)

Der Organizer beginnt die geschützte Job-Transaktion, bevor er eine neue
Quellenstufe für den Medienabgleich anlegt. Bei einem konkurrierenden
SQLite-Schreiber bleibt deshalb keine neue Stufe zurück, die den nächsten
Versuch blockiert. Der verschlüsselte Intent wird weiterhin vor dem Job und
den Nutzdaten dauerhaft gespeichert. In der Einzel- und der Batch-Prüfung
startete nach Freigabe des Schreibers eine neue Aktion mit unverändertem
Original. 47 ergänzende Cache-, Job- und Wiederherstellungstests bestanden.
[Befund und Prüfnachweis in #932](https://github.com/maik3531/Magnolie-Organizer/issues/932#issuecomment-7455130714).
Die Abnahme des installierten Paketpaars bleibt in
[#914](https://github.com/maik3531/Magnolie-Organizer/issues/914) offen.

## Nachgeholte Jahrestagserinnerungen (#1382, #1383, #1384, #1386)

Linux formuliert den Hinweis nach dem tatsächlichen lokalen Tagesabstand.
Liegt der Anlass bereits zurück, nennt die Meldung das Datum. Eine noch
fällige Erinnerung vom 31. Dezember wird auch am 1. Januar geprüft.
Windows behält übersetzte und selbst benannte Anlässe bei und prüft das
14-Stunden-Fenster für Vorlauf und Anlasstag getrennt. Genau 14 Stunden
sind noch zulässig. Die Frist für Termine und Aufgaben ändert sich nicht.

Geprüft sind die Linux-Auswahl und -Texte mit 276 Einzelbedingungen und
acht pytest-Fällen sowie die Windows-Erinnerungslogik mit synthetischen
C#-Fällen. Der plattformübergreifende Quellvergleich berücksichtigt den
bestehenden Schulferienfilter und die Linux-spezifische Clockenstein-Wahl.
Diese Tests prüfen keine sichtbare Systembenachrichtigung im installierten Paket.

## Kalender – Mehrquellen-Erinnerungen (#927)

Der Linux-Wecker meldet übereinstimmende freie Ganztagskopien mit gleicher
externer UID aus getrennten Kalenderquellen einmal, geprüft mit zwei und drei
Quellen pro Anlass. Die Quelldatensätze,
eigenständige Termine und getrennte Alarme bleiben erhalten. Im isolierten
System-Benachrichtigungsdienst kamen Nikolaustag und Zweiter Advent je einmal
an; Ausgangsstände lieferten beide doppelt. Der Vergleich mit Windows, macOS
und dem Android-Tablet sowie die gemeinsame Prüfung der Anzeige, der Motive
und abweichender Namen sind in [#927](https://github.com/maik3531/Magnolie-Organizer/issues/927),
[#853](https://github.com/maik3531/Magnolie-Organizer/issues/853) und
[#908](https://github.com/maik3531/Magnolie-Organizer/issues/908) dokumentiert.
Korrekturen für die übrigen Ausgaben und die native Paketabnahme bleiben in
[#928](https://github.com/maik3531/Magnolie-Organizer/issues/928) offen.

Die Quellprojektionen für macOS und Android-Tablet verwenden bei identischen,
freien Ganztagskopien mit gleicher externer UID die Kalenderidentität auch
für Erinnerungen. Der gemeinsame Zeitpunkt wird bei mehreren Quellen einmal
geplant. Bewusst andere Alarmzeiten, eigenständige Termine und die
Quelldatensätze bleiben erhalten. Das Tablet übernimmt vorhandene
Auslieferungsbelege auch beim Wechsel der repräsentierenden Quelle.
[Quellnachweis in #928](https://github.com/maik3531/Magnolie-Organizer/issues/928#issuecomment-7461390676):
28 Tablet-Editorfälle, 19 Vault-Tests und 380 Mac-Projektionsprüfungen.
Der Windows-Scheduler gruppiert qualifizierte Kopien im Direkt-, Laufzeit-
und Hintergrundpfad nach der tatsächlichen Sendezeit. Der Drei-Quellen-Fall,
der Wechsel der Quelle und die Übernahme bereits ausgelöster Alarme nach
einem Neustart sind im [C#-Quelltest](https://github.com/maik3531/Magnolie-Organizer/issues/928#issuecomment-7461465884)
bestätigt. Aliasnamen und Paketabnahmen bleiben offen.

## Linux – Originalfoto-Sicherung nach WLAN-Empfang (#921)

Nach bestätigtem Abschluss auf dem Telefon prüft der Linux-Organizer den
gespeicherten Buchstand und das Backupziel ohne doppelte Aufrufe derselben
Prüfung. Im synthetischen WLAN-Lauf mit einem Originalfoto sank die Wartezeit
von 11,78 auf 9,99 Sekunden bei unveränderter 12-Sekunden-Grenze. Eine
Buchpause oder ein Wechsel des Backupziels während der Kopie hält die
Veröffentlichung der Sicherung weiterhin an.
[Prüfstand in #921](https://github.com/maik3531/Magnolie-Organizer/issues/921);
die Abnahme der installierten Medien-Synchronisation läuft in
[#914](https://github.com/maik3531/Magnolie-Organizer/issues/914) weiter.

## Tablet-Druck – #907 und #918

Auf Android API 35 sind Druckabbruch, Freigabe der Druck-WebView,
anschließender PDF-Druck und reguläres Wiederöffnen mit demselben
gespeicherten Kalendertermin am Debug-Kandidaten nachgewiesen.
[Prüfnachweis in #907](https://github.com/maik3531/Magnolie-Organizer/issues/907#issuecomment-7443546085).
In [#918](https://github.com/maik3531/Magnolie-Organizer/issues/918) ist am
Debug-Kandidaten auch der Verlust des gemeinsam genutzten Haupt- und
Druck-Renderers nachgewiesen. Beide WebView-Handler liefen, die Druck-WebView
wurde freigegeben und Android lehnte ein neues Layout ab. Nach normalem Back,
frischer Activity und SaveACK blieb die vollständige gespeicherte Terminzeile
unverändert. Direkte Belege für späte Schreib- und Finish-Callbacks sowie
die Abnahme des exakten Folgepakets bleiben in
[#922](https://github.com/maik3531/Magnolie-Organizer/issues/922) offen.

## macOS und Android-Tablet – #810

Die macOS-Quellen enthalten die Identität 1.0.1 (Bundle 2034.1). Für beide
Architekturen sind Start, korrigierte Ansichten und regulärer Schluss der
gebauten DMGs nativ belegt. Für die signierte Tablet-APK 1.0.1 (Versionscode 2)
sind Upgrade, Wochenkalender, Länder-/Synchronisationseinstellungen und
regulärer Schluss beim Erst- und Zweitstart nativ geprüft. Die gemeinsame
Paketveröffentlichung wird separat in [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113) verfolgt.
[Paketabnahme in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810).

## Android-Tablet – Datei-WebDAV-Konto und Ordnerfreigaben (#973)

Die vorhandene Kontoprüfung kann bei fehlendem CalDAV/CardDAV einen reinen
Datei-WebDAV-Ordner erkennen. Sie verlangt eine genaue HTTPS-Ordnerantwort ohne
Weiterleitung und mit unveränderter Kontorevision. Die Tablet-Hosttests prüfen
den Nextcloud-Dateiroot und den konfigurierten generischen Ordner, falsche
Antworten und vorhandene Kalender-/Kontakte-Pfade. In den Kontoeinstellungen
lässt sich außerdem ein konkreter Serverordner lesend prüfen. Für diesen
Test gelten dieselbe Kontorevision, die vorhandenen Zugangsdaten und die
genaue HTTPS-Ordnerantwort. Geprüft sind 51 Tablet-JVM- und 213 Webchecks.
Für jede Kombination aus Foto oder Video und Upload oder Download lässt sich
ein eigener lokaler Ordner freigeben. Die App öffnet den Android-Ordnerdialog
nach der Serverordnerprüfung und speichert die Auswahl nur mit dauerhaftem
Leserecht, bei Downloads zusätzlich mit Schreibrecht. Beim Widerruf einer
Richtung bleiben gemeinsam genutzte Rechte für die übrigen Richtungen erhalten.
Geprüft sind Android-Kompilierung, die projizierte Weboberfläche und die
Android-JVM-Fälle zu Konto, Ordnerdialog und Rechteverwaltung.
Die Abnahme mit einem echten Android-Dokumentanbieter, Originaltransfers und
deren Löschabgleich stehen aus. [Prüfstand in #973](https://github.com/maik3531/Magnolie-Organizer/issues/973#issuecomment-7627185296).

## Desktop-Kalender – #903

Identische Gedenktage erscheinen in der Tagesansicht einmal, auch wenn sie
aus mehr als einem Kalender kommen. Die Originaldaten bleiben gespeichert;
Feiertagsarten, Ortsbezug und eigenständige Termine bleiben unterscheidbar.
In der Wochenansicht erscheinen die vier Grundmotive automatisch. Für
regionale Motive genügt die normale ausdrückliche Kalenderwahl.
[Prüf- und Paketstand in #903](https://github.com/maik3531/Magnolie-Organizer/issues/903).

## Direktrelease 2.0.31 – #113

[Organizer, Handbuch und Akonadi 2.0.31 mit Notes 1.0.22](https://github.com/maik3531/Magnolie-Organizer/releases/tag/v2.0.31)
sind veröffentlicht. Beide READMEs führen zu den geprüften Release-Dateien,
einschließlich der beiden macOS-DMGs und der eigenständigen Tablet-APK.
[F-Droid !60603](https://gitlab.com/fdroid/fdroiddata/-/merge_requests/60603)
verfolgt die separate Aufnahme von Notes 1.0.22 in den F-Droid-Katalog.

## Windows-PAD – Release-Aktualität (#595, #959)

Der Feed und sein Snapshot verwenden 2.0.34, veröffentlicht am 05.12.2026 UTC,
mit 177094691 Byte für den Windows-Installer. Die Prüfung gleicht beides mit
dem jüngsten veröffentlichten stabilen GitHub-Release ab. Fehlende Assets,
API-Fehler und veraltete Felder werden als Fehler gemeldet. Der Workflow
prüft PAD-Änderungen, nach Veröffentlichung und täglich. Die Vorgehensweise
steht in [docs/PAD.md](docs/PAD.md).

35 Regressionstests, Offlinevalidator und vollständiger Livevergleich
bestanden. Die Gegenprobe mit Feed und Snapshot zu 2.0.30 meldet beim
Livevergleich die abweichenden Metadaten. Installerbytes und die Übernahme
durch Portale sind eigene Prüfschritte unter #595.

## Notes – plattformübergreifende Release-Prüfung (#899)

Die beiden TCP-Tests für den privaten Notizen- und Aufgabenabgleich prüfen
nach Abschluss direkt, dass die ausgehenden Transfer- und Chunk-Einträge aus
dem Testdatenspeicher entfernt wurden. Beide Fälle bestanden im gezielten
Wiederanlauf mit den Linux- und Windows-Testgegenstellen in 35,41 Sekunden.
Gradle kompilierte den geänderten Kotlin-Test und verwendete die bestehende
App-Kompilierung weiter. Die breitere Cross-Suite und die Paketfreigabe
stehen separat aus. [Prüfstand in #899](https://github.com/maik3531/Magnolie-Organizer/issues/899).

## Tablet-Produktionsbau – #810

Bei einem auf 800 × 390 CSS-Pixel verkleinerten Fenster konnte der
Schreibrahmen für den Notiztext auf null Höhe schrumpfen. Der Fehler ließ sich
mit den Webdateien der signierten Tablet-APK 1.0.0 im WebKit-Host wiederholen.
Das Tablet-Stylesheet hält den Rahmen jetzt mindestens 48 Pixel hoch und
erlaubt vertikales Scrollen. Die beigesteuerten Chromium-Prüfungen bestätigten
Tap, Fokuswechsel und den simulierten Speichervorgang. Neubau und native
Notizabnahme wurden anschließend getrennt an der korrigierten signierten
APK durchgeführt.
[Quellpatch und Layoutnachweis in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7388407593).

Die Android-Ansicht verkleinert nun auch die WebView selbst, wenn die
Bildschirmtastatur Platz belegt. Mit derselben CSS blieb im API-35-Gegenlauf am
alten Host kein sichtbares Tippziel für den Notiztext. Mit dem Container-Patch
traf der echte Tipp das Textfeld; Android-Speicherbestätigung und unabhängiges
Rücklesen derselben Notiz-ID bestätigten Text und unveränderten Titel.
Die getrennte Kaltstartprüfung der Debug-Vergleiche erreichte keine sichtbare
Accessibility-Hierarchie. Die signierte 1.0.0 bestand den getrennten
Notiztest mit echter Eingabe, SaveACK, normalem Schließen und Wiederöffnen.
[Nativer Notiznachweis](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7398183893).
[Android-Gegenlauf und Quellpatch in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7389962361).

Der Produktionsaufruf aktiviert unter AGP 9 die Unit-Tests für den
Release-Buildtyp. Gradle setzt die Release-APK weiterhin auf nicht debuggbar;
die Paketprüfung kontrolliert dieses Merkmal im fertigen Manifest.
Auf dem privaten Paketstand bestanden 356 Release-Unit-Tests, elf
Host-Prüfschritte, 198 Web-Prüfungen sowie die Signatur- und Paketprüfung
der ersten Ausgabe 1.0.0. Der Produktionsbau bindet den sichtbaren Titel
der Weboberfläche an dieselbe Version wie das Android-Manifest.
Installation, sichtbarer Erststart und Kaltneustart der signierten APK
bestanden im isolierten API-35-Emulator. Die vollständige Tablet- und
Geräteabnahme bleibt offen. [Nachweis in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7377863526).

Die Produktionsausgabe verwendet lokalisierte Hinweise ohne Beta-Kennzeichnung.
Die neue signierte APK 1.0.0 zeigte den Hinweis beim Erststart und beim
Kaltneustart im isolierten API-35-Emulator. Die installierten Bytes stimmten
beide Male mit der geprüften APK überein. Notiz- und Geräteabnahme werden
getrennt geprüft. [Nachweis in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7384143392).

Die korrigierte signierte APK bestand außerdem Kalender-Taps, Hoch- und
Querformat sowie den Android-Dialog für Benachrichtigungen. Nach Widerruf
der OS-Berechtigung öffnete die App erneut sichtbar; ihre getrennte
Einwilligung ließ sich deaktivieren. Der Startprüfer erkennt die konkrete
WebView-124-Seedmeldung in beiden beobachteten Logformaten. Benachrichtigungs-
zustellung, weitere Provider und die vollständige Abnahme stehen aus.
[Kalender](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7406194221)
· [Berechtigungsnachweis](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7406513575).

## Mac-Paketbau und ICS-Kalenderfarben – #810

Der Swift-Import liefert `icsCalendarColor` auch bei farblosen Einträgen.
Beim ICS-Export bleiben Kalender- und Einzelfarben erhalten; gemischte oder
gelöschte Farben werden nicht durch eine gemeinsame Kopffarbe überschrieben.
Unter Swift 6.1.2 auf Linux bestanden je 59 Vergleiche für Export und Import
mit Wiederexport, darunter 40 Kalenderfarbenfälle.

Der Editor-Prüfer trennt Swift-Bau und Testzeit. Auf Intel macOS 15.7.9
liefen die vollständigen Swift-Suiten in UTC und Europe/Berlin mit je
560 gemeldeten Tests, fünf übersprungen und null Fehlern. Editor-XCTest und
nativer AppKit-PDF-Test bestanden in beiden Läufen.
[Quell- und Prüfnachweis in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7379475378).

Der Kalenderprüfer baut die Swift-Tests und startet sie anschließend mit
eigener Frist. Auf Intel macOS 15.7.9 brauchte der Kaltbau 163,2 Sekunden,
die vollständige Testphase 140,4 Sekunden. Beide blieben unter ihrer
jeweiligen 300-Sekunden-Frist. XCTest meldete 560 Tests, vier übersprungen
und null Fehler. Der Desktop-Parser bestätigte alle 59 Exporte und 59
Import-/Wiederexportfälle.
[Kalenderpatch und nativer Prüfnachweis in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7387935802).

Der geprüfte macOS-Quellstand verwendet die Paketidentität 1.0.0 und
enthält den Intel-Kalenderprüfer sowie die native WebKit-Zeichenprobe.
Das private Intel-DMG bestand auf macOS 15.7.9 Signaturprüfung, sichtbaren
Start, Speichern beim normalen Beenden und Wiederöffnen. Der einzige zuvor
fehlgeschlagene optimierte Swift-Test, der Live-Abruf von OpenHolidays,
bestand im gezielten Wiederanlauf. Das Apple-Silicon-DMG bestand seine
gesonderte Start-, Speicher- und Wiederöffnungsprüfung. Gatekeeper lehnte
beide nicht notarisierten Ausgaben bei der separaten Prüfung ab.
Die vollständige Funktionsabnahme einschließlich #680 und die
Paketfreigabe stehen aus.
[Intel-Nachweis in #810](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7406041031)
· [Apple-Silicon-Nachweis](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7384988410).

## Kontakt-Dateivorschau und Updateprüfung – #898

Ein eingehendes Ergebnis der automatischen Updateprüfung ändert den
gespeicherten Update-Status, ohne den Kontaktimport zu verwerfen.
Änderungen an Kontakten, Geburtstagen und Benutzereinstellungen sowie
Buchwechsel und Sperre machen eine offene Vorschau weiterhin ungültig.
Der Import benötigt nach wie vor den Wiederherstellungssnapshot.

Die Linux- und Windows-Weboberflächen wurden mit Rückrufen während der
Vorschau und während des Snapshots geprüft. Im isolierten GTK-Vergleich
brach die unveränderte Paketlaufzeit beim verzögerten Update-Ergebnis
mit „Conflict“ ab. Mit der Quellkorrektur wurde dieselbe VCF übernommen;
Kontakt und Update-Ergebnis waren nach regulärem Schließen gespeichert.
Der korrigierte Organizer muss noch als Paket abgenommen werden.

Die Mac-Dateiimportbrücke nutzt dieselbe Kontaktvergleichsfunktion für VCF,
LDIF und Claws. Sie bestätigt den Import erst nach tatsächlicher Übernahme
und dem erforderlichen Speicherschritt. Installierte 2.0.30-Beta-Prüf-DMGs
bestanden den sichtbaren macOS-Dateidialog, Import und Wiederöffnen auf
Intel und Apple Silicon. Die finalen 2.0.31-DMGs und ihre Abnahme bleiben
separat offen. [Nachweis in #898](https://github.com/maik3531/Magnolie-Organizer/issues/898#issuecomment-7369582752).

## Linux-Tray unter Plasma – #895

Der Organizer gibt die Buchgrafik und Aktivitätsmarkierungen als direktes
SVG aus. Das behebt den transparenten Tray-Zustand beim Laden durch Qt.
26 gezielte Tests und alle 32 Symbolzustände unter zwei Qt-Versionen
wurden geprüft. Mit dem separat gebauten Organizer-DEB war in Kubuntu
26.04 unter Plasma Wayland bei tatsächlicher KDE-Connect-Verbindung der
Wechsel von neutral zu gelb und nach Trennung zurück zu neutral sichtbar.
Fenster und Testgast wurden regulär beendet.

[#896](https://github.com/maik3531/Magnolie-Organizer/issues/896) entkoppelt die
Abfrage des Telefonstatus vom GTK-Thread. 47 gezielte Quelltests bestanden.
Am privaten DEB waren der sichtbare Plasma-Wechsel, der lokale Rückfall
und die Reaktion bei kontrolliertem Bluetooth-Zeitlimit erfolgreich.
Die Ursache der ursprünglichen BlueZ-Zeitüberschreitung bleibt offen.
Paketfreigabe und übrige Abnahmen bleiben bei
[#113](https://github.com/maik3531/Magnolie-Organizer/issues/113).

## Linux-AppImage und IBus – #894

Die Korrektur für [#894](https://github.com/maik3531/Magnolie-Organizer/issues/894)
packt das GTK-Eingabemodul und die IBus-Clientbibliothek aus der Jammy-Baubasis
zusammen. Die GTK-Registrierung verweist für IBus auf das Modul der laufenden
AppImage-Instanz. Der IBus-Dienst und die Auswahl der Eingabemethode gehören
weiterhin zur Desktopsitzung.

21 gezielte AppImage-Quelltests sowie die GTK-Paketprüfung bestanden.
Der regulär gebaute Kandidat bestand die [native IBus-Abnahme unter Mint
22.3 Cinnamon/X11 und Ubuntu 26.04 GNOME](https://github.com/maik3531/Magnolie-Organizer/issues/894#issuecomment-7339057813).
Im Organizer wurden IBus-Vorbearbeitung und `CommitText` mit „é“,
die fünf geladenen Bibliotheken aus dem AppImage sowie ein geschützter
WebKit-Webprozess nachgewiesen. Die Testnotiz blieb nach regulärem
Schließen und Wiederöffnen erhalten. Unter Ubuntu lief der Organizer
über XWayland und nutzte im Testgast den vorhandenen optionalen
Grafik-Kompatibilitätsmodus. Die Paketfreigabe bleibt bei [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113).

## Linux-AppImage und Enchant – #897

Der [Prüfläufer für #897](magnolie-organizer/pruefungen/APPIMAGE-ENCHANT.md)
ermittelt für jedes Wörterbuch den gewählten Provider und prüft zwei Wörter
über Enchant sowie über den Vorschlagspfad des gepackten Organizers.
15 gezielte Tests einschließlich beider Python-Paketlayouts und 18 bestehende
AppImage-Tests bestanden.

Auf Debian 13.7 lud Enchant 2.3.2 aus dem öffentlichen AppImage 2.0.30
keinen der drei Systemprovider. Im isolierten Gegenversuch mit den originalen
Ubuntu-26.04-Modulen und installierten Wörterbüchern für Deutsch und US-Englisch
traten dieselben drei Symbolfehler auf. Enchant 2.8.2 aus Ubuntu wählte auf
demselben Prüfstand für beide Sprachen Hunspell und bewertete die Wortpaare
korrekt. Der Organizer im öffentlichen AppImage meldete zusätzlich die fehlende
Python-Anbindung für Vorschläge.

Auf Mint 22.3 luden die identischen privaten AppImage-2.0.31-Bytes
(`e587ede0…`) die drei dortigen Systemprovider ohne Symbolfehler. Hunspell
bewertete beide Wortpaare richtig. Dem Organizer-Vorschlagspfad fehlte
weiterhin die Python-Anbindung: Der Prüfläufer erkannte die gefüllten
Fehlerfelder, obwohl auch die Tippfehler `richtig=True` zurückgaben.

Der Jammy-Bau erzeugt einen gemeinsam gebauten und verschiebbaren Enchant-Broker
mit privaten Providern. Das AppImage enthält PyEnchant, deutsche und
US-englische Hunspell-Wörterbücher und die zugehörigen Quellen und Lizenzen.
Der reproduzierte private Ersatzkandidat bestand alle sieben nativen
Startprüfungen. Auf Ubuntu 26.04 wurden die sichtbare Unterstreichung des
falschen Wortes und echte Korrekturvorschläge separat bestätigt.
Die Nachweise stehen in [#897](https://github.com/maik3531/Magnolie-Organizer/issues/897);
die Paketfreigabe bleibt bei #113.

## Debian-Pakettests – #893

Die Testadapter für GTK/WebKit, den benutzereigenen Dienst und die
UFW-Integration laden das private Python-Modul des DEB. Der öffentliche
Programmstarter bleibt der normale Aufruf für Installation und Dienst.
Die GTK-Prüfung erwartet die im Paket eingebundenen Startskripte.

Mit demselben vorhandenen Organizer-2.0.31-DEB bestanden `systemd-user`
und `gtk-webkit` unter Debian 13. GTK/WebKit prüfte 20 Sprachen, die
Startressourcen und die native Brücke. Das DEB wurde nicht neu gebaut.
Die separate Firewallprüfung wurde nicht ausgeführt.

## macOS-Editorprüfung auf Intel – #810

Der Folgepatch trennt den Bau der Swift-Tests von ihrer Ausführung. Beide
Phasen melden Zeitzone, Dauer und Ergebnis. Die vollständige Testsuite läuft
mit frisch erzeugten Editordaten in UTC und Europe/Berlin. Der zweite Lauf
kann die innerhalb derselben Prüfung gebauten Testdateien wiederverwenden.
Pacific/Honolulu bleibt die dritte Web-Gegenprobe.
[Prüfstand im Issue](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7378938564)

## Tablet-Produktionsgate #810 – 1. Dezember 2026

Der separate Produktionspfad aus [#810](https://github.com/maik3531/Magnolie-Organizer/issues/810)
ist in den gemeinsamen Quellstand übernommen. Die
[Gatebeschreibung](magnolie-organizer-android-tablet/PRODUCTION-GATE.md)
nennt Identität, Vertrauensgrenze und Abnahmebedingungen. Ein eigener
Release-Bau verwendet die bisherigen Owner-/Ressourcen-/Lockgrenzen, frische
Release-JUnit-Berichte und die bestehende Projektion. Der Bau erzeugt die
benötigten Desktop-JavaScript-Kataloge aus den gebundenen PO-Dateien.
Signierung benötigt einen extern festgelegten Tablet-Zertifikatspin und
weist das verifizierte Notes-Produktionszertifikat verbindlich zurück.
Die unveränderten finalen APK-Bytes werden separat installiert, gestartet und
nach kaltem Neustart zurückgelesen. Der Abschluss verlangt zusätzlich die
vollständigen nativen Produktbelege und beim Upgrade den Datenerhalt gegenüber
dem exakt bezeichneten Produktionsvorgänger. Fehlende, alte, übersprungene
oder während der Prüfung geänderte Belege führen zu keiner Freigabe.

Auf dem Integrationsstand bestanden 103 Werkzeug-/Negativtests. Der
Katalogschritt erzeugte im sauberen Checkout 19 Kataloge; der Projektor und
die Quellbindung prüften 84 Ausgaben. Die Herkunftsprüfung für die 17
vorhandenen nativen Suiten bestand mit 24/24 Fällen. Auf dem ursprünglichen
Gate-Stand bestanden zudem fünf SDK-Prüfungen mit synthetischen Test-APKs
und die Gradle-9.6.0-Konfigurationsproben für Debug und Produktion.
Sie bestätigen die standardmäßige Release-Sperre und den Ausschluss der
Debugvariante im Produktionsmodus.

Produktionsidentität, private Publisher-Anbindung und tatsächliche Abnahme
bleiben offen. Die enthaltene CI prüft die Werkzeuge mit synthetischen Daten,
enthält keine Produktionsgeheimnisse und veröffentlicht keine Pakete.

Die geprüften Einzelissues sind abgeschlossen; die weiterhin benötigten
Paket- und Geräteprüfungen sind in [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7215114176)
und [#121](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7215113730)
aufgeführt.

## Weitere Abnahme für den Gesamtrelease

- [#810](https://github.com/maik3531/Magnolie-Organizer/issues/810): Der
  Mac-Kandidatenbau erzeugt aus der optimierten nativen App ein
  schreibgeschütztes DMG. Die App ist lokal ad hoc signiert; ohne
  Apple-Entwicklerkonto hat sie keine Developer-ID-Signatur und ist nicht
  von Apple notarisiert. Beim ersten Start kann macOS warnen oder den Start
  blockieren. Der optionale CI-Pfad prüft das konkrete Image auf Apple Silicon
  und Intel nacheinander. Er gibt Prüfberichte aus. Die native Abnahme der
  fertigen Dateien, private Bereitstellung und gemeinsame Freigabe stehen aus.

- [#884](https://github.com/maik3531/Magnolie-Organizer/issues/884): Die
  paketexterne GUI-Vorprüfung ist in `main` übernommen.
  Sie prüft Interaktivität, die tatsächliche
  WinForms-Clientfläche nach HWND-Erzeugung und die Arbeitsfläche des
  ausgewählten Monitors. `BLOCKED` und Messfehler starten keinen GUI-Test;
  `READY` ist keine Abnahme. 66 Hostfälle mit 220 Prüfaussagen und der
  Windows-Zielbau bestanden. Der native Windows-CI-Job auf `9972c309`
  bestätigt in interaktiver Session 2 die Begrenzung auf 1028 × 749
  Clientpixel und `BLOCKED`/2 ohne Kindprozessstart. Originalberichte und
  Quellbindung liegen unter `pruefnachweise/windows-gui-preflight-884/`.
  Der native `READY`-Startpfad bleibt auf diesem kleinen CI-Desktop ungeprüft.
  Der bisherige installierte Handbuch-/Fensterschlussnachweis bleibt offen.
  Der Folgepatch trennt im Build klar gekennzeichnete, unsignierte
  CI-Transport-ZIPs von den regulären Windows-Selbsttests. Der reguläre
  Bau wartet auf den tatsächlichen Prozess-Exitcode. Der fehlende deutsche
  Windows-Wörterbuchbestand im gehosteten Selbsttest ist unter #891 erfasst.
  Vier unzulässige Transport-Aufrufe und der Release-Audit sind geprüft.
  Die [Transport-CI auf `9a1b9fb3`](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46602446394)
  bestand auf Windows mit dreimal 597/597 CoreTests und dem ZIP-Inhaltsaudit.
  Nur die Vorprüferbelege wurden hochgeladen. Die nativen Selbsttests und
  die installierte Abnahme der endgültigen Windows-Pakete stehen aus.
  Umfang, Wiederholung und Grenzen stehen im
  [Übergabevertrag](contracts/windows-gui-preflight-884.md).

- [#890](https://github.com/maik3531/Magnolie-Organizer/issues/890): Der
  Windows-Collection-Test gibt die optionalen Konstruktorargumente beim
  Reflexionsaufruf ausdrücklich mit. Die zuvor rote Gruppe und vier
  Nachbargruppen bestanden auf Windows; der vollständige Quellarchivlauf
  bestand mit 597/597 CoreTests. Die installierte Paketabnahme bleibt unter
  #113.

- [#889](https://github.com/maik3531/Magnolie-Organizer/issues/889): Der
  Handbuchgenerator schreibt die Download-QR-Matrix in ein einheitliches SVG.
  Jammy mit qrcode 7.3.1 und der Host mit 7.4.2 erzeugten die unveränderten
  QR-Dateibytes. Jammy erkannte sämtliche Bauabhängigkeiten und bestand
  alle 19 Katalogprüfungen; lxml ist für den QR-Bau nicht erforderlich.
  Paketbau und native Abnahme bleiben unter #113.

- [#883](https://github.com/maik3531/Magnolie-Organizer/issues/883): Der
  Live-Paritätsprüfer erkennt die vorhandenen, gebundenen Speicher-,
  Antwort-, Erinnerungs- und Feiertagsumschläge. Ungebundene Spreads bleiben
  Fehler. Die öffentliche Vertragsfixture wurde reproduzierbar aus der
  Quelle erzeugt; Live- und Vollvergleich mit 156 Befehlen und 97 Rückrufen
  bestanden. Die Prüfung des Gesamtkandidaten bleibt unter #113.

- [#887](https://github.com/maik3531/Magnolie-Organizer/issues/887): Der
  Windows-Bridge-Parser akzeptiert die vorhandenen Prepare- und Start-Befehle
  der persönlichen Verbindung mit ihren jeweiligen Pflichtfeldern. Gültige
  und ungültige Umschläge sowie die gezielten SaveACK- und SaveAsync-Gruppen
  sind geprüft. Windows-Paketneubau und installierte Abnahme bleiben in #113.

- [#885](https://github.com/maik3531/Magnolie-Organizer/issues/885): Die
  AppImage-Prüfung verwendet die installierte private Python-Projektion
  und die reguläre Paketkonfiguration. Der vollständige Hosttest mit
  WebKit-Sandbox und nachgewiesenem Rendern bestand am unveränderten
  AppImage 2.0.31. Die nativen Distributionsprüfungen laufen unter #113.

- [#886](https://github.com/maik3531/Magnolie-Organizer/issues/886): Die
  Flatpak-Prüfung liest die AppStream-Metadaten unter dem vom Builder
  exportierten Namen aus dem Bundle. Versionsprüfung und identischer
  OSTree-Commit im zweiten Bau bestanden; Startabnahme unter #113.

- [#881](https://github.com/maik3531/Magnolie-Organizer/issues/881): Die
  Windows-Feiertags- und Medienprüfungen finden ihre Quellen auch im
  entpackten Windows-Quellarchiv. Sieben Testprogramme bestanden je
  Layout; der Ländertest verwendete jeweils 20 echte Offline-Antworten
  des Linux-Adapters. Der vollständige Paketlauf bleibt unter #113 offen.

- [#882](https://github.com/maik3531/Magnolie-Organizer/issues/882): Der
  Windows-Feiertagsaufruf benennt die vorhandenen Bridge-Felder
  ausdrücklich. Die gezielten Prüfungen für SaveACK,
  Regionsbeschriftung, Handbuch und Bridge-Vertrag bestanden im Checkout.
  Der vollständige private Paketlauf bleibt unter #113 offen.

- [#873](https://github.com/maik3531/Magnolie-Organizer/issues/873): Linux
  und Windows behalten angebotene SFTP-Speicherpfade und Namen in
  unveränderlichen Metadaten; der bisherige Mountpfad bleibt gleich.
  45 Linux-Fälle und die native Windows-KDE-Testgruppe bestanden.
  Nemo zeigt den benannten SSHFS-Mount auf unterstützten Linux-Kerneln als
  eigenen Datenträger. Im isolierten Nemo 6.6.3 bestanden Öffnen, Aushängen,
  Wiederverwenden und erneutes Einbinden über echtes FUSE/SFTP. 152
  Linux-Fälle und die private Ausweichroute ohne eindeutige Kernel-Mount-ID
  bestanden. Windows prüft beim Wiederverwenden den NT-Gerätepfad eines
  neuen Handles. Zwei Aufrufe für dieselbe Sitzung verwendeten denselben echten
  WinFsp-Mount; getrennte gleichnamige Testmounts hatten verschiedene
  Geräteidentitäten. Ohne SFTP-Kapazitätsantwort meldet SSHFS einen
  synthetischen Wert. Explorer-Eintrag und nachgewiesene Telefon-Volume-Werte
  stehen aus.

- [#380](https://github.com/maik3531/Magnolie-Organizer/issues/380): In
  manuellen Müllserien lassen sich einzelne Termine ausdrücklich auslassen,
  ersetzen und wiederherstellen. Kommunale Importe behalten ihre eigenen
  Daten. Beide Desktop-Webprüfungen und der native Linux-Test mit SaveACK,
  kalter Wiederöffnung und Monatsdruckprojektion bestanden. Der historische
  Kommune-Fall sowie installierte Windows- und Portabnahmen bleiben offen.

- [#849](https://github.com/maik3531/Magnolie-Organizer/issues/849): Der
  Mehrpartner-Test für Notes prüft Fernabgleich über lokale TCP-Verbindungen.
  Der gebundene Release-JVM-Lauf bestand 34 Fälle, darunter 13 neue
  Gegenproben für Partnerrotation, Widerruf, getrennte Warteschlangen und
  Quittungen. Produkttransport unverändert. Echte Bluetooth-Paarungen,
  Rechnerwechsel, Fernwege über getrennte Netze und SaveACK am
  jeweiligen Organizer bleiben gesondert abzunehmen.

- [#258](https://github.com/maik3531/Magnolie-Organizer/issues/258): Der
  Desktop-Zeitzonendialog zeigt Aktivierung, Modus und manuelle Zone
  direkt; Quellen, Ersatz und Sonderbereiche sind unter „Erweitert“
  eingeklappt. Vier neu gezeichnete Felder behalten den Tastaturfokus.
  Linux-/Windows-Webtests sowie Leertaste, SaveACK und kalte Wiederöffnung
  unter Mint 22.3/WebKitGTK 2.52.6 bestanden. Vorhandene IANA-/iCalendar-
  Semantik und gespeicherte Termine bleiben unverändert. Der Modus
  „Manuell“ verwendet die passende Übersetzung, und das Handbuch erklärt
  die neue Bedienung in 20 Sprachen. Neun Katalogtests, die
  Handbuch-Webprüfung und native A4-PDFs auf Deutsch und Englisch
  bestanden. Die Linux- und Windows-Willkommensseiten zeigen die aktuell
  geltende System- oder manuelle Zone an (`dd0afe10`, `60959100`). Fünf
  GTK- und vier WinForms-Abläufe prüften Sprachwechsel und unveränderte
  Einstellungen. Eine bewusste Neuauswahl im Assistenten, Ports und
  installierte Windows-Abnahme stehen aus.

- [#465](https://github.com/maik3531/Magnolie-Organizer/issues/465): Zwei
  ICS-Ausnahmen zur selben Zielzeit bleiben nach nativem SaveACK und
  erneutem Öffnen in einem neuen Prozess getrennt. Der vollständige
  Vergleich der Termin- und Aufgabenzeilen bestand im Tablet-Emulator
  (API 35, `7211b35c0`) und in WKWebView/AtomicStore auf macOS 15.8.2
  ARM64 (`8bd88f25`). Installiertes Mac-Bündel, weitere RID-Parameter
  und gezielte Reparatur bereits doppelter Altbestände stehen aus.

- [#785](https://github.com/maik3531/Magnolie-Organizer/issues/785): Die
  allgemeine Mac-Importseite bietet fünf klassische Dateiimporte und vier
  lokale Apple-Kopieraktionen an. Das Gesamtarchiv ist als nicht verfügbar
  gekennzeichnet. Import- und Geräteseite teilen die bisherige Prüfung vor
  dem Start. Die reproduzierbare Projektion, 35 Mac-Hostgruppen sowie 148
  Importseiten- und 118 Geräteseitenprüfungen bestanden. Die Oberfläche
  wurde mit 20 aktiven Sprachkatalogen geprüft; Mac-Zusatztexte können
  außerhalb Deutsch und Englisch auf Englisch zurückfallen. Reale Picker
  und Apple-Quellen, lokale Quellenerkennung und Gesamtarchiv stehen aus.
  Beim ersten Öffnen eines neuen Mac-Buchs folgt nach dem Handbuchhinweis
  der Kontaktassistent mit Apple-Kontaktkopie und vCard. Die Einrichtungswahl
  öffnet die Synchronisationsseite ohne eine Quelle zu verknüpfen. Neun
  Tests an der projizierten Oberfläche und alle 35 Hostgruppen bestanden;
  native Antworten waren synthetisch.

- [#860](https://github.com/maik3531/Magnolie-Organizer/issues/860): Der
  Länderfolgepatch `a4957922` erweitert die Kalenderwahl von 12 auf 39 Länder.
  Die vier amtlichen Kalender haben feste Jahrgänge: US-FED und die vier
  britischen Landesteile 2026–2028, Russland und Türkei 2026/2027. Türkische
  Halbtage und belegte Ferienabschnitte bleiben getrennt. Vier CI-Jobs
  (`46252519616`) bestanden; der optionale Swift-Live-HTTP-Test blieb aus.
  UK/US-Livedaten bestätigen 82/33 Termine der belegten Jahrgänge.
  Der Debian-Bauschritt legt die GOV.UK-/OGL- und OpenHolidays-/ODbL-Hinweise
  unter `/usr/share/doc/magnolie-organizer/copyright` ab; die installierte
  Prüfroutine kontrolliert beide. Die Windows-Bauausgabe enthält die Hinweise
  unter `web/calendar-data-NOTICE.txt`; das Release-Audit weist fehlende oder
  veraltete Kopien ab. Mac und Tablet übernehmen dieselben Hinweisbytes in
  die geprüfte Lizenz- bzw. Web-Projektion. Die Paketabnahme auf finalen
  Bytes und gehostete Providerkorrekturen bleiben offen.

  Die vollständige Folgepatchreihe in `d16bdeec6` ergänzt den regionalen
  Kalenderkatalog, die amtlichen Schulferienquellen MEN und MŠMT sowie
  sichtbare Quellenbelege bei fehlenden oder zurückgezogenen Quellen,
  auch nach erneutem Abruf und Wiederöffnen. Negative Belege berechtigen
  nicht zum Ersetzen gespeicherter Kalendereinträge. 119 Python-Tests,
  397 Länder- und Katalogprüfungen, 14 Desktop-Testprogramme sowie 64
  Wiederöffnungs- und Mehrfachabruffälle bestanden. Linux- und Windows-
  Quellprojektionen übernehmen den neuen OpenHolidays-Beileger bytegleich.
  Die tatsächlichen C#-Abrufpfade bestanden 239 Fälle, der Tablet-Service
  67 JVM-Fälle und die Mac-Oberflächenprojektion auf der öffentlichen
  Desktopbasis 831 DOM-Prüfungen.
  Neue Paketbauten und installierte Abnahmen bleiben unter #113 und #810.

- [#888](https://github.com/maik3531/Magnolie-Organizer/issues/888): Die
  Mac-Projektion bindet das kanonische Handbuch an die jeweilige Desktopversion.
  Der native Startvertrag liest die gebündelte Handbuchversion; die
  Mac-Bundle-Identität bleibt eigenständig. Die Projektion mit 2.0.30 und
  2.0.31, der bytegleiche Handbuchbaum, die Ablehnung eines Versionskonflikts
  und je 831 DOM-Prüfungen bestanden. Das Swift-Modul las beide Versionen
  im Hosttest. Mac-Paketbau und native Abnahme bleiben unter #810.

- [#875](https://github.com/maik3531/Magnolie-Organizer/issues/875): Die
  Linux-Quellprojektion übernimmt den genau benannten OpenHolidays-
  Lizenzbeileger der Kalender-Fixtures bytegleich. Andere TXT-Dateien
  bleiben ausgeschlossen. Gemeinsame und eigenständige Quellen sowie
  die Binärgrenze wurden geprüft; 115 Paket- und Vertragsprüfungen
  bestanden. Die Windows-Quellarchive übernehmen denselben Beileger
  ebenfalls bytegleich; die Paketfixtures weisen falschen Pfad,
  leeren Text und ungültiges UTF-8 ab. Paketabnahme unter #113.

- [#876](https://github.com/maik3531/Magnolie-Organizer/issues/876): Der
  Debian-Ersteinrichtungstest prüft die vollständige Reihenfolge aller 71
  vorhandenen Kalenderländer. 54 Ersteinrichtungs- und Kalenderkatalogfälle
  bestanden. Die Produktauswahl blieb unverändert.

- [#878](https://github.com/maik3531/Magnolie-Organizer/issues/878): Der
  Cloud-Sicherungstest prüft den lokalen Aufruf nach erfolgreichem
  Speichern und die Grenze zum Hintergrunddienst. Je sechs Fälle auf
  öffentlicher Basis und privater Quellzusammenstellung bestanden.

- [#879](https://github.com/maik3531/Magnolie-Organizer/issues/879): Die
  Notes-Prüfung trennt die Quittung gemeinsamer Medieneinstellungen von
  der Aushandlung des nativen Fotoempfangs. Acht Dispatch- und elf
  Screen-Testfälle bestanden ohne Skips. Die abgeglichenen Einstellungen
  bleiben gültig; ein fehlender separater Foto-Handshake blockiert den
  Empfang. Produktcode und Buildschalter blieben unverändert.

- [#666](https://github.com/maik3531/Magnolie-Organizer/issues/666): Die
  Galerie-Testklasse verwendet eine eigene Robolectric-Sandbox, damit
  sie gleich nach Bildschirmtests keinen bereits initialisierten
  Standard-Linux-Shadow übernimmt. Der geordnete Lauf bestand mit elf
  Bildschirm- und allen 91 Galerietests im selben Testprozess.

- [#269](https://github.com/maik3531/Magnolie-Organizer/issues/269):
  Bei einem neuen direkten Linux-SSHFS-Mount wird der authentifizierte
  Gerätename als bereinigter Mountquellenname übernommen. Ein echter
  FUSE-Mount mit SFTP-Testserver bestätigt den Namen, den Dateizugriff
  und das Aushängen. 132 Python-Prüfungen bestanden. Die Darstellung
  in Nemo und Explorer und echte Speichervolumenwerte stehen weiter aus.

- [#128](https://github.com/maik3531/Magnolie-Organizer/issues/128):
  Für Vollabgleich und Notes-Import beschreibt
  [der Verbindungsvertrag](contracts/personal-connection-content.md) die
  getrennte Aushandlung, das Format und die Import-Richtung. Der bestehende
  Codec bestätigt die Beispielnachricht, den Hash der betroffenen Register
  und beide leeren Import-Laufrichtungen. Linux, Windows und Notes prüfen
  die Hülle und lehnen sie ohne eigene Aushandlung vor Lauf und Empfangsbeleg
  ab (`612be537`). 69 Linux- und 146 Notes-Fälle sowie zwei native Windows-
  Testgruppen bestanden. Die Laufzeitfreigabe und gekoppelten Produkttests
  für diese beiden Modi stehen aus.
  Linux belegt das Settings-ACK über dieselbe Verbindung und die
  tatsächlich gesendete Nachrichten-ID. Eine neue Inhaltsrevision braucht
  einen neuen Beleg; Zeit- und Custom-Einstellungen ändern den Inhaltshash
  nicht. 81 Linux-Fälle bestanden.
  Notes prüft dieselbe Nachrichten-ID auf der ursprünglichen Verbindung,
  bevor das ACK die ausstehende Einstellung verbraucht. Der kanonische
  Inhaltshash stimmt mit Linux und dem Vertrag überein. 155 Release-JVM-Fälle
  bestanden.
  Windows bestätigt den gleichen Inhaltshash erst nach dem geschriebenen
  Frame und einem passenden ACK des aktuellen Readers. Ungesendete und
  überholte Nachrichten behalten dabei ihren geschützten Status.
  Drei native Windows-Testgruppen bestanden (`dbcbe844`).
  Notes bindet das Format der Verbindungsautomatik für die Handysammlung
  an die tatsächlich gesendeten Versionslisten derselben Verbindung.
  Ein nicht angekündigtes Format bleibt gesperrt; beim eigenen Start
  wählt Notes das höchste gemeinsam angekündigte Format.
  177 Release-JVM-Fälle bestanden.
  Notes verbraucht den automatischen Start für die Handysammlung erst
  nach erfolgreicher Speicherung des Auftrags. Nach fehlgeschlagenem
  Schreiben und abgelaufener Vormerkung kann dieselbe Verbindung mit
  aktuellen Freigaben genau einmal starten. 175 Release-JVM-Fälle bestanden.
  Notes wartet beim automatischen WLAN-Import und WLAN-Vollabgleich auf
  die bestätigte gemeinsame Einstellung auf derselben Verbindung. Danach
  kann genau ein Lauf für den gewählten Inhalt starten. 168 Release-JVM-Fälle
  einschließlich verschlüsselter Gegenproben für beide Modi bestanden.
  Der Custom-WLAN-Abruf wartet unabhängig vom Notiz- und Aufgabenabgleich
  auf die beidseitig bestätigten Custom-Einstellungen derselben Verbindung.
  164 Release-JVM-Fälle einschließlich Aufbauphase, Widerruf und Bluetooth
  bestanden.
  Der automatische WLAN-Zeitabgleich wartet ebenfalls auf die aktuellen
  gemeinsamen Einstellungen und die beidseitige Zeitfreigabe. Nach einem
  Wechsel auf „Manuell“ oder einer abgelösten Verbindung hält der Versand.
  186 Release-JVM-Fälle und zwei Linux–Notes-Transportfälle bestanden.
  Notes nimmt Verbindungsautomatik erst an, wenn die aktuelle lokale
  Capability-Revision über genau diese Verbindung gesendet wurde.
  Ein fehlender oder veralteter Versandbeleg hält den Lauf vor der
  Speicherung zurück. Die verschlüsselte Gegenprobe und 156
  Release-JVM-Fälle bestanden. Installierte Kopplung und weitere
  Automatikumfänge sind offen.
  Linux prüft die Initiatorwahl jetzt auch beim Empfang eines
  automatischen Starts. Eine höhere oder gleiche UUID erzeugt keinen
  Lauf. 81 Hostfälle einschließlich WLAN, Bluetooth, Wiederholung
  und Wechsel der Verbindung bestanden.
  Notes setzt dieselbe Wahl vor der Anlage eines eingehenden
  automatischen Laufs durch. Alle 133 Release-JVM-Laufzeitfälle bestanden.
  Windows verwendet dafür die lokale UUID aus derselben authentifizierten
  Verbindung. Sechs native Windows-Testgruppen einschließlich des
  verschlüsselten Bluetooth-Kontrolltransports bestanden.
  Linux bindet den Lauf an die tatsächlich gesendete aktuelle Capability
  und das angebotene Modulformat. Eine spätere Revision setzt den alten
  Lauf nicht fort. 82 Hostfälle und die erweiterte verschlüsselte
  Gegenprobe bestanden.
  Pro Linux-Verbindung wird höchstens ein automatischer Start angenommen.
  Nach Abschluss oder Revisionswechsel bleibt die Grenze bestehen; ein
  neuer authentifizierter Reader kann starten. 85 Hostfälle bestanden.
  Notes nimmt pro Verbindung ebenfalls nur einen automatischen Start an.
  Die exakte Wiederholung bleibt möglich; ein gescheiterter SQLite-Commit
  reserviert die Verbindung nicht. 135 Release-JVM-Laufzeitfälle bestanden.
  Windows reserviert den Start ebenfalls beim SQLite-Commit. Wird die
  Bestätigung vor dem Versand ungültig, kann dieselbe Verbindung keinen
  zweiten Start annehmen. Folgeframes brauchen weiterhin die gesendete
  Bestätigung. Sieben native Testgruppen und der WinForms-Bau bestanden.
  Linux und Windows erreichen gewöhnlichen Telefonverkehr hinter
  gehaltenen Actor-Nachrichten in begrenzten Postfachfenstern. Priorisierte
  Steuerdaten und die Sendereihenfolge autorisierter Läufe bleiben erhalten.
  Beim Kontrollauftrag hinter 65 gehaltenen Nachrichten wurde keine davon
  gesendet oder verändert. 132 Linux-Hostfälle bestanden; 19 bereits auf der
  Basis rote Fälle sind in #870 und #871 erfasst. Zwölf native Windows-
  Testgruppen und der reguläre WinForms-Bau bestanden.

- [#871](https://github.com/maik3531/Magnolie-Organizer/issues/871):
  Der Linux-Bluetooth-Fallbacktest verwendet den tatsächlichen
  Capability-Anfangszustand des Readers. Alle 42 Linux-Telefontests
  bestanden auf unverändertem Produktcode.

- [#870](https://github.com/maik3531/Magnolie-Organizer/issues/870):
  Der Linux-Actor-Testaufbau erfasst gültige inhaltsfreie Tray-Aktivität
  getrennt. Falsche Zustandswechsel, falsche Payloads und unerwartete
  Callbacks bleiben sichtbar. 82 Transport-, Completion-, Postfach- und
  Tray-Fälle bestanden auf unverändertem Produktcode.

- [#869](https://github.com/maik3531/Magnolie-Organizer/issues/869):
  Der breite Linux-Webtest prüft Feiertagsabrufe über die kontrollierte
  Brücke mit exakter Regions- und Jahresabdeckung. Ungebundene Antworten
  bleiben wirkungslos. Der vollständige Webtest bestand.

- [#691](https://github.com/maik3531/Magnolie-Organizer/issues/691):
  Notes zählt Sendungen, die ausschließlich auf LAN-Freigabe warten, nicht
  mehr gegen das Postfachkontingent. Im Test bleiben 70 LAN-Sendungen
  unverändert im Postfach, während der nachfolgende explizite Fernversand
  genau einmal zugestellt wird. 46 Release-JVM-Tests bestanden, darunter
  der simulierte API-/Target-37-Rechtefall. Reguläres Target 35 und native
  API-37-Abnahme bleiben unverändert.

- [#395](https://github.com/maik3531/Magnolie-Organizer/issues/395):
  Der Tray-Langmodus lässt sich mit 10.000 oder 50.000 Einträgen je Bereich
  verbinden.
  Regelmäßige verborgene Messpunkte, bestätigte Buch-/Quellfingerprints,
  Rendererabbrucherkennung und eine getrennte JSONL-Auswertung sind ergänzt.
  57 Werkzeugfälle und drei isolierte native Piloten bestanden, davon zwei
  mit 50.000 bzw. 250.000 Gesamteinträgen. Quellen, Renderer und Buchdatei
  blieben unverändert; für jeden Lauf liegt ein Bereinigungsbeleg vor.
  N100, Windows und der kontinuierliche 30-Tage-Lauf bleiben offen.
  [Anleitung und Grenzen](magnolie-organizer/pruefungen/TRAY-DAUERTEST.md).
  Der Linux-Tray-Prüfer schreibt fortlaufende JSONL-Messpunkte und
  unterscheidet Aufwärmphase, Unterbrechung und Abschluss. 14
  Werkzeugprüfungen und ein isolierter GTK/WebKit-Pilot mit fünf
  Tray-Zyklen, 35 Messpunkten und unveränderten Buchdaten in 30,554 s
  bestanden. Der 30-Tage-Lauf und der N100-Nachweis bleiben offen.
  Linux normalisiert gelesene Wiederherstellungsarchive ohne zweite JSON-Kopie.
  Archivbytes und gelesene Daten blieben im Vergleich identisch. 25 Journal-/
  Restore-Fälle, Archiv-Goldenvektor und Archivierung der SMS-Felder bestanden.
  Die GTK-Vollfolge mit 250.000 Einträgen bestand für Basis und Änderung
  bei 4,7 GiB Spitze ohne Swap. Journalphasen im Save-Worker waren kürzer;
  über den gesamten Save hinweg blieb die Dauer bei rund 18,7 s.
  N100 und 30-Tage-Tray-Abnahme bleiben offen.

- [#867](https://github.com/maik3531/Magnolie-Organizer/issues/867) und
  [#868](https://github.com/maik3531/Magnolie-Organizer/issues/868):
  Die macOS-UI-Projektion bindet wieder die aktuelle Sendebrücke und
  die indexierte Geburtstagsnormalisierung. `MacBeta.send` bleibt
  der Mac-Pfad; reine Kontakt-Geburtstage erzeugen keinen Kalendertermin.
  Vollständige reproduzierbare Projektion und sechs Hostgruppen,
  darunter Save/Restore und 246 Kontaktkopieprüfungen, bestanden.
  Native Paketabnahme bleibt in #113.

- [#866](https://github.com/maik3531/Magnolie-Organizer/issues/866):
  Der macOS-Importhelfer projiziert die sieben benötigten Definitionen
  für ICS-Farben und Nextcloud-Geburtstage aus der Desktopquelle.
  20 Hosttests bestanden, darunter unbekanntes Schaltjahr, Kalender-
  und Terminfarbe, ursprüngliche ICS-Daten und die Ablehnung
  ungeprüfter Abhängigkeiten. Die getrennten UI-Projektionsfehler
  wurden in #867 und #868 behoben; die native Paketabnahme bleibt offen.

- [#860](https://github.com/maik3531/Magnolie-Organizer/issues/860):
  Die landesweite Tschechien-Auswahl zeigt nur als landesweit markierte
  abgerufene Schulferien. Regionale Einträge bleiben gespeichert, eine
  landesweite Antwort darf den Schulferiencache nicht ersetzen, und der
  Status meldet unbestätigte Abdeckung. 112 Desktop-Kalender-/Cache-Fälle
  und 16 MCP-Fälle bestanden. Die Live-Abfrage für `CZ-PR` liefert beide
  Prager Frühjahrsperioden 2027. Schulbezirksauswahl und Korrektur der
  abweichenden Herbstferiendaten bleiben offen.
  macOS verwirft für die tschechische Landesauswahl den
  Abdeckungsnachweis für Schulferien bereits im Anbieteradapter. Die
  Webprojektion zeigt ausdrücklich landesweite Ferien, behält regionale
  Cachezeilen und meldet die unbestätigte Abdeckung auch nach dem
  Wiederöffnen. 104 Swift- und 271 Oberflächen-Hostprüfungen bestanden;
  die installierte WKWebView-Prüfung steht aus.
  Die eigenständige Android-Tablet-Ausgabe hält dieselbe Grenze:
  315 JUnit- und 118 Kotlin-Anbieterprüfungen bestanden. In der
  API-35-Emulation blieben zwei regionale Einträge im verschlüsselten
  Buch erhalten. Nach dem Wiederöffnen zeigte die Landesansicht
  nur landesweite Schulferien und gesetzliche Feiertage und meldete
  die unbestätigte Abdeckung. Die physische Tablet-Abnahme steht aus.
  Separate OpenHolidays-Quellenprüfungen für das Schuljahr 2026/27
  bestätigten den lokalen Anbieterimport für
  [Guadeloupe, Saint-Barthélemy und Saint-Martin](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7251942045)
  sowie [Korsika](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7251960950).
  Die neuen Schulzeilen erscheinen nur in den vorgesehenen Gebieten;
  gesetzliche Feiertage und vorhandene Schulzeilen sind unverändert.
  Die gehostete API endet dort weiterhin beim Unterrichtsende am
  04.07.2026. Anbieterimport und gehostete Abnahme stehen aus.
  Der getrennte [Martinique-Handoff](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7252524354)
  bestand 120 Node-Prüfungen und den lokalen Anbieterimport. `FR-MQ`
  liefert acht neue Schulzeilen einschließlich der getrennten
  Osterperioden 2027; die bestehende Osterferienzeile 2026 behält
  ihre ID und liefert nun den 03.–19.04. Andere Gebiete und gesetzliche
  Feiertage blieben unverändert. Die gehostete API liefert noch das alte
  Osterintervall 2026 und keine neuen Zeilen; die Freischaltung wartet
  auf den Anbieterimport und die gehostete Gebietsprüfung.
  Die [Länder- und Sprachprüfung](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253595550)
  deckt zwölf vorhandene Kalenderländer und 20 Oberflächensprachen ab.
  Die Adapter erhalten Anbietertyp, Ganz-/Halbtagsangabe und Kommentare. Kalender
  und Druck behandeln Bank- und optionale Feiertage, halbe Tage und
  Schuljahresmarker entsprechend ihrer Bedeutung. Abrufe prüfen die
  angefragten Jahre und weisen fehlende Abdeckung getrennt für Feiertage
  und Ferien aus; vorhandene Einträge bleiben dabei erhalten.
  346 Desktop-, 110 Ersteinrichtungs- und 44 Python-Prüfungen sowie
  830 macOS-Oberflächenprüfungen im Host und der vollständige
  Linux-Oberflächentest bestanden. Die CI bestätigt
  außerdem 141 C#-, 34 Kotlin- und 25 Swift-Fälle
  (ein freiwilliger Swift-Liveabruf übersprungen). Das Tablet bestand
  197 Oberflächen- und 323 JVM-Prüfungen. Im API-35-WebView bestanden
  die Kalendermotive und der tschechische Landesabruf mit zwei
  erhaltenen, ausgeblendeten Bezirkszeilen nach dem Wiederöffnen.
  Installierte macOS-Abnahme, physisches Tablet und zusätzliche
  Kalenderländer bleiben offen.

- [#865](https://github.com/maik3531/Magnolie-Organizer/issues/865):
  OpenHolidays-Abrufe für polnische Schulferien 2026 und 2027 bleiben
  ausgesetzt. Gesetzliche Feiertage werden weiter aktualisiert;
  gespeicherte Ferien bleiben erhalten. Die Oberfläche und MCP weisen
  die nicht bestätigten Jahre aus. Anbieterpfade: 36 Python-, 44 C#-,
  99 Swift- und 113 Kotlin-Hostfälle; 110 Desktop- und 16 MCP-Fälle.
  Im Replay blieben 28 gesetzliche Feiertage erhalten. Der Anbieterpatch
  steht in #864, die Prüfung einer korrigierten API und weiterer Gebiete
  in #860.

- [#330](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7242988889):
  Windows kann den gemeinsamen Foto-/Videolauf einmalig über „Automatisch
  über WLAN“ starten (`20f38ab3`). Die bewusste Zeitwahl bindet beide
  SEND-Freigaben und Quellwurzeln an dieselbe Verbindung; der Start wartet auf
  bestätigte Einstellungen und die gemeinsame Vorabfrage. Im gekoppelten
  Windows–Notes-Test (Android-35-MediaStore-Testprovider) blieb Foto-RECEIVE
  allein ohne Schreibzugriff. Nach der getrennten Video-Freigabe wurden beide
  Originale bytegleich publiziert und rückgelesen, Windows schrieb beide
  Abschlüsse, der nächste Scheduler-Aufruf übertrug nichts erneut.
  Zwei Windows-Loopback-Gruppen und die gezielte STOP-Gegenprobe (`2be0d5d6`)
  bestanden: Eine spätere Freigabe belebte den gestoppten Lauf nicht wieder.
  Installierte Kopplung und Misch-Wiederaufnahme bleiben offen.
  Der manuelle Windows-Mischlauf „Jetzt synchronisieren“ braucht beide
  lokalen SEND-Freigaben, beide Quellwurzeln und eine gemeinsame bestätigte
  Vorabfrage auf derselben WLAN-Verbindung (`7afbd831`).
  Der verschlüsselte Windows-Loopback und ein gekoppelter
  Windows–Notes-Test mit Android-35-MediaStore-Testprovider bestanden.
  Foto-RECEIVE allein erzeugte keinen Insert oder Schreibzugriff. Nach der
  getrennten Video-Freigabe wurden PNG und MP4 je einmal bytegleich geschrieben
  und veröffentlicht. Beide wurden rückgelesen; beide Windows-Journale erreichten END.
  Die unveränderte Wiederholung übertrug nichts erneut.
  Windows kann ein manuell gesendetes PC-Original-MP4 nach bestätigtem
  `Saved` auf einer neuen WLAN-Verbindung rücklesen. Es sendet das Video
  dabei nicht erneut. Der Abschluss gehört zum ursprünglichen Journal und
  setzt die verifizierte Sicherung voraus. Sieben native Rücklesegruppen
  sowie manueller MP4-Versand, MP4- und Foto-Wiederaufnahme bestanden.
  Der reguläre WinForms-Bau war erfolgreich;
  installierte Windows–Notes-Kopplung bleibt offen.
  Der native Windows-Abbruchtest nach geplantem Fotoabschluss hält
  beide Originale, Saved, bestätigtes Rücklesen und Sicherungsreferenzen.
  Der bisherige Wiederanlauf für die Phase vor dem Rücklesen schreibt
  hier weder einen Abschluss noch sendet er erneut. Der lokale Abschluss
  nach Prozessneustart benötigt noch einen dauerhaften Buchzeugen, der
  Wiederherstellung und fremde Buchersetzung sicher unterscheidet.

- [#859](https://github.com/maik3531/Magnolie-Organizer/issues/859):
  Der aktive Notes-Verbindungstext aus #148 ist mit den vorhandenen
  Übersetzungen im Handbuchkatalog erfasst. Alle neun Katalog- und
  Extraktionsprüfungen einschließlich der installierten Pfadstruktur bestanden.

- [#858](https://github.com/maik3531/Magnolie-Organizer/issues/858):
  Der Windows-Assistent gibt ersetzte Seiten und ihre Fensterhandles beim
  Neuaufbau frei. Die native Gegenprobe prüfte den freigegebenen
  Seitenbaum und erreichte alle 20 Sprachblöcke statt des Abbruchs
  beim siebten. Der modale Telefonfall benötigt weiterhin einen
  interaktiven Windows-Desktop.

- [#872](https://github.com/maik3531/Magnolie-Organizer/issues/872):
  Desktop-Wasserzeichen verwenden nur ausdrücklich bestätigte Kalenderländer
  und -regionen. Eigene Anschrift, Sprache und Anbieterantworten liefern
  keinen Herkunftsnachweis; vorhandene Auswahlen ohne Herkunft können
  in den Ortseinstellungen bestätigt werden. 110 Setup-Fälle in 20
  Sprachen, 112 Cache- und 16 MCP-Fälle bestanden. Linux GTK/WebKit
  bestätigte Speichern, Wiederöffnen und unveränderte PDF-Raster.
  Die macOS-Quellprojektion bestätigte dieselben Regeln in 225 Host-
  Prüfaussagen einschließlich SaveACK und Wiederöffnung aus dem Snapshot.
  Der Tablet-WebView (API 35) bestätigte die Wahl nach nativem SaveACK
  im verschlüsselten Buch und nach Wiederöffnung. Installierte
  macOS-Abnahme und physisches Tablet stehen aus.

- [#853](https://github.com/maik3531/Magnolie-Organizer/issues/853):
  Das Handbuch erklärt Festtagswasserzeichen in allen 20 Sprachen
  allgemein nach Datum, ausdrücklich gewähltem Kalenderland und
  gegebenenfalls Region. Die bisherigen Motive stehen als Beispiele;
  neue Motive brauchen keinen eigenen Handbuchabsatz. Neun Katalogtests,
  beide Desktop-Editionen und je 170 englische/deutsche Inhaltsseiten
  bestanden.

  Bei ausdrücklich gewähltem Deutschland oder Österreich zeigt die
  Wochenansicht ab 1950 am 1.–4. Advent ein bis vier brennende Kerzen.
  Am 6. Dezember 2026 stehen zwei Kerzen neben den Nikolausstiefeln;
  am 24. Dezember 2028 stehen vier neben dem Weihnachtsmotiv. Beide
  Desktopquellen bestanden den 400-Jahres-Datumsvergleich, 40 DOM-Läufe
  und die GTK/WebKit-Probe mit getrennten SVG-Flächen und unverändertem
  PDF-Text und Seitenraster. Die macOS-Quellprojektion bestand 253
  Host-Prüfaussagen, einschließlich Kerzenzahl und Anordnung der Motive
  im Kalender-DOM. Das Tablet bestand 195 Webprüfungen und 36 Fälle
  im API-35-WebView. Die kombinierten Motive hatten dort rund 22 bzw.
  26 Pixel Abstand; Feiertagsdaten blieben unverändert. Die installierte
  macOS-Abnahme und die Abnahme auf einem physischen Tablet stehen aus.

  Bei ausdrücklich gewähltem Frankreich zeigt die Desktop-Wochenansicht
  am 1. Mai ab 2002 ein Maiglöckchen. Anschrift, Sprache und Ferienabruf
  lösen das Motiv nicht aus. Beide Desktopquellen bestanden je 192.491
  Datums-/Ländervergleiche; 40 Wasserzeichen-DOM- und 110 Setup-Fälle
  bestanden. GTK/WebKit bestätigte sichtbares SVG nach SaveACK und
  Wiederöffnung sowie unveränderten PDF-Text und unveränderte Seitenraster.
  Das Handbuch erklärt die ausdrückliche Kalenderwahl, das Datum und
  unveränderte gesetzliche Feiertage in allen 20 Sprachen. Neun
  Katalogtests sowie je 170 englische und deutsche Inhaltsseiten
  bestanden. Im nativen Druck waren die neuen Absätze in 170 englischen
  und 192 deutschen PDF-Seiten lesbar; keine Leerblätter.
  Die macOS-Quellprojektion enthält dieselbe Motivdatei bytegleich.
  Host-DOM prüfte die Datumsgrenze, die vier SVG-Teile, die bestätigte
  Wahl und den erhaltenen Feiertag. Die Tablet-Projektion bestand 195
  Webprüfungen und 29 native API-35-Kalenderfälle mit sichtbaren SVG-Teilen.
  Installierte macOS-Abnahme und physisches Tablet stehen aus.

  Bei gewähltem Polen zeigt die Desktop-Wochenansicht am 1. November ab
  1951 ein Grablicht mit Blumen für Allerheiligen (Wszystkich Świętych).
  Der 2. November und die Feiertagsdaten bleiben unverändert. Beide
  Desktopquellen bestanden je 35.760 Datums-/Ländervergleiche, zusammen
  40 DOM-Läufe in 20 Sprachen und den GTK-WebKit-/PDF-Vergleich.
  Das Handbuch erklärt Allerheiligen bei gewähltem Polen und den
  unveränderten 2. November in allen 20 Sprachen. Neun Katalogtests,
  die redaktionelle Prüfung beider Editionen und der vollständige Lauf
  mit 170 englischen und 170 deutschen Seiten bestanden.
  Die macOS-Quellprojektion übernimmt dasselbe Allerheiligen-SVG
  bytegleich. 196 Host-Prüfaussagen bestanden; die installierte
  macOS-Abnahme steht aus. Das Tablet-Debug-APK enthält dieselbe Motivdatei.
  195 Webprüfungen, 315 Unit-Tests und 22 Datums- und Regionsfälle im
  Android-WebView (API 35) bestanden. Das physische Tablet bleibt offen.
  Bei gewählten Niederlanden zeigt die Wochenansicht am 5. Dezember ab
  2000 einen Schuh mit Geschenk und Gedicht für Pakjesavond. Der
  6. Dezember bleibt unverändert. Datumsvergleich, 40 DOM-Läufe und
  GTK-WebKit-Anzeige mit unverändertem PDF-Druck bestanden.
  Das Handbuch erklärt Pakjesavond und das unveränderte Motiv am Folgetag
  in allen 20 Sprachen. Neun Katalogtests und der vollständige Lauf mit
  170 englischen und 170 deutschen Seiten bestanden.
  Die Android-Tablet-Quellprojektion übernimmt die Motivdatei bytegleich.
  Der Tablet-Webtest bestand mit 195 Prüfungen, darunter 25 Motiv- und
  Regionsfälle in der Wochenansicht. 16 Datums- und Regionsfälle bestanden
  zusätzlich im Android-WebView auf dem API-35-Emulator, einschließlich der
  sichtbaren Pakjesavond-Pfade für Schuh, Geschenk und Gedicht. Die Abnahme
  eines produktionssignierten Pakets auf einem physischen Tablet bleibt offen.
  Die macOS-Quellprojektion übernimmt die Motivdatei bytegleich. Der
  Hosttest der projizierten Wochenansicht bestand mit 176 Prüfaussagen,
  einschließlich Pakjesavond nur für NL ab 2000, unverändertem 6. Dezember,
  Sachsen, „Alle Bundesländer“ und kombinierter Valentinstags-/Rosenmontagsanzeige.
  Die installierte macOS-Abnahme ist offen.
  Zum Valentinstag zeigt die Wochenansicht bei gewähltem Deutschland am
  14. Februar zwei Herzen. Fällt Rosenmontag auf denselben Tag, ergänzt
  eine Faschingsmaske das Wasserzeichen. Modell, 40 DOM-Läufe in 20 Sprachen
  und GTK-WebKit-Anzeige mit unverändertem PDF-Druck bestanden.
  Das Handbuch erklärt die Motive für Muttertag, Vatertag, beide Kindertage
  und Valentinstag samt Rosenmontags-Kombination in 20 Sprachen. Neun Katalog-
  prüfungen und der vollständige Lauf mit 170 englischen und 170 deutschen
  Handbuchseiten bestanden.
  Bei gewähltem Deutschland erscheinen drei eingewickelte Bonbons am
  Internationalen Kindertag (1. Juni) und am Weltkindertag (20. September).
  Beide Termine bestanden Modell-, 40 Desktop-DOM- und GTK-WebKit-
  Prüfungen; PDF-Text und Seitenraster blieben unverändert.
  Bei gewähltem Deutschland erscheinen zum Muttertag eine Rose mit
  kleinem Herz und zum Vatertag ein Bollerwagen. Beide beweglichen
  Termine, 40 DOM-Läufe in 20 Sprachen und die GTK-WebKit-Anzeige
  mit unverändertem PDF-Druck wurden geprüft.
  Bei gewähltem Deutschland zeigt die Wochenansicht am Rosenmontag ab
  1991 eine Faschingsmaske. Der Termin liegt 48 Tage vor Ostersonntag.
  Modellprüfung über mehrere Jahre, 40 DOM-Läufe in 20 Sprachen und
  GTK-WebKit-Anzeige ohne Änderung der PDF-Ausgabe bestanden.
  Das Handbuch beschreibt Hexenbrennen, Halloween und Rosenmontag in
  allen 20 Sprachen. Neun Katalogprüfungen sowie die vollständige Prüfung
  mit 170 englischen und 170 deutschen Seiten bestanden.
  Bei gewähltem Deutschland erscheint am 31. Oktober ab 2000 ein
  geschnitzter Halloween-Kürbis. Das Motiv ändert keine Kalendereinträge.
  Modell, 40 DOM-Läufe in 20 Sprachen und GTK-WebKit mit unverändertem
  PDF-Text und Seitenraster bestanden.
  Für das Oberlausitzer Hexenbrennen zeigt die Wochenansicht bei gewähltem
  Sachsen am 30. April ab 1991 einen Reisigbesen. Die echte Regionsauswahl
  und „Alle Bundesländer“ wurden in beiden Desktopquellen geprüft.
  40 DOM-Läufe in 20 Sprachen und GTK-WebKit-Anzeige bei unverändertem
  PDF-Text und Seitenraster bestanden.
  Am 6. Januar zeigen beide Desktopquellen den Día de Reyes für Spanien
  (ab 1984) und die Befana für Italien (ab 1986). Maßgeblich ist das gewählte
  Feiertagsland. Die externe Probe bestand auf beiden Quellen mit je 200 Fällen,
  zusätzlich die Vorschau in 20 Sprachen. GTK-WebKit zeigte beide Motive;
  Text und Raster der gedruckten Seiten blieben unverändert. Das Handbuch
  nennt beide Motive in 20 Sprachen. 170 englische und 170 deutsche Seiten,
  neun Katalogprüfungen und die redaktionelle Laufzeit bestanden.
  Die Mac-/Tablet-Abnahme bleibt offen.
  Zwölf nationale Kalenderwasserzeichen sind in den Desktopquellen integriert:
  DE, AT, CH, FR, NL, BE, LU, IT, PL, LI, CZ und ES. Die Wochenansicht folgt
  dem gewählten Feiertagsland und Datum. Italien berücksichtigt die belegten frühen
  Feiern, die Sonntagsregel und den 2. Juni 1986; Polen zeigt das Motiv
  am 11. November 1937/38 und ab 1989. Liechtensteins Höhenfeuer-Motiv erscheint
  am 15. August ab 1940, das tschechische Motiv am 28. Oktober ab 1993 und
  das spanische Motiv am 12. Oktober ab 1982. 40 Desktop-DOM-Läufe in 20
  Sprachen sowie die SVG-Anzeige und unveränderte Druckausgabe im
  GTK-WebKit-Host bestanden. Das standardmäßig deaktivierte Entwicklerpanel
  bietet alle zwölf Motive in beiden Oberflächen und 20 Sprachen zur
  Auswahl. Das Handbuch beschreibt alle zwölf Motive in der Wochenansicht,
  die Zuordnung zu Land und Kalenderdatum, den Druck und die Vorschau
  in Testversionen. 170 englische und 170 deutsche Handbuchseiten,
  neun Katalogprüfungen und die redaktionelle Laufzeit in 20 Sprachen
  für beide Desktopplattformen bestanden. Weitere Festidentitäten und
  die Mac-/Tablet-Projektion bleiben in #853; installierte Pakete in #113.

- [#857](https://github.com/maik3531/Magnolie-Organizer/issues/857):
  Die Feiertagsdienste für Linux, Windows, macOS und Android-Tablet erkennen
  sechs belgische und niederländische Schulgruppen. Bei gültigen Antworten
  behalten Ferienzeilen mit Gruppen und ergänzenden Unterregionen ihre
  Gruppenidentität; lokale oder unvollständige Antworten bestätigen keine
  vollständige Abdeckung. Je 90 Gruppenfälle im Python- und C#-Host
  bestanden; bytegleiche Swift-/Kotlin-Nachweise: 98 und 112 Fälle.
  Die reguläre Desktop-Auswahl, ihr Cachevertrag und die getrennte
  Schulgebietswahl im Desktop-Assistenten sind in #854 ergänzt.
  Die native Paketabnahme bleibt in #113.

- [#854](https://github.com/maik3531/Magnolie-Organizer/issues/854):
  Die Desktop-Auswahl kennt zwölf bestätigte französische Schulferiengebiete.
  „Alle“ ruft weiterhin Frankreich in einer Anfrage je Kalenderart und Jahr
  ab. Bei der Regionswahl bleiben landesweite gesetzliche Feiertage sichtbar.
  Unpassende Antworten und unvollständig veröffentlichte Ferienjahre dürfen
  keine älteren Ferientermine entfernen. 94 Desktop-DOM- und zehn MCP-Fälle
  sowie offene und zonengebundene Abrufe mit aufgezeichneten Anbieterantworten
  geprüft. Quelle: [OpenHolidays API](https://www.openholidaysapi.org/en/),
  [Daten unter ODbL 1.0](https://github.com/openpotato/openholidaysapi.data).
  Auch alle sechs belgischen und niederländischen Schulgruppen sind jetzt
  in der normalen Desktop-Auswahl und im MCP verfügbar. Gruppenabrufe
  aktualisieren die gewählte Schuleinheit getrennt von den landesweiten
  Feiertagen; lokale Feiertage und andere Gruppen bleiben erhalten. Die
  Auswahl allein löst keinen Abruf aus. 106 Desktop-DOM-, 14 MCP- und
  94 Einrichtungs-DOM-Fälle in 20 Sprachen bestanden. Beide Desktopskripte
  verarbeiteten acht echte Anbieterantwortsätze (sechs Gruppen, beide
  Länder ohne Gruppenfilter). Die in den Adressschritt eingetragene
  Region gilt dabei nicht als eigene Schulferienwahl. Der Prüfsatz bestätigt
  `schoolHolidayAreaExplicit=false` für DE, US und C (`37f35494`).
  Der Desktop-Assistent hat eine separate, zunächst leere Auswahl. Land- oder Gebietswechsel
  widerrufen die Zustimmung; der Abruf beginnt erst nach bestätigter
  Speicherung. 106 Einrichtungs-DOM-Fälle, der native Windows-Bau mit
  Kerngruppe sowie GTK- und WinForms-Dialogprüfungen in 20 Sprachen bestanden.
  Die beiden Handbuchseiten erklären diese Auswahl und den Abruf in
  allen 20 Sprachen. Nach einem Abruf nennt der Desktop zur aktuellen
  Auswahl Jahre ohne bestätigte Schulferienabdeckung neben den weiterhin
  sichtbaren Feiertagen. 108 Desktop-DOM-, 14 MCP- und 106 Setup-DOM-Fälle
  sowie acht Replays aufgezeichneter Providerantworten bestanden.
  Installierte Paketabnahme bleibt offen.

- [#852](https://github.com/maik3531/Magnolie-Organizer/issues/852):
  Der Abrufstatus zählt gespeicherte Feiertage und Ferien der gewählten
  Geografie. Ein laufender Abruf wird nur seiner Auswahl zugeordnet;
  globale alte Abrufdaten und Jahre werden nicht regional ausgegeben.
  Status-/Cache-, MCP- und Einrichtungsprüfungen bestanden. Native
  Paketabnahme in #113.

- [#851](https://github.com/maik3531/Magnolie-Organizer/issues/851):
  Abgerufene Schulferien werden vor der Gruppierung geografisch gefiltert.
  Länder- und Regionswechsel aktualisieren den offenen Kalender. Die
  gespeicherten Cacheeinträge und unqualifizierte synchronisierte Ferien
  bleiben erhalten. Native Paketabnahme in #113.

- [#850](https://github.com/maik3531/Magnolie-Organizer/issues/850):
  Automatische Eiskristalle berücksichtigen das gewählte Land. Ein normaler
  Länderwechsel aktualisiert den Hintergrund sofort. 41 Modellproben und
  40 Oberflächenläufe mit 20 Sprachen auf beiden Desktopquellen bestanden.
  Die native Darstellung im Paket bleibt Teil von #113.

- [#856](https://github.com/maik3531/Magnolie-Organizer/issues/856),
  übernommener Folgefix zu #855: Die neun österreichischen ISO-Regionen
  werden an der OpenHolidays-Grenze in die tatsächlich erwarteten Kennungen
  übersetzt. Rückantworten einschließlich Umlautkennungen werden vor der
  Regionsprüfung wieder auf ISO abgebildet; Auswahl und gespeicherte Daten
  behalten ihre Identität. Ein echter Wien-Abruf bestätigte zuvor HTTP 200,
  ließ mit AT-9 aber Semester- und Sommerferien aus; AT-WI liefert beide.
  Unbekannte oder gemischte österreichische Kennungen dürfen keine vollständige
  Cache-Ersetzung bestätigen. Gleiche Vorher-/Nachher-Prüfer: Python
  27/35 -> 35/35, C# 30/43 -> 43/43, Kotlin 20/26 -> 26/26 und Swift
  12/17 -> 17/17 ausführbare Methoden; ein zusätzlicher Live-Mac-Test bleibt
  ausdrücklich übersprungen. Beide vollständigen Desktopoberflächen mit
  aufgezeichneten echten Providerantworten: 6/12 -> 12/12. Neue tatsächliche
  Linux-HTTP-Abrufe bestätigen Wien (13 Feiertage, 8 Ferien) und Kärnten
  (13 Feiertage, 9 Ferien). Eine unabhängige Gegenprüfung fand und schloss
  einen Linux-Grenzfall bei unqualifizierten AT-Kennungen; 36 gezielte
  Gegenproben bestanden. Bei der Übernahme wurden die 35 Python- und
  43 C#-Quellhostfälle sowie der echte Wien-Abruf erneut bestätigt.
  Die native Linux-WebKit-Prüfung des Reviews blieb vor dem Produktlauf
  am lokalen AF_UNIX-Socket hängen. Native App- und Paketabnahme bleiben
  Teil von [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113).

- [#855](https://github.com/maik3531/Magnolie-Organizer/issues/855),
  übernommener Quellfix: Feiertags-/Ferienabrufe ersetzen gespeicherte
  Bereiche nur anhand vollständig ausgewerteter nativer Abrufnachweise.
  Fremde Länder, nicht erneuerte Regionen und Ferien bei Opt-out/Teilfehlern
  bleiben erhalten. Gemeinsame Regionszeilen werden ohne wachsende Dubletten
  aufgeteilt beziehungsweise zusammengeführt. Vollständige Desktopskripte:
  80 gezielte JSDOM-Fälle und sechs MCP-/SaveACK-Fälle bestanden; bestehender
  Einrichtungsablauf: Nachprüfung mit allen 20 Sprachkatalogen, unveränderter
  vollständiger Prüfer mit 88 bestandenen Fällen. Die 38 Webkataloge wurden
  mit den regulären Generatoren und GNU msgfmt erzeugt.
  Python- und C#-Providerquellen: jeweils 26 kontrollierte Hostfälle bestanden,
  C# unter Linux mit .NET 8.0.428. Tablet-Dienst: 20 tatsächliche Kotlin/JUnit-
  Prüfungen bestanden, keine Android-Geräteabnahme. Der unveränderte
  Mac-Feiertagsdienst und seine vollständige XCTest-Klasse wurden nachträglich
  unter Swift 6.4.3 auf Linux kompiliert: elf Methoden bestanden, ein vorhandener
  Live-Mac-Test ausdrücklich übersprungen. Alle fünf neuen #855-Methoden
  bestanden. Das ersetzt keine vollständige Mac-App-/native Transportabnahme.
  Die Übernahme bestätigte die Desktop-, MCP- und Provider-Quellhostfälle
  erneut und enthält auch den separat geprüften österreichischen Regionsfix
  aus #856. Native Plattform- und Paketabnahmen gehören zu #113.
  Unvollständig abgedeckte nationale beziehungsweise jahresübergreifende
  Altzeilen werden konservativ erhalten; keine vollständige Aktualitätszusage
  für diese Restbestände. Keine Paketfreigabe durch diese Quellprüfung.

- [#192](https://github.com/maik3531/Magnolie-Organizer/issues/192):
  MCP liest die eingestellten SMS-/Anrufwege und Kommunikationsvorgaben.
  Nur die Anzeigedauer für SMS-Benachrichtigungen ist über dieses Werkzeug
  änderbar. Die beiden Desktop-Oberflächen haben identische Schemas; im
  nativen Linux-Test bestätigte das gespeicherte Buch genau diese Änderung.
  Aktive Kommunikationswege, SMS-Aktionen und die native Windows-Abnahme
  bleiben offen.

- [#121](https://github.com/maik3531/Magnolie-Organizer/issues/121):
  Tablet unter API 35: native Dateiauswahl und Abbruch, verschlüsselter
  Export mit Passwortprüfung sowie bestätigtes Wiederherstellen mit
  Vorsicherung und getrenntem Freigabestatus bestanden. Nach simuliertem
  Fehler direkt nach dem atomaren Dateiaustausch zeigte ein frischer
  Lesevorgang das wiederhergestellte Buch; alte UI-Schreibversuche wurden
  abgewiesen. API-34-Speicherabnahme ([#471](https://github.com/maik3531/Magnolie-Organizer/issues/471))
  und die 40 Touchwechsel bleiben offen.
  Die echten Android-35-Systemdialoge für Kontakte und Kalender wurden
  getrennt geprüft. Eine Kontaktablehnung ließ beide Listen gesperrt;
  die Kontaktfreigabe öffnete nur die Kontaktliste. Nach der eigenen
  Kalenderfreigabe blieben beide Quellen ohne Schreibrechte. Android
  beendete die laufende App beim Entzug des Kontaktzugriffs. Nach dem
  Neustart war die Kontaktliste wieder gesperrt, Kalenderzugriff und
  verschlüsselt gespeicherte eigene Notiz blieben erhalten.
  Ein separater API-35-Lauf löste den Entzug bei geöffnetem
  RawContacts-Cursor der nativen Importabfrage aus. Android beendete
  genau den Cursor-Eigentümer wegen der Berechtigungsänderung, bevor
  der Import Daten zurückgab. Dieselben Kalender- und Notizprüfungen
  bestanden nach dem Neustart.
- [#848](https://github.com/maik3531/Magnolie-Organizer/issues/848):
  Die isolierte Tablet-Druck-WebView lädt ihr Hauptdokument direkt.
  Die Android-Druckvorschau einer Notiz und die Speicherung über den
  Dateidialog bestanden unter API 35. Die erzeugte PDF enthielt den
  erwarteten Notiztext. Kontakte, Aufgaben und der Monatskalender
  bestanden unter API 35 ebenfalls vom App-Editor über die Android-
  Vorschau bis zur gespeicherten PDF. Der extrahierte Text enthielt
  die Kontaktkarte mit Notiz, die Aufgabe sowie den Termin samt Raum.
  Für Jahrestage und das Monatslayout des Jahresplaners wurde die
  Android-PDF-Kette ebenfalls bestätigt. Im PDF waren Datum und Anlass
  des Jahrestags sowie Uhrzeit und Titel des Planertermins lesbar.
  Weitere Druckbereiche bleiben Teil von #121.
- [#128](https://github.com/maik3531/Magnolie-Organizer/issues/128):
  Beim bisherigen automatischen WLAN-Abgleich speichert Notes den
  Lauf erst zusammen mit der Anfrage und den vorbereiteten Daten.
  Scheitert das Einreihen der Anfrage oder eines Datenpakets, kann ein
  erneuter Versuch sofort starten. 134 Release-JVM-Tests bestanden,
  darunter SQLite-Fehlschläge in beiden Protokollformaten und erneuter
  Versand ausschließlich über WLAN. Linux speichert den gewöhnlichen
  Lauf ebenfalls gemeinsam mit seiner Anfrage und bei einem gruppierten
  Start mit Daten und Anhängen. Zwei reale SQLite-Fehlertests ließen auf
  dem alten Stand einen Lauf zurück und bestanden nach der Korrektur,
  zusammen mit insgesamt 105 Hosttests. Windows speichert den
  gewöhnlichen Initialrequest und seine Laufdaten ebenfalls gemeinsam.
  Sechs native .NET-Testgruppen bestanden, darunter Rollback und Retry
  für Formate 1/2/3/14. Windows gleicht beim gruppierten Start alle
  Anhangsgrößen und MIME-Typen mit den geprüften Quellbytes ab, bevor
  eine Anfrage eingereiht werden kann. Fünf native Bridge-Fälle sowie
  zwei weitere Windows-Testgruppen bestanden. Linux weist beim gruppierten
  Senden, beim Einzelbatch und beim Empfang widersprüchliche Angaben zum
  selben Anhang ab.
  Ein fehlerhaftes empfangenes Paket erhält keine Annahmebestätigung.
  Alte widersprüchliche Gruppen bleiben bis zum Ablauf gespeichert
  und blockieren gültige Gruppen nicht. 124 Hosttests für gruppierte
  Übertragung und Empfang sowie 73 für den Einzelbatch-Stand bestanden.
  Windows gibt einen gewöhnlichen gruppierten Initialstart erst nach
  gemeinsamer Speicherung von Lauf, Anfrage, Batches und Anhängen an
  den Transport. Sieben native .NET-Testgruppen bestanden, darunter
  Rollback und identischer Retry bei Chunk- und Batch-SQL-Fehlern.
  Verliert Notes nach dem Speichern den ursprünglichen Kanal, stoppt
  es einen noch unbestätigten Abgleich. Die Entscheidung blockiert
  danach keine anderen ausstehenden Nachrichten. 139 Release-JVM-Tests
  bestanden; nach einem SQLite-Fehler gelang der Stopp beim zweiten
  Versuch. Buch, Entwurf und gespeicherte Belege blieben erhalten.
  Linux prüft den bestehenden WLAN-Trigger bei sammlungsgebundenen
  Anfragen vor dem Speichern: Ein Bluetooth-Request hinterlässt weder
  Lauf noch Sammlungsbindung. 69 Hosttests bestanden. Notes prüft den
  WLAN-Trigger ebenfalls vor dem Speichern und nimmt dieselbe Anfrage
  anschließend über WLAN an. 129 Release-JVM-Tests bestanden. Windows
  prüft ebenfalls vor dem Speichern und behält `not_granted` für Bluetooth
  und `wifi_only` für den WLAN-Lauf bei. Sieben native .NET-Gruppen bestanden.
  Unter Linux und Windows kann ein lokaler Einstellungsaufruf ohne beidseitige
  Unterstützung die WLAN-Automatik nicht durch „Bei Verbindung“ ersetzen.
  Die vorhandene WLAN-Wahl bleibt erhalten. 63 Linux-Hosttests und vier
  native Windows-.NET-Gruppen bestanden.
  Die aus der privaten Prüfung übernommenen Notes-Quellen binden den
  neuen Abgleich im Telefonumfang an den ursprünglichen authentifizierten
  Leser und die bestätigte Auswahl. Die kleinere Geräte-UUID darf
  höchstens einmal starten. Originalanhänge und die Bestätigung des
  Abschlussberichts bleiben an diesen Lauf gebunden. Die Notes-Quellen
  sind bytegleich mit den separat gekoppelten Loopback-Prüfungen.
  Auf der aktuellen Basis bestanden zusätzlich 160 Release-JVM-Fälle.
  Die Linux-Quelle für den lokalen Leser und Buchschreiber wurde mit der
  aktuellen GTK-Brücke und Oberfläche zusammengeführt; 140 Host- und
  acht Rendererfälle bestanden. Im gekoppelten verschlüsselten Loopback
  mit Notes bestanden beide UUID-Startrollen mit Originalanhängen und
  Abschlussbestätigung. Der separate Hintergrunddienst besitzt
  noch keinen durchgehenden Beleg vom Originalleser bis zur atomaren
  Buchersetzung. Die neue Fähigkeit wird weiterhin nicht angekündigt.
  Die Windows-Quelle übernimmt den lokalen Startplan, die an den Leser
  gebundenen Originalanhänge und den geschützten Abschluss nach dem
  tatsächlich bestätigten Bericht. Der bestehende Foto-Wiederanlauf gehört
  weiterhin zum separaten Medienpfad. Vier native Windows-Testgruppen,
  61 Oberflächenfälle und der vollständige WinForms-Bau bestanden.
  Beide Rollen der Windows/Notes-Kopplung sind separat am privaten
  Quellstand geprüft. Weitere Inhaltsmodi, Funk und die installierte
  Abnahme bleiben offen.
  In den Organizer-Einstellungen bleibt eine gespeicherte Wahl
  „Automatisch über die aktuelle Verbindung“ bei fehlenden
  Voraussetzungen sichtbar, mit einem Wartehinweis. Die Anzeige ändert
  die Wahl und die bestehenden manuellen/WLAN-Wege nicht. 54 Linux-Tests,
  die Einstellungen und Zeitabgleichs-Oberflächen beider Desktopquellen,
  acht Linux-Rendererfälle, zwei native Windows-Testgruppen und der
  vollständige WinForms-Bau bestanden. Marker 8 bleibt unbeworben.
  Der Fernabgleich eines ausgewählten Notes-Eintrags bindet die
  Postfachsendung an den eingerichteten Fernweg, die Schlüssel und das
  aktuelle Buch. Ein erneuter Versuch authentisiert denselben Partner
  über diesen Weg. Die Anhangsfreigabe bleibt Voraussetzung für das
  vollständige alte Notizformat. 57 Notes-Release-JVM-Prüfungen bestanden,
  darunter verschlüsselte Bestätigung des Einzelversands, Entzug nach
  Anmeldung und Wiederanlauf. Die automatische Fernverbindung und
  installierte Fernabnahme bleiben offen.
  Linux prüft die gemeinsame Richtung der Zeiterfassung vor Einreihung
  und Versand. „Nur importieren“ sperrt Desktop-Zeiteinträge und
  verwirft bereits eingereihte Pakete mit diesen Daten. Kalenderpakete
  ohne Zeiteinträge, Importanforderung und Eingang bleiben möglich.
  121 Hosttests bestanden, einschließlich SQLite-Rollback beim Wechsel
  der Richtung. Windows setzt dieselbe Grenze vor Einreihung und
  Versand durch. Zwei native Zeit-Testgruppen, gemeinsamer Speicher und
  Transport sowie der vollständige WinForms-Bau bestanden. Der neue
  Zeit-Automatiktrigger und die installierte Abnahme bleiben offen.
  Die gespeicherte Abschaltung des Custom-Abgleichs sperrt unter Linux
  und Windows sofort Custom-Daten und -Anfragen, auch bevor die ältere
  V4-Freigabe aktualisiert ist. Ausstehende Custom-Daten werden mit
  derselben Einstellung gespeichert bzw. verworfen; die Steuerung
  kann die Abschaltung weiterhin übertragen. 94 Linux-Fälle, drei
  native Windows-Testgruppen und der WinForms-Bau bestanden. Der
  Custom-Snapshot-Test lädt die normative Zeitzonen-Laufzeit (#862).
  Ungültige explizite Zonen melden ihren ursprünglichen Wert und
  führen weder zu Speichern noch zu Versand (#863). Bun und Node
  prüften beide Desktopquellen; der Python-Vergleich bestätigt
  ihre identischen Wire-Snapshots.
- [#148](https://github.com/maik3531/Magnolie-Organizer/issues/148):
  Bei der Notes-Fernprüfung beginnt die nächste Runde nach dem zuletzt
  tatsächlich versuchten Partner. Das vermeidet, dass langsame frühere
  Ziele spätere dauerhaft verdrängen. Die bestehende Zeitgrenze und das
  Limit von 32 Versuchen pro Runde bleiben erhalten. Zwölf Host-Ablauffälle
  und 19 Tests im regulären Notes-Release-JVM-Lauf bestanden.
  Im Rechnermenü der Notes-Kopfzeile beendet **Trennen** die Verbindung
  zum ausgewählten Rechner. Kopplungen, Freigaben und Warteschlangen
  bleiben erhalten; die alte Sitzung kann keine Änderungen mehr anwenden.
  Alle 22 Release-JVM-Tests zum Verbindungslebenszyklus bestanden.
  **Jetzt synchronisieren** ist im manuellen Modus nur für eine aktuelle
  authentisierte Verbindung mit einem freigegebenen, bereiten Abgleich aktiv.
  Automatik blendet das Symbol aus. Ein Klick prüft Verbindung und Auswahl
  erneut und startet nur die verfügbaren Bereiche. Der Notes-Release-JVM-Lauf
  bestand 144 Fälle, darunter fehlende Steuerungsbestätigung, verlorene
  Verbindung, eine Aktion mit veraltetem Rechnerschlüssel sowie ein alter
  manueller Klick nach Wechsel auf **Bei Verbindung**. Das Handbuch
  erklärt die Kopfzeile in allen 20 Sprachen. Im isolierten Android-34-Gast
  bestätigte der reguläre Linux-Telefondienst einen manuellen Abgleich,
  deaktivierten Knopf nach Freigabeentzug und einen neuen authentisierten
  Kanal nach **Trennen** und Wiederwahl derselben gespeicherten Paarung.
  Bluetooth, Wechsel zwischen mehreren Paarungen und Fernabnahme bleiben
  in [#849](https://github.com/maik3531/Magnolie-Organizer/issues/849) offen.
- [#790](https://github.com/maik3531/Magnolie-Organizer/issues/790):
  Die Workflow-Tests für Mac und Tablet prüfen den aktuellen Checkout,
  während die historische Codec-Referenz separat bleibt. Die Tablet-
  Quellenprüfung umfasst auch die absolute Terminbenachrichtigung.
  Sieben Mac- und 24 Tablet-Quelltests bestanden.
- [#330](https://github.com/maik3531/Magnolie-Organizer/issues/330) /
  [#338](https://github.com/maik3531/Magnolie-Organizer/issues/338):
  Die gemeinsame Medienmaske macht den noch nicht freigegebenen
  beidseitigen Abgleich nicht neu wählbar. Gespeicherte Werte bleiben
  sichtbar; reine Importbereiche bleiben unabhängig. Die gemeinsame
  Löscheinstellung ist in Linux, Windows und Notes nur lesbar.
  Linux- und Windows-Brückentests sowie 19 Notes-JVM-Prüfungen bestanden.
  Linux, Windows und Notes halten gespeicherte Zwei-Wege-Einstellungen nach
  gültiger Bestätigung auch beim manuellen Start und in der WLAN-Automatik.
  66 gezielte Linux-Prüfungen und 11 Windows-Testgruppen aus dem
  Standalone-Quellarchiv bestanden, einschließlich reinem Import und
  getrennter PC-Ausgabe. 94 gezielte Notes-JVM-Prüfungen bestanden,
  darunter fünf gekoppelte Python-/Kotlin-Prüfungen. Der sichere
  Rückweg, die Löschweitergabe und die Paket-Paarprüfung bleiben offen.
  Die gemeinsamen kanonischen Angebotsvektoren prüfen PC→Telefon.
  Windows und Notes weisen ein Zwei-Wege-Angebot ausdrücklich ab:
  42 Linux-, vier native Windows-Gruppen und 22 Notes-JVM-Fälle bestanden.
  Linux behält bei unveränderten WLAN-Fähigkeiten oder -Rechten den
  bereits bestätigten Stand bis zur neuen Quittung; tatsächliche
  Änderungen sperren ihn. 58 gezielte Prüfungen bestanden.
  Notes behält dieselbe Vereinbarung ebenfalls während der erneuten
  Quittung und sperrt bei tatsächlich geänderten Rechten. 75 JVM-Fälle
  bestanden, einschließlich der Prüfungen am verschlüsselten WLAN-Leser.
  Die Linux-Standardziele für Fotos und Videos lassen sich unter
  einem verifiziert privaten Gruppen-Elternordner anlegen. Modus
  und vorhandene Dateien bleiben erhalten; unsichere Ziele bleiben
  gesperrt. Alle 194 Fälle der Ziel- und Dialogprüfung wurden erfasst.
  Der manuelle Linux-Foto-Erstempfang startet über „Jetzt synchronisieren“.
  Er braucht die bestätigte WLAN-Einstellung, native SEND-/RECEIVE-Freigaben
  und die getrennte Android-Leseberechtigung. Gespeicherte Ablehnungen
  bleiben erhalten. 91 Python- und 12 DOM-Fälle bestanden.
  Ein vor dem ersten Fotoempfang nativ gewählter Ordner bleibt beim
  Start erhalten. Wurde der Ordner am selben Pfad ausgetauscht oder
  war der Empfang schon ausdrücklich aus, bleibt der Start gesperrt.
  151 Prüfungen zu Erstempfang, Präferenzen und Ordnerwahl bestanden.
  Der manuelle gemischte Erstempfang prüft beide Ziele und beide
  Android-Lesefreigaben, bevor der erste Transfer beginnt. 82 Python-
  und 12 DOM-Fälle bestanden. Notes kann erstmals nur Videos senden,
  ohne Foto-SEND oder Android-READ freizugeben. 114 JVM-Fälle bestanden.
  Linux kann erstmals nur Videos manuell empfangen. Am verschlüsselten
  WLAN-Kanal wurde ein MP4 bytegleich im Videoziel gespeichert, ohne Fotoziel
  oder Fotoempfangsrecht. Getrenntes Video-READ, bestehendes AUS und lokaler
  Widerruf sind geprüft. 147 Python- und 12 DOM-Fälle bestanden.
  Die Linux-WLAN-Ersteinrichtung startet erst nach einer bewussten Aktion
  und plant erst nach bestätigtem Android-Lesezugriff für alle ausgewählten
  Typen. Reiner Videoempfang wartet nach einem WLAN-Wechsel auf die frische
  Vereinbarung und läuft dann auch bei geschlossenen Einstellungen an.
  154 Python- und 13 DOM-Fälle sowie die 19 Sprachkataloge bestanden.
  Vor dem ersten reinen Videoempfang kann Linux einen bestehenden
  Ordner separat wählen. Die Wahl erteilt noch kein Empfangsrecht.
  Beim Start bleibt das gewählte Ziel erhalten; ein am selben Pfad
  ausgetauschter Ordner hält den Lauf an. Die Original-MP4-Übertragung
  in das gewählte Ziel und 14 DOM-Fälle sind geprüft.
  Alle 23 nativen Ordnerdialogfälle bestehen mit einem ausdrücklich
  gebundenen Test-Standardordner, einschließlich beider Altpfade nach
  einer abgelehnten Aktivierung.
  Eine native Windows-Quellprüfung mit synthetischer Gegenstelle
  bestätigt den WLAN-Wiederanlauf nach bewusster Einrichtung. Die
  neue Verbindung wartet auf ihre eigene Bestätigung und prüft den
  Zugriff auf Fotos und Videos erneut. Danach sind PNG und MP4 mit
  unveränderten Bytes und Abschlussquittungen angekommen, ohne die
  Einstellungen wieder zu öffnen. Der reguläre manuelle Windows-Start
  sendet aus dem ausgewählten Fotoquellordner nach eigener SEND-Freigabe.
  Zwei Original-PNGs waren bytegleich; Saved und vollständiges v2-Rücklesen
  führten zum lokalen Abschluss. Fehlt ein Rücklesemitglied, bleibt der
  Abschluss aus. Windows-Videoausgabe, gemischte Ausgabe, automatische
  Ausgabe und die Abnahme mit installierten Windows- und Notes-Paketen
  bleiben offen.
  Windows zeigt bei noch fehlenden gemeinsamen Einstellungen den
  Wartezustand. Lesen und gegebenenfalls Stop bleiben verfügbar;
  neue Medienaktionen werden bis zur bestätigten Projektion gehalten.
  Frisch aufgebaute Zeilen behalten ihre ersten lokalen
  Wiederherstellungsantworten. Elf gezielte DOM-Fälle bestanden.
  In Notes trat beim gleichzeitigen Zugriff auf den Galerieindex und
  die Statusabfrage eine gegenläufige Sperrreihenfolge auf. Galerieindex,
  Dateisteuerung und Freigabepolitik verwenden jetzt denselben Monitor;
  das Lesen der Android-Zugriffsbeobachtung wartet nicht auf die
  Dialogsperre. 148 Notes-Release-JVM-Tests bestanden, einschließlich des
  Konkurrenzfalls sowie getrennten Video-SEND- und Empfangsfreigaben.
  Bei einer Android-Leseanfrage wartet der WLAN-Leser vor der nächsten
  Dateianfrage auf die tatsächliche Berechtigungsantwort, höchstens fünf
  Sekunden und innerhalb der ursprünglichen Frist. Der Android-Dialog
  bleibt bedienbar und seine Entscheidung erfolgt weiterhin getrennt.
  60 gezielte Notes-Release-JVM-Tests bestanden.
  Linux und Notes akzeptieren wie Windows bis zu 250 ms Uhrvorlauf
  bei der WLAN-Erkennung gemeinsamer Medieneinstellungen. Der Ablauf
  des Hello und die ursprüngliche Zehn-Sekunden-Frist gelten weiter.
  32 Linux- und 33 Notes-Release-JVM-Prüfungen sowie drei gekoppelte
  Linux/Notes-Reader-Fälle einschließlich WLAN-Wiederverbindung bestanden.
  Der separat aktivierbare Notes-Empfang einer einzelnen Original-MP4
  braucht Marker 22, die bestätigte WLAN-Einstellung und eine eigene
  Video-Empfangsfreigabe. Zwei verschlüsselte Dispatcher-Fälle bestätigten
  bytegleiches Speichern, Rücklesen und Abbruch bei Einstellungswechsel.
  Mit dem verifizierten Linux-Quellsender bestand der gekoppelte Lauf
  einschließlich Android-Testdialog, Saved, Rücklesen, Quellenabschluss
  und unveränderter Wiederholung. Die installierte Windows/Notes-Gegenprobe
  bleibt offen.
  Linux kann im separat aktivierbaren privaten Build eine Original-MP4
  aus einem ausdrücklich gewählten Videoordner manuell an Notes senden.
  Der gekoppelte WLAN-Quelltest bestätigte die getrennte Video-Freigabe,
  bytegleiches Speichern, Saved, Rücklesen und den Quellenabschluss.
  Bei unveränderten Dateien blieb der Folgelauf still. 87 Linux-
  Regressionstests, der einzeln wiederholte Sammlungsfall und die
  Oberflächenprüfung bestanden. Die Abnahme mit installierten
  Linux-/Notes-Paketen und MediaStore bleibt offen.
  Der separat aktivierbare Foto-Batch-Empfang in Notes nimmt neue
  PC-Originale über dieselbe WLAN-Verbindung wie die bestätigten Einstellungen an.
  Er benötigt die separat ausgehandelte Foto-Batch-Fähigkeit und die
  ausdrückliche Foto-Empfangsfreigabe. Notes sendet nach Saved einen
  gemeinsamen v2-Nachweis erst, wenn alle veröffentlichten Originale
  einschließlich Inhalt, Dateiende und Galeriezeile rückgeprüft sind.
  Bei Ablehnung wegen eines Herkunftskonflikts entsteht keine Teilreservierung.
  131 Notes-Regressionstests und zwei gekoppelte WLAN-Quelltests mit
  Linux-Sender und Android-35-Testprovider bestanden. Zwei bytegleiche PNGs
  erreichten den geschützten Quellenabschluss; bei unverändertem Ordner
  wurde nichts erneut übertragen.
  Die manuelle Linux-Ausgabe neuer Foto-Originale ist im privaten Build
  separat aktivierbar. Ein ausdrücklich gewählter PC-Bilderordner,
  Foto-SEND und der tatsächliche Notes-Fotoempfang sind Voraussetzung.
  Linux bindet Saved, den v2-Nachweis aller Batch-Mitglieder und die
  geprüften lokalen Sicherungen an denselben Quellenabschluss.
  Der gekoppelte WLAN-Quelltest mit Android-35-Testprovider bestätigte
  zwei bytegleiche PNGs, stillen Wiederholungslauf und den Widerruf
  auf der ursprünglichen Verbindung. Die MP4-Gegenprobe, 32 Prüfungen
  zu Build-Komposition und Videorechten sowie die Linux-Oberfläche
  bestanden ebenfalls. Geschützte Altfälle, unterbrochene
  Abschlüsse und installierte Abnahme bleiben offen.
  Im privaten Linux-Build kann eine bewusst gewählte WLAN-Ausgabe
  eine Original-MP4 aus dem gewählten Videoordner ohne manuellen
  Start senden. Das funktioniert auch bei geschlossenen Einstellungen.
  Bei ausstehender Notes-Empfangsfreigabe bleibt
  „Stopp“ verfügbar. Der gekoppelte Quelltest bestätigte bytegleiche
  Übertragung, Saved, v1-Rücklesen und den geschützten Quellenabschluss.
  Stopp, Ausschalten und erneutes Einschalten mit der alten WLAN-Wahl
  starteten keinen Versand; eine neue bewusste WLAN-Wahl war wirksam.
  Die manuellen Foto- und MP4-Gegenproben, 41 Linux-Prüfungen für
  Planung, Erstempfang und Videorechte sowie die Oberfläche bestanden.
  Der private Linux-Build kann auch neue Originalfotos
  aus einem gewählten Bilderordner nach ausdrücklicher WLAN-Wahl senden.
  Der gekoppelte Notes-Quelltest bestätigte zwei bytegleiche PNGs,
  Saved, vollständiges v2-Rücklesen und den geschützten Quellenabschluss.
  Bei erneuter bewusster WLAN-Wahl blieb ein unveränderter Ordner ohne
  weitere Übertragung. Stopp während der ausstehenden Foto-Freigabe
  verhinderte einen Start durch deren spätere Bestätigung. Die
  MP4-Gegenprobe für Stopp und Ausschalten bestand. Beide manuellen
  Gegenproben, 41 Linux-Regressionstests und die Oberfläche bestanden.
  Automatischer Versand nach einem Verbindungswechsel und installierte
  Abnahme bleiben offen.
  In den separat aktivierbaren Linux-/Notes-Builds kann „Jetzt
  synchronisieren“ aus ausdrücklich gewählten Foto- und Videoordnern auf
  derselben WLAN-Verbindung senden. Die Vorprüfung verlangt beide
  typbezogenen SEND- und RECEIVE-Freigaben, bevor ein Transfer beginnt.
  Im gekoppelten Test blieb der Lauf bei alleinigem Foto-RECEIVE stehen.
  Nach der getrennten Videofreigabe kamen PNG und MP4 bytegleich am
  Android-35-Testprovider an. Saved, Foto-v2-/Video-v1-Rücklesen und
  geschützter Quellenabschluss wurden jeweils getrennt bestätigt.
  Der unveränderte Folgelauf übertrug keine Medien. 73 Linux-Prüfungen
  und die Oberflächenprüfung bestanden. Wenn Linux nach vollständigem
  Foto-Rücklesen beim lokalen Archivabschluss unterbrochen wurde, kann
  „Jetzt synchronisieren“ den bestehenden Abschluss fortsetzen. Das
  setzt dieselbe Buch-, Ordner- und Freigabebindung sowie alle lokalen
  Sicherungen voraus. Beide Unterbrechungspunkte vor und nach der
  Cache-Umbenennung wurden geprüft. Im gekoppelten Test blieb das
  bereits empfangene Foto unverändert und wurde nicht erneut übertragen;
  die noch ausstehende Original-MP4 folgte separat. Nach vollständigem
  MP4-Saved/v1 kann der manuelle Lauf auch dessen unterbrochenen
  Quellenabschluss lokal fortsetzen. Im gekoppelten Mischlauf behielt
  Notes genau eine Veröffentlichung je Typ, und der Folgelauf
  übertrug keine Medien. Bei einem Verbindungsabbruch nach dauerhaftem
  Saved, aber vor der Rücklesung, kann „Jetzt synchronisieren“ in der
  privaten Linux-/Notes-Konfiguration bereits veröffentlichte
  Originale über eine frisch bestätigte Verbindung erneut rücklesen.
  Im gekoppelten Test wurden Foto-v2 und MP4-v1 jeweils nach einem
  eigenen TCP-Abbruch bytegleich überprüft, lokal gesichert und im
  ursprünglichen Job abgeschlossen. Notes veröffentlichte jede Datei
  genau einmal. Der manuelle Windows-Fotoexport kann nach dauerhaftem
  Saved und einem Verbindungsabbruch den ursprünglichen Auftrag über
  einen frisch bestätigten Leser rücklesen und lokal abschließen. Der
  native verschlüsselte Windows-Loopback bestätigte zwei unveränderte
  Originale, unveränderte Sendequittungen und ein Ende für genau den
  ursprünglichen Auftrag; ein erneutes Angebot oder erneute Dateidaten
  wären im Test zurückgewiesen worden. Zwei Codec-Gruppen und drei
  native Windows-Gruppen bestanden. Ohne belegten ursprünglichen Leser
  bleibt ein älterer unterbrochener Auftrag gehalten. Windows-MP4,
  Windows/Notes-Providerkopplung, installierte Paketpaare, gemischte
  WLAN-Automatik und Änderungen vorhandener Galeriezeilen bleiben offen.
  Windows kann in der privaten Medienkonfiguration Original-MP4 aus
  einem ausdrücklich gewählten Videoordner manuell senden. Die Auswahl
  startet keine Übertragung. Der Lauf braucht getrennt bestätigtes
  Video-SEND und das tatsächliche RECEIVE-Echo der Gegenstelle.
  Drei native Windows-Gruppen bestätigten den bytegleichen MP4-Versand
  mit Saved, Rücklesen und gespeichertem Quellenabschluss, den bisherigen
  Fotoexport und den Video-Erstempfang. Der Windows-Produktbuild und die
  DOM-Prüfungen bestanden. Die bewusst eingerichtete Windows-WLAN-Ausgabe
  für Videos wartet bei geschlossenen Einstellungen auf das eigenständige
  Empfangsecho und überträgt einmal pro bestätigter Einstellung und Verbindung.
  STOP und AUS sperren ein verspätetes Echo; eine neue WLAN-Wahl kann nach
  STOP erneut aktivieren. Vier native Windows-Prüfgruppen und der Produktbuild
  bestanden. Nach STOP während des Wartens fragt auch das Einstellungsfenster
  den aktuellen Status ab. 38 Ordner-/STOP-, sechs Warte- und fünf
  Wiederherstellungsprüfungen sowie die allgemeine Maske bestanden.
  Dieselbe bewusst eingerichtete WLAN-Automatik funktioniert auch für
  Fotos aus einem ausdrücklich gewählten Quellordner. Der native Test
  bestätigte zwei bytegleiche PNGs, Saved, vollständiges v2-Rücklesen,
  geschützten Quellenabschluss und einen stillen Folgedurchlauf bei
  unverändertem PC-Empfangsrecht. Vier native Gruppen und der Windows-
  Produktbuild bestanden.
  Windows-Mischversand bleibt offen.
  Die Prüfung mit installierten Paketen bleibt offen.
- [#823](https://github.com/maik3531/Magnolie-Organizer/issues/823):
  Ergänzendes Wiederherstellen hält eine eindeutige lokale Kontaktkarte
  zusammen, wenn ein Import ihr zwischenzeitlich eine UID zugewiesen hat.
  Aktuelle UID und Quellbindungen bleiben erhalten; mehrdeutige IDs werden
  nicht willkürlich zugeordnet. Die vollständige Notfallkontaktliste
  einschließlich Betreuer und Betreuerin bleibt erhalten. 113 Linux-
  Prüfungen, 53 gemeinsame Fälle im C#-Wiederherstellungspfad und
  die Kontakteditorprüfungen beider Oberflächen sind bestanden.
- [#566](https://github.com/maik3531/Magnolie-Organizer/issues/566):
  Der CSV-Import hält generische, private und geschäftliche Anschriften
  auseinander und erhält zugeordnete Telefonrollen. Die Korrektur
  betrifft CSV und den anschließenden VCF-Rundlauf. 54 Linux-Prüfungen
  und neun native Windows-Gruppen bestanden. Die gemeldete
  Sammelentscheidung im installierten Windows-Organizer bleibt offen.
- [#842](https://github.com/maik3531/Magnolie-Organizer/issues/842):
  Der Windows-Dateiimport weist beschädigtes UTF‑16 mit der vorhandenen
  Fehlermeldung ab. Direkte Dateien, ZIP-Einträge und der Müllkalender
  wurden über den tatsächlichen Importcode geprüft.
- [#843](https://github.com/maik3531/Magnolie-Organizer/issues/843):
  Linux und Windows geben Blob-URLs für Serien-Worker nach Startfehlern
  sofort frei. Absturz, falsche Zeitzonenidentität und Fensterende
  räumen den jeweiligen Worker auf. Beide Webquellen und die
  Portprojektion bestanden. Die native Langzeitprüfung bleibt in #395.
- [#395](https://github.com/maik3531/Magnolie-Organizer/issues/395):
  Das Terminblatt baut Namensvorschläge erst bei Fokus oder Eingabe
  und zeigt bis zu 250 Treffer. Ein später exakter Name bleibt aus
  dem vollständigen Bestand erreichbar. E-Mail-Auswahl und gespeicherte
  Organisatorwerte bleiben erhalten. Zehn gezielte Fälle mit beiden
  Desktop-Oberflächen bestanden. Der Host-Lasttest besteht mit
  50.000 Einträgen insgesamt.
  Beim Öffnen großer Bücher suchen Linux und Windows Geburtstage über
  einen Index statt pro Kontakt in der gesamten Jahrestagsliste. Im
  Linux-Quelllauf mit GTK/WebKit und 250.000 synthetischen Einträgen
  war die Anwendung nach 8,26 Sekunden bereit; vorher lief die
  Initialisierung in den Timeout. Beide Desktop-Oberflächen berechnen
  gleiche Datumsprojektionen in der Jahrestagsansicht einmal pro
  Anzeige. Im isolierten Linux-Vergleich sank die Zeit für das Öffnen
  des Registers von 608 auf 194 ms und für „Mehr anzeigen“ von 543
  auf 132 ms. Die sichtbare Reihenfolge blieb gleich.
  Der Linux-Speicherpfad berechnet den Buchhash für Notes und Kontakte
  bei demselben bestätigten Schreibvorgang nur einmal. Im isolierten
  250.000-Einträge-Test sank die Zeit bis zum SaveACK von 16,71 auf
  12,85 Sekunden; der neue Titel und alle Bestandszahlen wurden von der
  Platte bestätigt. [`39f57898`](https://github.com/maik3531/Magnolie-Organizer/commit/39f57898)
  entfernt unbenutzte Terminlisten aus der Erinnerungsbrücke;
  [`46c5864f`](https://github.com/maik3531/Magnolie-Organizer/commit/46c5864f)
  vermeidet eine zweite JSON-Escapierung bei großen regulären GTK-
  Schreibvorgängen und unnötige Wiederherstellungs-Fingerprints.
  Mit 10.000 Einträgen je Bereich bestand die native Linux-Vollfolge:
  bereit in 4,29 s, Notizsuche in 153 ms und Speicherung in 2,14 s
  mit erneuter Dateiprüfung. Große gewöhnliche GTK-Schreibvorgänge
  übertragen den Buchtext in bestätigten Abschnitten und bilden den
  unveränderten kanonischen Buchhash ohne zweite vollständige Textkopie.
  Mit 50.000 Einträgen je Bereich bestand die Linux-Vollfolge unter
  2 CPU/5 GiB ohne Swap: bereit in 6,63 s, Scrollen in 107 ms,
  Notizsuche in 518 ms, Speicherung und erneute Dateiprüfung in 18,70 s.
  Der längste Bildabstand beim Speichern betrug 1,56 s. Weitere
  Reaktionszeitverbesserungen sowie Windows, N100 und 30 Tray-Tage
  bleiben offen.
  Der Vorher-/Nachher-Vergleich für das Wiederherstellungsjournal
  sortiert unveränderte Bereiche nicht mehr. Die erneuten nativen
  Vollfolgen bestanden mit 18,19 s (50.000 je Bereich) und 1,91 s
  (10.000 je Bereich) bis zur bestätigten Speicherung mit Dateiprüfung.
  Die langen Bildpausen beim großen Save bleiben offen.
- [#847](https://github.com/maik3531/Magnolie-Organizer/issues/847):
  Linux und Windows überspringen beim Kontaktdateiimport überflüssige
  Buchsortierungen und die unbenutzte Kontaktsuche bei expliziter Auswahl.
  Konflikte und die Prüfung der Buchgrundlage bleiben erhalten. Der
  Linux-Hosttest mit 250.000 Einträgen besteht: Import und Darstellung
  18,419 Sekunden bei unverändertem 20-Sekunden-Limit; mehrfache
  Rufnummern und Anschriften bleiben erhalten. Fünf gezielte
  Oberflächensuiten bestanden auf beiden Desktop-Quellen.
- [#844](https://github.com/maik3531/Magnolie-Organizer/issues/844):
  Linux und Windows übernehmen ICS-Eintragsfarben und gültige
  Kalendervorgaben. Eigene Farben haben Vorrang; Bearbeiten, Löschen
  und gemischte Exporte behalten den jeweiligen Eintragsbezug.
  69 Linux-Prüfungen, vier native Windows-Gruppen und beide
  Oberflächenpfade bestanden.
  Der Nachtrag übernimmt Farben auch für Jahrestage in Kalender,
  Planer und Druck. Eine unveränderte parametrisierte Quellfarbe
  bleibt beim Export erhalten. Unvollständige ICS-Dateien melden
  den vorgesehenen übersetzten Fehler. 81 Linux-Prüfungen,
  sieben native Windows-Gruppen und je 12 Farbfälle beider
  Desktop-Oberflächen bestanden.
- [#845](https://github.com/maik3531/Magnolie-Organizer/issues/845):
  Linux und Windows erkennen eindeutig markierte Nextcloud-Geburtstage.
  Fehlende Geburtsjahre bleiben unbekannt; der 29. Februar behält beim
  Export die Nextcloud-Regel für den letzten Februartag. Widersprüche,
  andere Markertypen und Serienausnahmen bleiben Kalendertermine.
  102 Linux-Prüfungen, sechs native Windows-Gruppen, beide
  Oberflächenpfade und 44 Projektionsprüfungen bestanden.
  Der Nachtrag hält die Regel für den letzten Februartag bei einem
  weiterhin passenden Typ- oder Jahreswechsel. Ein exportierter
  Geburtstag bleibt bei einer späteren Ausnahme Teil der Terminserie.
  Linux-CalDAV meldet ausdrücklich, wenn solche Jahrestage im reinen
  Terminabgleich nicht verarbeitet werden können. Die vollständige
  DAV-Jahrestagsintegration bleibt in #441. 219 Linux-Prüfungen und
  neun native Windows-Gruppen bestanden.
- [#846](https://github.com/maik3531/Magnolie-Organizer/issues/846):
  Ältere ICS-Serienausnahmen lassen sich wieder über die MCP-Importvorschau
  übernehmen. Eine fehlende Kalenderfarbe bleibt fehlend; der Import
  behält die vorhandene Farbzuordnung. Beide Desktop-Oberflächen
  bestanden unter Node und Bun. Die native Standalone-Quellarchivprüfung
  unter Windows ist auf dem korrigierten Stand `f8ad956e` bestanden.
- [#841](https://github.com/maik3531/Magnolie-Organizer/issues/841):
  Organizer übernimmt die Schreibrichtung auch bei regionalen arabischen
  Sprachcodes aus dem primären Sprachuntertag. 16 Startfälle mit den
  Linux- und Windows-Oberflächen bestanden; macOS und Tablet übernehmen
  den korrigierten Kern bei ihrer nächsten Projektion.
- [#840](https://github.com/maik3531/Magnolie-Organizer/issues/840):
  Normale Windows-CI-Läufe bauen und testen ohne Paket-Upload. Nur der
  ausdrücklich offizielle Lauf kann die vorgesehenen Dateien hochladen.
- [#809](https://github.com/maik3531/Magnolie-Organizer/issues/809):
  Beide ISO-Abbilder sind anhand offizieller Signaturen geprüft.
  Dieselben 2.0.30-Baseline-DEBs wurden auf Mint 22.3 und Mint 27
  Cinnamon Beta ohne Upgrade vorhandener Pakete installiert und
  verifiziert. Unter X11 sind Kalender → Aufgaben → Kontakte → Kalender
  sowie Vor- und Zurückblättern im Handbuch auf beiden Systemen belegt.
  Beide Programme schlossen regulär. Die Abnahme der finalen Paketbytes
  steht aus.
- [#815](https://github.com/maik3531/Magnolie-Organizer/issues/815):
  Der Linux-Hintergrunddienst verdeckt bei einem fehlgeschlagenen
  Telefon-Stopp keine unerwartete Ausnahme mehr. Vier gezielte
  Dienstfälle, ein echter GLib-Lebenszyklustest und die strikte
  Kompilierung mit Python 3.14 sind bestanden.
- [#747](https://github.com/maik3531/Magnolie-Organizer/issues/747):
  Die Bereitschaftsabfrage des Linux-Hintergrunddiensts liest
  den IPC-Status, ohne mit dem Dienst um dessen Start-Sperre zu
  konkurrieren. Das Rennen wurde vor dem Fix reproduziert;
  danach bestanden vier Prüfungen einschließlich beider
  GLib-Neustartvarianten und des Weckerdienstfalls.
- [#748](https://github.com/maik3531/Magnolie-Organizer/issues/748):
  Der Windows-Webcam-Test bereitet beide Test-Gegenstellen vor
  dem Medienstart vor. Der betroffene Fall und insgesamt
  19 gezielte Testgruppen bestanden nativ unter Windows.
- [#831](https://github.com/maik3531/Magnolie-Organizer/issues/831):
  Die Windows-Web-Brücke lässt die vorhandenen Webcam-Befehle und
  Medienfelder bis zu ihren nativen Prüfungen durch. Alle 56 erfassten
  Web-Nachrichten bestanden den Vertragsvergleich, zuvor 38. Acht
  gezielte Gruppen bestanden nativ unter Windows. Die Aufnahme mit
  echter Kamera und Mikrofon bleibt Teil der Geräteabnahme.
- [#830](https://github.com/maik3531/Magnolie-Organizer/issues/830):
  Der Downloadgenerator erhält benachbarte URL-Konstanten und damit
  den F-Droid-QR-Eintrag im Linux-Erstassistenten. Neun Prüfungen und
  das Generator-Gate bestanden mit unveränderten Downloadzielen.
- [#829](https://github.com/maik3531/Magnolie-Organizer/issues/829):
  Der Linux-/Windows-Quellvergleich prüft 153 Befehle, 97 Rückrufe
  und sieben unterschiedlich benannte Medienwege. Der Linux-Sender
  erzeugt dieselben Foto-/Video-Freigabefelder; sieben Vergleichsfälle
  und die reproduzierbare Erzeugung des Vertrags bestanden.
  [#833](https://github.com/maik3531/Magnolie-Organizer/issues/833):
  Die Linux-Quellordnerprüfung meldet für ihre Testgegenstelle den
  erforderlichen WLAN-Status. Zehn Quellordner- und 20 benachbarte
  Medien-Wiederherstellungsprüfungen bestanden.
- [#832](https://github.com/maik3531/Magnolie-Organizer/issues/832):
  Eine veraltete Handbuchkopie wird nach vollständigem Bytevergleich
  mit Dateiname und kurzer Fehlermeldung abgelehnt. Drei Prüffälle sowie
  der Test der kanonischen Quelle über 170 Seiten bestanden.
- [#824](https://github.com/maik3531/Magnolie-Organizer/issues/824):
  „Alles“ zeigt und bestätigt beim Wiederherstellen das vollständige
  Ersetzen. Nach dem Abwählen gilt wieder das zuvor gewählte Verfahren
  für Teilbereiche. Zwölf Dialogprüfungen auf Linux-/Windows-Quellen
  sowie der Handbuchhinweis in 20 Sprachen und auf beiden Plattformen
  bestanden. Der native Wiederherstellungsablauf bleibt unverändert.
- [#821](https://github.com/maik3531/Magnolie-Organizer/issues/821):
  Notes begrenzt den gesamten Ordnerimport und speichert erst nach
  vollständig erfolgreicher Vorbereitung. 28 JVM-Prüfungen und die
  Handbuchprüfung in 20 Sprachen auf beiden Plattformen bestanden.
  Die Prüfung echter Android-Dokumentanbieter bleibt offen.
- [#827](https://github.com/maik3531/Magnolie-Organizer/issues/827):
  Die kanonischen Handbuchkataloge enthalten 463 Schlüssel. Neun
  bestehende Laufzeitübersetzungen wurden pro Sprachkatalog übernommen
  und drei alte Schlüssel entfernt. Neun Katalogtests und 360
  Sprach-/Plattformfälle der betroffenen Abschnitte bestanden.
  [#834](https://github.com/maik3531/Magnolie-Organizer/issues/834):
  Auch der vollständige Hosttest bestand mit 40 Notes-Navigationsfällen
  und je 170 englischen und deutschen Seiten. Der Lauf dauerte lokal
  8 Minuten 38 Sekunden; die frühere manuelle Frist von 315 Sekunden
  lag mitten in den regulären Prüfungen.
- [#828](https://github.com/maik3531/Magnolie-Organizer/issues/828):
  Die portugiesischen Desktop-Kataloge zeigen „Não“. Beide Generatoren
  und beide Statusanzeigen bestanden den Vorher-/Nachher-Vergleich.
- [#823](https://github.com/maik3531/Magnolie-Organizer/issues/823):
  Die ergänzende Wiederherstellung unterscheidet gleichlautende UIDs
  verschiedener Kalender und behält bei einem Quellenwechsel die
  eindeutige lokale Identität ohne alte Providerbindung. 97 Linux-Fälle
  und der gemeinsame Vektortest aus dem nativen Windows-Quellarchiv
  bestanden. Kalender-Synchronisation wird separat in #826 geprüft.
- [#826](https://github.com/maik3531/Magnolie-Organizer/issues/826):
  Der Kalenderabgleich ordnet gleichlautende UIDs der richtigen Quelle
  zu. Reine Adressbuchläufe erhalten nicht ausgewählte Kalender samt
  lokalen Änderungen. Alle 56 Dialogfälle auf den Linux-/Windows-Quellen
  sowie MCP-, Kontaktkonflikt- und Paritätsprüfungen bestanden.
- [#838](https://github.com/maik3531/Magnolie-Organizer/issues/838):
  Zeichenblattimport, Export, Gesamtblattrotation und Einbetten in eine
  Notiz zeigen wieder die vorgesehenen Fehlermeldungen. 16 Fehlerfälle
  in Deutsch und Englisch und beide Zeichenblatt-Integrationstests auf
  den Linux-/Windows-Webquellen bestanden. Ein erfolgreicher
  Wiederholungsimport ersetzt die alte Meldung durch den Dateinamen;
  alle vier Plattform-/Sprachfälle bestanden.
- [#837](https://github.com/maik3531/Magnolie-Organizer/issues/837):
  Der Aufgaben-CSV-Import erhält Erledigtstatus und die drei
  Prioritätsstufen einschließlich `H` und `N`. Leere und unbekannte
  Prioritäten bleiben normal. Vierzehn gemeinsame Aufgaben bestanden
  den CSV-/VTODO-Rundlauf auf Linux und nativ aus dem Windows-Quellarchiv.
  Der Linux-Import-/Export-Vertrag und die portable Windows-Regression
  zur Hauptkorrektur bestanden ebenfalls.
- [#836](https://github.com/maik3531/Magnolie-Organizer/issues/836):
  Notes bereitet Anhänge im Hintergrund vor und zeigt bei Cache-,
  Provider- oder Startfehlern die vorhandene Meldung. Fünf gezielte
  Robolectric-Fälle und 24 benachbarte Tests bestanden; die native
  Geräteabnahme gehört zum Gesamtrelease.
- [#835](https://github.com/maik3531/Magnolie-Organizer/issues/835):
  Linux und Windows planen absolute ICS-Erinnerungen einmal pro
  UTC-Auslösezeitpunkt, auch außerhalb des Serienfensters. Sekunden,
  Neustart und geschützte Projektion sind geprüft. 209 Linux-Fälle,
  der vollständige Parserlauf und vier Gruppen aus dem nativen
  Windows-Quellarchiv bestanden. Die Port-Fortsetzung steht in #839.
- [#825](https://github.com/maik3531/Magnolie-Organizer/issues/825):
  Notes erkennt verschachtelte ZIP-Inhalte beim Lesen des Eintrags und
  bricht die Importvorbereitung ab. Takeout- und Samsung-Exporte bleiben
  lesbar. Alle 30 Import-, Ordner- und Transaktionsprüfungen bestanden.
- [#822](https://github.com/maik3531/Magnolie-Organizer/issues/822):
  Beliebige JSON- und HTML-Dateien behalten beim Notes-Import Inhalt,
  Herkunft und Dateizeit. Keep-Text, Checklisten und Titelnotizen
  werden weiter erkannt. Alle 37 Importprüfungen bestanden.
- [#819](https://github.com/maik3531/Magnolie-Organizer/issues/819):
  Notes übernimmt Sekundenbruchteile und UTC-Offsets korrekt.
  Gültige lokale und numerische Altformate bleiben lesbar, ungültige
  Zeitangaben bleiben ohne Importzeitpunkt. Alle 42 Zeit- und
  Importprüfungen bestanden.
- [#818](https://github.com/maik3531/Magnolie-Organizer/issues/818):
  Automatische Sicherungen prüfen die Zielordnergrenze vor der
  Archiverzeugung. Abgewiesene Wiederholungen lassen vorhandene
  Dateien unverändert. Elf Linux-Prüfungen und der native
  Windows-DPAPI-Rundlauf aus dem Quellarchiv bestanden.
- [#817](https://github.com/maik3531/Magnolie-Organizer/issues/817):
  Der Linux-CSV-Import und der daraus erzeugte macOS-Importhelfer
  lesen UTF-16LE und UTF-16BE mit BOM auch aus ZIP-Dateien.
  Beschädigtes UTF-16 und eingebettete Nullzeichen werden abgewiesen.
  35 Linux-Prüfungen und 18 Prüfungen des Importhelfers auf Linux bestanden.
- [#820](https://github.com/maik3531/Magnolie-Organizer/issues/820):
  Linux übersetzt „Medien wiederherstellen“ und die GIF-Bestätigungen.
  Die Katalogextraktion erfasst die bedingten Regelkalendertexte.
  Alle 19 Kataloge, zehn Katalogprüfungen und 39 Oberflächenfälle bestanden.
- [#839](https://github.com/maik3531/Magnolie-Organizer/issues/839):
  Fallen absolute und reguläre Alarme desselben Eintrags aus derselben
  Quelle auf denselben UTC-Zeitpunkt, erscheint nur eine Meldung. Das Tablet erkennt
  bereits gespeicherte eindeutige Alarmgruppen und bewahrt die
  Zustellquittung beim Entfernen einer Alarmvariante. 305 JVM-, 194 Web-
  und 27 Erinnerungsfälle sind bestanden. Der API-34-Emulator bestätigte
  nach echter ICS-Dateiauswahl zwei unabhängige Hintergrundmeldungen
  mit verschlüsselten Quittungen und eine stumme vertrauliche Aufgabe.
  Auf macOS sind 374 Prüfungen
  bis zur Vordergrund-Benachrichtigungsbrücke bestanden; die Zustellung
  durch das installierte macOS-Programm bleibt Teil von #680.
- [#810](https://github.com/maik3531/Magnolie-Organizer/issues/810):
  Mac und Android-Tablet sind als Quellen übernommen. Die
  Entwicklungsbundles und Debug-APKs sind noch keine normal
  signierten Releaseartefakte. Der lokal nachgeholte Tablet-Bau
  `c9745c9e` bindet beide Debug-APKs an den exakten Quellstand;
  303 Unit- und 194 Webtests sind bestanden. Auf API 34 waren
  Start, Editor, verschlüsselte Ablage, Wiederöffnen und
  Layout erfolgreich. Die vollständige native Abnahme ist offen.
- [#811](https://github.com/maik3531/Magnolie-Organizer/issues/811):
  `c363dc01` aktualisiert den Prüfer für die Zeitzonenidentität
  der Serien-Worker-Jobs. Im quellgebundenen API-34-Lauf wurden
  17/17 fertige echte Worker-Jobs und 17 eindeutige datierte
  Vorkommen bestätigt. Zwei echte Registerwechsel bestanden.
  Die dritte Zielvorbereitung erreichte ihr Zeitlimit;
  der weitere Touch-Nachweis steht in
  [#816](https://github.com/maik3531/Magnolie-Organizer/issues/816).
- [#330](https://github.com/maik3531/Magnolie-Organizer/issues/330):
  Die Linux-Korrekturen des Einstellungsabgleichs fehlten in dem
  privaten DEB. Auf `work/330-linux-settings-on-user-deb`
  (`f1ad42a6138671a4c2a5cda70c09eac3d562a34a`) sind 30 verschlüsselte
  Linux-Prüffälle bestanden. Der anschließende Quelltest mit dem
  vorgesehenen Notes-Stand bestätigte Wiederverbindung und
  verspätete Duplikate beider Leser ohne Transfer.
  Das [Upgrade des privaten Linux-Pakets](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7216108304)
  auf Debian 13 bestand mit 15 bestätigten installierten Prüfsummen
  und regulärem Fensterschluss. Zwei [isolierte Android-Updateproben](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7216893207)
  mit exakt dieser Linux-Paketkomposition bestätigen erhaltene Kopplung
  und Rechte, erneut vereinbarte Medienwahl AUS nach dem Wiederverbinden
  und keinen Transfer. Der echte Originaltransfer bleibt offen.
  Fünf Notes-Tests für den getrennten lesenden Galerieentwurf
  bestanden. Alte Telefonreferenzen bleiben vom Neuimport getrennt.
  Rückschreiben in dieselbe Galeriezeile ist weiterhin offen.
- [#753](https://github.com/maik3531/Magnolie-Organizer/issues/753):
  Die optionale Messung ist ausschließlich im Test aktiv. Elf
  Recorderprüfungen und die automatische Bildprobe bestanden.
  Die Bildprobe benötigte 11,862 Sekunden Ereigniswartezeit bei
  unverändertem 12-Sekunden-Limit. Das ist keine Beschleunigung
  und kein Nachweis am installierten Paket.
  Die Testfixture konkurriert jetzt nicht mehr mit dem Worker um
  dessen Einstellungszugriff. Nach dieser Korrektur bestanden
  30 private Medienfälle sowie zwölf Standardprüfungen; die
  Standard-Bildprobe schloss nach 11,661 Sekunden ab.
- [#812](https://github.com/maik3531/Magnolie-Organizer/issues/812):
  Der Regelkalender-Test findet seine Vektoren und die Python-Referenz
  auch im eigenständigen Windows-Quellarchiv. Die Prüfung der 1.434
  Archiveinträge und je 9.260 Assertions aus dem Checkout und dem
  entpackten Archiv bestanden. [#813](https://github.com/maik3531/Magnolie-Organizer/issues/813)
  ist ebenfalls geprüft: Alle 19 Windows-Sprachkataloge bestehen
  im Checkout und nach Regeneration aus dem entpackten Archiv.
  Der Medien-Wiederherstellungstest [#814](https://github.com/maik3531/Magnolie-Organizer/issues/814)
  prüft den direkt sichtbaren Offline-Bereich ohne aktive Notes-Verbindung.
  Je 20 UI-Fälle und 19 Kataloge bestehen im Checkout und im Quellarchiv.
  Die vollständige Windows-Abnahme steht in #113.

## Linux-Telefonstatus und lokale Buchspeicherung – 27. November 2026

Die geprüften Issue-Patches #760 und #761 sind übernommen. Bei einem
fehlgeschlagenen Hintergrunddienst-Lesezugriff zeigt der Organizer
eine nicht verfügbare Telefonverbindung und aktualisiert sich wieder
nach erfolgreicher Antwort. Der lokale Buchcodec bildet den Nachweis
für die Medien-Aufbewahrung auch bei gültigen Dezimalzahlen.
39 fokussierte Tests und vier zusätzliche Zielordner-IPC-Fälle
bestanden. Der Auslöser des früher gemeldeten GUI-Abbruchs ließ sich
nicht bestimmen. Die installierte Speicher- und Wiederöffnungsprobe
für die Medienaufbewahrung steht in #113.

[#762](https://github.com/maik3531/Magnolie-Organizer/issues/762):
Notes berücksichtigt nach authentifizierter WLAN-Rückkehr verspätete
Inhaltsfreigaben, bevor es den einmaligen automatischen Abgleich auslöst.
Alle 135 gezielten Notes-Tests bestanden, einschließlich der Fälle für
gültige Alt-Läufe, Widerruf und ersetzte Verbindungen. Die Heimkehrprobe
mit der persönlichen Organizer-Gegenstelle wurde nicht ausgeführt.

## Windows-Testbereinigung – 27. November 2026

[#794](https://github.com/maik3531/Magnolie-Organizer/issues/794):
Auf echtem Windows war `phone.db` nach dem WLAN-Medientest noch
geöffnet. Die Fixture gibt jetzt ihre beiden eigenen SQLite-Pools
frei. Der zuvor rote Einzeltest, elf Webcam-Nachbargruppen und der
Isolationstest für unabhängige Pools bestehen nativ. Die Telefon-
und Medienlogik im Produkt bleibt unverändert.

## Mac-Integration – 27. November 2026

Der Mac-Quellstand aus `work/macos-issue-fixes-20261126` ist mit der
bereits integrierten Tablet-Serie zusammengeführt. Der native
[Mac-Lauf auf ARM64 und Intel](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45827353062)
belegt den Entwicklungsbau und App-Lebenszyklus auf macOS 15.
In der kombinierten Quellfassung bestanden die Windows-Archivprüfung
mit 1.427 Dateien, 321 Geburtstagstests, 72 Herkunftschecks für
Erinnerungskopien und 88 Setup-Feiertagsfälle. Die neue gemeinsame
Tablet-Projektion bestand 194 Web- und 46 Import-/Anhangsprüfungen
im Host-Test.
Produktionssignatur, Notarisierung und die offenen Systemanbieter- und
iPhone-Prüfungen brauchen eigene Nachweise.

## Tablet-Integration – 27. November 2026

Die Quellserie aus [PR #795](https://github.com/maik3531/Magnolie-Organizer/pull/795)
ist mit dem aktuellen Standardstand zusammengeführt. Gegenüber dem
[API-34-Lauf mit 303 Unit-Tests und Providerprüfung](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45822320243)
blieben die Tablet-Laufzeitquellen und ihre gemeinsamen Eingaben unverändert.
Die 24 Provenienztests und die Windows-Archivprüfung mit 1.406 Dateien
bestanden bei der Übernahme. Der historische Tablet-Audit bleibt im
Repository und gehört nicht in das eigenständige Windows-Quellarchiv.

Offen bleiben die in #795 aufgeführten Android-Laufzeitprüfungen und das
signierte Tablet-Release. Der geprüfte Debug-Bau ist kein Release-Paket.

## Nachprüfung und spätere stabile Übernahme – 26. November 2026

**Aktueller Quellkandidat:** `3f3ec069895dec254c53660d14e6851cb23077cd`,
Tree `176fa7f362227c92ec4d7c4bf08d09b855951ae7`, gesichert auf
`work/macos-issue-fixes-20261126`. Der erweiterte native
[Lauf #104](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45827353062)
ist auf **ARM64 und Intel vollständig erfolgreich abgeschlossen**. Er lief am
26. November von **14:15:18 bis 14:49:42 Uhr Europe/Berlin**. Spätere reine
Berichtscommits sind nicht mit diesem tatsächlich geprüften Quellcommit
gleichzusetzen.

Beide Architekturen bestehen je **26 Runtime-, 27 AirPlay- und 17 Helperfälle**,
die Host-Suite mit **34 bestandenen Fällen und einem Linux-only Skip**, vier
Debug-Swift-Kontexte sowie den zusätzlichen optimierten Release-Testkontext.
Die fünf Kontexte enthalten dieselben **501 Testnamen**; keine Fehler, je nach
Kontext 4/5/5/6/6 dokumentierte Skips. Die neue echte Swift→gebündelte
Python-Prozessprobe bestätigt **9/9 Kriterien**, der App-Lebenszyklus **7/7**.
Die unabhängige Prüfung beider tatsächlichen Pakete besteht je **65/65 Checks**.
Der [dauerhafte #104-Gesamtbeleg](magnolie-organizer-macos/verification/native-run-104.json)
sichert die zugehörigen Quell-, Log-, Paket- und Prüfsummenbindungen.

Der getrennte Windows-Lauf **#552** auf `8c860a14` ist dagegen mit **551 von
552 bestandenen Core-Testgruppen** fehlgeschlagen. Die weiterhin geöffnete
`phone.db` beim Fixture-Cleanup reproduziert #794; dafür wurde hier kein
Windows-Produktfix vorgenommen. Die Mac-Ergebnisse ersetzen diese offene
Windows-Abnahme nicht.

Die zusätzlichen gemeinsamen Hostregressionen und die vollständige
Wiederherstellung aller 24 Originalpatches sind abgeschlossen. Der
[Stabilitätsbericht](magnolie-organizer-macos/STABILITY-VERIFICATION-2026-11-26.md)
sichert Ergebnisse, Quellenhashes, Fehlversuche und Prüfgrenzen. Der
[Übernahmeplan](contracts/macos-stable-integration-2026-11-26.md)
ordnet Folgecommits, spätere gemeinsame Änderungen und stabile Freigabegates.
Die gezielte Remote-Nachprüfung um **14:16:51–14:16:58 Uhr Europe/Berlin**
bestätigt `main` auf `d4da48a5`, 0/23 Commits und einen konfliktfreien
Merge-Tree exakt gleich dem Kandidaten. Der abschließende API-Read um
**14:52:15 Uhr Europe/Berlin** bestätigt dieselbe Main-Referenz. Es wurde kein
Merge ausgeführt.

### Erhaltener Verlauf der erweiterten Nachprüfung

Die Nachprüfung hat den engen Bauprüferrest #806 bestätigt und als eigenen
Quellcommit `6599dcb2a7d337f4b248b8b172e5e18c537a2dfa` gesichert: eindeutige
macOS-Plattform-/Mindestversionsangabe für Runtime, App und optionales AirPlay.
Lokal bestehen 23 Runtimefälle mit einem zusätzlichen Darwin-only Skip und
26 AirPlayfälle. Der folgende native Lauf ergänzt genau diesen Darwin-Fall,
den tatsächlichen Swift→ImportHelper-Prozessweg und optimierte Swift-Tests.
Bis zur echten Ausführung bleiben diese neuen nativen Gates offen.

Der tatsächliche [Lauf #100](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45821167801)
auf `8c860a14f7e10904c1b3a159ae84619c2c24ba82` hat auf beiden Architekturen
einen direkten Nachbesserungsrest in #806 aufgedeckt: Der positive native
Mach-O-Test verwertete neben `minos` auch die im selben `LC_BUILD_VERSION`-
Block ausgegebene Linker-`version` als Deploymentwert. Je 24 Runtimefälle
endeten deshalb mit genau einem Fehler; der eigentliche Runtimebau und die
nachfolgenden Gates wurden nicht ausgeführt. Die Korrektur liest beim modernen
Command ausschließlich `minos`, beim ausdrücklich erlaubten Legacy-Command
ausschließlich dessen `version`. Plattform-, Mehrdeutigkeits- und
Mindestversionsgrenzen bleiben bestehen; zwei neue Regressionen bilden die
echte Apple-Ausgabestruktur ab. Lokal bestehen danach 24 Runtimefälle mit
einem zusätzlichen Darwin-only Skip und 27 AirPlayfälle. Ein neuer nativer Lauf ist für diesen
Nachbesserungsstand erforderlich. Der fehlgeschlagene #100-Beleg bleibt erhalten.

[Lauf #102](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45823313660)
prüft `625233067cd49e204786deb5706e6bc08ef85c4e`. Beide abgeschlossenen
Mac-Jobs bestätigen je **25 Runtimefälle ohne Skip**, einschließlich der
echten Mach-O-Positiv-/Fremdplattformprobe. Die erstmals nativ mitlaufende
AirPlay-Suite zeigt danach zwei Testwurzelvergleiche mit `/var` statt
`/private/var`. Dieser Callerrest gehört zu #793: Ein echter temporärer
Linux-Elternalias reproduziert beide Fehler. Nur die unmittelbar selbst erzeugte
Wurzel in `BundleCase.setUp` wird nun kanonisiert; Produktcode und SDK-/Linkgrenzen
bleiben unverändert. Danach bestehen lokal 27/27 AirPlayfälle und gezielt beide
zuvor gescheiterten Fälle unter dem echten Elternalias. Der eigentliche
Runtimebau und die weiteren nativen Gates benötigen einen neuen Folgelauf.
#102 endete auf beiden Architekturen mit genau diesem Testwurzelbefund.

[Lauf #103](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45824626525)
auf `f7957801ba99c0e65e7eaeb70f69824efcd55fd0` bestätigt auf ARM64 und Intel
je **25 Runtime- und 27 AirPlayfälle ohne Fehler oder Skip**. Der danach
gestartete tatsächliche XZ-Bau scheitert jedoch nach erfolgreichem `configure`:
Der sichere Quellenextraktor verwirft Archivzeitstempel, sodass später
entpackte, tatsächlich ältere Eingaben unnötig `am--refresh` und das fehlende
`aclocal-1.18` auslösen. Der ursprüngliche Abbruch bleibt als eigener Beleg
erhalten; CPython, Host-, Importprozess-, weitere Swift-, App- und Paketgates
wurden in #103 nicht erreicht.

Der vor Änderung angelegte neue Befund
[#808](https://github.com/maik3531/Magnolie-Organizer/issues/808) ist mit dem
echten hashgeprüften Archiv auch auf Linux reproduziert. Der enge Fix erhält
beim bisherigen exklusiven Kopieren regulärer Quelldateien deren Archiv-mtime;
Pins, Pfad-/Link-/Größengrenzen und Baubefehle bleiben unverändert. Eine echte
Make-Regression scheitert vor dem Fix und besteht danach: ältere, später im
Archiv stehende Eingaben lösen keinen Neubau aus, eine tatsächliche spätere
Änderung löst ihn weiterhin aus. Die Runtime-Suite führt lokal **26 Fälle**
aus: **25 bestanden, ein Darwin-only Skip**. Der tatsächliche produktive
XZ-Bauhelfer besteht anschließend `configure`, statischen lib-only-Bau und
private Installation; alle **655 Quelldateien** behalten Archivbytes und
Zeitstempel. Ein neuer vollständiger nativer Folgelauf ist erforderlich.

## Fortsetzung: native Mac-Läufe und konkrete Folgefixes – 26. November 2026

**Nativer Abschluss auf ARM64 und Intel:** [#97 / 45807249788](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45807249788)
ist auf genau `215d89029df02df2dce78f35412785ec9f9b36d8` erfolgreich.
Beide Architekturen bestanden Runtimebau, 21 Runtimebuildertests,
17 ImportHelper-/Pfadtests, 35 Hosttests ohne Fehler mit einem Skip und
vier Swift-Kontexte mit jeweils 501 Fällen ohne Fehler (4/5/5/6 Skips).
Auch äußere App-Signatur, tatsächlicher Start, Speichern, normales Beenden,
Wiederöffnen und Entwicklungspaketierung sind bestanden. Der vorherige
Signaturrest #802 ist damit nativ bestätigt behoben. Vollständige produktive
UI-, Monterey-, TCC-, Konto- und Geräteabnahme bleiben gesonderte offene Teile.

Die Übergabe aus dem unterbrochenen Chat wurde auf dem unveränderten Remote-Head
`97baf780fa3474eba54d03e41d0258c97ae8b1ca` wieder aufgenommen. Alle 24 Patches,
29 SHA256SUMS-Einträge, 30 publizierten Manifestdateien und 31 vollständigen
Issue-Kommentartexte wurden erneut auf Identität geprüft; keine Abweichung und
keine doppelte Veröffentlichung. Die entfernte Main-Basis ist weiterhin
`d4da48a5eadd0bda22422b924bef4ee3b4324040`.

Über die bereits angemeldete GitHub-Weboberfläche wurde der vorhandene Workflow
gezielt mit `target=macos` auf dem Arbeitszweig gestartet:
[Lauf 45786948279](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45786948279).
Dies ist ein tatsächlicher neuer nativer Lauf, kein historischer CI-Beleg.
Beide Architekturen bestätigten dieselben zwei Swift-Kompilierfehler; [#788](https://github.com/maik3531/Magnolie-Organizer/issues/788)
behebt die verdeckte `text`-Instanzmethode und die throwing Kurzschlussauswertung
mit unveränderter Import-/Konfliktsemantik. Der tatsächliche
[Folgelauf #92 / 45788423617](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45788423617)
auf `689266570cda17f463132a182c02d78ea732dfbd` hat die BetaCore-Kompilierung
und beide Zeitzonenreferenzphasen auf **ARM64 und Intel** bestanden. Vorhandene
native XCTest-Fälle bleiben erhalten; ihre spätere Ausführung wurde noch nicht
erreicht.

Beide Architekturen scheiterten anschließend im privaten Runtimebuilder an
den regulären CPython-Buildlinks; beide Logs bestätigen außerdem fehlendes
`_lzma`. [#789](https://github.com/maik3531/Magnolie-Organizer/issues/789) begrenzt
die Korrektur auf streng validierte gleichnamige Quellziele und privat statisch
gebautes liblzma aus verifiziertem XZ 5.8.4. Der ausgelieferte Runtimebaum bleibt
symlinkfrei; Modulmenge, Architektur-/Mindestversions-/Systemlink-, Signatur-
und Relokationsgates bleiben erhalten. Die XZ-Quelle und ihre begrenzte
statische Linux-Baufolge wurden tatsächlich geprüft; dies ersetzt keinen
nativen Mac-Runtime-Erfolg. Die erweiterte Runtimebuilder-Suite besteht lokal
mit **13/13 Tests**. [Mac-Lauf #93 / 45791918626](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45791918626)
hat auf genau dem veröffentlichten Fixcommit
`cc9dc29a606658b7937eb7261409564c96f93775` den Runtimebau auf **ARM64 und Intel
bestanden**: isolierter Modulabschluss einschließlich LZMA, je 704
inventarisierte Dateien und 52 Mach-O-Dateien, deklariertes Deploymentziel 12.7, nur
Systembibliotheksabhängigkeiten sowie beide originalen XZ-Lizenztexte.

Beide Jobs zeigten danach denselben nächsten Prüftreiberrest
[#793](https://github.com/maik3531/Magnolie-Organizer/issues/793): selbst erzeugte
temporäre Wurzeln laufen über den macOS-Systemalias `/var`, den die strikte
Projektion zurückweist. Die ImportHelper-Suite kam deshalb auf 0 ausgeführte
Tests; XCTest und Bundle-/App-Abnahme wurden noch nicht erreicht. Der
Callerfix kanonisiert nur unmittelbar selbst angelegte Tempwurzeln; die
allgemeine Quell-/Projektionspfadprüfung bleibt unverändert. Ein echter
Linux-Elternsymlink hat den ursprünglichen Fehler reproduziert. Danach
bestanden alle drei gezielten Dateisystemregressionen, auch mit einem
Elternalias im Tempstamm. Die vollständig betroffenen Check-/Testaufrufer
verwenden denselben engen Korrekturpfad; `safe_path` bleibt textgleich.
Der vollständige aktuelle Host-/Apple-Erfolg ist noch nativ zu prüfen.

[Mac-Lauf #94 / 45794303684](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45794303684)
hat auf `8c01f75b2ae6a9e753b9c23b0e3c65a7d7826c66` den Pfadfix auf ARM64
und Intel bestätigt: je **17 ImportHelper-/Pfadtests**, frische UI-Projektion
und **90 OR6→UI-Prüfungen** bestanden. Die folgende Hostsuite endete je mit
35 Tests, vier Fehlerergebnissen und einem Skip. Die vollständige Swift-Suite
kompilierte und führte je Lauf 498 Tests aus; wiederholt erscheinen dieselben
fünf Assertions in drei Fällen. Ein separater Kommunikations-Harnessfehler
komplettiert den Befund; noch kein App-Bundle-/Smoke-Erfolg.

[#796](https://github.com/maik3531/Magnolie-Organizer/issues/796) korrigiert die
fehlende echte Zeitzonen-Bootstrap-Ladung des Kommunikationsprüfers aus dem
Rohcheckout. Danach stimmen lokal alle 15 Payloads mit der bytegleichen
historischen Fixture überein; ausdrücklich gelieferte Projektionen müssen
ihre eigene Datei besitzen. [#797](https://github.com/maik3531/Magnolie-Organizer/issues/797)
korrigiert zwei unzutreffende Swift-Testprüfungen (Notes-Reason vs. Bodyfeld,
Character- vs. Byteentfaltung) und ersetzt den verlustbehafteten JSON-Reparse
vor der Reminder-Editorprüfung durch eine begrenzte native Wertkopie.
Originaltext, mutable-input-Isolation, Budgets und Revisionbindung bleiben
Gegenstand der gezielten nativen Regressionen. Die lokale Umgebung hat kein
Swift; der nachfolgende echte Mac-Lauf bestätigt die Änderungen.

[Mac-Lauf #95 / 45799895334](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45799895334)
prüfte exakt `3c0b4bb410a5ab514e3deae7fb665a692eb436c2`. Auf ARM64 und
Intel bestehen nun beide gesamten Hostläufe: **35 Tests, 0 Fehler, 1 Skip**
(594,947 beziehungsweise 800,281 Sekunden). Alle vier Swift-Gesamtläufe
führen je **501 Tests ohne Fehler** aus; die Kontexte haben je **4/5/5/6
Skips**. Die Wiederholungen werden nicht addiert. #796/#797 sind damit auf
beiden Architekturen nativ bestätigt, einschließlich der neuen FEFF-,
Revision-, Textkopier- und Faltungsregressionen.

Der App-Code kompiliert. Erst die äußere Appsignatur scheitert auf beiden
Rechnern am gemischten Python-Verzeichnis unter `Contents/Helpers`: ARM64
meldet `runtime.json`, Intel `LICENSE-XZ-Utils.txt` als unsignierten Code.
Der neue Folgeauftrag [#802](https://github.com/maik3531/Magnolie-Organizer/issues/802)
trennt deshalb Programm, native Plug-ins und Ressourcen in einem echten
internen Helper-Bundle. Ein begrenzter isolierter PyConfig-Launcher erhält
den statischen Python-Kern und feste interne Suchpfade. Das SDK-Inventar
entsteht außerhalb des Helpers nach dessen Signatur; die äußere App wird
zuletzt signiert. Die erweiterte Runtime-Hostsuite besteht mit 21/21 Tests;
lokale C/API-Proben und unabhängiger Quellreview sind abgeschlossen.
App-Smoke und Entwicklungspaketierung sind in #95 noch nicht erreicht.
Der tatsächliche Folgelauf #97 bestätigt den veröffentlichten Layoutfix auf
beiden Architekturen einschließlich der äußeren Appsignatur und aller sieben
App-Smoke-Kriterien. Zwei Entwicklungskandidaten mit Quellen-, Runtime-,
Build-, Signatur- und Lebenszyklusbelegen wurden erzeugt und heruntergeladen.
Die Aufbewahrung der CI-Artefakte beträgt 14 Tage; es ist keine Releasefreigabe.

Der zusätzliche Desktop-Archivblocker
[#787](https://github.com/maik3531/Magnolie-Organizer/issues/787) ist im Quellstand
eng korrigiert: Windows und die gemeinsame Linux-Quellauswahl schließen nur die
zwei konkreten publizierten Mac-Belegverzeichnisse aus. Neue reguläre Verträge,
Pflichtdateien und die Inhalts-/Pfadprüfung bleiben erhalten. Die Regression
reproduzierte vor dem Fix beide Python-Varianten; danach bestanden 7/7 Tests
und die byte-/modusgleiche Projektion aller 138 ausgewählten echten Verträge.
Der native [Windows-Folgelauf 45788221321](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45788221321)
auf dem Archivfix hat die erweiterten nativen Archivregressionen mit explizitem
Erfolgsmarker bestanden. Die folgenden CoreTests endeten mit **551/552**:
Ein separater `phone.db`-Cleanupfehler des Medienprüffalls ist im Folgeauftrag
[#794](https://github.com/maik3531/Magnolie-Organizer/issues/794) dokumentiert.
Dadurch scheiterte der Gesamtworkflow; ZIP-/Installerbau und Artefaktupload
wurden übersprungen. Der erfolgreiche Archivnachweis wird davon getrennt
ausgewiesen. Der Stand und die
Grenzen der nativen Fortsetzung stehen in
[NATIVE-VERIFICATION-2026-11-26.md](magnolie-organizer-macos/NATIVE-VERIFICATION-2026-11-26.md).

Der Nutzerauftrag bleibt die reviewbare Patch-/Issue-Übergabe für Codex.
Kein Merge nach `main`, keine Issue-Schließung und keine Releaseveröffentlichung.

## Veröffentlicht: 31 Mac-Issue-Übergaben – 26. November 2026

Der Arbeitszweig `work/macos-issue-fixes-20261126` ist auf GitHub verfügbar.
**Alle 31 zugeordneten Issue-Kommentare sind veröffentlicht und einzeln mit
identischem vollständigem Text zurückgelesen.** Die festen Beleglinks zeigen
auf den Dokumentations-/Artefaktstand `cf7b3f2bf4e8afee662a4926f32fc989d7ff7df8`.
[Alle Kommentar-URLs und Publikationsbelege](contracts/macos-issue-publication-receipts-2026-11-26.md)
sowie [Zusammenfassung und Fortsetzungs-Prompt](contracts/macos-next-chat-prompt-2026-11-26.md)
sichern die Übergabe unabhängig vom bisherigen Chat.

API-Quellcommit `8efc6834abd16f18300f3d59a1897c81758b0c34` enthält exakt den
Originaltree von `0dfeb1b30a208480eb6901e3d3148a5efeaae5ff`; die ursprünglichen
Einzelcommits sind im geprüften Git-Bundle erhalten. Die
[Wiederherstellungsanleitung](contracts/macos-issue-publication-2026-11-26/CODEX-RESTORE.md)
ordnet die unterschiedlichen Commitmetadaten und die 24 Patchdateien zu.
Nachfolgende Publikationsbelege ändern keine Produktquellen.

Die zusätzlichen [Dell-/NFC-Befunde](contracts/windows-dell-nfc-research-2026-11-26.md)
und [sechs Windows-Featurevorschläge](contracts/windows-feature-opportunities-2026-11-26.md)
sind recherchierte Entwicklungsaufträge, keine implementierte neue Authentisierung.
Die vollständige native UI-, Monterey-, TCC-, Konto- und Geräteabnahme sowie
die nachstehenden technischen Restpunkte bleiben offen; der definierte
CI-Umfang von #97 ist inzwischen bestanden. Die ursprüngliche Übergabe
änderte weder `main` noch Issue-Zustände oder veröffentlichte Pakete.

## Mac-Issue-Audit, aktuelle Importe und Apple-Abgleich – 26. November 2026

**Vollständiger Prüfzweig: `work/macos-issue-fixes-20261126`.** Der abschließend
geprüfte Codecommit ist `7c9cf20394aef73d261a77f746ebca7340826d30`; die
nachfolgenden Übergabedateien dokumentieren genau diesen Implementierungsstand.
Die Main-Basis `d4da48a5eadd0bda22422b924bef4ee3b4324040` ist enthalten und
wurde vor Auslieferung erneut unverändert bestätigt. Die bisherige komplette
Mac-Folge bis `616069f1` bleibt erhalten. Nutzerauftrag: reviewbare Patches und
Belege in den jeweiligen Issues für die spätere Codex-Prüfung und Übernahme.

Alle 128 aktuell offenen Issues wurden abschließend abgeglichen: 31 gehören
zur Mac-Übergabe (26 ursprüngliche plus #781/#783/#784/#785/#786), 97 haben einen
individuell dokumentierten Ausschlussgrund. #9/#455/#460 sind zusätzlich als
bereits geschlossene historische Fälle nachverfolgt. Maßgeblich sind:

- [Gesamtbericht mit Einzelbefunden und Patchreihenfolge](contracts/macos-issue-handoff-2026-11-26.md).
- [Maschinenlesbares vollständiges Inventar](contracts/macos-issue-inventory-2026-11-26.json).
- [Tatsächliche Prüflogs und Quellbindungen](contracts/macos-verification-2026-11-26/README.md).
- [Recherchierter Cloud-/macOS-VM-Prüfplan](magnolie-organizer-macos/CLOUD-MAC-TESTING.md).

### Inhalt der neuen Folge

#783 entfernt die Rücksetzung aktueller gemeinsamer Mac-Bauquellen auf die
veröffentlichte Desktopbasis v2.0.30. Source-Proof, Freeze und reproduzierbare
Projektion binden die konkreten Bytes. #784 korrigiert die Geräteseite auf
vorhandene Mac-Einstiege. Es wird **keine eigene Magnolie-Notes-Begleitapp**
vorausgesetzt; bestehendes KDE Connect und Apple-Programme bleiben im Umfang.

#785 stellt aktuelle ICS/VCS/LCS-, OR6/CSV-, vCard/CSV-, Claws/LDIF-, klassische
ZIP- und Müllvorschauparser bereit. Das originale `magnolie_or6.py` bleibt
bytegleich. Ein gebündelter privater CPython-Interpreter, konkreter Regional-
und Zeitzonenkontext, Byte-/Manifestbindung, native Auswahl sowie gemeinsame
Vorschau und Save-ACK bilden die neue Route. Gesamtarchiv und lokale
Programmerkennung sind präzise dokumentierte Folgearbeiten. Der unabhängig
belegte optionale zstd-Konfigurationspfad ist explizit deaktiviert.

#786 verbindet einen bewusst gebundenen manuellen Kalender-/Kontakt-/
Erinnerungs-Feldabgleich mit echten Provideradaptern, Dreiwegevergleich,
Readback, verschlüsseltem Journal und unabhängig gelesenem lokalen
Speicherabschluss. Bestehende Kopien erteilen keine Quellberechtigung.
Neuanlagenexport, Löschungen, Serien/weitere Felder, Automatik, geführte
Ungewissheits-Recovery und vollständiger Apple-Notes-Rückabgleich bleiben offen.
Die öffentlichen Apple-APIs bieten keinen von uns nachgewiesenen atomaren
Vergleich-und-Schreibabschluss gegenüber gleichzeitig ändernden Apps.

Weitere gezielte Korrekturen betreffen #771 (Zeitfenster), #778/#781
(Importfehler und Speicherbestätigung), #776 (gemeinsame Kontaktgeburtstage)
sowie Teilfixe #465/#511. #779 erhielt einen echten Regressionstest, weil der
zunächst vermutete Metadatenverlust nicht auftrat. Die Einzelbelege benennen
die jeweilige Reichweite; die verbleibenden Teile werden nicht geschlossen.

### Tatsächlich geprüft und weiter ausstehend

Der integrierte Schlusslauf bestand **35/35 Hostgruppen in 118,272 Sekunden**.
Dazu gehören die 107 neuen Sync-UI-Prüfungen in EN/DE. Separat bestanden
14 Parsergruppen mit allen 27 originalen OR6-Fixtures, 90 echte OR6→Helper→UI-
Prüfungen, sieben Runtimebuildertests und die Quellselektionssuite. Die aktuelle
UI-Abgrenzung bestand 27 Assertions, 30 originale Notizsuchfälle und 181
nicht angebundene Desktopbefehle. Die Umfänge überlappen und werden nicht addiert.
Zwei Testtreiberfehler im ersten Gesamtversuch sind mit ihrer Korrektur und dem
vollständigen erfolgreichen Wiederholungslauf im Rohprotokoll erhalten.

Diese Umgebung „Magnolie-Organizer einrichten“ ist tatsächlich Linux x86_64;
Swift/Apple-SDK, Modulrechte und `/dev/kvm` fehlen. Hier wurden kein neuer
nativer Mac-Bau und kein Apple-/KDE-Konten-/Gerätelauf ausgeführt. Die neuen
Swift-Tests, CPython-Apple-Bau-/Signatur-/Relokationsgates und echten Bundle-
Prüfungen sind vorbereitet. Geeignete echte macOS-VMs sind der vorgesehene
Prüfweg; eigener physischer Macbesitz ist nicht nötig. iCloud benötigt beim
untersuchten Apple-Silicon-Weg einen geeigneten Host und frisch erzeugten Gast
ab macOS 15. Mindestversionsabnahme 12.7, Intel und ARM bleiben getrennte Ziele.
Der recherchierte xnulinux-Weg scheitert hier bereits an Architektur und
Modulrechten. Der Workflow-Start ist konkret dokumentiert; die lokale GitHub-
CLI hatte keine Anmeldung, daher wird kein Dispatch behauptet.

Der Vorschlag ist nicht nach `main` übernommen; kein neues Paket, keine
Issue-Schließung und keine Veröffentlichung. Codex soll den vollständigen
Prüfzweig samt Abhängigkeiten lesen, die ausgewiesenen nativen Gates ausführen
und erst danach die passenden Quellpatches übernehmen.


## Mac #777: Apple-Erinnerungen als eigenständige lokale Aufgaben – 25. November 2026

**Aktueller vollständiger Arbeitszweig: `work/777-macos-reminder-copy`, Basis
`a706c57132d3646139464d7d432abe3f860514d6` aus #775.** Der Zweig enthält weiter
AirPlay #721, Kalender #770, Apple-Notes-Textkopien #772, die Einstellungs-
Korrekturen #773/#774 und Kontakte #775. Die entfernte Standardbasis wurde als
`00776ce70e155c7a607ed55a4502d6fcee5a860c` bestätigt. Gemäß Nutzerauftrag
werden überprüfbare Quellpatches im Issue und auf dem Arbeitszweig für die
spätere Codex-Übernahme bereitgestellt; kein Merge nach `main`, kein Paket
und keine Veröffentlichung.

Der parameterlose Befehl `macos_erinnerungen_importieren` ist im nativen Menü
und unter den System-Internetkonten angebunden. Der neue direkte
EventKit-Reader nutzt die bestehende serielle Store-Queue und ausdrückliche
Systemfreigabe. Auswahl von Liste/Konto und offenen oder erledigten Einträgen,
vollständige Vorschau, erneuter ausgewählter Quellenabruf und dauerhafte
Speicherquittung sind verbunden. Die älteren allgemeinen Reader/Snapshots
behalten ihre getrennten Verträge und Einschränkungen.

Bis zu 100 Einträge und 16 MiB werden als eigenständige lokale Aufgaben
vorbereitet. Titel, Klartextnotiz, Erledigtstatus, unterstützte Daten und eine
sichtbar erklärte Gruppierung in drei Prioritäten werden übernommen.
Originalwerte und tatsächlich gelesene öffentliche Felder bleiben passiver
Quellenbeleg. Unteraufgabenbeziehungen, Tags, Markierungen, Anhänge,
Zuweisungen, Rich Text und Provider-Sonderfelder werden als nicht verfügbar
gekennzeichnet; ihre Abwesenheit wird nicht erfunden. Serien und Alarme
werden sichtbar ausgeschlossen. Es gibt keine Quelländerung, keinen
Rückabgleich, keine neue Benachrichtigung und keine zusätzliche iPhone-App.

DATE und floating werden direkt als unveränderte Gregorianische
Kalenderwerte abgebildet. Eine fehlende eigene DateComponents-Zeitzone wird
weder durch Kalender-, Objekt- noch Systemzeitzone ersetzt. Die Prüfung
deckte eine zusätzliche Verankerung durch den bisherigen Kalenderdecoder
auf; der neue Civil-Pfad erhält auch floating Uhrzeiten in Sommerzeitlücken
und -überlappungen. Nur ausdrücklich gebundene Zeiten verwenden die
gepinnten Zeitzonendaten; mehrdeutige Zeiten, Subminuten und nicht
bearbeitbare Kombinationen werden sichtbar ausgeschlossen.

Quellidentitäten werden bytegenau verglichen, alle neun Listen-/Kontofelder
und ausgewählten Rohdatensätze einschließlich Ausschlüssen neu geprüft.
Das ist eine Revision gelesener Felder, kein atomarer Serverstand. EventKit
liefert für die Eintragsauswahl bereits vollständige EKReminder-Objekte;
die Metadatengrenze von 10.000 greift nach dem Callback und ist keine
Zusicherung über dessen interne Allokation. Abbruch/20-Sekunden-Frist
beenden die eigene Fortsetzung genau einmal; verspätete Ergebnisse werden
verworfen, ohne sofortigen Abbruch synchroner Systemzugriffe zu behaupten.

Die tatsächliche kanonische UI erzeugt neue lokale IDs und Zeitstempel.
Sie prüft den gesamten Aufgabenbaum auf Klonen und hängt neue Wurzelaufgaben
erst nach bestätigtem Erhalt aller Bestandsaufgaben an. Lokale Änderungen,
bekannte Kopien und Papierkorbeinträge bleiben erhalten. Vorschautoken,
fünfminütige Frist, konkretes Buch samt vollständigem Inhalt, Zeitzone,
Entwürfe, Wiederherstellungspunkt und Save-ACK sind gebunden.

Die unabhängige Prüfung reproduzierte einen Folgefehler nach dem Anhängen:
Eine Ausnahme im öffentlichen Renderer-Hook ließ die neue Kopie im Buch und
einen Speichertimer aktiv, meldete aber nur den Darstellungsfehler. Der
neue Anschluss unterscheidet jetzt bestätigtes Save-NACK von noch nicht
bestätigter Speicherung. Eine echte UI-Regression prüft Erhalt, Save-Retry
und Wiedererkennung ohne Duplikat. Der gleiche Quellpfad älterer
Kalender-/Notes-/Kontaktkopien wird getrennt in **#778** geprüft.

Der von Root ausgeführte gemeinsame Lauf bestand **7/7 Testgruppen** in
29,029 Sekunden, Node 24.22.3 / CI-JSDOM 26.1.0:

| Prüfung | Tatsächlich bestanden |
| --- | --- |
| Erinnerungskopien mit vollständigem gemeinsamem Core-Fixture und echter projizierter UI | 369 Prüfungen |
| Kontaktkopien einschließlich Geburtstag/Editor und 14 Anker-Driftprüfungen | 230 Prüfungen |
| Apple-Notes-Textkopien einschließlich Kontoentwürfen | 179 Prüfungen |
| Systemkalenderkopien einschließlich Settings-Einstieg | 307 Prüfungen |
| Allgemeiner tatsächlicher UI-Host-Vertrag | 109 Assertions |
| Bridgeinventar | Bestanden |
| Freeze-/Manipulationserkennung | Bestanden |

Danach wurde ausschließlich der deutsche native Berechtigungsfehlertext
ergänzt. Der abschließende getrennte Erinnerungs-Runner bestand auf diesen
finalen Eingaben erneut **369 Prüfungen mit unveränderter Eingabeinventur**.
Vier deutsche UI-/Vorschauprüfungen sind enthalten. Native Nutzlasten und
Transportantworten sind synthetisch. 31 neue Swift-Core-/Bridge-Testmethoden
sind vorbereitet, **hier weder kompiliert noch ausgeführt**. Tatsächlich
geprüft sind außerdem JSON-/Plist-Format, Übereinstimmung der 20 Rohfelder,
unabhängiger Identitätshash, vollständige ergänzte deutsche Meldungen und
sauberes Diff-Whitespace. Die finale Produktinventur enthält **432 Dateien**,
SHA-256 der sortierten Inventur
`39622893d7205e8485d8f47cdea8ebdefe378cb566c75a223a071a8ed2a75754`.
Kein SourceFreeze und kein dauerhaft erzeugter Bundle-Stand.

Native Swift-/EventKit-/AppKit-/TCC-/Konten- und Geräteabnahme bleibt gemäß
[SYSTEM-REMINDER-IMPORT.md](magnolie-organizer-macos/SYSTEM-REMINDER-IMPORT.md)
offen. Der gemeinsame Aufgaben-Normalizer anderer Editionen übernimmt die
neuen Herkunftsfelder nicht wie der Mac-Erhaltungsvertrag. Diese konkrete
Quellenabweichung und die gesonderte Linux-/Windows-JSON-Austauschprüfung
stehen in **#779**; kein dortiger nativer Datenverlust wird behauptet.
**#776** bleibt der separate Kontaktgeburtstagsfall. Nächster Schritt ist
die Codex-Übernahme und native Abnahme des gesicherten Gesamtzweigs sowie
die getrennte Bearbeitung der benannten Folgeprüfungen.

## Mac #775: ausgewählte Systemkontakte als lokale Kopien – 25. November 2026

**Aktueller vollständiger Arbeitszweig: `work/775-macos-contact-copy`, Basis
`f32f4daa71acea7f76fb9f58ff0f8d4794f728ab` aus #774.** Er enthält weiterhin
AirPlay #721, Kalender #770, direkte Apple-Notes-Textkopien #772 und die
Einstellungs-Guards #773/#774. Die entfernte Standardbasis wurde als
`00776ce70e155c7a607ed55a4502d6fcee5a860c` bestätigt. Gemäß Nutzerauftrag wird
der prüfbare Quellpatch im Issue und auf dem Arbeitszweig für die spätere
Codex-Übernahme bereitgestellt; kein Merge nach `main` und kein Paket/Release.

Der neue parameterlose Befehl `macos_kontakte_importieren` öffnet die native
Adressbuch-/Kontaktauswahl. Der direkte Contacts-Reader nutzt die vorhandene
serielle Store-Queue und ausdrückliche Systemfreigabe. Zunächst liest er
Kennungen/Namen, danach nur die ausgewählten nicht vereinheitlichten Kontakte.
Containerzugehörigkeit, Quellmetadaten und Berechtigung werden vor/nach dem
Detailabruf und nach der Vorschau erneut geprüft. Kein Note-Key, kein breiter
vCard-Descriptor, keine private Datenbank und keine Quellschreiboperation.

Bis zu 100 Kontakte und 16 MiB werden als bewusste lokale Kopien vorbereitet.
Standardfelder, Mehrfachwerte, Labels, Originalfotos und unterstützte Geburtstage
laufen durch die tatsächliche kanonische Normalisierung. Nur ausdrücklich
angezeigte E-Mail-Kleinschreibung ist zugelassen; andere verlustbehaftete Fälle
werden sichtbar ausgeschlossen. Zusätzliche gelesene öffentliche Felder bleiben
als gekennzeichnete Ursprungsdaten erhalten, ohne vollständige Provider-Sicherung
zu behaupten. Das entitlementgeschützte Kontakt-Notizfeld wird nicht angefordert.

Native Herkunft und unabhängige lokale IDs bleiben getrennt. Gleiche Namen,
E-Mail-Adressen oder Telefonnummern führen zu keiner Zusammenführung. Bekannte,
veränderte und im Papierkorb liegende Kopien werden nicht überschrieben oder
neu angelegt. Der Vorschlag bindet das tatsächliche Buch und dessen Inhalt,
läuft nach fünf Minuten ab, prüft Entwürfe/Restore erneut und verwendet
Wiederherstellungspunkt plus dauerhafte Speicherquittung. Fehler nach dem
Anhängen lassen die Kopien ausdrücklich ungespeichert sichtbar.

Für `birthdayPolicy: "contact-only"` bleibt das Datum direkt am Kontakt; 14 enge
Mac-Projektionsanker verhindern automatische Jahrestage/namensgleiche Zuordnung
und bewahren die Semantik im Editor, beim Laden, im Druck-/ODS-Fallback und bei
MCP-`birth_date`. Jahrfreier 29.02. und ein ausdrücklich vorhandenes Jahr 1604
bleiben erhalten. Die unabhängige Durchsicht fand eine Lücke bei ungültigen
Texteingaben im neuen Geburtstagsfeld; sie wurde innerhalb dieses neuen
Anschlusses korrigiert. `31.02.2000` und `12.` behalten nun den gesamten Kontakt,
die Eingabe und den Editorfokus; bewusstes Leeren bleibt möglich. Gewöhnliche
Kontakte und ausdrücklich angeforderte Jahrestagsmutationen bleiben unverändert.

Der abschließende von Root ausgeführte gemeinsame Lauf bestand **6/6
Testgruppen** in 20,627 Sekunden, Node 24.22.3 / CI-JSDOM 26.1.0:

| Prüfung | Tatsächlich bestanden |
| --- | --- |
| Kontaktkopien mit gemeinsamem vollständigem Core-Fixture, echtem Editor, Settings, MCP und ODS | 230 Prüfungen sowie Driftprüfung der 14 Geburtstagsanker |
| Apple-Notes-Textkopien einschließlich Kontoentwürfen | 179 Prüfungen |
| Systemkalenderkopien einschließlich Settings-Einstieg | 307 Prüfungen |
| Allgemeiner tatsächlicher UI-Host-Vertrag | 109 Assertions |
| Bridgeinventar mit neuer expliziter Fähigkeit | Bestanden |
| Freeze-/Manipulationserkennung | Bestanden |

Native Nutzlasten und Transportantworten sind synthetisch. Der getrennte
Kontakt-Runner bestand ebenfalls 230 Prüfungen mit unveränderter
Eingabeinventur. 25 neue Swift-Core-/Bridge-Testmethoden sind vorbereitet,
**hier weder kompiliert noch ausgeführt**. Zusätzlich tatsächlich geprüft:
JSON-/Plist-Format, Fixture-Identität, PNG-Struktur/CRC/Scanlines und sauberes
Diff-Whitespace. Finale Produktinventur: **428 Eingangsdateien**, SHA-256 der
sortierten Inventur `791b8f37633ef06cb44171bc6c42f758777f36e4a0c10eb4c0b73c652bb33968`;
kein SourceFreeze und kein dauerhaft erzeugter Bundle-Stand.

Native Swift-/Contacts-/ImageIO-/AppKit-/Konten- und Geräteabnahme bleibt gemäß
[SYSTEM-CONTACT-IMPORT.md](magnolie-organizer-macos/SYSTEM-CONTACT-IMPORT.md)
offen. Vollständige Sprachkatalog-/Paketprüfung wird nicht aus den ergänzten
und tatsächlich geprüften deutschen Mac-UI-Texten abgeleitet. Der gemeinsame
Normalizer anderer Editionen kennt die neue Geburtstagsregel noch nicht;
die konkrete Quellenabweichung und gesonderte Linux-/Windows-Austauschprüfung
stehen in **#776**. Kein dortiger nativer Datenverlust oder Alarm behauptet.
Nächster Schritt ist die Codex-Übernahme und native Abnahme des gesicherten
Gesamtzweigs; Erinnerungen behalten ihren getrennten offenen Abbildungsumfang.

## Mac #774: Kontoentwürfe beim Notes-Import erhalten – 25. November 2026

**Aktueller vollständiger Arbeitszweig: `work/774-notes-account-draft`, Basis
`fbb50c2c9146091a778fdb45608b315a67d64899` aus #773.** Dieser Zweig enthält
die direkte Apple-Notes-Textkopie #772 sowie die getrennten Korrekturen #773 und
#774, aufbauend auf Kalender #770 und AirPlay #721. Die Patches bleiben für die
spätere Codex-Übernahme bereitgestellt; `main` und Pakete sind unverändert.

Die mit erfundenen Testdaten tatsächlich reproduzierte Lücke im neuen Notes-
Start ist geschlossen: Separate Server-/Benutzerentwürfe und eine alleinige
Kennworteingabe in sichtbaren Einstellungen blockieren den Import vor der
Navigation und erneut nach dem Save-ACK. Dialog, Werte und Buchdaten bleiben
erhalten; weder native Notes-Auswahl noch DAV-Speicherung werden gestartet.
Verborgene alte Felder nach bewusstem Schließen blockieren spätere Menüstarts
nicht. Die vorherige Reproduktion betraf nur ungespeicherte Formulareingaben,
keine bereits gespeicherten Zugangsdaten oder tatsächlichen Nutzerkonten.

Der gezielte Notes-Runner bestand mit **179 Prüfungen** und stabiler
Eingangsdatei-Inventur. Der anschließend von Root gemeinsam ausgeführte Lauf
gegen den vollständigen aktuellen Stand bestand **3/3 Testgruppen**:

| Abschließende Prüfung | Ergebnis |
| --- | --- |
| Apple-Notes-Textkopien, tatsächlicher Settings-Knopf und Kontoentwürfe | 179 Prüfungen bestanden |
| Systemkalenderkopien einschließlich Settings-Einstieg und Kontoentwürfen | 307 Prüfungen bestanden |
| Allgemeiner tatsächlicher UI-Host-Vertrag | 109 Assertions bestanden |

Node 24.22.3 / CI-JSDOM 26.1.0; native Quellnutzlasten und Transportantworten sind
synthetisch. Der zuvor abgeschlossene #772-Lauf bestand zusätzlich die
Notizdateiübernahme (23 Prüfungen), das Bridgeinventar und die Freeze-/
Manipulationserkennung. Die neue Korrektur verändert nur den Notes-Startpfad,
seine Regressionstests und Dokumentation. Finales Quellaudit: 424 Eingangsdateien,
kein Freeze oder dauerhaft erzeugter Bundle-Stand; Diff-Whitespace sauber.

18 neue Swift-Core-/Bridge-Tests aus #772 bleiben mangels Swift/Mac unkompiliert
und unausgeführt. Native Notes-Dictionary, Automation-Berechtigung, stabile
Objektreferenzen und die echten Mac-/iPhone-Daten müssen nach
`APPLE-NOTES-IMPORT.md` geprüft werden. Vollständige Sprachkatalog-/Native-Bau-
und Geräteabnahme werden durch diese Projektionsprüfungen nicht behauptet.
Nächster Schritt ist die native Übernahme-/Abnahme dieses gesamten Zweigs;
Kontakte und Erinnerungen behalten ihre getrennten offenen Abbildungsaufgaben.

## Mac #773: Kalenderimport aus den Einstellungen – 25. November 2026

**Quellpatch auf `work/773-calendar-settings-entry`, Basis
`6ffe768f382fbbca3e8f531c93f9ee197eba59a7` aus #772.** Der reproduzierte Fehler
im bestehenden Kalender-Startpfad #770 ist korrigiert: Nach Navigations-Guard
und dauerhafter Speicherquittung schließt ausschließlich der eigene
Einstellungsdialog über dessen kanonischen Pfad. Zusätzliche Modale, abgebrochene
Editorentwürfe und fehlgeschlagene Speicherung verhindern weiterhin den Start.
Der native Befehl bleibt parameterlos; die Vorschaugrenzen bleiben unverändert.

Separate DAV-/Nextcloud-Entwürfe liegen nicht im gewöhnlichen Buch-Save oder im
aktiven Organizer-Editor. Deshalb prüft der Start sichtbare Einstellungen vor
Navigation/Speicherung und erneut nach dem Save-ACK auf geänderte Kontofelder
oder eine nichtleere Kennworteingabe. Die Felder bleiben erhalten; es gibt weder
automatisches Speichern noch Verwerfen. Versteckte alte Kennwortfelder nach
einem bewussten Schließen blockieren spätere Menüstarts nicht.

Der vorhandene gezielte Kalenderprüfer bestand mit **307 Assertions**, Node
24.22.3 / CI-JSDOM 26.1.0 und stabiler Eingangsdatei-Inventur. Er führt den echten
Settings-Knopf mit korrelierter Quellenantwort und vollständigem synthetischem
Kalender-DTO bis zur Vorschau, zum Recovery-Checkpoint und zur dauerhaften
Speicherquittung aus. Zusätzliche Modale, tatsächliche Editorentwürfe,
Speicherfehler sowie URL- und alleinige Kennworteingaben vor/während des
Start-Speicherns sind geprüft. Diff-Whitespace sauber.

Keine Swift-/EventKit-/native Mac-Prüfung aus diesem JS-Nachweis abgeleitet;
keine gemeinsame Linux-/Windows-Quelldatei geändert. Kein Merge oder Paket.
Bei derselben Prüfung ist die gesonderte Kontoentwurfslücke im neuen
Notes-Start #772 konkret reproduziert worden; sie wird anschließend als
eigenständiger Patch zu #774 behoben. Die Reproduktion verwendet ausschließlich
erfundene Werte und zeigt Verlust ungespeicherter Eingaben, keine Veränderung
gespeicherter Zugangsdaten.

## Mac #772: direkte Apple-Notizen als lokale Textkopien – 25. November 2026

**Quellpatch auf `work/772-apple-notes-copy`, Basis Kalenderpatch
`2b3a7cea5093b80de1dd14bdf5afaf84231d66ad` aus #770.** Die abgerufene
Standardbasis ist `00776ce70e155c7a607ed55a4502d6fcee5a860c`. Weiterhin gilt der
Nutzerauftrag, konkrete Patches im Issue zur späteren Codex-Prüfung und Übernahme
bereitzustellen. Kein Merge nach `main`, kein installierbares Paket und kein Release.

Der neue parameterlose Befehl `macos_apple_notizen_importieren` startet die
ausdrückliche Konto-/Ordner-/Notizauswahl. Der eingebaute Reader verwendet feste
NSAppleScript-Handler, typisierte Apple-Event-Argumente und Antworten sowie eine
prozessweit serielle Hintergrundqueue. Die reguläre Automation-Zweckbeschreibung
ist ergänzt. Keine zusätzliche Anwendung, kein `osascript`, keine private
Notes-Datenbank und keine Apple-Notes-Schreib- oder Löschbefehle. Notizen vom
iPhone müssen im gewählten vorhandenen Mac-Notizkonto verfügbar sein.

Bis zu 32 ausgewählte Notizen werden als bewusste Textkopien vorbereitet;
Schutzstatus, Anhänge, Titel, Plaintext, HTML-Repräsentation, Änderungsinformation
und tatsächliche Konto-/Ordner-/Notizkennungen werden geprüft. Geschützte und
anhangshaltige Notizen liefern keine Bodies und erscheinen als Ausschlüsse.
Je Text-/HTML-Feld gelten 1 MiB; Nachweis und finale Nutzlast sind unabhängig auf
8 MiB begrenzt. Dies sind Antwort-/Verarbeitungsgrenzen, keine zugesicherte
Vorab-Allokationsgrenze innerhalb der Apple-App.

Die Vorschau zeigt die vollständigen Texte und das tatsächliche Zielnotizbuch.
Die Kopieridentität bindet bytegenau Konto und Notiz, der Ordner gehört zur
Revision. Wiederimport, geänderte Quelle und Ordnerwechsel überschreiben keine
lokale Bearbeitung; Papierkorbeinträge werden nicht neu angelegt. Nach Freigabe
wird dieselbe Auswahl erneut gelesen. Der private UI-Vorschlag bindet Buch,
Zielnotizbuch, Entwürfe einschließlich ausstehender Notizeditor-Snapshots und eine
begrenzte Gültigkeit. Nur neue kanonische Notizen werden normalisiert. Erfolg
folgt erst nach Recovery-Checkpoint und dauerhafter Speicherquittung.

Quell-HTML bleibt inaktive Herkunft und wird nicht gerendert. Leere Inhalte,
LF, Tabs, Emoji und kombinierende Zeichen bleiben in der geprüften Projektion
erhalten; CR/CRLF und sonst durch den vorhandenen Editor veränderte Texte werden
sichtbar ausgeschlossen. Formatierung, Checklisten, Tabellen, Zeichnungen und
andere Notes-Funktionen werden nicht als entsprechende Funktionen konvertiert.
Die Textkopie ist kein vollständiges Notes-Archiv oder laufender Abgleich.

| Tatsächlich geprüfter Umfang | Ergebnis |
| --- | --- |
| Neue Notes-Übernahme mit tatsächlicher kanonischer UI und synthetischen nativen Daten/Antworten | 155 Prüfungen bestanden; Node 24.22.3, CI-JSDOM 26.1.0 |
| Bestehende Notizdateiübernahme | 23 Prüfungen bestanden |
| Bestehende Kalenderübernahme | 258 Prüfungen bestanden |
| Allgemeiner UI-Host | 109 Assertions bestanden |
| Gemeinsamer abschließender Python-Lauf | 6/6 Tests bestanden, einschließlich Bridgeinventar und Freeze-/Manipulationserkennung |
| Quellaudit, JSON/Plist, Python-Syntax und Diff-Whitespace | 424 Eingangsdateien; neuer Befehl und Automation-Zweckbeschreibung vorhanden; kein Freeze oder dauerhaft erzeugter Bundle-Stand |
| Neue Swift-Kern-/Bridgeverträge | 18 XCTest-Methoden vorbereitet, nicht ausgeführt; `swift`/`swiftc` hier nicht vorhanden |
| Native Swift-/AppKit-/Notes-Dictionary-/Automation-Ausführung und echte Mac-/iPhone-Konten | Nicht durchgeführt |

Native Restmatrix und Quellen: `Magnolie-Organizer-macOS-Beta/APPLE-NOTES-IMPORT.md`.
Die genaue Dictionary und Rückgabetypen, stabile zurückgelieferte Objektreferenzen,
Zugriff/Entzug, gesperrte/komplexe Notizen, Laufzeit und Abbruch sowie dauerhafte
Wiederöffnung müssen auf macOS 12.7 und einem aktuellen unterstützten macOS für
Intel/Apple Silicon geprüft werden. Ein Apple-Event-Timeout oder Task-Abbruch
behauptet keine harte Beendigung der Zielanwendung. Native Ergebnisse nach
Abbruch/Dokumentwechsel werden verworfen; blockierte Aufrufe erzeugen keine Queue
weiterer Importe. Die vollständige Sprachkatalogprüfung bleibt mangels `msgfmt`
offen. JavaScript-Prüfungen sind keine native Freigabe.

Separater bestätigter Befund #773: Der ältere Kalender-Importknopf in den
Einstellungen lässt den Einstellungsmodal offen und blockiert damit die spätere
Vorschau. Reproduziert über den echten projizierten Knopf mit synthetischem
Transport. Der neue Notes-Einstieg schließt ausschließlich diesen eigenen
Einstellungsdialog nach dem bestehenden Speicher-Guard; andere Modale bleiben
geschützt. Die entsprechende Kalenderkorrektur wird getrennt bearbeitet.
Keine gemeinsame Linux-/Windows-Quelldatei geändert oder dortige Behebung behauptet.

## Mac #770: Systemkalender als lokale Termin-Kopien – 25. November 2026

**Quellpatch auf `work/770-macos-calendar-import`, aufbauend auf dem gesicherten
AirPlay-Commit `25c5a849a89d8846b211ff98922a708dcc7e127d` aus #721.** Die erneut
abgerufene Standardbasis bleibt `00776ce70e155c7a607ed55a4502d6fcee5a860c`.
Nutzerauftrag: ohne eigene iPhone-App weiterentwickeln; Patches im Issue zur
späteren Codex-Übernahme bereitstellen. Kein Merge nach `main`, kein Paketbau
oder Release aus diesem Schritt.

Der neue parameterlose Mac-Befehl `macos_kalender_importieren` öffnet einen
nativen EventKit-Kalender-/Datumsdialog. Nach ausdrücklich angeforderter
Systemfreigabe werden höchstens 366 Tage, 10.000 Datensätze und 16 MiB gelesen
und geprüft. Einfache Einzeltermine werden über den bestehenden kanonischen
ICS-Codec vorbereitet. Präzise UTC-Zeiten einschließlich Sekunden und Folds
sowie DATE-/Ganztagsgrenzen bleiben erhalten. Serien, Alarme, Teilnehmer,
Geburtstagsquellen und sonst nicht unverändert abbildbare Termine erscheinen
mit Gründen als Ausschlüsse.

Die Vorschau unterscheidet neue, bereits übernommene, an der Quelle geänderte
und ausgeschlossene Termine. Herkunft bindet tatsächlichen Kalender,
Ereigniskennung und Elternkonto; gleiche Titel sind keine Dublettenidentität.
Vorhandene Kopien und lokale Bearbeitungen werden nicht überschrieben,
Papierkorbeinträge nicht neu angelegt. Nach Bestätigung wird die Quelle erneut
gelesen. Der private UI-Vorschlag prüft Buchinhalt, Generation/Zeitzone,
Sperre/Restore und auch zwischenzeitlich geöffnete Editorentwürfe vor und nach
dem bestehenden Recovery-Checkpoint. Erfolg erst nach dauerhafter Speicherquittung;
gescheiterte Abschlussspeicherung bleibt ausdrücklich ungespeichert sichtbar.

Gezielte Mac-Projektion in Normalisierung, Termin-Editor und Erinnerungsprüfung
verhindert erfundene Standardalarme bei den neuen Kopien. Bewusst im Editor
gesetzte Standardalarme oder einzelne lokale VALARMs bleiben nutzbar. Der
native bestätigte/vorläufige Status folgt dem vorhandenen editierbaren
`vorlaeufig`-Vertrag; sein ursprünglicher EventKit-Wert bleibt in der Herkunft.
Keine widersprüchliche zusätzliche rohe STATUS-Zeile.

| Tatsächlich geprüfter Umfang | Ergebnis |
| --- | --- |
| Neue Übernahme mit echter projizierter UI, vollständigen synthetischen DTOs, echtem Editor/Kalender/Erinnerungsplan und synthetischem nativen Speichertransport | 258 Assertions bestanden; Node 24.22.3, CI-JSDOM 26.1.0 |
| Bestehender allgemeiner UI-Host-Vertrag | 109 Assertions bestanden; gleiche CI-JSDOM-Version |
| Zusammengehöriger abschließender Python-Lauf | 5/5 Tests bestanden: neuer Import, vorhandener UI-Host, Bridgeinventar, Alarmadapter-/Ankerabweichung, Freeze-/Manipulationserkennung |
| Eingangsdateien im gezielten Importprüfer | Unverändert im abschließenden Lauf; zwischenzeitliche Änderungen werden ausdrücklich zurückgewiesen |
| Statisches Quellaudit | 420 Eingangsdateien; neuer Befehl inventarisiert; kein Freeze und kein dauerhaft erzeugter Bundle-Stand |
| Swift-Kern/SDK-Verträge | 16 XCTest-Fälle angelegt; nicht ausgeführt, `swift`/`swiftc` hier nicht vorhanden |
| Python-Syntax, JSON-Ressource und Diff-Whitespace | Geprüft |
| Native AppKit-/EventKit-/WKWebView-Ausführung, echte Mac-/iPhone-Konten und Geräte | Nicht durchgeführt |

Ein erster zusätzlicher allgemeiner UI-Lauf mit JSDOM 31.0.1 vermisste den
Capability-Block. Der unveränderte Test bestand anschließend sowohl gegen den
Vorgängerstand als auch gegen den aktuellen Stand mit 31.0.1 und mit der
CI-Vorgabe 26.1.0. Kein reproduzierter Produktfehler oder belegter genereller
JSDOM-31-Fehler; keine Testbedingung abgeschwächt. Die vollständige frühere
Sprachkatalogprüfung bleibt mangels `msgfmt`/erzeugter Kataloge unbestätigt und
wird nicht aus den gezielten englischen UI-Prüfungen abgeleitet.

Details, Bedienung, Grenzen, wiederholbarer Prüfbefehl und native Restmatrix:
`Magnolie-Organizer-macOS-Beta/SYSTEM-CALENDAR-IMPORT.md`.
`systemAccountSyncImplemented` bleibt false. Keine automatische Aktualisierung,
Rückschreibung oder Löschung in Apple-Konten. JSON-Sicherungen erhalten die
Herkunftserweiterungen; der strenge ICS-Export solcher Kopien bleibt bis zu einer
vollständigen Herkunftsabbildung gesperrt. Erinnerungen, Kontakte und Apple
Notes sind weiterhin eigene offene Anschlussaufgaben ohne neue iPhone-App.

Separater statischer Befund #771: Der ältere allgemeine EventKit-Leseguard
erlaubt 1464 Tage, während Apple Fenster über vier Jahre verkürzt. Die neue
Übernahme bleibt bereits vor dem nativen Read unter dieser Grenze (366 Tage).
Keine native Reproduktion oder Datenverlustbehauptung; kein nachgewiesener
Linux-/Windows-Fehler. Gemeinsame kanonische Produktdateien wurden hier nicht
verändert. Als Nächstes native Kompilierung und tatsächliche Kalender-/Rechte-/
Abbruch-/Speicher-/Wiederöffnungsfälle auf beiden Mac-Architekturen abnehmen;
danach den getrennten Aufgaben-/Kontakt-/Notizenanschluss fortsetzen.

## Mac #721: eingebauter iPhone-AirPlay-Empfänger – 25. November 2026

**Prüfbarer Quellpatch auf `work/721-macos-airplay`, Basis
`00776ce70e155c7a607ed55a4502d6fcee5a860c`; Übernahme und native Abnahme offen.**
Der Nutzer möchte Patches im Issue zur späteren Prüfung/Übernahme mit Codex.
Dieser Anschluss wird deshalb als benannter Arbeitszweig bereitgestellt.

UxPlay 1.73.7 ist mit Versions-/Quellenhashes und erhaltenen Lizenzen direkt
unter `Magnolie-Organizer-macOS-Beta/Receiver` enthalten. Der native Mac-Host
bietet Start/Stop/PIN, verarbeitet ausschließlich feste lokale Statusereignisse
und besitzt seinen eigenen Empfängerprozess. Das iPhone benötigt nur seine
vorhandene Bildschirmsynchronisierung. Der zusätzliche Bundlebau nimmt ein
ausdrücklich vorbereitetes SDK, baut den Helfer und liefert GStreamer/OpenSSL 3/
libplist samt Bibliothekskette, Quellen und Lizenzhinweisen innerhalb der App.
Eine Installation zusätzlicher Empfängerprogramme beim Anwender entfällt in
einem erfolgreich so gebauten Paket. Noch kein solches natives Paket erstellt.

| Prüfung dieses Patches | Ergebnis |
| --- | --- |
| Echter portabler C++-IPC-/Registrierungscode, `-Wall -Wextra -Werror` | 11 Tests bestanden |
| Synthetische Paket-/Bibliotheks-/Relocation-/Quellenfälle | 25 Tests bestanden |
| Versionierter Upstream-Abgleich | 76 vendorte Dateien geprüft; lokaler Delta-Patch gegen sauberen v1.73.7-Stand anwendbar |
| Bestehende Host-Prüfungen für Identität, Freeze-/Manipulationserkennung und Ablehnung falscher Linux-Bauzusage | 3 Tests bestanden |
| Bestehender vollständiger UI-Projektionstest | Fehlgeschlagen an fehlender Bauvoraussetzung: 0 statt 19 erzeugte Sprachkataloge; `msgfmt` in dieser Umgebung nicht vorhanden |
| Neuer portabler Swift-Vertrag, Decoder, Bundlepfade und private Ablage | 27 XCTest-Fälle vorbereitet; nicht ausgeführt, keine vorhandene Swift-Toolchain |
| Native Swift/AppKit-/GStreamer-Kompilierung, Codesign, echter Mac/iPhone-Lauf | Nicht ausgeführt |

Die Katalogvorbereitung bleibt der bestehende `po_zu_js.py`-/`msgfmt`-Weg.
Es wurden weder Tests abgeschwächt noch Ersatzkataloge erzeugt, um die fehlende
Voraussetzung zu verdecken. Die oben genannten gezielten AirPlay-Prüfungen
belegen keinen vollständigen Mac-Build. Der UI-Audit liest die neuen Quellen;
Produkt- und Gerätefreigabe bleiben getrennt.

Der ergänzende Nutzerauftrag zu Notizen, Terminen und weiteren iPhone-Funktionen
ist in `IPHONE-INTEROPERABILITY.md` gegen Apple-Primärquellen und vorhandenen
Magnolie-Code geprüft: Kalender/Erinnerungen über EventKit, Kontakte über
Contacts und gemeinsame Konten, Notizen über bestehenden Dateiimport oder einen
noch zu entwickelnden AppleScript-Connector am Mac. Eine eigene iPhone-App ist
dafür keine Voraussetzung. AirPlay liefert keinen Datensatzabgleich; der
bestehende Status `systemAccountSyncImplemented: false` bleibt zutreffend.

Nächster Schritt: Patch mit Codex übernehmen, die vorhandene Katalogvorbereitung
ausführen und native Swift-/Bundle-/iPhone-Abnahme für Intel und Apple Silicon
nach `AIRPLAY.md` durchführen. Keine Release-Veröffentlichung erfolgt.

`main` ist die Standardquelle. Dieser Eintrag trennt den verifizierten
Quellstand von der installierten Produktversion. Die nachfolgenden
Integrationsstände sind noch nicht Teil von `main`. Ihre Git-Zweige beim
Wechsel des Werkzeugs im autorisierten privaten Projekt-Git prüfen
(in der bestehenden Arbeitskopie: Remote `work-private`; in einer neuen
Arbeitskopie den vorhandenen autorisierten Remote einrichten). Ein
Arbeitsverzeichnis eines Assistenten ist keine Wiederherstellungsquelle.

Vor Änderungen `git status` lesen und fremde Änderungen im bestehenden
Arbeitsbaum stehen lassen. Die Zweige lassen sich nach
`git fetch work-private` mit
`git log -1 work-private/work/330-linux-settings` (entsprechend für Notes
oder Windows) prüfen. Erst den Pin vergleichen, dann bei Bedarf einen
eigenen Git-Arbeitsbaum auf dieser Revision anlegen.

| Aufgabe | Integrationszweig | Quellstand |
| --- | --- | --- |
| [#330](https://github.com/maik3531/Magnolie-Organizer/issues/330), Linux | `work/330-linux-settings` | `c418ddfaf5c9de1e422b03fdecb8bb9f92e72747` |
| #330, Linux – manuelle Bild-Gesamtsammlung | `work/330-linux-manual-images` | `6fcaa6cd1d058f29d6b89e5efb940b509f639a5e` |
| #330, Android Notes | `work/330-notes-settings` | `3fb976ecd45fbb6c4ad7a6f059990aa1eaa40d9e` |
| #330, Windows (nur Quelle) | `work/330-windows-media` | `7c83bdee58f2d56235032735b02952a2fc162caf` |
| [#245](https://github.com/maik3531/Magnolie-Organizer/issues/245), Linux – Spiegelung | `work/245-logind-owner` | `e1810778903a4fe534120742b93703684c1e86e6` |
| #245, Linux – privates Testpaket auf installierter Basis | `work/245-user-deb` | Paketquelle `47c84874c069c4700a42d79bc38795005e14320d`; Diagnose-Folgequelle `e61697c37cc3f16261a31a93a59adf3915667fc0` |
| #245/#763, Notes – Quellprüfung bestanden | `work/245-notes-user-draft` | `5993dbb3d289f20e2852a21cd20d28053a6ba72c` |

**Geprüft:** Linux-Oberfläche und beide Seiten des Einstellungsabgleichs in
Quell-/Loopback-Tests. Der Abgleich startet keinen Medienvorgang. Linux
gleicht gespeicherte WLAN-Einstellungen auch dann wieder ab, wenn der
Dateivorgang aufgrund eines fehlenden Zielordners oder einer nicht
unterstützten Richtung sicher gesperrt bleibt. Windows: String-/UI- und
portable Prüfungen sowie Windows-Zielkompilierung, kein nativer Medienlauf.

Die kombinierte Wiederholungsprobe ist auf den verlinkten Linux-/Notes-Pins
bestanden: Nach erneutem Verbinden blieb die Übereinkunft auf demselben
verschlüsselten Testkanal trotz unveränderter höherer Fähigkeitsrevision und
verspäteter älterer Meldung auf beiden Seiten erhalten. Kein Dateivorgang.
Das ist kein installierter WLAN- oder Gerätenachweis.

Die manuelle Bild-Gesamtsammlung kann auf dem separaten Linux-Zweig starten,
wenn das lokale Senderecht, eine ausdrücklich gewählte Bildquelle und der
kompatible, empfangsbereite Gegenpart vorliegen. Der Organizer lässt den
Start sichtbar, aber deaktiviert, solange die Voraussetzungen fehlen.
Eine passive Statusabfrage startet nichts. Oberfläche und drei
verschlüsselte Quelltests bestanden:
Abschluss mit zwei Originalen und Archiv, echter Widerruf, sowie sicheres
Anhalten vor dem Versand einer geänderten zugeordneten Handydatei. Der
Rückweg für „Nur Handybestand“ ist dadurch nicht freigegeben.

**Vorrangig [#763](https://github.com/maik3531/Magnolie-Organizer/issues/763):**
Eine zuvor aktive Telefonverbindung muss nach einem Notes-Update ohne Öffnen
der App oder manuelles Umschalten wiederkommen. AUS muss AUS bleiben. Der
Notes-Fix ist als Quellstand `fcfe26935e931df60945bb708a44223ec07f7856`
in `main` enthalten. Die drei gezielten Tests bestanden auf der Standardbasis
und separat auf `work/763-notes-integration`
(`381d2a5724c54e79bd4d8925fa4ae3bbf4d75626`). Die isolierte
Upgrade-Prüfung für AN und AUS ist vorbereitet: Sie kontrolliert den Dienst
und die authentifizierte WLAN-Verbindung noch vor dem Öffnen von Notes.
Die Messlogik ist mit zwölf Einzeltests geprüft; der alte Kandidat wird vor
dem Start abgelehnt. Das regulär signierte private Paket hat beide
Upgrade-Fälle im isolierten Android-Gast bestanden: AN verbindet
vor dem Öffnen, AUS bleibt aus; Paarung und Rechte sind erhalten.

**Danach #330:** den sicheren Rückweg für bereits zugeordnete Handydateien
getrennt nachweisen. Den allgemeinen Neuimport dafür nicht verwenden; die
ursprüngliche Galerie-ID muss erhalten bleiben. Dafür ist auf
`work/330-notes-original-hold-draft` (`86315e3b870f9779a89122a69c59f0f99fb0ac3e`)
eine **noch ungeprüfte** Sperre gegen versehentlichen Neuimport und gegen
eine Auswahl zwischen widersprüchlichen Galerie-Zuordnungen vorbereitet.
Der Entwurf kann bei neu bestätigten Originalen das Android-Volume geschützt
speichern und das wiedergefundene Original lesend gegen Revision und
Dateihash prüfen. Alte Einträge ohne Volume werden nicht umgedeutet.
Ein sicherer Rückweg mit Schutz vor gleichzeitigen Änderungen ist damit
noch nicht nachgewiesen. Native Windows- und
Geräteabnahme stehen ebenfalls aus. Kein weiteres Benutzer-Testpaket; die installierte Ausgabe
nicht aus ihrer Versionsnummer ableiten. [Webcam #503](https://github.com/maik3531/Magnolie-Organizer/issues/503),
[Spiegelung #245](https://github.com/maik3531/Magnolie-Organizer/issues/245)
und [Erweiterung #727](https://github.com/maik3531/Magnolie-Organizer/issues/727)
bleiben getrennte Abnahmen.

Bei #245 darf ein neuer Sitzungsdienst die frühere Sperrfreigabe nicht
übernehmen. 38 isolierte Tests prüfen u. a. den D-Bus-Namenswechsel,
die Entfernung der gebundenen Sitzung und den Ausschluss nichtgrafischer,
entfernter oder nicht eindeutig bekannter Sitzungen. Im KDE-/Wayland-Gast
ordnete logind weder der PID des tatsächlich installierten Organizers
noch dem Prozess an der von GTK verwendeten Wayland-Verbindung eine
Sitzung zu. Das rechtfertigt keine Startfreigabe; der native
Spiegelungslauf bleibt offen.
Der Organizer unterscheidet in der
geprüften Oberfläche eine nicht bestätigte oder gesperrte Desktopsitzung
vom fehlenden WLAN-Gegenpart. Der Start bleibt in diesem Fall gesperrt.
Der Hinweis ist in allen 19 Linux-Sprachkatalogen geprüft.
Ein zusätzlicher isolierter Test mit echtem GTK-Viewer, lokalem
Hintergrunddienst und verschlüsseltem Testgegenpart bestätigt: Ein
simuliertes logind-Sperrsignal stoppt die Ansicht auch ohne weitere
Bilder, lässt die Datenverbindung auslaufen und erhält den Telefon-Steuerkanal.
Das Sperrsignal zwischen Vorbereitung und Sendefreigabe verhindert außerdem
die Freigabe auf demselben Kanal.
Für einen späteren privat installierten Nutzertest ist ein kleiner,
isoliert geprüfter Diagnoseumfang vorbereitet. Die Paketfreigabe und
die native Geräteabnahme stehen noch aus.
Die getrennte Integration für diesen Test basiert direkt auf dem bereits
installierten Linux-Teststand. Browser-Test und 126 isolierte Quelltests
sind bestanden. Binärvergleich und In-place-Startprobe im Debian-Gast
bestätigen die vorhandenen Foto-/Video- und Kamerafunktionen in der
Paketkomposition sowie eine inaktive Spiegelung ohne Gegenstelle. Das ist
kein Beleg für eine Aufnahme oder eine echte Sperre. Das passende
signierte Notes-Paket und der gemeinsame Bildtest stehen noch aus.
Im ersten vollständigen Notes-Lauf bestanden der neue Spiegelungstest
und die drei Update-Regressionsfälle. Ein älterer Job-Test setzte die
aktuell notwendige Einstellung „AN“ in seiner Testumgebung nicht.
Nur diese Testvoraussetzung wurde danach korrigiert. Der vollständige
Folgelauf bestand alle 2.594 Fälle ohne Fehler oder Skips. Der spätere
kanonisch signierte Build bestätigt dieselben 2.594 APK-gebundenen
Testfälle und das bisherige Produktionszertifikat. Im isolierten
Upgrade-Fall AN nahm Notes den Dienst und die authentifizierte
WLAN-Verbindung vor Öffnen der App wieder auf; Paarung und Rechte
blieben erhalten. Der getrennte native AUS-Fall blieb 35 Sekunden
ohne Vordergrunddienst und ohne WLAN-Verbindung, ebenfalls bei
erhaltener Paarung und unveränderten Rechten. Das genaue Paar liegt
für den ausdrücklich gewünschten lokalen Privattest bereit.
Der eigentliche Bild- und Sperrtest durch den Nutzer steht noch aus;
kein Nutzergerät wurde automatisch verändert und kein Testpaket
öffentlich veröffentlicht.
Handy → Organizer benötigt keinen Wayland-Bildschirmmitschnitt auf Linux.
X11 wird dafür nicht pauschal ausgeschlossen; ohne verifizierten
lokalen Sperrzustand gibt es jedoch keinen Start. Die echte Erweiterung
ist eine eigene Funktion und setzt einen nachgewiesenen zusätzlichen
Ausgang voraus.

## Notes #758: genaue JVM-Verbindungsablehnung – 24. November 2026

Der Quellfix [dc1a97e](https://github.com/maik3531/Magnolie-Organizer/commit/dc1a97e51d78afa74de705857fc4c8e20c389b92)
ist in `main` enthalten. `Transport.kt` erkennt im vorhandenen Connect-Schritt
jetzt auch die beiden vollständigen Meldungen `Connection refused (connect failed)`
und `Verbindungsaufbau abgelehnt (connect failed)`. Ein vorhandenes Android-Errno
hat weiterhin Vorrang. Timeout, Reset, Teiltreffer und Fehler nach dem
Verbindungsaufbau ergeben weiterhin keine sichere Nichtannahme.

Geprüft auf der Standardbasis `832519716085cda7fcb720cc5d425999f9bddac6`
mit diesem Fix, Linux und Temurin/OpenJDK 21.0.13.1, unveränderter
Gradle-/SDK-Konfiguration und strikter Abhängigkeitsprüfung. Die Release-Unit-Tests
liefen mit `-PmagnolieFdroid=true`, ohne Produktionssignierung oder Installation.
Die folgende Tabelle dokumentiert den damaligen #758-Lauf. Der anschließende
vollständig grüne Release-Unit-Lauf steht im Abschnitt zu #764.

| Prüfung | Ergebnis |
| --- | --- |
| `Baum1ReceiptTest`, `C.UTF-8` | 12 bestanden, keine Fehler oder Skips |
| `Baum1ReceiptTest`, `de_DE.UTF-8` | 12 bestanden, keine Fehler oder Skips |
| Vollständiges `testReleaseUnitTest` nach Einrichtung des benötigten Test-Elternordners | 2.497 Tests: 2.485 bestanden, 6 fehlgeschlagen, 6 übersprungen; Gate nicht bestanden |
| Gezielter Host-Nachlauf mit vollständigen Voraussetzungen | 16 bestanden, keine Fehler oder Skips |

Der echte Loopback-Ablehnungs-/Wiederholungsfall besteht in beiden Locales und
im Vollgate: Die Sendung bleibt mit unverändertem verschlüsseltem Umschlag
erhalten und wird nach Erreichbarkeit erfolgreich zugestellt. Die ergänzten
Tests prüfen außerdem Android-Errno-Konflikte und mehrdeutige Meldungen.

Die fünf fehlgeschlagenen `PairedPublishedReadbackTest`-Fälle des Vollgates
konnten ihren Python-Testhost wegen fehlendem `pytest` nicht starten. Die sechs
übersprungenen Desktop-Screen-Interop-Fälle benötigen ihr ausdrückliches
Host-Test-Opt-in. Der getrennte Nachlauf mit `pytest` 8.3.5,
`MAGNOLIE_PYTHON`, `MAGNOLIE_DESKTOP_SCREEN_INTEROP=1` und den vorhandenen
synthetischen Linux-Gegenstellen bestand alle fünf Readback-Fälle sowie
`DesktopScreenDraftInteropTest` und alle zehn `DesktopScreenViewerTest`-Fälle.
Der No-Skip-Guard blieb unverändert. Diese Nachläufe sind eigene Prüfnachweise.

**Folgebefund: [#764](https://github.com/maik3531/Magnolie-Organizer/issues/764).**
`KontaktUiUndRessourcenTest` verlangte noch den mit #755 entfernten zusätzlichen
5-mm-Abstand. Diese unbegründete Testannahme ist mit dem unten dokumentierten
Arbeitsschritt beseitigt. Die Oberfläche wurde für #758 nicht geändert.

Die Nachweise gelten für die Standardquelle. Die oben benannte private
Notes-Integration zu #330 war hier nicht verfügbar und ist damit nicht
mitgeprüft. Native Android-/Geräte- und Paketabnahmen bleiben separat offen.

## Notes #764: unbegründete Abstandsforderung entfernt – 24. November 2026

**Die 5 mm waren keine Vorgabe des Nutzers.** Er hat diese fälschlich übernommene
Annahme ausdrücklich widerrufen. Der Quellfix
[3ac8f0a](https://github.com/maik3531/Magnolie-Organizer/commit/3ac8f0a360f6c2b79fad81d369d2d97b48ce4b3d)
entfernt deshalb ausschließlich die entsprechende Assertion aus
`KontaktUiUndRessourcenTest`. Die funktionalen Prüfungen für getrennte,
anfangs geschlossene Bereiche bleiben erhalten; eine neue numerische
Abstandsvorgabe wird nicht eingeführt. Der Produktcode bleibt der mit #755
korrigierte Stand mit normalem Schaltflächenabstand.

| Prüfung auf dem korrigierten Quellstand | Ergebnis |
| --- | --- |
| `KontaktUiUndRessourcenTest` | 4 bestanden, keine Fehler oder Skips |
| Vollständiges bestehendes `testReleaseUnitTest` | **2.497 bestanden, 0 Fehler, 0 Skips; BUILD SUCCESSFUL** |

Der vollständige Lauf enthält auch alle zwölf Wiederholungs-/Quittungstests aus
#758, alle fünf `PairedPublishedReadbackTest`-Fälle sowie die elf
Desktop-Screen-Interop-/Viewer-Fälle. Verwendet wurden die zuvor belegten
Host-Testvoraussetzungen mit `pytest` 8.3.5 und
`MAGNOLIE_DESKTOP_SCREEN_INTEROP=1`. Testfilter, Buildkonfiguration und
No-Skip-Guard sind unverändert. #764 ist damit als Testkorrektur abgeschlossen;
die oben genannten privaten Integrations- und nativen Paketabnahmen bleiben
getrennte Aufgaben.

## Presseschau #765: Veröffentlichungsabgleich – 24. November 2026

Die Presseschau und `docs/PRESSE.md` führen jetzt zusätzlich den direkt
bestätigten LicitPro-Verzeichniseintrag zu Magnolie Notes. Damit sind 17
Verzeichnis- und Listenfundstellen erfasst. Die dort genannten Prüfzeitpunkte
werden nicht als Erstveröffentlichung ausgegeben; die dokumentationsbasierte
Beschreibung zählt nicht als unabhängiger Praxistest. Der Abgleich ergab keinen
zusätzlichen Originalartikel bei den geprüften Einreichungsempfängern.

OpenAPK konnte erneut direkt gelesen werden. Die aktuellen Abrufgrenzen von
FindOpenSources, LibHunt und SilentStars sind getrennt von früheren Belegen
vermerkt. Die LinuxParty-Zusage bleibt für den 27. November angekündigt;
eine veröffentlichte Artikeladresse ist am 24. November nicht bestätigt.

Geprüft auf der Standardbasis `92677041f7cb6678c0318f6acd2ec4c457992d7b`
mit diesen Inhaltsänderungen: 20 Rechtsübersetzungen und 64 statische Ausgaben
konsistent, 562 Sprachrouting-Prüfungen bestanden, Website-Build mit 62
HTML-Seiten und Prüfung der lokalen Links erfolgreich. Es wurden ausschließlich
Website-Inhalte und diese Arbeitsstandsnotiz geändert. Die Veröffentlichung
erfolgt über den bestehenden GitHub-Pages-Ablauf aus `main`.

Nächster inhaltlicher Schritt: Bei belegter Artikeladresse den angekündigten
Beitrag anhand der Originalseite neu einordnen. Einreichungsliste und private
Recherchebelege bleiben außerhalb des öffentlichen Repositorys.

## Presseschau #768: Preisbestätigung und Abendprüfung – 24. November 2026

FindOpenSources zeigt die korrigierte Preiskennzeichnung „Free“ in allen sechs
angebotenen Sprachfassungen. Die englische Preis-FAQ ist ebenfalls angepasst;
die deutschen und niederländischen FAQ enthalten noch den alten Preistext.
Die Abgrenzung zwischen Organizer und Android Notes sowie die genauere
Lizenzangabe bleiben in #595 offen. Der direkte öffentliche Abruf war am Abend
wieder möglich; die frühere Abrufgrenze ist damit im aktuellen Eintrag ersetzt.

Unstock ist nun durch direkt gelesene Vergleichsseiten und das App-Profil
belegt. Diese Ansichten zählen gemeinsam als eine Fundstelle. Die Übersicht
nennt jetzt wie Rubrik und Markdown-Liste 17 Verzeichnis- und Listenfundstellen.
Der erneute Abgleich aller 308 Einreichungsdatensätze und ergänzender öffentlicher
Suchtreffer ergab keine zusätzliche bestätigte Veröffentlichung gegenüber dem
Vormittag. Nicht indexierte Inhalte bleiben unbestätigt; bei zwei Empfängern
lieferte nur eines der beiden Suchsysteme eine auswertbare Antwort. Für die
LinuxParty-Ankündigung vom 27. November ist weiterhin keine Artikeladresse
bestätigt; auch der aktuelle öffentliche Feed enthält keinen Magnolie-Beitrag.

Geprüft auf Standardbasis `aacbf6ee2020fb4157165d8636a515136bd1d497` mit diesen
Inhaltsänderungen: 20 Rechtsübersetzungen und 64 statische Ausgaben konsistent,
562 Sprachrouting-Prüfungen bestanden, Website-Build mit 62 HTML-Seiten und
Prüfung der lokalen Links erfolgreich; `git diff --check` ohne Befund. Die
Inhaltsänderung wird über den bestehenden GitHub-Pages-Ablauf veröffentlicht.

Nächster inhaltlicher Schritt: Belegte neue Artikeladressen ergänzen und die
noch offenen FindOpenSources-Metadaten bei einer späteren Rückmeldung prüfen.
Es wurden keine erneuten Einreichungen oder Nachrichten versendet.

## Presseschau #780: Kampagnenrückmeldungen und Quellenprüfung – 26. November 2026

Die Presseschau und `docs/PRESSE.md` berücksichtigen die neu übermittelte
Freischaltungsbestätigung von PostLaunchKit. Sie bezieht sich auf den bereits
erfassten Eintrag; Übermittlungsdatum, Prüfdatum des Portals und unbekanntes
Erstveröffentlichungsdatum bleiben getrennt. UpdateStar ist jetzt durch das
direkt gelesene öffentliche Profil belegt. Bei LiteFile bestätigen Produktseite
und Katalogübersicht dieselbe Fundstelle; die Beschreibung unterscheidet den
Windows-Organizer von der separaten Android-App.

Die heutigen Originalabrufe von AIDIR3, Freeware-base, Windows 10 Download,
ZIRULAB und OpenAPK sind datiert. FindOpenSources zeigt weiterhin sechs
„Free“-Kennzeichnungen; die deutschen und niederländischen Preis-FAQ sowie
Produktabgrenzung und Lizenzpräzisierung bleiben offen. LibHunt ist beim
Direktabruf weiterhin gesperrt, SilentStars liefert 404. Die LinuxParty-Startseite
und der aktuelle Atom-Feed enthalten am 26. November noch keinen Magnolie-Beitrag;
die Zusage für den 27. November bleibt eine Ankündigung.

Der Abgleich der 319 erfassten Einreichungsvorgänge aus dem aktuellen
Kampagnenstand mit zwei Suchsystemen und zusätzlichen öffentlichen Fundstellen
ergab gegenüber dem 24. November abends keine neue bestätigte Veröffentlichung.
Die 17 Verzeichnis- und Listenfundstellen sowie die übrigen Rubrikenzahlen
bleiben unverändert. Fehlende Suchtreffer belegen kein Nichterscheinen;
unbestätigte Alias- oder Spiegeladressen werden nicht zusätzlich gezählt.

Geprüft auf Standardbasis `00776ce70e155c7a607ed55a4502d6fcee5a860c` mit diesen
Inhaltsänderungen: 20 Rechtsübersetzungen und 64 statische Ausgaben konsistent,
562 Sprachrouting-Prüfungen bestanden, Website-Build mit 62 HTML-Seiten und
Prüfung der lokalen Links erfolgreich; `git diff --check` ohne Befund. Die
Veröffentlichung erfolgt über den bestehenden GitHub-Pages-Ablauf aus `main`.

Nächster inhaltlicher Schritt: Eine belegte Artikeladresse zur angekündigten
Veröffentlichung prüfen und danach neu einordnen. Die privaten Kampagnenbelege
bleiben außerhalb des Repositorys. Es wurden keine Nachrichten oder neuen
Einreichungen versendet; #595 bleibt für ausstehende Portalangaben offen.

## Eigenständiger Android-Tablet-Organizer – 26. November 2026

Nutzerauftrag: alle Tablet-Issues gegen den tatsächlichen Quell-/Prüfstand
abgleichen, die aktuelle gemeinsame Oberfläche tabletgerecht verwenden und
Kontakte/Kalender direkt über Android anbinden. Magnolie Notes und KDE Connect
sind keine Voraussetzung; lokale Organizer-Notizen bleiben Bestandteil der App.
Die präzisierte Plattformabgrenzung steht auch in `AGENTS.md` und der Tablet-README.

**Einstieg für die spätere Übernahme:**
[Übergabe, Aktualisierung und vollständige Prüfreihenfolge](pruefnachweise/android-tablet-followup-2026-11-26/handover/README.md).
Festgehaltene Dokumentations-/Nachweisbasis ist `8d5dc47fecf77b7ebc2db0e5cbb7cb4754005b29`;
der tatsächlich in CI #101 gebaute und mit Android-Providern geprüfte Head bleibt
`7a7d90b04796cf338b98f0fdbb87e8da1c967043`. Die Übergabe ergänzt diese Basis als
Folgepatch 13. Der [vollständige Patchindex](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7188858114)
bindet die ersten fünf Patches, alle Folgepatches und den jeweils aktuellen
Remote-Head. Die Anleitung enthält das Vorgehen bei späteren Änderungen in
`main`, die vorhandenen Workflowtargets und die offenen nativen Freigabepunkte.
Die frische Integritätsprüfung bestätigt die bisherigen 232 Belegdateien,
462 CI-Inputs und 83 bytegleichen Laufzeitoutputs; sie ist kein neuer Funktionstest.

Arbeitsbasis ist `d4da48a5eadd0bda22422b924bef4ee3b4324040`; Änderungen werden im
Prüfzweig `work/android-tablet-20261126` mit vollständigen Issue-Patches zur
späteren Prüfung/Übernahme bereitgestellt. Keine Freigabe eines neuen APK-Pakets
oder Release erfolgt aus diesem Quellnachweis. Der vollständige Audit mit
26 maßgeblichen Issues steht in `contracts/android-tablet-audit-2026-11-26.md`.
Die Fortsetzung baut auf PR-Head `29acde7e3df2b8bcaaab0cc19b3377b8dbf4bd14`
auf und ergänzt denselben Draft-PR #795. Der Folgeaudit in
`contracts/android-tablet-followup-2026-11-26.md` erfasst vier weitere
reproduzierte Fehler (#798–#801). Zwei tatsächliche CI-Prüfcodebefunde
(#804/#805) und der spätere native Serienfixture-Befund #807 ergänzen die
Zuordnung auf 33 Issues. CI #101 belegt inzwischen den vollständigen APK-Gate
und die begrenzte API34-Providerstufe auf dem oben genannten Testhead. Die
vollständige native Bedien-/Geräteabnahme und Produktionsfreigabe bleiben offen.

- #790: Der Tablet-CI-Bau verwendet den aktuellen gemeinsamen Checkout. Das alte
  `v2.0.30` bleibt nur unabhängige Codec-Referenz. Git-/Datei-/Projektions- und
  geprüfte APK-Hashes werden gebunden; JDK21/Gradle9.6/AGP9.5.1 mit integriertem
  Kotlin2.4.21 und compileSdk37.2 sind angeglichen. TargetSDK35 und minSDK26 bleiben.
  Das neue manuelle Workflowziel `tablet-build-only` nutzt denselben vollständigen
  APK-Gate mit allen Ressourcen-/Koordinationsgrenzen. Es überspringt ausschließlich
  Runtimeimage, KVM, Emulator und native Prüfschritte. Job, Artefaktname und
  Metadaten kennzeichnen den reinen Bau; es entsteht keine native Abnahme.
- #791: explizite native Kontakt- und Kalenderkopien mit Quellenwahl,
  Berechtigungsprüfung, Abbruch/Fristen und Session-/Revisionsbindung. Nur neue
  Identitäten ergänzen; vorhandene Datensätze bleiben erhalten. Die gemeinsame
  Normalisierung schützt Kontaktgeburtstage und wiederholtes Öffnen. Termine
  werden für 1–366 Kalendertage als Instanzen übernommen; keine laufende
  Synchronisierung oder Provider-Schreibrechte. Erfolg erst nach Save-ACK.
  #799/#800 ergänzen Schema 2 für Kopierantwort und Herkunft: Kontakte verwenden
  Provider-Source-/Backup-ID beziehungsweise einen gerätegebundenen Raw-ID-Fallback
  mit zusätzlicher Zeilenbindung. Einzelterminidentität hängt nicht von bearbeiteten
  Zeiten ab; Serieninstanzen behalten ihren ursprünglichen Slot einschließlich
  verschobener Ausnahmen. Alte experimentelle Herkunft oder Identitätskonflikte
  werden abgelehnt, nicht geraten oder pauschal bereinigt. Keine allgemeine
  Identitätsgarantie über Provider-Resets und Gerätewechsel hinweg.
- #792: Buchaufteilung nach Fensterbreite, mindestens 48 CSS-Pixel große
  Aktionsziele, kompakte Register und erreichbare, begrenzte Dialoge. Bestehende
  Darstellung sowie Scroll-, RTL- und reduzierte Bewegungsoptionen bleiben.
  #798 erhält den Fokus bei asynchronem Neuaufbau des Quellenbereichs nur, wenn er
  zuvor darin lag. Abbruch, Abschluss und Freigabe besitzen erreichbare Folgeziele;
  andere Controls/Editoren werden nicht zurückfokussiert. Importtexte sind für
  dieselben 20 Sprachkataloge vorhanden; sprachliche Gesamtabnahme nicht behauptet.
- #682: gespeicherte HTTPS-Kalenderanhänge werden nach dem bestehenden
  Speicherschutz direkt an Android übergeben; kein Notes-/KDE-Umweg. Die native
  Richtlinie prüft den tatsächlichen gespeicherten Anhang und dessen Freigabe.
- #463: fehlender/fehlgeschlagener Accessibility-Nachweis wird von positiv
  erkanntem fremdem Paket/Fenster und eigenem nicht bereitem Appzustand getrennt.
  Fokus vorhanden, beide Fensterkennungen `-1` und leeres aktives Paket bedeutet
  jetzt `input-ownership-unverified`. Besitzbedingung, Flags und 420-ms-Geste sind
  unverändert. Keine Ursachenlösung für `-1`, kein Retry/Prewarm und keine
  Zulassung einer unbelegten Geste.

Erste Patchserie, jeweils an ihrem dokumentierten Stand geprüft: 194 bestehende
Tablet-Webchecks; 31 zusätzliche tatsächliche
Frontend-Integrationsfälle mit synthetischer Native-Bridge; 31 JVM-Tests der
Import-/Quellen-/Anhangsrichtlinien; alle 38 Kotlin-Produktdateien gegen echte
Android-37.2-/AndroidX-Abhängigkeiten einschließlich aapt2-Ressourcenübersetzung;
19 Provenienztests plus ein gezielter JAVA_HOME-Weitergabetest; 150/150 echte
Chromium-Layoutchecks in zehn Fenster-/Schrift-/RTL-Fällen. Derselbe Layoutrunner
fand mit dem alten CSS 40 Fehler. Der korrigierte Legacy-CSS-Test prüft die
tatsächlich geltenden vh-/dvh-Fallbacks; Mac-Prüfungen bleiben erhalten.

Gezielte Folgeprüfungen: **22 Provenienz-/Workflowvertragstests** einschließlich
Build-only-Auswahl und unveränderten bisherigen Zielen; **9 JVM-Tests mit 432
Zustandskombinationen** für die unveränderte Besitzentscheidung und neue
Ownership-Diagnose. Der zugehörige Android-Adapter ist gegen echte API 37.2
kompiliert, ohne native Laufzeitprüfung. Zusätzlich sind **46 JVM-Tests** der
Import-/Quellen-/Anhangsregeln und **167 echte Chromium-Prüfungen** des
Importformulars mit synthetischer Native-Bridge, Fokus-/Touchabläufen und
Katalogvollständigkeit belegt. #801 ergänzt die persistente Statusregion im
Dialog; der echte Identitätskonflikt erhält Live-/Speicherbuch und seine Meldung
ist nach Scrollen vollständig sichtbar und per Hitprobe unverdeckt.
**194 Webchecks, 46 Import-/Anhangsintegrationschecks und 150/150 Layoutchecks**
sind auf der gemeinsamen finalen Projektion erneut bestanden:
`7a0c31a550761badd32e07f4bdaee6b016fd158a769a64017c7525332bb70416`.
Rohbelege, Quellhashes und Reproduktion stehen in
`pruefnachweise/android-tablet-followup-2026-11-26/`. Diese Zahlen sind
spezifische Hostnachweise, kein gemeinsamer Androidlauf.

Der echte Actions-Baulauf 45806941029 auf `e7d396e` bestand Vorbereitung,
Readiness, Provenienz und die 194/46 Web-/Importchecks. Er stoppte vor Gradle,
weil der gemeinsame Desktop-Setuptest einen nicht vorhandenen generierten
Zeitzonencache erwartete. Folgepatch 8 zu #790 erzeugt den bestehenden Bootstrap
für diesen Test im Speicher; 88 Cross-Desktop-Fälle in 20 Sprachen sind bestanden.
Veraltete Caches werden nicht gelesen, beschädigte normative Daten bleiben ein
harter Fehler. Neue Projektion:
`3dcf2073c46012e193900fce971a5bab91cefd5194f433bac7169e7f98917907`.
Alle 83 Laufzeitdateien sind exakt identisch zum zuvor geprüften Stand; nur der
gemeinsame Test ist als Projektionsquelle verändert. Dieser gemeinsame
Cross-Desktop-Befund ist zusätzlich in #804 mit engem Quellpatch dokumentiert.

Der folgende echte Actions-Lauf 45809316206 auf `2dd93930` bestätigt den
Setupfix im frischen Checkout: 88/20 Fälle, 194/46 Web-/Importchecks und
22 Provenienztests bestanden. Gradle kompiliert Produkt-Kotlin, Manifest und
Ressourcen; `compileDebugUnitTestKotlin` scheitert anschließend an fünf auf dem
Android-Kompilierpfad fehlenden `JSONObject.similar`-Aufrufen. Der eigene
Test-Kompilierbefund #805 wird mit einem vollständigen strukturellen Vergleich
über öffentliche JSON-APIs korrigiert. Genaue Zahlenwerte, Arrayreihenfolge,
Null-/Fehlfeld- und Typunterschiede bleiben Prüfanforderungen. Die originalen
CI-Fehlerbelege stehen in `pruefnachweise/android-tablet-followup-2026-11-26/ci-run-45809316206/`.
Dieser Lauf erzeugte kein APK und führte keine nativen Schritte aus.
Die enge Korrektur zu #805 kompiliert gegen die echten Android-37.2-APIs;
42/42 gezielte JVM-Tests sind bestanden, darunter alle betroffenen Dokument-/
Kalender-/Vaulttests sowie zwölf neue exakte Vergleichsfälle. Die vorherige
Kompilierstörung und die unveränderten 38 Produktquellen sind hashgebunden belegt.
Kein Produktcode, Manifest, Gradle-Gate oder vorhandener Test wurde dafür entfernt
oder umgangen. Rohbelege unter `pruefnachweise/android-tablet-followup-2026-11-26/issue-805/`.

Für #791 wurde zusätzlich `tablet-system-records` vorbereitet: vollständiger
APK-Bau, anschließend eine eigene API-34-/google_apis-Providerstufe mit elf
Prüfgruppen. Sie verwendet echte Kontakt-/Kalenderprovider, ausschließlich eigene
synthetische Fixtures und die tatsächlichen Produktleser. Schreibrechte gelten
nur bei Fixture-Arbeiten; jeder Produktzugriff prüft zuvor die abgelegte
Shellidentität und fehlende Schreibrechte. Zwei Kalender erlauben einen echten
Auswahlvergleich; Kontakt-Quellenisolierung wird mit der einzigen lokalen
Kontaktquelle ausdrücklich nicht behauptet. 24 Quellen-/Workflowprüfungen,
vier Owner-Verträge und die reale API-Kompilierung sind belegt; die beiden letzten
Scope-Literale wurden gesondert nachkompiliert. Diese Vorbereitungsbelege enthielten
noch keine Emulator-/Provider-Ausführung. Der anschließend tatsächlich ausgeführte
Lauf #99 wird im folgenden Absatz getrennt ausgewertet. Ein UI-/Berechtigungsdialog-,
Save-ACK- oder vollständiger nativer Abnahmenachweis folgt daraus nicht.
Die Rohbelege der Vorbereitung stehen im Unterordner `system-records/`.

Der tatsächliche Actions-Lauf #99 auf Head `92e2c645cf0a8075325874f335087412e7f79c79`
ist getrennt ausgewertet. Versuch 1 scheitert extern an Maven-Central-HTTP429.
Versuch 2 besteht den vollständigen APK-Gate und **303 JUnit-Tests aus 42 XML-Reports,
0 Fehler/Ausfälle/Skips**. Tatsächliche App-/Instrumentierungsbytes,
Kandidatenmanifest und die Projektion innerhalb der APK sind gegen die
Quellbindung geprüft. Die native Providerstufe besteht acht Fachgruppen und
Cleanup, scheitert aber an der erwarteten Zweiermenge nach einer Serienausnahme.
Ihre Ist-Anzahl fehlt im Originalreceipt; kein Duplikat wird daraus abgeleitet.
Alle 16 Produktaufrufe liefen ohne WRITE. Eigene Kontakte/Kalender vollständig
entfernt; Cancellation nach dem Fehler nicht erreicht. Belege: `ci-run-45817099578/`.

Der enge Folgefix #807 ergänzt die bereits synthetische Syncadapter-Fixture um
vollständige Master-/Ausnahmeverknüpfung, direktes Event-Rücklesen und begrenzte
Vorher-/Nachher-Slots. Alle bisherigen Anzahl-/Identitäts-/Zeitprüfungen bleiben
hart; Produktcode und Gates bleiben unverändert. Die unsyncte lokale
Serienausnahme ist ausdrücklich nicht durch diese Fixture abgenommen. Bei
Erstellung von Folgepatch 11 stand dessen native Wiederholung noch aus.

Die anschließende Wiederholung [Actions #101](https://github.com/maik3531/Magnolie-Organizer/actions/runs/45822320243)
auf Head `7a7d90b04796cf338b98f0fdbb87e8da1c967043` / Tree
`06c1a8cf6f115908dc21252682c2a358246f2cb7` besteht den vollständigen APK-Gate
und die echte API34-Providerstufe. 42 Original-JUnit-Reports bestätigen erneut
303 Tests ohne Fehler/Ausfälle/Skips. Alle elf Providergruppen einschließlich
Cleanup bestehen. Die Serien-Fixture liefert vor/nach der Ausnahme genau zwei
Instanzen: 09:00 wird bei gleicher ursprünglicher ID zu 12:00; der Folgetag
bleibt unverändert. Beide vorab abgebrochenen Abfragen wurden erreicht;
19 protokollierte Produkt-/Readbackaufrufe liefen ohne WRITE. Die zwei eigenen
RawContacts und zwei Kalender wurden vollständig entfernt. Originalbelege und
ausgeführter Artefaktprüfer stehen unter `ci-run-45822320243/`.
Der abschließende Nachtrag ändert nur Dokumentation und Nachweise; der tatsächlich
gebaute und nativ geprüfte Head bleibt ausdrücklich der oben genannte.

Offen bleiben unsynchronisierte lokale Serienausnahmen, eine zweite Kontaktquelle,
Android-Berechtigungsdialoge und Live-Widerrufe, UI-/Save-ACK, laufende Query-Cancellation,
TalkBack, IME, Stift, native Pixel-/SAF-/Restore-/Neustartmatrix und tatsächliche
HTTPS-/Clipboard-Bedienung. Historische native
Teilnachweise und heutige Reste werden im Audit getrennt geführt. Für die
unterschiedlichen Befunde in #458, #463 und #471 bleiben die jeweiligen Ursachen-
und Restprüfungen offen. Geschlossene Quell-/Native-Teilfixes werden nicht ohne
neue Regression wieder geöffnet.

## Periodenvorhersage – Integration zu #803, 27. November 2026

[Issue #803](https://github.com/maik3531/Magnolie-Organizer/issues/803)
enthält den geprüften Patch auf Basis von
`d4da48a5eadd0bda22422b924bef4ee3b4324040`. Er ist mit den
zwischenzeitlichen Mac-/Tablet-Änderungen zusammengeführt.
Die dauerhaften Dateien liegen im Artefaktzweig
`work/issue-803-period-forecast-patch` unter `patches/issue-803/`.
Es ist eine Erweiterung der bestehenden Funktion aus #79: optionales
Schätzfenster mit blassen Tropfen, getrennte gestrichelte Hinweissymbole mit
Tooltip, ausdrückliche Bestätigung einzelner tatsächlich beobachteter Tage
und Verfall unbestätigter Vorhersagen ohne erfundene Blutungseinträge.

Bekannte, selbst angegebene Gründe wie Schwangerschaft, Stillzeit,
Medikamente/hormonelle Behandlung und Wechseljahre können die Planung
pausieren. Schwangerschaft schlägt neun anpassbare Kalendermonate vor;
unbefristete Pausen sind ebenfalls möglich. Neu erfasste Blutung beendet
eine Pause erst nach separater Bestätigung als neue Periode. Danach beginnt
die Berechnung mit neuen bestätigten Anfängen. Vertrag und Handbuch erklären
diese Regeln einschließlich der medizinischen Grenzen in allen 20 Sprachen.

Geprüft: 60 unabhängige Datums-/Kontextfälle, 1.000 erzeugte Verläufe je
JavaScript-Frontend, vollständiger JS-/Python-Abgleich, 9.260 JS-Prüfaussagen,
16 Python-Testgruppen, 1.114 portable C#-Prüfaussagen einschließlich
250 erzeugter Verläufe, 60 vollständige Python-/C#-Vergleiche, 113 bestehende
Desktop-Regressionsfälle, MCP-Prüfung beider Oberflächen und zehn reale
Chromium-Szenarien. Dazu kommen die geprüften Sprachkataloge und eine
unabhängige Bedienungsprüfung. Die Prüfprotokolle nennen die genauen Grenzen.
Keine klinische Genauigkeitsprüfung, keine Abnahme installierter Windows-
oder Linux-Pakete und keine native Zustellungsprüfung von Benachrichtigungen.
Auf der zusammengeführten Quelle bestanden beide Oberflächen mit 9.260
Vorhersage-Prüfaussagen, 113 Desktop- und 321 Kontaktgeburtstagsprüfungen.
Dazu kommen 95 Python-Fälle und auf dem vorhandenen Windows-Rechner 1.114
C#-Prüfaussagen. Beide Sprachkataloge enthalten die neuen Texte aus den
beiden Patchserien. Die installierte Benachrichtigungsprüfung bleibt offen.
