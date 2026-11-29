# Weihnachtsidentitäten: geprüfte Datums- und Bereichszuordnung

Refs #860. Prüfung am 29. November 2026; vorgeschlagener Produktzeitraum 2026–2028.
Die JSON-Datei `cultural-date-research.json` enthält dieselbe Zuordnung strukturiert.
Die folgende Matrix ist ein redaktioneller Vorschlag für kulturelle Motive, keine
Erweiterung von Feiertags-, Ferien- oder Arbeitszeitberechtigungen.

## Ergebnis

| Land / kultureller Bereich | Weihnachtsabend | Weihnachtsfest | Empfohlener Länderstandard |
| --- | --- | --- | --- |
| Russland, russisch-orthodoxe Kalendertradition | 6. Januar | 7. Januar | Diese Januarzuordnung; kein automatisch ergänztes Dezemberfest oder westlicher Advent |
| Ukraine, heutige nationale Datumszuordnung sowie neuer Kalender von OCU/UGCC | 24. Dezember | 25. Dezember | Dezemberzuordnung |
| Ukraine, UOC und ausdrücklich gewählte Gemeinden des alten Kalenders | 6. Januar | 7. Januar | Nur mit eigener kultureller Bereichswahl; nicht durch `UA` allein |
| Japan, dokumentierter säkularer Weihnachtsbrauch | 24. Dezember | 25. Dezember | Dezemberzuordnung; ohne Arbeitsfreiheit oder abgeleitete Adventsregeln |
| Festlandchina, dokumentierte christliche Gemeinden | 24. Dezember | 25. Dezember | Kein pauschaler Länderstandard ohne kulturelle Bereichswahl |
| Indien, dokumentierter Weihnachtsbrauch | 24. Dezember | 25. Dezember | Dezemberzuordnung; kein Anspruch auf Teilnahme aller Einwohner oder landesweit einheitliche Arbeitsfreiheit |
| Vereinigtes Königreich | 24. Dezember | 25. Dezember | Dezemberzuordnung; Ersatzbankfeiertag verschiebt das Fest nicht |
| Vereinigte Staaten | 24. Dezember | 25. Dezember | Dezemberzuordnung; Bundesbeschäftigten-Ersatzruhetag verschiebt das Fest nicht |

`christmas` bezeichnet in allen Zeilen dasselbe Fest. `christmas-eve` bleibt eine
eigene Vorabendidentität; beide dürfen entsprechend der Produktentscheidung dasselbe
vorhandene Weihnachts-SVG verwenden. Die Darstellung wird aus ausdrücklicher
Datums-/Land-/Bereichszuordnung bestimmt, nicht aus Namen, Übersetzung, Sprache,
`providerType`, arbeitsfreiem Ersatzdatum oder Vermutungen über die Religion einer Person.

## Primärbelege und Grenzen

### Russland

