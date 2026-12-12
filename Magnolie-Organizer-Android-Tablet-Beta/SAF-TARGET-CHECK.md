# Sichere SAF-Zielprüfung für Datei-WebDAV-Downloads

Refs [#973](https://github.com/maik3531/Magnolie-Organizer/issues/973).

## Zweck und Grenze

Die Downloadvorbereitung prüft den bereits freigegebenen Android-Zielordner
lesend. Sie bindet jede Beobachtung an die aktuelle DAV-Konto-/Ordnerfreigabe,
die genaue Tree-URI und das daraus abgeleitete Wurzeldokument. Ein vollständig
gelesener Treffer wird weiterhin getrennt von einer eigenen Veröffentlichung
gespeichert. Fehlt dieser Name später, bleibt der bestehende Namensschutz auch
bei einem Serverversionswechsel und nach Wiederöffnung erhalten.

Der Prüfer besitzt keine Operation zum Erstellen, Umbenennen, Ersetzen oder
Löschen und öffnet Dokumente ausschließlich mit `"r"`. Auch ein freier Name
erteilt keine Veröffentlichungsfreigabe:

| Beobachtung | Explizite Publikationssperre | Bedeutung |
| --- | --- | --- |
| `ABSENT` | `NO_REPLACE_UNPROVEN` | Der Name war in zwei vollständigen Beobachtungen frei. Eine atomare Operation auf genau diesem Endnamen ist damit nicht bewiesen. |
| `MATCHED` | `EXISTING_READ_ONLY` | Das vorhandene Dokument stimmt in tatsächlicher Länge und vollständigem SHA-256 überein. Daraus entstehen keine Eigentums-, Schreib- oder Löschrechte. |
| `CONFLICT` | `TARGET_CONFLICT` | Name, Identität, Dokumenttyp oder Bytes sind nicht eindeutig passend. Das Original bleibt zurückgehalten. |

Unverfügbare oder widersprüchliche Providerdaten liefern den begrenzten
Fehlercode `dav_original_target_unavailable`. Der vorhandene Dateidurchlauf
hält diesen Einzelfall zurück. Geht die Konto-/Ordnerfreigabe oder die native
Ordneridentität verloren, endet der Durchlauf; ein solcher Fehler wird nicht
in einen harmlosen Dateikonflikt umgewandelt. Abbruch bleibt Abbruch.

## Geprüfte Bindungen

1. **Ordner:** kanonische gespeicherte Tree-URI, tatsächlich persistierte
   READ+WRITE-Rechte für die Downloadrichtung, genau eine passende
   Verzeichniszeile und `FLAG_DIR_SUPPORTS_CREATE`. Virtuelle oder unvollständige
   Wurzeldokumente werden abgewiesen. Die Auswahl fordert keine zusätzlichen
   Berechtigungen während eines laufenden Downloads an.
2. **Abfrage:** alle Pflichtspalten müssen vor der Iteration vorhanden sein,
   auch bei einem leeren Cursor. Dokument-ID, Anzeigename und MIME-Typ müssen
   nichtleere Zeichenketten sein; Flags müssen ein nichtnegativer Integer im
   unterstützten Wertebereich sein. NULL-Flags werden nicht in den gültigen
   Wert `0` umgewandelt. Jede Rohzeile wird geprüft, auch wenn sie zu einem anderen
   Dateinamen gehört. Doppelte IDs, die Eltern-ID als Kind und mehr als 10.000
   Zeilen verwerfen den Befund.
3. **Vollständigkeit:** `EXTRA_LOADING`, `EXTRA_ERROR` und `EXTRA_INFO` werden
   vor und nach der gesamten Iteration geprüft. Ein vorhandener Loading-Wert
   muss ausdrücklich Boolean `false` sein. INFO kann unvollständige Daten
   ankündigen; lokalisierter Freitext wird nicht als Vollständigkeitsbeleg
   interpretiert. Null-Cursor, Iteratorfehler und fehlende Pflichtwerte sind
   niemals ein leerer Zielordner.
4. **Datei:** Ein Treffer muss den exakten Anzeigenamen tragen. Mehrere
   gleichnamige Einträge, auch bei unterschiedlicher Groß-/Kleinschreibung,
   blockieren. Verzeichnisse, virtuelle und unvollständige Dokumente sind keine
   Originaldateien. Die separate Dokumentabfrage muss vor und nach dem
   Readback dieselbe ID, denselben Namen, MIME-Typ und Flags liefern.
5. **Bytes und Aktualität:** Der vorhandene Rohdatenstream wird vollständig
   bis EOF gelesen und mit Länge und SHA-256 der bereits verifizierten Stage
   verglichen. Jede Provideroperation ist von einer erneuten Prüfung des
   nativen Ordners umgeben. Während des Streams bleiben Konto, Rechte und
   Abbruch pro Block geprüft. Abschließend muss auch die erneute
   vollständige Namensabfrage denselben Treffer liefern.

Die Dokument-IDs bleiben opak. Ein Schrägstrich in einer ID wird weder als
Dateisystempfad ausgewertet noch entfernt. Dokument-URIs werden ausschließlich
mit `DocumentsContract.buildDocumentUriUsingTree` und dem ausgewählten Baum
gebildet. Der native Adapter speichert beim Namensvergleich nur passende
Zeilen, obwohl er alle Rohzeilen validiert; die strengere Prüfung erzeugt
dadurch keine vollständige zusätzliche Objektliste je Original.

## Warum die Veröffentlichung gesperrt bleibt

Android erlaubt einem `DocumentsProvider`, den angeforderten Anzeigenamen bei
`createDocument` und `renameDocument` zur Vermeidung von Namenskollisionen zu
ändern. Ein gewöhnliches Create-/Write-/Rename-Flag beweist keine atomare
No-Replace-Operation. Zwei erfolgreiche Abfragen schließen eine Änderung nach
der letzten Beobachtung ebenfalls nicht aus.

Ein späterer Publisher benötigt daher eine getrennt nachgewiesene Operation
des konkreten autorisierten Providers, die genau den gewünschten Endnamen
verwendet und bereits vorhandene Dateien unverändert erhält. Exakter Name,
Dokumentidentität und unabhängiges vollständiges Rücklesen müssen anschließend
erneut geprüft werden. Der vorliegende Prüfer führt keinen Probeschreibvorgang
aus und stellt keinen solchen Providervertrag in Aussicht.

## Primärquellen

- [DocumentsProvider: createDocument und renameDocument](https://developer.android.com/reference/android/provider/DocumentsProvider)
- [DocumentsContract: Cursor-Extras und Tree-URIs](https://developer.android.com/reference/android/provider/DocumentsContract)
- [Document: Dokument-ID und Flags](https://developer.android.com/reference/android/provider/DocumentsContract.Document)

## Prüfstand

Am 12. Dezember 2026 wurden 33 echte Quell-/Testdateien mit Kotlin 2.4.21,
JRE 21 und Bytecodeziel 17 gegen das offizielle Android-SDK 37.2 kompiliert.
Der isolierte Hostlauf war erforderlich, weil in der Arbeitsumgebung kein
regulärer Gradle-/JDK-Bauplatz eingerichtet war; die Produktkonfiguration
und der bestehende Buildablauf wurden nicht geändert.

| Prüfung | Ergebnis |
| --- | --- |
| Neue Ziel-, Cursor- und Android-Spaltenmappertests | 27/27 bestanden |
| Bestehende DAV-, Konten-, Downloadstage- und Uploadkandidatentests | 77/77 bestanden |
| Separate Hostprobe mit echtem Android-API-34-`Bundle` und `MatrixCursor` | 8/8 bestanden |
| Nachträglicher Hashvergleich der geprüften Quellen | identisch |

Die 27 neuen JVM-Fälle liegen im normalen `app/src/test`-Quellensatz.
Die acht Framework-Proben liegen getrennt unter `tests/saf`, weil reguläre
SDK-Stubs keine ausführbaren `Bundle`-/`MatrixCursor`-Implementierungen
enthalten. Sie wurden gegen SDK 37.2 kompiliert und mit dem verifizierten
Framework-JAR `org.robolectric:android-all:14-robolectric-10818077` ausgeführt.
Der tatsächliche Android-Cursormapper verarbeitet dabei auch erst nach der
Iteration auftauchende Lade-/Fehler-/Informationskennzeichen.

Die gezielten Nachweise und ihre Quellhashes stehen in
[`tests/evidence/saf-target-973.json`](tests/evidence/saf-target-973.json).
Sie gelten ausschließlich für die dort aufgeführten Eingaben und Umgebungen.
Native ContentResolver-/Provider-IPC, installierte Tablet-App, atomare
Zielpublikation und automatische Downloadjobs bleiben eigene Abnahmen unter
[#973](https://github.com/maik3531/Magnolie-Organizer/issues/973).
