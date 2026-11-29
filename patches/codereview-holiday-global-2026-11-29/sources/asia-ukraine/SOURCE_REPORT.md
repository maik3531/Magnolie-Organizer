# Indien, China, Japan, Ukraine: geprüfter Kalender-Nachtrag zu #860

Prüfstand: **29. November 2026**. Die Daten wurden aus amtlichen Primärquellen gelesen; sie sind kein Abruf eines allgemeinen Ferienaggregators. Die erzeugte Datei `catalog-shard.json` enthält 107 Einträge. Die Produktadapter erhalten daraus getrennte Anzeigejahre, nachgewiesene vollständige Geltungsbereiche und informative Termine.

## Ergebnis und Grenzen

| Land | Positive Termine | Vollständige Feiertagsabdeckung | Schulferien |
| --- | --- | --- | --- |
| China | 7 veröffentlichte Ruhezeiträume je Jahr 2026/2027, insgesamt 62 Kalendertage; außerdem 11 separat erfasste zusätzliche Arbeitstage | Allgemeiner Festland-Jahresplan des Staatsrats, 2026/2027 | Keine nationale Vollständigkeit behauptet |
| Japan | 18 Termine 2026 und 17 Termine 2027 | Nationale Kabinettsliste 2026/2027 | Keine nationale Vollständigkeit behauptet |
| Indien | 19 bestätigte Behörden-Schließtage 2026; 13 veröffentlichte feste Termine und 4 informative mondabhängige Termine 2027 | Ausschließlich `IN-CG-DL` für 2026: Verwaltungsstellen der Zentralregierung in Delhi/Neu-Delhi | Keine Schulabdeckung |
| Ukraine | Je 11 benannte Daten 2026/2027, sämtlich `Observance` | Keine; `publicCoverage` ist leer | Keine nationale Vollständigkeit behauptet |

`publicYears` benennt vorhandene Datenjahre. Nur `publicCoverage` darf eine vollständige Jahresersetzung für den ausdrücklich genannten Geltungsbereich autorisieren. `schoolYears` und `schoolCoverage` sind bei allen vier Profilen leer. Örtliche Schulkalender sind weder aus gesetzlichen Feiertagen noch aus statistischen Ferienregeln abgeleitet worden.

Alle Profile setzen `allowAllRegions:false`. Besonders bei Indien bezeichnet der auswählbare Scope einen Arbeitgeber- und Ortsbezug, keine pauschale Rechtslage für einen Bundesstaat.

## China

Grundlage sind die vollständigen amtlichen Wiederveröffentlichungen von **国办发明电〔2025〕7号**, datiert 4. November 2025, und **国办发明电〔2026〕10号**, datiert 5. November 2026:

