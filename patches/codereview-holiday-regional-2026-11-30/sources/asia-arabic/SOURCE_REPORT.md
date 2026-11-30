# Zusätzliche Schulkalender Asien und arabische Profile

Geprüft am **30. November 2026** für Magnolie #860. Dieses Paket ergänzt **31 echte Ferienintervalle in neun Länderprofilen**, führt **elf zusätzliche Schulbereiche** ein und erweitert den vorhandenen Bereich `AE-MOE`. Es beruht auf dreizehn vollständig abgerufenen Primärquellen mit SHA-256-Bindung. Der gemeinsame Produktkatalog, Generator und die Oberflächen wurden hier nicht verändert.

## Fertiger Datenbeitrag

| Profil | Geltung | Neue Intervalle | Zeitlicher Umfang |
|---|---|---:|---|
| CN | Beijing: Pflichtschulstufe und nichtpflichtiger Sekundarbereich getrennt; Shanghai: Grund- und weiterführende Schulen | 6 | Schuljahr 2026/27 |
| IN | KVS-Regionalverbände Chennai und Ernakulam getrennt | 6 | Schuljahr 2026/27 |
| JP | Reguläre Ferien der städtischen Pflichtschulen von Yokohama; an Oberschulen angegliederte Mittelschulen ausdrücklich ausgenommen | 8 | Schuljahre 2026 und 2027, einschließlich Winter 2027/28 und Schuljahresende März 2028 |
| AE | Schülerinnen und Schüler an Schulen nach dem Ministeriumslehrplan, vorhandener Bereich `AE-MOE` | 6 | Veröffentlichte Schuljahre 2027/28 und 2028/29 |
| EG | Schulen nach dem Kalender für voruniversitäre Bildung | 1 | 23.01.–04.02.2027 |
| KW | Schulen nach dem Bildungskalender des Ministeriums | 1 | 24.01.–04.02.2027 |
| JO | Öffentliche, private und UNRWA-Schulen, soweit sie dem veröffentlichten Ministeriumskalender folgen | 1 | 05.01.–23.01.2027 |
| SY | Schulen im Geltungsbereich des Ministeriumsrundschreibens vom 18.11.2026 | 1 | 13.01.–21.01.2027 |
| SD | Schulen nach dem Kalender des Landesbildungsministeriums im Bundesstaat Gezira | 1 | 07.02.–13.02.2027 |

Alle neuen Zeilen haben `art=school-holiday`, `providerType=School`, `temporalScope=FullDay`, `nationwide=false` und genau einen ausdrücklich benannten Schulbereich. Die Enddaten sind einschließlich. Namen und Geltungshinweise liegen in Englisch, Deutsch und der örtlichen Sprache vor. Schulanfänge, Prüfungszeiträume, Unterrichtsschluss und Sommeranfänge ohne veröffentlichtes Ende wurden nicht zu Ferienintervallen umgedeutet.

## Entscheidende Quellen- und Grenzprüfungen

### China

