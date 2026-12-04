# Kontakt-Crosshost: Sender und synthetischer Peerwechsel (#900)

## Zweck und Grenze

Der Notes-Crossfall
`ContactReadTransportTest.windowsRenamesTheSameNativeGroupAcrossItsMembers`
prüft Gruppenname, native Gruppenidentität, Mitgliedschaften und Rücklesen.
Der Windows-Testhost prüft danach zusätzlich eine unbestätigte Paarung und
den Widerruf von `device_status`. In #900 war das Rücklesen bereits erfolgreich,
bevor der portable .NET-Host mit `shared_settings_peer_changed` abbrach.

`RunAsync` pumpt weiterhin ausgehende Nachrichten. Ein Ping/Pong nach dem
Rücklesen bestätigt die zuvor übertragenen Frames, verhindert aber keinen
neuen Pumpdurchlauf. Die bisherigen direkten `SavePeers`-Aufrufe konnten
zwischen der ersten Peerprüfung des Shared-Settings-Senders und dem zweiten
Bindungscheck im Speicher liegen.

`SetFixturePeerAsync` synchronisiert ausschließlich diese künstlichen
Testzustände über das vorhandene `NotePolicyGate`, das der Sender bereits
verwendet. Die Peer-/Schlüsselsperren bleiben unverändert.
Die Kontaktprüfung verlangt bei unbestätigter oder widerrufener Freigabe den
konkreten Fehler `contacts_not_granted`. Nach Wiederherstellung derselben
Bindung muss die Lesebereitschaft wieder vorhanden sein.

Der Host schreibt Phasen und den Status seines Empfangs-/Sendepumpentasks
nach stderr. Die erste stdout-Zeile bleibt ausschließlich der Loopback-Port.
Ein vorzeitig abgeschlossener Task wird vor den weiteren Phasen eingesammelt;
seine ursprüngliche Ausnahme bleibt ein Testfehler. Das abschließende Cleanup
wandelt `InvalidOperationException` nicht in einen erfolgreichen Lauf um.
Nach dem gesendeten Close wird nur das erwartete Stream-Ende akzeptiert;
andere IO-Fehler gelten nicht als regulärer Abschluss.

## Deterministische Prüfungen

