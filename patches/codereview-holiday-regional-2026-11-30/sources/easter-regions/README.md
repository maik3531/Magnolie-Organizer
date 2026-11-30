# Ostern und Advent: kulturelle Geltungsbereiche 2026–2028

Stand: 30. November 2026. Separater Datenbeitrag zu Magnolie #860. Dieses Paket ergänzt **18 Osterregeln für 17 bereits unterstützte Länder** und **vier neue Adventländer**. Es bescheinigt keine vollständige Länder-, Regions- oder Gemeinschaftsabdeckung. Die bestehenden 98 Weihnachtsregeln werden unverändert weiterverwendet.

## Integration

`culture-rules.json` ist die Integrationsdatei mit `sources`, `easterRules` und `adventRules`. Jede aktive Quelle besitzt den SHA-256-Hash der tatsächlich abgerufenen Originalbytes. Die 34 aktiven Quellen sind von den neun nur recherchierten beziehungsweise nicht aktivierten Quellen getrennt. `source-manifest.json` dokumentiert insgesamt 43 Ressourcen: 40 erfolgreiche Originalabrufe und drei fehlgeschlagene Abrufe. Fremde HTML-Seiten, PDFs und Bilder sind nicht Bestandteil dieses Veröffentlichungspakets.

Die Regeln sind dekorative Kulturregeln. Sie lesen und verändern keine Public-, Bank- oder School-Einträge, keine Arbeitszeit, keine Teilfeiertagsdauer und keine Lösch- beziehungsweise Ersetzungsbefugnis. Auch ein leeres Onlinekalender-Ergebnis verhindert einen belegten Adventssonntag nicht. Umgekehrt genügt ein Feiertag mit dem Namen „Easter“ ohne kulturelle Regel nicht für ein Motiv.

- `festivalId: "easter"` bleibt für beide Kalendertraditionen identisch. `calendar: "western"` beziehungsweise `"orthodox"` und die ausdrücklich gespeicherten Jahresdaten bestimmen den Termin. Das bestehende Eiermotiv steht für die Festidentität; es behauptet keine identischen örtlichen Bräuche.
- Ein leeres `regions` bedeutet eine positiv belegte landesweite Regel. Eine regionale Regel verlangt eine tatsächlich gewählte passende Region. Ohne Regionswahl werden regionale Alternativen nicht vereinigt.
- Die spanischen Nachfahren erben ausschließlich über die explizite `regionParents`-Zuordnung des geprüften Anbieterkatalogs. `test-region-parents.json` enthält den Prüfstand dieser Zuordnung. Zeichenfolgenpräfixe wie `ES-CT-*` begründen keine Zugehörigkeit; ein erfundenes `ES-CT-FAKE` erhält daher kein Motiv.
- Die alte pauschale Sonntags-/Montagsregel für zwölf Länder darf die nachstehenden Scope- und Jahresgrenzen nicht durch einen anschließenden Fallback aufheben. Insbesondere darf sie Spanien ohne passenden Bereich und die gesamte Schweiz am Montag nicht wieder freischalten.
- Die Sprache der Oberfläche wählt weder Land noch Region noch kirchliche Kalendertradition. Ein Regionswechsel muss das Motiv sofort neu bestimmen.
- Advent wird unabhängig von einer anderen Festidentität als zweites Motiv zusammengesetzt. Am **24. Dezember 2028** müssen bei DE, AT, DK, NO, SE und LU gleichzeitig die bestehende Weihnachtsabend-Identität und vier Adventskerzen erhalten bleiben.

## Positiv belegte Osterbereiche

Alle neuen beziehungsweise präzisierten Osterregeln gelten ausschließlich für **2026, 2027 und 2028**. „Kein automatisches Motiv“ bedeutet hier „in diesem Beitrag nicht ausreichend freigegeben“ und keine Aussage darüber, ob einzelne Einwohner das Fest feiern.