Die [Bildungskommission Beijing, 京教办〔2026〕4号](https://jw.beijing.gov.cn/xxgk/2024zcwj/2024qtwj/202604/t20260417_4588623.html) veröffentlicht unterschiedliche Ferienanfänge. In der Pflichtschulstufe reichen die Winterferien vom **18. Januar bis 21. Februar 2027**, im nichtpflichtigen Sekundarbereich vom **25. Januar bis 21. Februar**. Im Sommer beginnt die Pflichtschulstufe am **6. Juli**, die andere Stufe am **13. Juli**; beide enden am **31. August**. Hochschulen und Erwachsenenbildung werden daraus nicht abgeleitet. Der kommunale Vorbehalt für spätere Notfallanpassungen bleibt im Eintrag sichtbar.

Die [Bildungskommission Shanghai, 沪教委基〔2026〕14号](https://edu.sh.gov.cn/xxgk2_zdgz_jcjy_05/20260605/19ca2cb2e10a47fe86047bcc0bfdd0e8.html) nennt **23. Januar–21. Februar 2027** sowie **1. Juli–31. August 2027**. Die Unterschiede zu beiden Beijing-Stufen werden nicht vereinheitlicht.

### Indien

Die beiden amtlichen KVS-Regionalstellen veröffentlichen eigene Tabellen: [Chennai](https://rochennai.kvs.gov.in/en/holiday-list/) und [Ernakulam](https://roernakulam.kvs.gov.in/en/holiday-list/). Chennai nennt Sommerferien **3. Mai–20. Juni 2026**, Ernakulam **9. April–28. Mai 2026**. Die Herbstferien liegen in beiden Verbänden am **15.–24. Oktober 2026**. Der Winter endet in Chennai am **2. Januar 2027**, in Ernakulam bereits am **1. Januar**; Beginn ist jeweils der **23. Dezember 2026**. Die veröffentlichten Tageszahlen 49/10/11 beziehungsweise 50/10/10 stimmen mit der unabhängigen inklusiven Zählung überein.

Die Bereiche bezeichnen Schulträger-Regionalverbände, keine pauschalen Kalender für Tamil Nadu oder Kerala. Insbesondere wird `IN-CG-DL` nicht als Feiertags-Elternbereich übernommen.

### Japan

Die [kommunale Schulordnung Yokohama](https://cgi.city.yokohama.lg.jp/somu/reiki/reiki_honbun/g202RG00001153.html) legt in Artikel 4 Standardferien fest. Artikel 3 grenzt die erfassten Schulen ab und nimmt die an Oberschulen angegliederten Mittelschulen nach Artikel 49 aus. Genau diese Einschränkung steht in Bereichsname und Eintragskommentar. Schulleitung und Bildungsbehörde dürfen gemäß Artikel 4 genehmigte Änderungen vornehmen; daher gibt es keine vollständige schulgenaue Abdeckungszusage.

Die [beschlossene Änderung, veröffentlicht mit Stand 5. Oktober 2026](https://www.city.yokohama.lg.jp/kosodate-kyoiku/kyoiku/plankoho/kyouikukoho/202604.html), verlängert die Sommerferien ab Schuljahr 2027 bis **31. August**. Für Sommer 2026 bleibt das Ende **26. August**. Der Datensatz ist eine begrenzte Anwendung veröffentlichter Regeln für zwei Schuljahre, keine beliebig fortgeschriebene Ferienformel.

### Vereinigte Arabische Emirate

Der [dreijährige Ministeriumskalender](https://www.moe.gov.ae/en/guides/Pages/academic-calendar-2026-2028.aspx) nennt für 2027/28 **11.–17. Oktober 2027**, **13. Dezember 2027–2. Januar 2028** und **27. März–2. April 2028**. Für 2028/29 nennt er **16.–22. Oktober 2028**, **11. Dezember 2028–1. Januar 2029** und **29. März–1. April 2029**. Die ausdrückliche Veröffentlichung erlaubt diese Daten, ohne spätere Jahre zu errechnen.

Die bereits vorhandenen detaillierten 2026/27-Schülerferien bleiben unverändert. Ihr PDF grenzt Unterrichtswochen enger ab als die Übersichtsseite mit angrenzenden Wochenenden. Das Paket überschreibt insbesondere **12.–16. Oktober 2026** nicht durch **12.–18. Oktober**. Die zusätzlich aufgenommenen Folgejahre verwenden dagegen genau die jeweils ausdrücklich veröffentlichten Gesamtzeiträume. Das bleibt im Kommentar erkennbar.

### Ägypten, Kuwait, Jordanien und Syrien

Für Ägypten berichtet der [amtliche Oberste Universitätsrat über die Verabschiedung des voruniversitären Schulkalenders](https://scu.eg/news/%D9%88%D8%B2%D9%8A%D8%B1-%D8%A7%D9%84%D8%AA%D8%B1%D8%A8%D9%8A%D8%A9-%D9%88%D8%A7%D9%84%D8%AA%D8%B9%D9%84%D9%8A%D9%85-%D9%8A%D8%AA%D8%B1%D8%A3%D8%B3-%D8%A7%D8%AC%D8%AA%D9%85%D8%A7%D8%B9-%D8%A7%D9%84-4/). Übernommen wird nur die beidseitig datierte Halbjahrespause, keine Sommerzeit aus unterschiedlichen Prüfungsdaten. Sonderkalender internationaler Schulen bleiben unzertifiziert.

Der [Bildungskalender Kuwaits](https://www.moe.edu.kw/pages/calendar) enthält auch Personalurlaub, Prüfungen und Anmeldefristen. Aus diesem gemischten Kalender wird ausschließlich die explizite Schul-Halbjahrespause übernommen. Der folgende Unterrichtsbeginn am 7. Februar wird nicht als weiterer Ferientag eingetragen.

Die amtliche [Jordan News Agency Petra](https://petra.gov.jo/bands/index.php/ar/news/2027-7) veröffentlicht die Ministeriumsankündigung mit einer ausdrücklich begrenzten Winterpause. Der separat genannte Sommerbeginn am 21. Juni 2027 hat kein veröffentlichtes Ende in dieser Quelle und erzeugt daher kein Ferienintervall.

Die amtliche [Syrian Arab News Agency SANA](https://sana.sy/education/2638350/) veröffentlicht das Ministeriumsrundschreiben vom 18. November 2026. Seine Halbjahrespause wird verwendet; ältere oder abweichende Datumsangaben aus anderen Seiten werden nicht übernommen.

### Sudan: Bundesstaat Gezira

Die [amtliche Kalenderseite des Landesministeriums](https://gmoe.gov.sd/?page_id=2736) verlinkt das [unterzeichnete Original des Entscheids 105/2026 vom 8. Oktober 2026](https://gmoe.gov.sd/wp-content/uploads/2026/11/1000028505-1.jpg). Die Tabelle wurde direkt im Originalbild gelesen. Ihre erste Ferienpause für alle Schulstufen reicht von **Sonntag, 7. Februar, bis Samstag, 13. Februar 2027**. Beide Wochentage passen zu den gregorianischen Daten.

Eine spätere Zeile nennt den **8. Mai 2027** als Beginn der zweiten Pause, aber kein Ende. Diese Zeile erzeugt keinen Ferienzeitraum. Die umliegenden Prüfungszeilen werden ebenfalls nicht übernommen. Der neue Bereich gilt nur für Schulen nach diesem Kalender in Gezira; er wird weder auf Khartoum noch auf ganz Sudan ausgedehnt. Eine automatische Texterkennung wird nicht als Ersatz für die erfolgte Sichtprüfung behauptet.

## Öffentliche Feiertage und Vollständigkeit

Alle bestehenden Einträge, Quellenmetadaten, `publicYears`, `publicCoverage`, `schoolCoverage`, `allowAllRegions`, `workingDays` und `workingDaySources` bleiben gegenüber dem geprüften Ausgangskatalog unverändert. Kein neues Schuljahr erhält dadurch einen Vollständigkeitsstatus.

Jeder neue Schulbereich erhält `publicParentRegions: []`: Es gibt **keine zusätzlichen** Elternbereiche für Arbeitgeber, Behörden oder Religionsgemeinschaften. Bereits landesweite `Public`-Zeilen des Länderprofils bleiben unabhängig davon gültig. Eine leere Elternliste darf bei der Integration deshalb weder durch eine beliebige Behördenregion ersetzt werden noch landesweite Feiertage unterdrücken. `AE-MOE` bleibt ein vorhandener, getrennter Bereich.

`schoolYears` nennt lediglich Kalenderjahre mit belegten Einträgen. Beispielsweise zertifizieren drei veröffentlichte Pausen eines Schuljahres nicht automatisch sämtliche Schulen, alle lokalen Abweichungen oder ein vollständiges bürgerliches Kalenderjahr.

## Auslieferung und Reproduktion

- `reviewed_facts.json`: eigene normalisierte Fakten und Bereichsdefinitionen.
- `sources.json`: Primärquellen, endgültige URLs, Abrufzeit, Originalantwortgröße und SHA-256; Vollseiten sind nicht beigefügt.
- `asia-arabic-country-shard.json`: vollständige Ersatzprofile ausschließlich für die neun betroffenen Länder gegen den gebundenen Ausgangskatalog.
- `additions.json`: dieselben neuen Zeilen und Metadatenänderungen als additive Integrationsgrundlage.
- `profile-notice-deltas.json`: vorher/nachher für Geltungshinweise und veraltete Einschränkungen.
- `integration-contract.json`: Grenzen und sichere Zusammenführungsregeln.
- `verify.py`: unabhängig transkribierte Grenzen/Dauern, Erhaltungsprüfungen, Quellenbindung und gezielte negative Fälle.
- `research-disposition.json`: Kandidaten und belegte Gründe, warum andere Profile hier nicht erweitert wurden.
- `MONITORING_GAPS.md`: lesbare Restlückentabelle für alle 29 beauftragten Länderprofile mit Bereich, Schultyp, Jahren, Quelle, Blocker und nächstem Prüfschritt.

Die vollständige 71-Länder-Ausgangsfassung hat SHA-256 `c34a78429f1fdd8747b5752642831d9921be05dc8f88f86ab52aef5c5e9464b2`. Der Builder verweigert eine abweichende Fassung. Auf einer bereits anderweitig erweiterten Fassung dürfen die Vollprofile nicht unbesehen ersetzt werden; dafür stehen die additiven Daten und Vorher-/Nachher-Deltas bereit.

```bash
python3 build.py --base-catalog /path/to/contracts/holiday-official-catalog.json
python3 verify.py --base-catalog /path/to/contracts/holiday-official-catalog.json
```

Mit `--private-source-root /path/to/private/captures` prüft `verify.py` zusätzlich die dreizehn gespeicherten Originalantworten, kurze textuelle Datumsanker und die Verknüpfung der Gezira-Seite mit dem geprüften Originalbild. Die Sichtprüfung des Bildes ist ausdrücklich als solche protokolliert. Ohne die privaten Dateien meldet der öffentliche Modus die Rohquellenprüfungen als übersprungen. Er behauptet keine erneute Prüfung des aktuellen Webseitenstands. Dynamische Webseiten können bei einem neuen Abruf abweichende Hashes haben; die gespeicherten Hashes binden die tatsächlich geprüften Antwortbytes.

Die lokalen Ergebnisse belegen die Quellen- und Datenprüfung dieses Pakets. Produktintegration, Plattformtests und neue CI-Läufe sind nicht Teil dieses Agentenbeitrags.
