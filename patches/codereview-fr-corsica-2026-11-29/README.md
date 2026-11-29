# #860 – Korsika: belegte Schulferien 2026/27 in Anbieterquelle ergänzen

29.11.2026. Externer OpenHolidays-Datenpatch (ODbL-1.0; Attribution: OpenHolidays API / OpenPotato). **Nicht auf Magnolie-main anwenden.** Datenbasis a42b397470b265d3f588fe4d8ec59db04e1e9678; CO-Dateiblob 3003767404d50b8fc4c5456ed9b5003bb0c540a4, identisch zum früheren Basiscommit 65673ec67926c7819deac742ed78ae548d83272c. Magnolie-main b5b85371ddd1adafd78558f8932d094ce0035228.

Die tatsächliche Datei endet mit Unterrichtsende 04.07.2026. Amtliche Kalender: [Académie de Corse](https://www.ac-corse.fr/calendrier-scolaire-122048), [Service Public 2026/27](https://www.service-public.gouv.fr/particuliers/actualites/A18563), [2025/26](https://www.service-public.gouv.fr/particuliers/actualites/A17114?lang=en), [amtlicher Simulator, Pont de l’Ascension](https://www.service-public.gouv.fr/simulateur/calcul/Dates_Vacances_Scolaires). Die Fakten werden in der vorhandenen Anbieterkonvention wiedergegeben: erster vollständiger Ferientag nach Unterrichtsende, letzter vollständiger Tag vor Wiederaufnahme. Für Schüler ohne Samstagsunterricht beginnt die freie Zeit früher; keine individuelle Schultypzuordnung behauptet. Brücke 06.–09.05.2027 gemäß amtlichem Simulator (nach Unterricht am 05.05., Wiederaufnahme 10.05.; die Académie bestätigt den unterrichtsfreien 07.05.). Sommer 2026 Ende anhand bestätigter Wiederaufnahme 03.09.2026. Sommer 2027 nur EndOfLessons am 03.07.2027, keine erfundene Rückkehr. Einzelne lokale schulfreie Tage/Prüfungsausnahmen und das Schuljahr 2027/28 sind hier nicht vollständig inventarisiert.

- 2026-07-05 bis 2026-09-02 – Sommerferien
- 2026-10-18 bis 2026-11-01 – Allerheiligenferien
- 2026-12-20 bis 2027-01-03 – Weihnachtsferien
- 2027-02-14 bis 2027-02-28 – Winterferien
- 2027-04-11 bis 2027-04-25 – Frühjahrsferien
- 2027-05-06 bis 2027-05-09 – Brückentage zu Christi Himmelfahrt
- 2027-07-03 (Unterrichtsende) – Unterrichtsende

Die bestehende CO-Kennung und sämtliche ursprünglichen Zeilen bleiben unverändert. Der Patch betrifft keine anderen Dateien. Die tatsächliche FR-CLI-Konfiguration auf API-Basis bd07111f622e80e95ef6cfd9bde3fe6e058d5336 verweist auf den Ordner holidays; ImportManager iteriert dort *.csv. Kein zusätzlicher Konfigurationspatch erforderlich. Kein gehosteter API-Abruf und kein .NET-/PostgreSQL-Import in diesem Lauf.

Tatsächlich ausgeführt: 20/49 vor, 49/49 nach; 7/7 absichtliche Mutationen erkannt. Lokale IDs, Scope CO, Grenztage, Jahreswechsel, Altbyte-Erhalt, exakter Kontext-Hunk-Rundlauf (kein git apply). [Patch](corsica-school-860.patch), [Prüfer](audit.cjs), [Ergebnisse](results.json). Repro: Kopie des Anbieter-Checkouts patchen; git apply --check und git apply ausführen; anschließend node audit.cjs ORIGINAL_CHECKOUT PATCHED_CHECKOUT/src/fr/holidays/holidays.school.co.csv. Die kontrollierten Tests wurden im V8-Host ausgeführt, nicht als Node-Prozess. Globale UUID-Kollisionsprüfung, Anbieterimport, Produkt- und native Abnahme offen. Anbieter muss importieren und tatsächliche FR-CO-Abdeckung prüfen; keine Cache-Löschbefugnis aus dem Patch ableiten. Eigener enger Quellenumfang fertig, #860 bleibt für andere Regionen und Produktintegration offen.