Die CoreTests-Gruppen unter `Notes contact lifecycle` verwenden den echten
Store, `PumpOutboxNowAsync` und die verschlüsselte Ausgabe. Ein optionaler
`partial void`-Messpunkt liegt unmittelbar nach der vollständigen
`SharedControlsReady`-Prüfung und vor dem zweiten Speicher-Bindungscheck.
Nur `tests/PhoneContactReadLifecycleProbe.cs` implementiert ihn. Das
Produktprojekt schließt `tests/**/*.cs` aus; ohne Implementierung entfernt
der C#-Compiler Deklaration und Aufruf vollständig
([C#-Dokumentation](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/keywords/partial-method)).
Es gibt keine zusätzliche Laufzeitfunktion im Produkt und keine Wartezeit,
die eine bestimmte Threadreihenfolge lediglich wahrscheinlich machen soll.

Der frühere `SharedLocalCapabilities`-Rückruf eignet sich nicht für genau
diesen Negativbeleg: Danach prüft `PersonalSettings` den Paarungszustand erneut
und kann einen schon dort gesetzten `pending`-Zustand frühzeitig abweisen.
Der neue Messpunkt vermeidet, einen anderen Schlüsselwechsel lediglich als
Ersatz für den gemeldeten Zustandswechsel zu prüfen.

- Die ungeschützte Negativkontrolle erzwingt den ursprünglichen Wechsel auf
  `pair_commit_pending` genau in dieser Lücke. Sie erwartet den konkreten
  Bindungsfehler und keine gesendete Nutzlast. Das ist ein Diagnosebeleg für
  diesen künstlichen Ablauf, keine gewünschte Produkt-Absturzsemantik.
- Die geordnete Gegenprobe startet an derselben Stelle den Fixture-Wechsel.
  Dessen Task muss auf das vom Sender gehaltene Gate warten. Der autorisierte
  Versand wird zuerst abgeschlossen; erst danach darf der Wechsel stattfinden.
  Bei unbestätigter Bindung darf kein weiterer Settings-Versand stattfinden.
- Die Berechtigungsprüfung verlangt bei unbestätigter Paarung, geändertem
  Schlüssel und widerrufener Statusfreigabe eine lokale Ablehnung des echten
  Kontakt-Leseaufrufs ohne zusätzliche Wire-Bytes. Die ursprüngliche Bindung
  muss zuvor und nach ihrer Wiederherstellung positiv erkannt werden.

Ein gezielter Mutationstest kann das Gate ausschließlich in einer wegwerfbaren
Prüfkopie aus `SetFixturePeerAsync` entfernen. Die geordnete Gegenprobe muss
dann fehlschlagen. Produktionsquellen oder ausgelieferte Pakete werden dafür
nicht verändert.

## Gezielte Befehle

Vom Repository-Hauptverzeichnis aus, mit dem vorhandenen .NET-8-SDK:

```bash
dotnet restore magnolie-organizer-windows/tests/CoreTests.csproj --locked-mode
dotnet build magnolie-organizer-windows/tests/CoreTests.csproj -c Release --no-restore
dotnet magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll 'Notes contact lifecycle'
dotnet magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll 'Shared preference'
dotnet magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll 'Notes contact'
```

Für die bestehende Notes-Crossprüfung `MAGNOLIE_DOTNET` auf dieses `dotnet`
und `PHONE_TEST_WINDOWS_DLL` auf die gerade gebaute `CoreTests.dll` setzen;
beide Pfade müssen absolut sein. Vom Verzeichnis `magnolie-notes` aus:

```bash
./gradlew :app:testReleaseUnitTest --rerun -PmagnolieFdroid=true -PmagnolieCrossTests=true \
  --tests 'io.gitlab.maik3531.magnolienotes.telefon.ContactReadTransportTest.windowsRenamesTheSameNativeGroupAcrossItsMembers' \
  --tests 'io.gitlab.maik3531.magnolienotes.telefon.ContactReadTransportTest.pythonRecoversALostGroupTitleResultByNativeIdentity'
```

Die zweite Auswahl verwendet `MAGNOLIE_PYTHON` beziehungsweise `python3`.
`magnolieFdroid=true` nutzt die vorhandene unsignierte Release-Konfiguration;
es werden nur Unit-Tests ausgeführt. `--rerun` erzwingt einen frischen Testlauf
auch dann, wenn lediglich die externe .NET-Testgegenstelle geändert wurde.
JDK, Android-SDK und Gradle werden nach der vorhandenen Notes-Bauanleitung
bereitgestellt; fehlende Voraussetzungen sind kein bestandener Crosslauf.
Den .NET-Host neu bauen, damit der Crosslauf tatsächlich den Prüfpatch lädt.

## Linux-/Notes-Vergleich und offene Produktgrenze

Die bestehenden Linux-Tests `test_shared_sync_settings.py`,
`test_shared_sync_storage.py`, `test_shared_sync_transport.py`,
`test_phone_contact_read.py` sowie
`test_phone_repair.py::test_pending_pair_does_not_obtain_confirmed_pairing_authority`
prüfen Bindung und Kontaktfreigaben getrennt vom Notes-Crosslauf.

Der Python-Kontakthost widerruft die Statusfreigabe unter `service.lock`.
Seine Gruppen-, Werte- und Titelfälle kehren aber vor diesem allgemeinen
Widerrufsblock zurück. Ein erfolgreicher Python-Titellauf belegt deshalb
keinen identischen `pending -> paired -> revoked`-Ablauf. Notes synchronisiert
den Shared-Settings-Sender und seine regulären Lebensdaueränderungen über
den Werk-Monitor und prüft die aktuelle Peer-/Generationsbindung.

Echtes Windows-Entkoppeln (`RemoveAsync`) und Paaren verwenden nicht überall
`NotePolicyGate`. Dieser Fixture-Patch ist dafür kein vollständiger
Nebenläufigkeitsnachweis. Der reguläre Windows-Sitzungseinstieg fängt
Sitzungsfehler ab; der Crosshost startet `RunAsync` direkt. Ein Exit 134 des
portablen Testhosts belegt daher keinen Absturz einer installierten
Windows-Anwendung. Native Windows-/Android-Gerätetests und Paketfreigabe
sind getrennt von diesen synthetischen Quellprüfungen auszuweisen.

Auch `NotePolicyReady` liest im normalen Nachrichtenempfang gemeinsame
Einstellungen außerhalb des Pump-Gates. Die Senderprobe beansprucht deshalb
keinen vollständigen Beweis für beliebige zusätzliche Nachrichten während
eines künstlichen `pending`-Zustands. Der Crosslauf mit dem tatsächlichen
Notes-Testpartner bleibt eine eigene Abnahme dieses Fixture-Ablaufs.
