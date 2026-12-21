# #146 – Automatische Eigenprofil-Geburtstagsübernahme im Kartenmodus (21.12.2026)

Basis main 86a898771119b67be9a27e25ee1402117af1985b, v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b; Notes 1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c; Mac/Tablet 1.0.1 Beta im v2.0.34-Release. Release-Liste erneut über GitHub gelesen. Main 12 Commits nach 47bd934b7cbc, Ortsuche-/Paket-/Katalogänderungen. #64 bleibt an der unabhängigen #272-Vertrauensgrenze offen, #75 Diagnose bereits übernommen (keine selektive externe Alarmübergabe), #128/#938 Fernendpunkt/native Abnahme offen; #121 laufender Portumfang nicht konkurrieren. #146 nächster freier Teil: Reservierung 7912685552 vor Implementierung gelesen. #158 in #146 konsolidiert, Suchbegriffe profilJahrestage/Eigenprofil Geburtstag/erganzeEigenprofilDaten sowie PR-Suche geprüft; kein weiteres passendes offenes Fachissue. #194 MCP und bestehender Negativcache-Patch unberührt.

## Reproduktion und Korrektur

Im echten Kartenmodus-Callback wird `erganzeEigenprofilDaten` für gespeicherte Profildaten verwendet. Diese Methode legt einen erstmalig gelieferten Geburtstag bislang nur in `geburtstag` ab. Der tatsächliche Editor priorisiert aber ein nichtleeres `profilJahrestage`-Array, z.B. mit Hochzeitstag. Beim Öffnen und Speichern entsteht kein Geburtstagsereignis, der Legacy-Wert wird auf leer gesetzt. Der synthetische Kartenmerge und die Original-Auswahl/Mapping-/Speicherausdrücke reproduzieren dies auf beiden Webroots in Release und main. Keine belegte Änderung eines echten Nutzerbuchs.

Der Einzelpatch ergänzt im vorhandenen Merge ausschließlich einen gültigen neuen Geburtstag in beiden Darstellungen; unbekanntes Jahr bleibt beim kanonischen Teilformat markiert. Bestehende skalare Werte (auch manuelle) oder bereits typisierte Geburtstage bleiben unverändert. Kein Überschreiben unbekannter Container, keine normalen Kontakte/Jahrestage, keine weitere Berechtigung und kein neuer Dialog. Vorhandener anderer Jahrestag bleibt mit ID erhalten. Keine Nachträgliche Reparatur historisch widersprüchlicher Skalar-/Arraydaten, keine automatische Wiederherstellung absichtlich gelöschter Geburtstage, keine MCP-/Alias-/native Reminderänderung; diese Grenzen bleiben getrennt. Das Verhalten bei bewusst gelöschtem Datum folgt dem vorhandenen automatischen Ergänzungsvertrag, keine neue Einstellung.

## Tatsächliche Prüfungen

Kontrollierter V8-Host führt die exakten elf extrahierten Produktfunktionen (inklusive Originaltyp-/Datumsvalidierung und kanonischem Entwurf), Original-JT_TYPEN sowie die tatsächlichen Editor-Auswahl-, Mapping- und Speicherausdrücke aus. Telefon/E-Mail/Adresse/Foto, msgid/Übersetzung und pad2/Clone sind synthetische Doubles. Vier vollständige Quellblobs:
- magnolie-organizer/web/anwendung.js @ 86a898771119b67be9a27e25ee1402117af1985b: 00a16a75987ff2e73d6a56638346934b0a35a6d5; vorher 3/8, nachher 8/8.
- magnolie-organizer/web/anwendung.js @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b: f61b99afa2011f57b0d504378ef008bb3cbe2bd3; vorher 3/8, nachher 8/8.
- magnolie-organizer-windows/app/web/anwendung.js @ 86a898771119b67be9a27e25ee1402117af1985b: cf3b72b652b2ec7acc161e7b8a300a95c219568c; vorher 3/8, nachher 8/8.
- magnolie-organizer-windows/app/web/anwendung.js @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b: 234660842c215f55f3374da28e3821bf12de8b7f; vorher 3/8, nachher 8/8.

**12/32 vorher, 32/32 nachher**. Vier vollständige Kandidatensyntaxprüfungen, vier eindeutige Hunkkontexte und vier exakte Vorwärts-/Rückrekonstruktionen. Einzelpatch nur auf zwei Desktop-Webdateien. Node-CLI nicht separat ausgeführt, keine native GUI/DOM-/SaveACK-/Geräte-/Paketabnahme, kein physischer Telefonabruf, keine echte Git-CLI-Anwendung. Das Modelltestprogramm und die konkrete Fallmatrix sind beigefügt. Vor Integration frisch main und #146 prüfen; bei Übernahme den vorhandenen DOM-Eigenprofiltest um automatischen Kartenmerge mit bestehendem Hochzeitstag, SaveACK und Wiederöffnung erweitern. #146 insgesamt offen.

- [Einzelpatch](146-own-profile-birthday-20261221.patch)
- [Ausführbare Quellenprobe](146-own-profile-birthday-20261221-probe.cjs)
- [Fallmatrix](146-own-profile-birthday-20261221-results.json)

Keine Änderung an Produkt-main, kein Release.
