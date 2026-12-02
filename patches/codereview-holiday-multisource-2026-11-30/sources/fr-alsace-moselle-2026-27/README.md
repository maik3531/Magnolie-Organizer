# #860 – Elsass-Mosel: Datumsvergleich und Geltungsbereich (30.11.2026)

Die amtliche API für Elsass-Mosel wurde für 2026 und 2027 erfolgreich gelesen ([2026](https://calendrier.api.gouv.fr/jours-feries/alsace-moselle/2026.json), [2027](https://calendrier.api.gouv.fr/jours-feries/alsace-moselle/2027.json)). Die Quelle ist laut [data.gouv.fr](https://www.data.gouv.fr/datasets/jours-feries-en-france) unter Licence Ouverte 2.0 verfügbar. Die nationalen Daten stimmen mit den [amtlichen Tabellen für 2026](https://www.service-public.gouv.fr/particuliers/vosdroits/F24496) und [2027](https://www.service-public.gouv.fr/particuliers/vosdroits/F2405) überein. Direkte Métropole-JSON-Abrufe waren in diesem Lauf nicht verfügbar. Die Datumslisten sind eine aus dem angezeigten JSON abgeleitete Mitschrift, keine unveränderten HTTP-Rohbytes.

## Ergebnis

Alle 26 relevanten Datumseinträge (11 nationale + zwei lokale je Jahr) stimmen mit dem gespeicherten OpenHolidays-FR-Bestand überein. Die zwei Anbieter-Karfreitagszeilen sind jedoch für die drei vollständigen Départements codiert. Das amtliche JSON unterscheidet ebenfalls nicht nach Gemeinden. Nach [L3134-13](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000006902635/2026-06-03) gilt Karfreitag nur für entsprechend qualifizierte Gemeinden. [L3134-1](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000033021075/2026-08-26) beschränkt das lokale Arbeitsrecht auf Moselle, Bas-Rhin und Haut-Rhin und enthält zusätzliche berufliche Ausnahmen. Der 26. Dezember hat den engeren geographisch korrekten Drei-Département-Umfang, ohne die Karfreitags-Gemeindebedingung. Keine pauschale individuelle Arbeitsfreistellung ableiten.

Das Regionalinventar enthält für FR zwölf auswählbare Bereiche, u.a. die Schulzonen A/B/C, aber nicht die drei Départementcodes. Diese drei Codes existieren im Provider-Metadatensatz als Kinder von Grand Est; keine Gemeindeauflösung im gebundenen Datensatz. Schulzone B und Grand Est sind keine Stellvertreter für Elsass-Mosel. Eine neue amtliche Quelle allein löst diese fachliche Differenz nicht.

## Prüfstand

Basis: Produkt-main a8c9d346d901c9ad2eda4df7a47239be3668ceaf nur gelesen; Quell-/Inventarcommit 853c6f61d6d39b321ebf061f4d9df6b358556d52. Exakte Eingabeblobs in evidence.json. In einem V8-Lauf ausgeführt: 40/40 Quellen-/Strukturprüfungen, 10/10 absichtliche Negativmutationen erkannt. Die Tests bestätigen auch den erwarteten unaufgelösten Karfreitags-Scope und die fehlende UI-Auswahl; sie sind keine Produktabnahme. Reproduzierbares Node-Prüfprogramm audit.cjs (dieselbe Prüffunktion und Mutationen; Node selbst nicht separat ausgeführt). results.json enthält die einzelnen Resultate.

## Integrationsentscheidung

* Amtlichen Feed als Datumskandidat für genau 2026/27 erfassen. Nationaler Datumsvergleich und drei-Département-Weihnachtsregel separat von Karfreitag behandeln. Keine Freigabe des gesamten Feeds oder aller Jahre.
* Karfreitag erst mit belegter Gemeindezuordnung, eigener expliziter Ortsauswahl und kontrollierter Arbeitszeitprojektion freigeben. Solange keine Gemeindequalifikation vorhanden ist, keine automatische gesetzliche Freigabe aus der départementweiten Zeile.
* Gesetzlicher Feiertagsbereich und Schulzone müssen unabhängig auswählbar sein. Keine Vereinigung alternativer Kalender und keine pauschale Zuordnung von Zone B.
* Bei nachfolgender Produktintegration aktuelle Quellenrevision, Herkunft, explizite Gebietszuordnung, Negativfälle (andere Gemeinden/Départements, Landwechsel, fehlende Auswahl), Offline- und Bestandsabgleich prüfen. Keine Löschautorität aus positiven Zeilen; bestehende manuelle Daten schützen.

Diese Lieferung ist ein begrenztes Quellenpaket, **kein Produktpatch**, keine neue Produktfreigabe und keine vollständige Frankreich-Abdeckung. Keine Anbieterwertreparatur erforderlich für die geprüften Daten. Die aktive Leeren-Gegenprobe 7292903235 bleibt unberührt. Eigene Quellenreservierung 7293061635 nach Übergabe beenden. Kein neues Issue, kein main-Merge, kein Release; Gesamtmonitoring offen.