- [Staatsratsplan 2026, Regierung des Kreises Shache](https://www.shache.gov.cn/scx/c118335/202511/5048185cc52b402eaf7115296e881827.shtml)
- [Staatsratsplan 2027, Regierung des Kreises Shache](https://www.shache.gov.cn/scx/c118335/202611/6dbd74b2ceba40f886c7decc9a81e527.shtml)
- [Amtlicher Zhengzhou-Erlass mit dem tatsächlichen Neujahrstag 17. Februar 2026](https://public.zhengzhou.gov.cn/D0104X/9884252.jhtml)

Der Builder liest die sieben nummerierten Abschnitte beider Erlasse direkt aus den gespeicherten HTML-Antworten. Er trennt die vorgegebenen Ruhezeiträume von den Sätzen mit `上班` (Arbeit). Datumsgrenzen sind einschließlich des letzten Tages.

Das Frühlingsfest liegt als Ruhezeitraum 2026 am **15.–23. Februar**, 2027 am **5.–13. Februar**. Der eigentliche Neujahrstag ist **17. Februar 2026** bzw. **6. Februar 2027**. Die Erlasse ordnen das jeweilige Ende ausdrücklich dem siebten bzw. achten Tag des ersten Mondmonats zu. Daraus wird `festivalDate` abgeleitet; der gregorianische 1. Januar wird nicht als chinesisches Neujahr ausgegeben.

Zusätzliche Arbeitstage:

| Jahr | Amtlich bestimmte Arbeitstage am Wochenende |
| --- | --- |
| 2026 | 4. Januar, 14. Februar, 28. Februar, 9. Mai, 20. September, 10. Oktober |
| 2027 | 31. Januar, 14. Februar, 8. Mai, 26. September, 9. Oktober |

Diese elf Termine stehen nur in `workingDays` und den jährlichen Quellenmetadaten. Kein solcher Tag liegt in einem erzeugten Feiertagszeitraum. Die Produktanzeige muss sie als zusätzliche Arbeitstage kennzeichnen; sie sind keine Feiertagszeilen. Die Ruhezeiträume enthalten gesetzliche Feiertage, verschobene Ruhetage und Wochenenden. Sie dürfen nicht als Liste der gesetzlichen Zuschlagstage interpretiert werden.

Die Abdeckung gilt für den allgemeinen Festland-Staatsratsplan. Hongkong, Macau, Taiwan, örtliche Zusätze in autonomen Gebieten und personengebundene Teilfreistellungen sind kein Bestandteil dieses Plans. Ein 2028-Jahresplan wird nicht extrapoliert.

## Japan

- [Kabinettsamt: 国民の祝日について](https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html)
- [Original-CSV des Kabinettsamts](https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv)
- [e-Gov-Datensatz und Lizenzmetadaten](https://data.e-gov.go.jp/data/dataset/cao_20190522_0002/resource/d9ad35a5-6c9c-4127-bdbe-aa138fdffe42)

Der Builder dekodiert die CSV mit CP932 und übernimmt ausschließlich die bereits veröffentlichten Jahre 2026 und 2027. Die HTML-Tabelle dient zur Unterscheidung der zusätzlichen Tage nach Artikel 3 des Feiertagsgesetzes:

- **6. Mai 2026:** Ersatzfeiertag nach Artikel 3 Absatz 2.
- **22. September 2026:** Feiertag zwischen zwei nationalen Feiertagen nach Artikel 3 Absatz 3, `国民の休日`.
- **22. März 2027:** Ersatzfeiertag nach Artikel 3 Absatz 2.

Der Frühlingsäquinoktium-Feiertag ist 2026 der **20. März**, 2027 der **21. März**. Die Berechnung benutzt keine vorausberechnete Äquinoktiumformel. Die amtliche Seite kündigt die Veröffentlichung der 2028-Termine ausdrücklich für Februar 2027 an. Deshalb liefern alle Adapter für Japan 2028 eine leere Termin- und Coverage-Antwort.

Japanische Namen stammen aus dem Original. Bei `休日` wird die rechtlich zugeordnete Erläuterung `振替休日` bzw. `国民の休日` angezeigt; `originalSourceName` erhält den CSV-Namen. Englische Namen und Kommentare sind redaktionelle Übersetzungen, keine behauptete amtliche Übersetzung.

## Indien

Die beiden amtlichen DoPT-Verfügungen **12/2/2023-JCA** vom **3. Juli 2025** und **16. Juli 2026** unterscheiden ausdrücklich Verwaltungsstellen in Delhi/Neu-Delhi, Zentralstellen außerhalb Delhis, Industriebetriebe, Banken, Auslandsvertretungen und individuell wählbare Restricted Holidays:

- [DoPT 2026, amtlicher NHSRC-Mirror](https://nhsrcindia.org/sites/default/files/Holidays_year_2026.pdf)
- [DoPT 2027, amtlicher NIC/S3WaaS-Mirror](https://cdnbbsr.s3waas.gov.in/s32d2ca7eedf739ef4c3800713ec482e1a/uploads/2026/11/2026112510.pdf)

Beide Annex-I-Tabellen auf PDF-Seite 4 wurden gerendert und visuell geprüft. Die kleine, maschinenlesbare Transkription in `reviewed-pdfs.json` ist an den SHA-256 des jeweiligen Original-PDFs gebunden. Es werden keine OCR-Ziffern ungeprüft in Daten umgewandelt.

Die 17 Annex-I-Termine allein genügen für 2026 nicht. Drei spätere Verfügungen wurden zusätzlich berücksichtigt:

| Nachtrag | Auswirkung | Amtlicher Nachweis |
| --- | --- | --- |
| DoPT 12/4/2020-JCA, 9. April 2026 | **14. April 2026**, Geburtstag Dr. B. R. Ambedkars, zusätzlich aufgenommen | [ICMR-Mirror, Seite 2](https://www.icmr.gov.in/icmrobject/uploads/Circular/1775813407_drbmambedkarjayanti2026.pdf) |
| DoPT 12/3/2023-JCA, 22. Mai 2026 | Bakrid von **27. auf 28. Mai 2026** verschoben; alter Termin entfernt | [DoPT-Verfügung, ICMR-Mirror](https://www.icmr.gov.in/icmrobject/uploads/Circular/1779704410_changeofdateofholidayonaccountofid-u-zuha.pdf), [PIB-Bekanntgabe](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2264022&lang=2&reg=3) |
| DoPT 12/7/2023-JCA, 3. September 2026 | **11. September 2026**: Schließung der Zentralbehörden in Delhi/Neu-Delhi anlässlich des BRICS-Gipfels | [ICMR-Mirror mit DoPT-Original auf Seite 2](https://www.icmr.gov.in/icmrobject/uploads/Circular/1788945869_18thbricsleaderssummitfor11_09_2026.pdf) |

Die Daten ergeben damit 19 Schließtage für den expliziten Behörden-Scope 2026. Als zusätzliche Plausibilitätsbelege für die bereits vergangenen mondabhängigen 2026-Daten sind die amtlichen PIB-Mitteilungen zu [Id-ul-Fitr, 21. März](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2243238&lang=1&reg=3), [Muharram/Imam Hussain, 26. Juni](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2278113&lang=1&reg=48) und [Milad, 26. August](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2303398&lang=2&reg=48) gesichert. Die Rechtsgrundlage bleibt der DoPT-Erlass; Grußbotschaften selbst begründen keinen arbeitsfreien Tag.

Für 2027 unterliegen vier Termine ausdrücklich einer möglichen amtlichen Änderung nach Mondsichtung gemäß Absatz 5.1. Sie werden bis zur Bestätigung als `Observance`, `dateStatus:provisional` dargestellt: **10. März, 17. Mai, 16. Juni und 15. August**. Deshalb ist 2027 nicht in `publicCoverage` enthalten. Die übrigen 13 Annex-I-Termine sind veröffentlichte feste `Public`-Termine innerhalb des Behörden-Scopes.

Die zufällig zusammenfallenden Einträge am 15. August 2027 bleiben getrennt: Independence Day ist `Public`, Milad ist vorläufig `Observance`. Nach Absatz 3.2 wird weder dafür noch für Wochenendtermine ein Ersatzmontag erfunden. Neujahr am 1. Januar steht nur in Annex II und wird nicht als gemeinsamer Behörden-Schließtag importiert. Andere Bundesstaaten und Unionsterritorien, Banken, private Arbeitsverhältnisse und Schulen werden mit diesem Scope nicht freigeschaltet.

## Ukraine

- [Aktueller Arbeitskodex, Artikel 73, amtliche Druckfassung](https://zakon.rada.gov.ua/laws/show/322-08/print)
- [Gesetz 2136-IX, Artikel 6 Absatz 6, amtliche Druckfassung](https://zakon.rada.gov.ua/laws/show/2136-20/print)
- [Präsidialerlass 1060/2026](https://www.president.gov.ua/documents/10602026-62221)
- [Parlamentsbestätigung der Verlängerung bis 29. Januar 2027](https://www.rada.gov.ua/news/news_fr/276211.html)
- [Amtliches Programm der Stadt Shepetivka 2026–2029, Ostern in Anlage 2, Zeile 14](https://shepetivka-rada.gov.ua/wp-content/uploads/2025/08/%E2%84%9639-pro-zatverdzhennya-programy-z-vidznachennya-derzhavnyh-miskyh-pofesijnyh-svyat-2026-2029.pdf)
- [Staatlicher Dienst für Ethnopolitik und Gewissensfreiheit: Pfingsten als 50. Tag ab Ostern](https://dess.gov.ua/den-sviatoi-triytsi-piatydesiatnytsia/)

Die neun festen Daten stammen aus der aktuellen Artikel-73-Fassung. Der Builder verwendet **8. Mai, 15. Juli, 1. Oktober und 25. Dezember**. Die historischen Varianten 9. Mai, 28. Juli, 14. Oktober und 7. Januar werden nicht wieder eingeführt. Weihnachten wird trotz zweifacher Erwähnung im Gesetz nur einmal je Jahr importiert.

Ostern ist für **12. April 2026** und **2. Mai 2027** in einer amtlichen mehrjährigen Terminplanung veröffentlicht. Pfingsten wird nachvollziehbar als sieben Wochen nach diesen belegten Sonntagen abgeleitet: **31. Mai 2026**, **20. Juni 2027**. Die 2026-Daten wurden zusätzlich mit [dem amtlichen Kherson-Kalender](https://khersonrda.gov.ua/kalendar-na-2019/) abgeglichen. Dessen veralteter zusätzlicher Statehood-Eintrag am 28. Juli wurde bewusst nicht übernommen; bei Namens-/Rechtskonflikten hat der aktuelle Gesetzestext Vorrang.

Artikel 6 Absatz 6 des Gesetzes 2136-IX setzt während des Kriegsrechts unter anderem Artikel 73 und die automatischen Ersatzruhetagsregeln außer Anwendung. Der geprüfte letzte Erlass verlängert das Kriegsrecht ab **31. Oktober 2026, 05:30 Uhr, um 90 Tage**, also bis **29. Januar 2027, 05:30 Uhr, Ortszeit**. Die Parlamentsmitteilung bestätigt das Enddatum. Daraus folgt keine Aussage über das gesamte Jahr 2027.

Alle 22 Zeilen tragen deshalb `providerType:Observance`, unabhängig davon, ob sie vor oder nach dem geprüften Stichtag liegen. `temporalScope:FullDay` beschreibt nur die Datumsanzeige. Es entsteht kein arbeitsfreier Volltag und keine Jahres-Coverage. `statusValidUntil`, `statusValidUntilLocalTime`, `statusTimeZone` und zweisprachige Statushinweise verlangen eine erneute Rechtsprüfung nach dem Stichtag.

## Reproduktion, Tests und öffentliche Belege

Lokal wurden die vollständigen Originalantworten mit Abrufzeit, finaler URL, Dateigröße und SHA-256 in `sources.json` dokumentiert. HTML/CSV werden direkt aus den Bytes gelesen, PDF-Faktentabellen aus den an Original-Hashes gebundenen visuellen Transkriptionen. Der Builder benötigt nur die Python-Standardbibliothek. PDF-Werkzeuge wurden ausschließlich bei der ursprünglichen visuellen Quellenprüfung eingesetzt.

```sh
python3 build.py
python3 verify.py
python3 adapter-tests/test_asia_ukraine.py
```

`verify.py` prüft lokal alle Original-Hashes, baut das Shard erneut und vergleicht es bytegenau. Unabhängige Fachprüfungen kontrollieren bekannte Nachträge, Zeiträume, unbestätigte Jahre, Ersatzfeiertage, Scope-Grenzen, Mondsichtungsstatus und Arbeitstage. Der Python-Test verwendet den tatsächlichen Produktadapter samt generiertem Katalog. Die C#-, Swift- und Kotlin-Probes verwenden ebenfalls die echten Adapter; nur der unbenutzte HTTP-Transport darf durch die vorhandenen Testdoubles ersetzt werden. Native Ausführung erfolgt über die Plattform-CI; lokal werden dafür keine Toolchain-Erfolge behauptet.

Das öffentliche Reviewpaket enthält **keine** vollständigen Rohseiten, PDF-Kopien, Renderbilder oder Textauszüge. Es enthält unsere Faktenaufbereitung, Builder, Tests, Quellen-URLs/Hashes, den Bericht und Übersetzungen. In diesem Paket funktioniert die ausdrücklich eingeschränkte Prüfung:

```sh
python3 verify.py --without-captures
```

Sie meldet für Rohbyteprüfung und Quellenneubau ausdrücklich `NOT RUN`. Ein erfolgreicher semantischer Test ist damit kein neuer Nachweis über die Originalbytes. `fetch_sources.py` kann die amtlichen URLs in ein neues Kandidatenverzeichnis erneut abrufen; veränderte Bytes werden nicht stillschweigend als geprüft übernommen.

Die Rechte- und Attributionsgrenzen stehen in `ATTRIBUTION.md`. Die 152 zusätzlichen UI-Übersetzungen in `ui-translations.json` sind eigene Produkttexte; alle `%(date)s`-Platzhalter wurden unverändert geprüft.