| Land/Bereich | Freigegebene Tage | Kulturelle Primärbelege und Grenze |
| --- | --- | --- |
| DE | Westlicher Sonntag und Montag | [Deutsche Zentrale für Tourismus](https://www.germany.travel/en/inspiring-germany/spring-in-germany.html), [katholisch.de](https://www.katholisch.de/kirche-erklaert/feiertage-und-feste/ostern/karwoche-und-ostern-das-muessen-sie-wissen). |
| AT | Westlicher Sonntag und Montag | [Österreich Werbung](https://www.austria.info/en-us/inspiration/easter-markets-and-traditions/), [katholisch.at](https://www.katholisch.at/aktuelles/152990/stichwort-ostermontag). |
| CH | Westlicher Sonntag | [Schweizer Bundesquelle zu Frühlingsbräuchen](https://www.aboutswitzerland.eda.admin.ch/en/spring-festivals-and-customs). Der belegte [Montagsbrauch Zwanzgerle](https://www.zuerich.com/en/events-nightlife/zurich-traditions/zwanzgerle) gilt für die Stadt Zürich; die derzeitige Kantonsauswahl CH-ZH genügt nicht. |
| LI | Westlicher Sonntag | [Historisches Lexikon](https://historisches-lexikon.li/Kirchenjahr), [Liechtensteinische Gesellschaft für Umweltschutz](https://lgu.li/beitraege/schoene-ostertage). Eine örtliche Montagsveranstaltung in Triesenberg wird nicht auf das Land ausgedehnt. |
| LU | Westlicher Sonntag | [Regierungsportal zu Osterbräuchen](https://luxembourg.public.lu/en/society-and-culture/festivals-and-traditions/easter-tradition-luxembourg.html). Das dort ebenfalls beschriebene Eimaischen betrifft Luxemburg-Stadt und Nospelt und ist keine landesweite Freigabe für Montagseier. |
| BE | Westlicher Sonntag | [Freilichtmuseum Bokrijk](https://bokrijk.be/en/past-traditions-then-and-now-2/), [EgliseInfo](https://blog.egliseinfo.be/fetes/fetes-liturgiques/paques/il-est-ressuscite/chassons-les-oeufs/). Weitere Montags- und Gemeinschaftsbereiche bleiben offen. |
| NL | Westlicher Sonntag und Montag | [Niederländisches Tourismusbüro](https://www.holland.com/global/tourism/travel-essentials/travel-tips/public-holidays) beschreibt den kulturellen Osterbrauch und die beiden Ostertage. Die Freigabe beruht nicht auf einem Provider-Datentyp. |
| FR | Westlicher Sonntag und Montag | [Katholische Kirche in Frankreich](https://eglise.catholique.fr/approfondir-sa-foi/la-celebration-de-la-foi/les-grandes-fetes-chretiennes/careme-et-paques/semaine-sainte-paques/371454-dou-vient-coutume-oeufs-paques/) und [Innenministerium](https://formation-civique.interieur.gouv.fr/fiches-par-thematiques/histoire-geographie-et-culture/patrimoine-francais-les-jours-feries/) zum Eierbrauch, ausdrücklich auch am Montag. |
| IT | Westlicher Sonntag und Montag | [Italia.it zu Ostereiern](https://www.italia.it/en/italy/things-to-do/italian-easter-dove-bread-and-easter-eggs) und zu [den beiden Festtagen](https://www.italia.it/en/italy/things-to-do/events-for-easter-and-easter-monday-in-italy). |
| PL | Westlicher Sonntag und Montag | [Polnisches Regierungsportal](https://study.gov.pl/news/easter-poland-week-full-unique-traditions): Eiertradition und der eigenständige Montagsbrauch Śmigus-Dyngus. Dasselbe Festmotiv behauptet nicht, beide Tagesbräuche seien identisch. |
| CZ | Westlicher Sonntag und Montag | [CzechTourism](https://www.visitczechia.com/en-us/news/2026/03/n-czech-easter-celebrations), einschließlich des ausdrücklich montäglichen Eier-/Volksbrauchs. |
| ES-CT, ES-VC, ES-IB, ES-MC und ausdrücklich zugeordnete Nachfahren | Westlicher Montag | [Spanisches Tourismusamt](https://www.spain.info/es/descubrir-espana/dulces-comidas-semana-santa/) benennt den Mona-Brauch mit Eiern in diesen vier autonomen Gemeinschaften; [Comunitat Valenciana](https://www.comunitatvalenciana.com/en/be-inspired/easter-getaways) bestätigt Montag. Unabhängig davon, ob dieser Montag am jeweiligen Ort arbeitsfrei ist. |
| ES-MC und ausdrücklich zugeordnete Nachfahren | Zusätzlich westlicher Sonntag | [Tourismusbehörde Murcia](https://www.turismoregiondemurcia.es/es/gastronomia_semana_santa/) nennt Sonntag beziehungsweise Lunes de Mona. Andere spanische Sonntagsbereiche bleiben als Recherche offen. |
| DK | Westlicher Sonntag | [VisitDenmark](https://www.visitdenmark.com/denmark/inspiration/seasons/easter), Eier und sonntäglicher Osterbrauch. |
| NO | Westlicher Sonntag | [Visit Norway](https://www.visitnorway.com/typically-norwegian/easter/), nationale Oster- und Eierbräuche. Weitere Tageszuordnungen bleiben offen. |
| SE | Westlicher Sonntag und Montag | [Visit Sweden](https://visitsweden.com/what-to-do/culture-history-and-art/swedish-traditions/easter-sweden/) beschreibt die mehrtägigen Festlichkeiten. Die Quelle bezeichnet den Samstag als Haupttag; dieser bleibt als notwendige Erweiterung offen, weil der vereinbarte Integrationsvertrag hier nur `dayOffsets` 0/1 vorsieht. |
| RO | Traditioneller östlicher Ostersonntag | [Radio Romania International mit ethnographischer Originalauskunft](https://www.rri.ro/en/features-and-reports/rri-encyclopaedia/romanian-easter-traditions-id169880.html). Westliche Gemeinschaftskalender werden nicht als zweite Landesalternative vereinigt. |
| UA | Traditioneller östlicher Ostersonntag | [UNESCO zur Pysanka-Tradition](https://ich.unesco.org/en/RL/pysanka-ukrainian-tradition-and-art-of-decorating-eggs-02134); [Orthodoxe Kirche der Ukraine](https://www.pomisna.info/uk/document-post/202245/) und [Ukrainische griechisch-katholische Kirche](https://ugcc.ua/data/istorychne-rishennya-ugkts-v-ukrayni-perehodyt-na-novyy-kalendar-2056/) zur beibehaltenen Paschalie trotz Reform der unbeweglichen Feste. Lateinische Gemeinschaftsalternativen bleiben gesondert offen. |

Für RO und UA dokumentiert die Länderregel die belegte östliche Kulturtradition. Sie bestimmt keine persönliche Religionszugehörigkeit und bescheinigt keine Alleinvertretung aller Einwohner. Ein späterer Gemeinschaftsselektor benötigt eigene exklusive Bereiche und Nachweise.

## Termine und Advent

Die [Church of England](https://www.churchofengland.org/liturgy/common-worship/calendar-and-date-easter-and-other-variable-dates) veröffentlicht die westlichen Oster- und ersten Adventstermine. Die erfasste [Tabelle des rumänischen Patriarchats](https://next.basilica.ro/anul-viitor-toti-crestinii-serbeaza-pastile-la-aceeasi-data/) belegt die östlichen Ostertermine. Die Werte wurden zusätzlich mit voneinander getrennten gregorianischen beziehungsweise julianischen Datumsberechnungen geprüft.

| Jahr | Westlicher Ostersonntag | Östlicher Ostersonntag | Erster bis vierter Adventssonntag |
| --- | --- | --- | --- |
| 2026 | 5. April | 12. April | 29. November; 6., 13., 20. Dezember |
| 2027 | 28. März | 2. Mai | 28. November; 5., 12., 19. Dezember |
| 2028 | 16. April | 16. April | 3., 10., 17., **24. Dezember** |

Die neue Adventfreigabe umfasst DK, NO, SE und LU, jeweils nur 2026–2028. Die kulturellen Nachweise behandeln den Vierkerzen-/Vier-Sonntagsbrauch: [Den Gamle By, Dänemark](https://www.dengamlebyaarbog.dk/article/view/135885), [Oslo kommune ausdrücklich zu norwegischen Traditionen](https://www.oslo.kommune.no/english/welcome-to-oslo/norwegian-society/christmas-in-oslo/), [Visit Sweden](https://visitsweden.com/what-to-do/culture-history-and-art/swedish-traditions/christmas/swedish-christmas-best-holiday-season/), [Luxemburger Regierungsportal](https://luxembourg.public.lu/en/society-and-culture/festivals-and-traditions/christmas-tradition-luxembourg.html) und [Erzbistum Luxemburg](https://cathol.lu/en/news-en-1/lavent-quatre-semaines-pour-attendre-noel).

Die bestehende DE/AT-Adventsregel **ab 1950** wird durch `preserveLegacyAdvent` ausdrücklich erhalten. Sie darf nicht versehentlich auf das neue Dreijahresfenster gekürzt werden. Andere Länder werden durch diesen Beitrag nicht automatisch für Advent freigeschaltet.

### Dokumentierte Quellenfehler und Abrufgrenzen

- Die rumänische Patriarchatsseite nennt in ihrer **westlichen** Tabelle für 2027 fälschlich den 28. April. Dieser Tag ist ein Mittwoch. Die aktive Regel nutzt nur die zutreffende **östliche** Tabelle dieser Quelle; westliches Ostern 2027 bleibt nach dem unabhängigen westlichen Kalender der 28. März. Der Verifier weist die falsche Übernahme ausdrücklich zurück.
- Der griechisch-orthodoxe Paschalion stimmte in der Webrecherche überein, der direkte Originalabruf lieferte HTTP 403. Der indexierte ROEA-PDF-Link lieferte HTTP 404. Beide besitzen keinen erfundenen Hash und sind keine aktive Originalquelle.
- Der russische staatliche Kulturbeleg lieferte beim direkten Abruf HTTP 503 und bleibt inaktiv.
- Gute kulturelle Belege zu Finnland und Griechenland bleiben inaktiv, weil FI und GR derzeit nicht zu den 71 wählbaren Produktländern gehören. Kulturbelege allein schaffen keinen neuen unterstützten Kalenderstaat.

## Prüfung und verbleibende Arbeit

Aus diesem Verzeichnis:

```sh
python3 verify.py
python3 verify.py --capture-dir /path/to/private-captures --product-root /path/to/product --report verification-results.json
```

Die erste Variante prüft Daten, Scope und Erwartungen ohne private Originaldateien. Sie meldet dafür ausdrücklich null geprüfte Originalhashes und keinen Produktdatei-Abgleich. Der dokumentierte vollständige Lauf prüfte **827 Assertions**, darunter **149 Osterfälle**, **130 Adventfälle**, **34 Originalhashes**, beide veröffentlichten Datumstabellen sowie die unveränderten Weihnachtsbytes. **Alle 13 gezielt falschen Mutationen** wurden abgewiesen. `verification-results.json` enthält die genauen Ergebnisse.

Das sind Daten- und Regelprüfungen. Die neun zusätzlichen `integrationCases` in `culture-cases.json` verlangen eigenständige Produktprüfungen für Regionswechsel, Sprachen, leere beziehungsweise irreführende Providerdaten, Mehrfachmotive, gleiche Festidentität an unterschiedlichen Tagen, Ersatzruhetage und unveränderte Arbeits-/Ferienkalender. Dieser Beitrag behauptet keinen bereits ausgeführten Browser-, nativen oder Renderer-Test.

Die 98 Weihnachtsregeln bleiben bytegleich:

```text
contracts/holiday-festival-identities.json
SHA-256 5bbd8dbc910feaeecb8287877bbddfceade7e05299a1212c8da20010c1ee45aa
```

`coverage-gaps.json` führt **alle 71 Länder ausdrücklich mit `complete: false`**. Es enthält positive Bereiche, ausgeschlossene automatische Verallgemeinerungen und weiter zu prüfende Bereiche. Dazu gehören insbesondere spanische Restgebiete/Sonntage, Schweizer Gemeinden und weitere Montagsbräuche, Triesenberg, die örtlichen Luxemburger und belgischen Bräuche, der schwedische Haupttag Samstag, zusätzliche christliche Gemeinschaftskalender, weitere Adventländer und alle neu nicht belegten Jahrgänge. Die bestehenden Ferien-/Feiertagslücken bleiben zusätzlich im bisherigen Kalender-Monitoring bestehen. **Kein neues Monitoring wird angelegt und kein offener Bereich als vollständig geschlossen.**

Ein Quellbeleg plus unabhängige Datumsberechnung ist nicht automatisch eine zweite unabhängige kulturelle Bestätigung. Wo eine solche zweite Prüfung noch fehlt, bleibt sie Bestandteil der offenen Abdeckung; der technische Erfolg des Pakets darf nicht als abschließende weltweite Kulturprüfung ausgelegt werden.
