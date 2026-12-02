# #860 – Mehrere Kalenderquellen, begrenzte Datenfreigaben und Quellenwechsel

Stand: 30. November 2026. [Verbindliche Nutzerlenkung](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7273885147).

## Entscheidung und Arbeitspriorität

Magnolie soll mehrere Quellen verwalten und für jeden angefragten Kalenderbereich ausschließlich passende, nachgewiesen korrekte Daten verwenden. Vor weiteren OpenHolidays-Datenreparaturpatches stehen der Vergleich geeigneter Originalquellen und eine dokumentierte Quellenentscheidung. Die bisherige Serie einzelner Anbieterwertkorrekturen ist kein dauerhafter Standardweg.

Diese Entscheidung bedeutet weder eine pauschale Freigabe eines neuen Anbieters noch einen pauschalen Ausschluss sämtlicher OpenHolidays-Daten. Feiertage eines Landes können aus einer anderen Quelle stammen als dessen Schulferien. Eine Freigabe muss an Datenart, Land, tatsächlichen Bereich, Schulträger/-typ/-gruppe, Zeitraum und konkrete Quellenversion gebunden sein. Ein nachgewiesener Fehler sperrt den betroffenen Umfang; geprüft korrekte andere Bereiche bleiben nutzbar. Kulturregeln werden getrennt geführt.

Der Nutzer hat ausdrücklich verlangt, dies in #860 zu dokumentieren, damit andere Bearbeiter nicht als nächsten Schritt erneut einen bloßen OpenHolidays-Korrekturpatch erstellen. Die jüngste Lenkung ersetzt ältere widersprechende Folgeaufträge. Bestehende Fehlerbelege, Schutzmechanismen und Zuständigkeiten bleiben relevant. Das bestehende Monitoring bleibt bis zur vollständigen, mehrfach geprüften Abdeckung aktiv.

## Geprüfter Ausgangsstand und Grenzen

Produkt-main wurde am 30.11.2026 unverändert als `8b319a8fa90a59f3124554b5275a3b340b1cdc62` gelesen. Der regionale Reviewstand ist `853c6f61d6d39b321ebf061f4d9df6b358556d52`, zuletzt geprüftes Produktpaket `ce1427f4264d6eb5e363526cfcf69b04c569cb6a`. Diese Untersuchung ersetzt oder verändert dessen eingefrorene Produkt-/CI-Nachweise nicht.