Das Russische Patriarchat berichtet ausdrücklich über den Weihnachtsabend am
[6. Januar 2026](https://patriarchia.ru/document/119150). Sein
[Kalender für den 7. Januar 2026](https://patriarchia.ru/bu/2026-01-07)
setzt dieses zivile Datum mit dem 25. Dezember alten Stils gleich und benennt die
Geburt Christi. Daraus folgt die Januarzuordnung für diese Tradition. Sie belegt
keine gemeinsame Kalenderwahl aller Bewohner Russlands. Die feste gregorianische
Zuordnung wird hier auf 2026–2028 begrenzt; kein unbegrenzter Kalenderkonverter wird
aus diesen Belegen abgeleitet.

### Ukraine

Der [OCU-Beschluss](https://www.pomisna.info/uk/document-post/202245/)
beschreibt den neuen Kalender und erlaubt Gemeinden unter den genannten Bedingungen
die Beibehaltung des alten Kalenders. Die
[UGCC-Regelung](https://ugcc.ua/data/istorychne-rishennya-ugkts-v-ukrayni-perehodyt-na-novyy-kalendar-2056/)
nennt Weihnachten ausdrücklich am 25. Dezember. Der
[offizielle feste Kirchenkalender](https://docs.ugcc.ua/1686/) benennt zusätzlich
den 24. Dezember als Weihnachtsabend. Die damalige Übergangsausnahme
endete im September 2025 und ist daher kein pauschaler Ausnahmebeleg für 2026/2027.
Die [aktuelle gesetzliche Benennung](https://zakon.rada.gov.ua/laws/show/322-08/print)
enthält ebenfalls den 25. Dezember. Arbeitsfreiheit während des Kriegsrechts ist
eine getrennte Frage und bleibt vom Motiv unberührt.

Gleichzeitig belegen die UOC selbst und ihre Diözese den
[Weihnachtsabend am 6. Januar 2026](https://bilatserkva.church.ua/2026/01/06/6-sichnya-navechirya-rizdva-xristovogo/)
und das [Weihnachtsfest am 7. Januar 2026 in Kyiv](https://news.church.ua/2026/01/07/u-den-rizdva-xristovogo-predstoyatel-zvershiv-bozhestvennu-liturgiyu-u-kijevo-pecherskij-lavri-2026/).
Diese Alternative ist gemeindebezogen. Die Datumszuordnung darf weder alle
Ukrainer auf Januar festlegen noch aus der Bezeichnung „orthodox“ automatisch den
7. Januar folgern.

### Japan, China und Indien

Die staatliche [Japan National Tourism Organization](https://www.japan.travel/en/blog/finding-new-traditions-with-christmas-and-new-year-s-eve-in-japan/)
beschreibt Geschenke, Treffen und Dekoration am 24. oder 25. Dezember als verbreiteten
Weihnachtsbrauch, zugleich ausdrücklich ohne nationalen Feiertag. Ein dekoratives
Weihnachtsmotiv ist daher begründbar; pauschal `none` wäre für Japan zu grob. Die
Quelle trägt keine automatische westliche Adventsserie.

Der [chinesische protestantische Dachverband](https://www.ccctspm.org/newsinfo/19910)
belegt das christliche Weihnachtsfest am 25. Dezember in Gemeinden Guangdongs. Ein
[Kirchenbericht aus Qingshuihe](https://www.hhhtjdj.com/sys-nd/352.html)
nennt ausdrücklich Feiern am 24. und 25. Dezember. Das belegt Gemeindepraxis, keinen
einheitlichen Brauch für ganz Festlandchina. Die Empfehlung ohne Bereichswahl lautet
daher `none`. Entscheidend ist der begrenzte kulturelle Beleg, nicht allein das
Fehlen eines gesetzlichen Feiertags.

Indiens [Tourismusministerium](https://www.incredibleindia.gov.in/en/festivals-and-events/christmas)
nennt den 25. Dezember 2026, Feierlichkeiten in Indien und die Mitternachtsmesse am
Vorabend. Die [Ramakrishna Mission in Mumbai](https://mumbairkm.org/event/christmas-eve-7/)
bezeichnet ihre Feier am 24. Dezember 2026 ausdrücklich als Christmas Eve; der
Vortag wird somit auch unabhängig datiert belegt. Der vorhandene
[amtliche Arbeitskalender](https://nhsrcindia.org/sites/default/files/Holidays_year_2026.pdf)
bestätigt den 25. Dezember für seinen eigenen Zentralregierungsbereich. Der kulturelle
Länderstandard behauptet weder eine Religionszugehörigkeit aller Menschen noch
einheitliche Feiertagsberechtigung sämtlicher Bundesstaaten oder privater Arbeitgeber.

### Großbritannien und USA: Ersatzruhetage bleiben getrennt

Der [British Council](https://study-uk.britishcouncil.org/why-study/about-uk/holidays)
beschreibt Weihnachten als verbreitetes britisches Fest. Der
[Kalender der Church of England](https://www.churchofengland.org/liturgy/common-worship/calendar-and-date-easter-and-other-variable-dates)
nennt den 24. Dezember als Vorabend und den 25. als Weihnachtsfest. Der auf
[GOV.UK](https://www.gov.uk/bank-holidays) für 2027 genannte Ersatzbankfeiertag am
Montag, 27. Dezember, ist daher keine zusätzliche Weihnachtsidentität.

Die US-amerikanische Bischofskonferenz bestätigt
[24. Dezember als Christmas Eve](https://www.usccb.org/prayer-and-worship/liturgical-year/advent/advent-december-24)
und [25. Dezember als Christmas](https://bible.usccb.org/bible/readings/122526.cfm).
Das [Office of Personnel Management](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)
führt für 2027 Freitag, 24. Dezember, als Ersatzruhetag für Bundesbeschäftigte auf.
An diesem Datum bleibt die kulturelle Identität der Vorabend; das Fest selbst bleibt
am Samstag, 25. Dezember. Textmatching auf „Christmas Day“ würde hier falsch liegen.

## Reproduzierbare Quellenbindung

`cultural-source-captures.json` enthält die Abrufzeit, URL und SHA-256 für alle
20 Belege. 18 Originalantworten wurden neu gesichert; zwei vorhandene amtliche
Antworten wurden gegen ihren gespeicherten Hash erneut geprüft. Die vollständigen
Antworten liegen nur lokal in der Quellensammlung. Öffentliche Reviewdateien erhalten
lediglich URLs, Hashes und eigene knappe Fakten. Die Quellen werden dadurch nicht
pauschal zur Weiterveröffentlichung von Text, Bildern oder PDFs freigegeben.

Die konkrete Registry wurde anschließend getrennt in der Produktquelle umgesetzt.
Der Bericht `proof/holiday-cultural-motifs.json` dokumentiert 110 bestandene Fälle
mit dem abgestimmten Verhalten in beiden Desktop-Ausgaben. Dieser Quellenbericht
selbst bleibt die unabhängige fachliche Datumsgrundlage; er ist keine native
Geräte- oder visuelle Abnahme.
