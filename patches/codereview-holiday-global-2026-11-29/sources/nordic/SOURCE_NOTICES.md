# Quellen, Attribution und Veröffentlichungsgrenzen

Refs #860. Prüfstand: 29. November 2026. Das Paket veröffentlicht eigene Programme, eigenständig normalisierte Kalenderfakten und Quellen-/Hashmetadaten. Es enthält keine vollständigen fremden Webseiten, PDFs oder extrahierten Quellentexte. Quellenbezug und Änderungen sind ausdrücklich gekennzeichnet; eine amtliche Billigung wird nicht behauptet.

## Quellenmatrix

| ID | Herausgeber / Originalquelle | Verwendungszweck und Grenze |
|---|---|---|
| `dk-law` | [Retsinformation, Gesetz Nr. 214 vom 6. März 2023](https://www.retsinformation.dk/eli/lta/2023/214/pdf) | Benannte dänische Feiertage, Abschaffung des Großen Bettags und räumliche Abgrenzung; keine Freigabe fremder PDF-Volltexte |
| `dk-prayer-abolition` | [Retsinformation, Verordnung Nr. 270 vom 7. März 2023](https://www.retsinformation.dk/eli/lta/2023/270/pdf) | Bestätigung der Abschaffung als Feiertag ab 2024 |
| `dk-bank` | [Danmarks Nationalbank, Bank holidays](https://www.nationalbanken.dk/en/what-we-do/stable-prices-monetary-policy-and-the-danish-economy/bank-holidays) | Datierte Bankkalender 2026/2027; zusätzliche Banktage werden nicht als allgemeine Feiertage übernommen |
| `dk-vejle-school` | [Vejle Kommune, Ferier og andre fridage i skoleåret](https://www.vejle.dk/da/service-og-selvbetjening/borger/boern-skole-og-familie/skole-og-uddannelse/skoleliv/ferier-og-andre-fridage-i-skoleaaret/) | Ausschließlich veröffentlichte kommunale Ferienintervalle einschließlich beider Grenzen; kein landesweiter Schulkalender |
| `no-law` | [Lovdata / NAV, Lov om helligdager og helligdagsfred](https://lovdata.no/nav/lov/1995-02-24-12) | Benannte norwegische Feiertage; gewöhnliche Sonntage verbleiben im Arbeitswochenmodell |
| `no-may-law` | [Arbeidstilsynet, Lov om 1. og 17. mai](https://www.arbeidstilsynet.no/regelverk/lover/lov-om-1-og-17-mai/) | Eigenständige gesetzliche Grundlage für den 1. und 17. Mai |
| `no-bank` | [Norges Bank, Oppgjørsdager](https://www.norges-bank.no/tema/Norges-Banks-oppgjorssystem/Oppgjorsdager/) | Datierte Bankkalender 2026/2027 und Bestätigung der Überschneidung am 17.05.2027; Heiligabend bleibt Bankhinweis |
| `no-oslo-school` | [Oslo kommune, Ferie og fridager i skolen](https://www.oslo.kommune.no/skole-og-utdanning/ferie-og-fridager-i-skolen) | Öffentliche Oslo-Schulen, getrennte Schulstufenwahl am Wahltag; AKS und individuelle VGS-Ersatztage sind nicht pauschal abgedeckt |

Alle acht Quellen wurden am 29. November 2026 abgerufen. Präzise UTC-Abrufzeiten, ursprüngliche und gegebenenfalls endgültige URLs, Byteanzahl und SHA-256 stehen in `source-manifest.json`. Dessen `rawFile`-Angaben sind Zuordnungen zum separat vorhandenen lokalen Prüfarchiv; die Dateien sind im öffentlichen Paket nicht enthalten.

## Rechte und eigene Bearbeitung

Für keine dieser vollständigen Quellenkopien wird hier eine pauschale Publikationslizenz beansprucht. Amtliche Herkunft, die öffentliche Abrufbarkeit einer Seite und eine im Gesetz geregelte Datumsangabe werden nicht gleichgesetzt mit freier Wiederveröffentlichung der zugehörigen HTML-/PDF-Ausgestaltung. Es wurde für dieses Nordic-Paket keine allgemeine Lizenz für fremde Bilder, Logos, Datenbankstrukturen oder redaktionelle Volltexte festgestellt. Solche Bestandteile werden nicht veröffentlicht.

Die eigene Bearbeitung besteht aus der Auswahl endlicher, belegter Termine, ISO-Datumsformaten, präzisen Geltungsbereichen, eigenen Übersetzungen/Kurzbezeichnungen und Erläuterungen. Die sieben Osterabstände sind gesetzlich definiert; die beiden verwendeten Osteranker werden durch die datierten Zentralbankkalender bestätigt. Spätere öffentliche Jahrgänge werden nicht extrapoliert. Die beiden Oslo-Sommerintervalle werden transparent aus den veröffentlichten letzten und ersten Schultagen abgeleitet.

Die maschinenlesbare `source-rights.json` dokumentiert für jede Quelle dieselbe vorsichtige Grenze: Herausgeber ist genannt, Volltextpublikation ist ausgeschlossen, eine darüber hinausgehende Wiederveröffentlichungslizenz wird nicht behauptet. Die Lizenz des übergeordneten Projekts wird dadurch nicht auf fremde Originalinhalte ausgedehnt.

## Vollprüfung gegenüber Faktenprüfung

Ein vollständig bestandener lokaler Prüflauf setzt die wirklichen Originalbytes voraus und gleicht sie mit dem Quellenmanifest ab. Die öffentliche Option `--without-captures` reproduziert und prüft nur die normalisierten Fakten; sie lässt die Originalbyte- und HTML-Inhaltsprüfung sichtbar aus. Die getrennten Berichte und der README-Ablauf verhindern, dass diese beiden Aussagen verwechselt werden.