Der [bestehende Regionalpatch](https://github.com/maik3531/Magnolie-Organizer/blob/853c6f61d6d39b321ebf061f4d9df6b358556d52/patches/codereview-holiday-regional-2026-11-30/README.md) besitzt bereits 36 amtlich belegte Profile, 237 konkrete Bereiche und 3.028 datierte Zeilen. Das sind begrenzte geprüfte Datenstände, keine vollständige weltweite Abdeckung und keine bereits erfolgte Übernahme in main.

Die [PT-Quellenprüfung](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7270654595) und der [PT-Anbieterbefund](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7272863006) dokumentieren echte Datums- und Strukturfehler. Davon zu trennen sind eigene Adapter-, Cache-, Export-, Test-, Build- und Paketierungsprobleme. Die 174 Dateien des Regionalpatches sind keine Zählung von 174 Anbieterfehlern. Die wiederholten echten Datenfehler begründen dennoch die neue Priorität.

## Konkrete Quellenkandidaten

Die folgenden Veröffentlichungen bzw. Dokumentationen wurden für diesen Vergleich am 30.11.2026 gelesen. Ein Eintrag in dieser Tabelle ist ein Kandidat mit überprüfter Herkunft und beschriebenem Umfang, noch keine Produktfreigabe sämtlicher enthaltenen Termine.

| Datenbereich | Originalquelle / Format | Entscheidung und Grenzen |
| --- | --- | --- |
| DE, allgemeine Landesferien | [KMK-Ferienkalender 2026/2027](https://www.kmk.org/service/ferienregelung/ferienkalender.html): HTML und angebotene ICS-Dateien für alle 16 Länder | Konkreter Pilot für einen direkten amtlichen Import. Sachsen gegen [REVOSax 2026/2027](https://www.revosax.sachsen.de/vorschrift/21547-VwV-Bedarf-und-Schuljahresablauf-2026-2027) prüfen. Bewegliche Tage, einzelne Schulen/Schularten und Inselsonderregeln sind gesondert abzugrenzen. |
| PL, Schulferien | [MEN-Jahreskalender 2026/2027](https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego-20262027) mit PDF und [Winterferien nach Woiwodschaft](https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20262027) als HTML | Geprüfte direkte MEN-Daten in den vorhandenen amtlichen Datenpfad übernehmen. Drei Wintergruppen genau auf die 16 Woiwodschaften abbilden; besondere Unterrichtsenden nicht als allgemeine Ferien ausgeben. Keine Abhängigkeit von einer vorgeschalteten Anbieterübernahme. Bestehende Ownership beachten. |
| CZ, Schulferien | [MŠMT: Organisation des Schuljahres](https://msmt.gov.cz/organizace-skolniho-roku): HTML, Bezirkszuordnung und Schuljahres-PDF | Amtliche Daten je Schuljahr übernehmen. Maßgeblich ist der Bezirk des Schulstandorts, einschließlich Prager Teilgebieten. Der vorhandene Herbstbefund für 2027 wird durch die Prüfung der anderen Jahresfassung 2026/2027 nicht automatisch geschlossen. |
| PT, öffentliche Regelkalender und abgegrenzte weitere Schulformen | Diário da República: [8368/2024](https://diariodarepublica.pt/dr/detalhe/despacho/8368-2024-873447631), geändert durch [9989/2025](https://diariodarepublica.pt/dr/detalhe/despacho/9989-2025-932720956) und [10430/2026](https://diariodarepublica.pt/dr/detalhe/despacho/10430-2026-1160677001); amtliche HTML-Tabellen / Veröffentlichungen | Einen versionierten direkten Kalender aus Basis und Änderungen erstellen. Klassenstufe, Schulart, Semesterorganisation und konkrete regionale Geltung bleiben Auswahlmerkmale. Festland nicht auf Madeira/Azoren ausweiten. Unterrichtsende begründet ohne Beleg kein vollständiges Sommerferienintervall. |
| FR, Schulferien | [Bildungsministerium: Le calendrier scolaire](https://www.data.gouv.fr/datasets/le-calendrier-scolaire): amtlicher Datensatz und ICS nach Zonen, Korsika sowie mehreren Überseegebieten | Direkten maschinenlesbaren Bezug für genau geprüfte Gebiete/Jahre bewerten. Ferienbeginn nach Unterricht und Wiederbeginn am Morgen korrekt normalisieren. Angegeben ist Licence Ouverte 2.0. Bestehende FR-Daten und Schulgruppengrenzen erhalten. |
| GB, Bank Holidays | [Amtlich dokumentierte API](https://www.gov.uk/help/reuse-govuk-content), [JSON-Feed](https://www.gov.uk/bank-holidays.json) für England/Wales, Schottland und Nordirland | Geeigneter direkter amtlicher Aktualisierungsweg für diesen begrenzten Datenbereich; amtliche GB-Daten sind im Reviewpaket bereits vorhanden. Bank Holidays sind keine Schulferien- oder pauschale individuelle Arbeitsfreiheitsgarantie. Die Dokumentation nennt die Open Government Licence. |
| Weitere Länder, begrenzter Feiertagsvergleich | [Nager.Date-Dokumentation](https://github.com/nager/Nager.Date/blob/main/README.md) und [Bedingungen des gehosteten Dienstes](https://nagerholidays.com/legal/termsofservice) | Vergleichskandidat für Land und erste Verwaltungsebene, kein pauschaler Ersatz für Gemeinden, Bezirke oder Schulferien. Aktuell v4; v3-Supportende laut Dokumentation 31.01.2027. Hosted-Service-Bedingungen getrennt von der Code-Lizenz prüfen; kommerzielle API-Nutzung verlangt laut Bedingungen Sponsoring. Frühere konkrete Magnolie-Befunde vor einer Freigabe erneut prüfen. |
| Weiter geeignete OpenHolidays-Bereiche | [OpenHolidays FAQ](https://www.openholidaysapi.org/en/faq/), [Originalquellen](https://www.openholidaysapi.org/en/sources-europe/) | Geprüfte Bereiche dürfen erhalten bleiben. Aufbereitete Daten stehen laut FAQ unter ODbL. Fehlerfreiheit nicht aus Offenheit, HTTP-Erfolg oder dem bloßen Vorliegen einer Quellenliste ableiten. |

Die KMK dokumentiert, dass die Länder ihre übrigen Ferientermine an sie übermitteln. KMK und Landesquelle sind daher nicht automatisch zwei unabhängig erhobene Wahrheiten. Ihr Vergleich kann aber Übertragungs-, Aktualisierungs- und Importfehler sichtbar machen. Dasselbe gilt für zwei APIs, die denselben amtlichen Kalender aufbereiten.

Bei PL/CZ/PT wurde in diesem Vergleich kein amtlicher JSON-/ICS-Feed als Voraussetzung unterstellt. Ein zentral geprüfter, versionierter Import der zuständigen HTML-/PDF-Veröffentlichung ist ebenfalls möglich. Vier native Plattformen sollten nicht unabhängig voneinander dieselben wechselnden Webseiten auswerten.

## Regeln für die Auswahl und Datenqualität

Die Quelle erhält keine globale Markierung „fehlerfrei“. Stattdessen wird ein nachweisbarer Umfang freigegeben:

- Quelle, ursprünglicher Herausgeber, genaue URL und konkrete Revision bzw. Rohdatenhash.
- Datenart und fachliche Bedeutung: Public, Bank, Optional, Observance, School, Unterrichtsbeginn/-ende sowie Teilereignisse getrennt.
- Land, Verwaltungsebene und tatsächliche Elternbeziehungen; bei Bedarf Schulträger, Schule, Schulart, Klassenstufe oder weitere exklusive Kalendergruppe.
- Kalender-/Schuljahr, gültiger Zeitraum, Publikations-/Änderungsstand und Datum der letzten fachlichen Prüfung.
- Fachlicher Status getrennt von Erreichbarkeit: geprüft passend, teilweise vorhanden, ungeprüft, widersprüchlich/gesperrt, veraltet bzw. zurückgezogen oder noch nicht veröffentlicht.
- Vollständigkeitsnachweis für einen Bereich getrennt von einzelnen positiven Terminen. Nur ein belegter vollständiger Umfang kann eine begrenzte Ersetzung zuvor eigener importierter Daten rechtfertigen.
- Nutzungsbedingungen, Attribution und bekannte Abhängigkeiten von weiteren Quellen.

Für einen Abruf wählt die gemeinsame Logik zunächst nur Kandidaten mit passender Geltung, Version, Datenart und ausreichendem Prüfstatus. Unter geeigneten Kandidaten ist die zuständige aktuelle Originalveröffentlichung der fachliche Maßstab. Amtliche Herkunft allein ersetzt keine Umfangs- oder Importprüfung.

Ein Ausweichweg darf nur zu einer bereits für denselben Umfang geprüften Quelle führen. Ein erfolgreicher HTTP-Abruf oder mehrere übereinstimmende Kopien machen zweifelhafte Daten nicht korrekt. Ein zweiter Anbieter dient nicht als spontane, ungeprüfte Lückenfüllung.

Widersprüchliche Datensätze werden bis zur Klärung nicht als bestätigt übernommen. Noch gültige geprüfte Bestände können mit ihrem Datenstand weiter angezeigt werden. Ein als falsch erkannter oder amtlich widerrufener eigener Import darf dagegen nicht durch einen bloßen Verweis auf den „letzten guten Stand“ als gültig konserviert werden. Manuelle Nutzertermine und fremde Importe bleiben außerhalb einer automatischen Quellenersetzung.

Dubletten derselben fachlichen Ereignisse sind anhand belegter Identität und Provenienz zu vermeiden. Unterschiedliche Schülergruppen und alternative Kalender werden nicht vereinigt. Eine Quellensperre kann gezielt einen Zeitraum, eine Region oder einen Datentyp betreffen; andere nachweislich korrekte Daten desselben Anbieters bleiben verfügbar.

Die Bedienung bleibt Land → passende Region bzw. Schulbereich/Gruppe. Eine gewöhnliche Einrichtung soll keine Anbieterbewertung durch den Anwender verlangen. Herkunft, letzter Prüfstand und eine konkrete Datenlücke können in der Kalenderinformation verständlich angezeigt werden.

## Umsetzung im vorhandenen Produktaufbau

Der regionale Produktpatch verwendet bereits `contracts/holiday-official-catalog.json` und `tools/generate_holiday_catalog.py` zur gemeinsamen Erzeugung der Python-, C#-, Swift- und Kotlin-Daten. Diese Grundlage weiterverwenden.

Die Architekturprüfung am regionalen Patch zeigt bislang eine weitgehend landesweise Entscheidung zwischen amtlichem Katalog und Onlineanbieter. Swift `HolidayService.fetchResult` und der entsprechende Kotlin-Abruf kehren für amtliche Katalogländer früh zum amtlichen Ergebnis zurück. Ein Land nur wegen neuer amtlicher Schulferien einzutragen, könnte deshalb zugleich dessen bisherigen Feiertagsabruf verdrängen.

Der nächste gemeinsame Vertrag muss die Quellenwahl deshalb mindestens nach **Land + Datenart + fachlichem Bereich + Zeitraum** treffen; bei Schulkalendern zusätzlich nach den erforderlichen exklusiven Gruppen. Die vorhandenen vier Plattformpfade erhalten dieselbe generierte Entscheidung. Amtliche Ferien und geeignete Online-Feiertage desselben Landes dürfen nebeneinander denselben normalisierten Ergebnisvertrag bedienen.

Vorhandene Trennung von positiven Daten und expliziter Abdeckung erhalten: `publicYears`/`schoolYears` sind nicht automatisch `publicCoverage`/`schoolCoverage`. Ebenso bleiben tatsächliche Gebietshierarchien, `allowAllRegions:false`, Cache-Schutz und die bestehenden PL-Sperren wirksam, bis eine belegte Ablösung korrekt integriert ist.

Ein Wechsel der Quelle muss an Quelle, Revision, Gebiet/Gruppe und den verwalteten Import gebunden sein. Gerade beim Ersetzen falscher Ferienintervalle dürfen weder die alte falsche und neue richtige Periode nebeneinander übrig bleiben noch andere Kalenderdaten pauschal gelöscht werden. Quelle und stabile fachliche Identität gehören deshalb in die Ersetzungsprüfung.

Für laufende Aktualisierung den vorhandenen zentralen Aufbereitungs- und Generierungsweg ausbauen. Ein späterer versionierter Datenaktualisierungspfad ist gesondert zu prüfen; aus dieser Entscheidung folgt noch kein neuer Live-Update- oder Vertrauensmechanismus.

## Nächste konkrete Arbeit und Abschlussnachweise

1. Frischen main- und #860-Stand sowie aktuelle Codex-Zuständigkeiten lesen. Quellenvergleich und diese Entscheidung als neue Priorität berücksichtigen; reservierte PL-/CZ-Arbeit nicht doppeln.
2. Gemeinsame Quellenzuordnung pro Datenart und Bereich entwerfen und in den vorhandenen Vertrag integrieren. Vor jeder Umstellung genaue Zuständigkeit, Zeitraum, Aktualität und Nutzungsbedingungen der ausgewählten Quelle belegen.
3. Bekannte Problemumfänge PL/CZ/PT anhand der bereits vorhandenen amtlichen Veröffentlichungen priorisieren. Nicht auf die Übernahme eines Anbieterkorrekturpatches warten müssen. DE/Sachsen bietet mit dem KMK-ICS einen konkreten begrenzten Pilot für einen direkten maschinenlesbaren Adapter.
4. Rohdaten, erwartete normalisierte Daten und Grenzfälle getrennt prüfen: Enddatumsemantik, Jahreswechsel, Änderung einer amtlichen Veröffentlichung, zurückgezogene Daten, falsche Region, fehlende Klasse, leere/teilweise Antwort, veralteter Stand und Quellenausfall.
5. Echte integrierte Pfade prüfen: Feiertage aus A und Ferien aus B desselben Landes, Wechsel zwischen geprüften Quellen, gezielte Sperre einer Region, Cache-/Importersetzung ohne Dubletten oder fremde Löschungen, Offlinefall, Export, Wiederöffnung und Parität der Plattformen/20 UI-Sprachen.
6. Kulturwasserzeichen getrennt mit regionalen Belegen prüfen. Advent braucht keinen Feiertagsdatensatz; Motive und Schulferien erzeugen keinen gesetzlichen Sollzeitabzug.
7. Abdeckungsinventur und Monitoring fortführen. Die Quellenentscheidung und einzelne erfolgreich umgestellte Bereiche schließen nicht die vollständige Länder-, Regions-, Jahres-, Gruppen- und Kulturabdeckung oder die spätere installierte Abnahme.

## Was diese Lieferung belegt

Aktuelle Originalquellen/Dokumentationen, vorhandene Reviewarchitektur und jüngste #860-Befunde wurden gelesen und gegengeprüft. Die Mehrquellenanforderung und Arbeitspriorität sind dokumentiert. Dieser Stand ist eine Quellenentscheidung und ein konkreter Umstellungsauftrag, kein bereits implementierter Mehrquellenrouter und keine Freigabe aller Inhalte der vorgeschlagenen Quellen.

Die Arbeitsreservierung für genau diese Recherche und Dokumentation endet mit ihrer Issue-Übergabe. Die vollständige Aufgabe bleibt im bestehenden Monitoring offen. Lieferung weiterhin in #860 zur geprüften Übernahme durch Codex; kein Produkt-main-Merge oder Release aus diesem Auftrag.
