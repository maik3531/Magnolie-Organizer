# Persönliche Freigaben und Original-Medienleser (#924)

Die Regression betrifft den bereits authentifizierten WLAN-Leser mit tatsächlich
ausgehandeltem `media_support.hello`. Änderungen an `personal_notes_sync`,
`personal_tasks_sync` oder `personal_deletions_sync` dürfen dessen Medienunterstützung
und eine bereits bestätigte Medienauswahl erhalten. Die vollständige neue
Freigabeliste muss trotzdem gespeichert und durch den passenden sicheren ACK
bestätigt werden. Alle übrigen Freigaben, Fähigkeiten und Identitäten bleiben
Bestandteil der bisherigen Prüfung.

## Ausführen

Im Repository-Stamm mit .NET SDK 8:

```sh
dotnet restore magnolie-organizer-windows/tests/CoreTests.csproj --locked-mode
dotnet build magnolie-organizer-windows/tests/CoreTests.csproj -c Release --no-restore -p:MagnoliePrivateMediaSettings=true
dotnet run --project magnolie-organizer-windows/tests/CoreTests.csproj -c Release --no-build -- "Media grant isolation /"
```

Der vorhandene Testläufer meldet jede Gruppe einzeln und liefert bei einer
fehlgeschlagenen oder nicht gefundenen Gruppe einen Fehlercode. Der gezielte
[CI-Ablauf](../../.github/workflows/windows-media-grants.yml) führt dieselbe Suite
unter Linux und Windows aus. Er prüft zusätzlich die vorhandenen Metadaten-ACKs,
Datei-SEND-/RECEIVE-Rechte, sicheren Dateitransport und Metadatenkommandos. Auf
Windows kommen die vorhandenen Tests für die Wiederaufnahme bereits gespeicherter
Foto- und Video-Originale bis zum Quellenabschluss hinzu. Die Belege enthalten
Commit, Betriebssystem, SDK und vollständige Ausgaben. Es werden keine
Installationspakete gebaut oder veröffentlicht.

## Was tatsächlich geprüft wird

- Alle drei persönlichen Freigaben werden einzeln aktiviert und deaktiviert.
  Die Prüfung hält den echten Empfang nach dem Speichern vor dem neuen ACK an
  und kontrolliert den bisherigen Mediennachweis. Danach werden ACK,
  Heartbeat-Barriere, genaue gespeicherte Freigaben und unveränderte lokale
  Rechte geprüft. Eine erneute Medienaushandlung wäre ein Fehler.
- Gleiche Metadaten mit höherer Revision bleiben gültig. Andere Freigaben,
  geänderte Fähigkeiten und der Widerruf von `own_device` entziehen den
  ursprünglichen Mediennachweis bereits vor der ACK-Ausgabe.
- Fehlende, zusätzliche, leere oder falsch typisierte Freigabefelder dürfen
  weder die gespeicherte Revision ändern noch bis zum abgelehnten ACK eine
  bestehende Medienberechtigung erhalten.
- Gleiche/ältere Revisionen, historische Duplikate, abgelehnte Verarbeitung und
  ein ACK ohne passende gespeicherte Freigaben erzeugen keinen neuen Nachweis.
  Späte Hello-ACKs dürfen einen verworfenen Leser nicht wiederbeleben.
- Ein gezielter Schreibfehler unterbricht den echten verschlüsselten ACK nach
  dem Speichern. Der Original-Leser muss im normalen Fehler-/Aufräumpfad enden.
  Paarungswechsel, Schlüsseltausch, Entpaarung, Deaktivierung und Restore-Sperre
  bleiben wirksam, auch wenn alte gespeicherte Daten zurückgestellt werden.

Die portablen Fälle verwenden den vorhandenen C#-Produktcode, echte Loopback-TCP-
Streams, AES-GCM-Frames und die normalen Reader-/Writer-Pfade. Die Sitzungsschlüssel
und Geräteidentitäten sind ausschließlich synthetische Testdaten; die eigentliche
Paarungsoberfläche und ein Android-Gerät gehören nicht zu diesem Test.

## Zusätzliche Windows-Prüfung

Die Windows-Gruppen legen mit dem unveränderten DPAPI-Speicherschutz eine echte
Medienauswahl an und bestätigen sie durch den vollständigen wechselseitigen
Einstellungs-/ACK-Austausch. Danach müssen derselbe eingefangene Leser-Nachweis,
die übereinstimmenden Einstellungen und deren gespeicherter Inhalt bei allen
sechs persönlichen Änderungen gültig bleiben. Ein tatsächliches Medien-`OFF`
widerruft den bisherigen Import-Nachweis. Auch der ACK-Schreibfehler wird mit
dieser zuvor bestätigten Auswahl geprüft.

Die Windows-Gruppen werden ausschließlich unter Windows registriert. Ein grüner
Linux-Lauf bestätigt deshalb weder DPAPI noch diese zusätzlichen Gruppen. Die
CI-Logs weisen die tatsächlich ausgeführte Gruppenzahl aus. Auch ein grüner
Windows-Quelltest ersetzt keine Bedienungs- oder Paketabnahme eines exakt
bezeichneten Windows-/Notes-Paares. Issue #924 bleibt bis zur dort geforderten
Paketabnahme entsprechend offen.

## Testfixture

`PhoneCameraParentTests.Fixture` besitzt einen optionalen Stream-Decorator.
Der Decorator beobachtet die ACK-Ausgabe; im Fehlerfall lässt er genau eine
Ausgabe mit `IOException` scheitern. Verschlüsselung, Sequenzen, ACK-Erzeugung, Socket-Dispose
und Reader-Abschluss bleiben im Produktcode. Akzeptierte Hello-Zustände,
Metadaten-Receipts und Medienberechtigungen werden im Test nicht gesetzt.
