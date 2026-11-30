# Lokale Vorprüfung des MŠMT-Patches

Der vollständige zusätzliche Produktpatch wurde auf dem exakt rekonstruierten Regional- und Mehrquellenstand angewendet und alle 24 Nachher-Dateihashes geprüft. Nach der gezielten Setup-Testkorrektur wurden Rückwärts-/Vorwärtsanwendung und sämtliche Vorher-/Nachher-Hashes erneut geprüft.

- Tatsächliche Desktop-CZ-Pfade: 28/28; bestehender Cachevertrag: 188/188.
- Vollständige Python-Kalenderregression: 119/119; zusätzliche unabhängige Einstiegsprobe: 17/17.
- Vollständiger Generator/Profilvertrag: 105/105 einschließlich historischer 17 Schulbereichsfälle und 20 Aliasfälle.
- Quellenfakten: 404 positive Prüfungen und 24 abgewiesene gezielte Änderungen. Quellenoriginale und wiederholte aktuelle Abrufe sind separat dokumentiert.

In der Entwicklung der neuen Desktopfälle wurden zwei Testfixtures berichtigt: jahresübergreifende Weihnachtszeilen benötigten Quittungen für beide angefragten überlappenden Jahre; Anzeigetext enthält absichtlich den Kommentar, deshalb wird der Name darin statt als unveränderter Gesamtstring verglichen. Dazu war keine Produktkorrektur erforderlich.

Die lokale macOS-DOM-Prüfung benötigte zuerst den im Produkt gepinnten Importhelfer und danach GNU gettext. Der Importhelfer wurde mit seinem erwarteten Hash bereitgestellt; msgfmt war lokal nicht vorhanden. Deshalb wird kein lokaler macOS-DOM-Erfolg behauptet. Der echte Projektions-/DOM-Test wurde in der CI mit dem regulären Importhelfer und gettext ausgeführt; dessen unveränderte Originalprotokolle sind maßgeblich. Keine installierte GUI-, WKWebView-, APK- oder Geräteabnahme aus DOM-/Servicetests ableiten.

Erster vollständiger CI-Kandidat: b78d1deb08b06eecc3fe711c73dc9e1e315ba561. Einzige fehlgeschlagene Prüfung: veraltete Setup-Gesamtzahlerwartung 861. Tatsächliche vollständige Listen: 51 DACH + 794 ursprüngliche Anbietergebiete + 16 polnische Provinzen + 78 tschechische Schulgebiete = 939. Listenidentität, Länderfilter und Ausschlüsse blieben unverändert geprüft; ausschließlich die zwei Erwartungs-/Beschreibungszeilen wurden angepasst. Neuer Kandidat: 84347a2a1ca7b2d53804cfa5e59e60bfc2fce827, die übrigen 23 Produktdateien sind bytegleich.
