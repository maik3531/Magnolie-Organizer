# #860 – Guadeloupe, Saint-Barthélemy, Saint-Martin: Schulferien 2026/27

29.11.2026. Externer OpenHolidays-Datenpatch, ODbL-1.0, Attribution OpenHolidays API / OpenPotato. Nicht auf Magnolie-main anwenden. Basis a42b397470b265d3f588fe4d8ec59db04e1e9678, Datei src/fr/holidays/holidays.school.gp.csv, Blob 5906c38cab4fdd3e6d25cdd7048f40843b6f24e6; der aktuelle Standardzweig lieferte denselben Blob. Magnolie-main b5b85371ddd1adafd78558f8932d094ce0035228.

Amtliche Grundlage: [regionaler Kalender](https://www.ac-guadeloupe.fr/calendriers/calendrier_vacances_scolaires), [CAEN-Beschluss vom 06.03.2026, PDF](https://www.ac-guadeloupe.fr/media/21487/download), [Service-Public-Simulator](https://simulateurs.boamp.fr/simulateur/calcul/Dates_Vacances_Scolaires). PDF und HTML bestätigen Unterrichtsschluss 25.03.2027 und Wiederaufnahme 12.04.2027; der Simulator bestätigt beide. Die [Ministeriumsübersicht](https://www.education.gouv.fr/calendrier-scolaire-toutes-les-dates-des-cours-et-des-vacances-100148?annee=159&zone=0) nennt widersprüchlich Donnerstag 26.03.2027 (tatsächlich Freitag). Der spezifische CAEN-Kalender ist hier maßgeblich. Die Daten verwenden den ersten vollständigen Ferientag nach Unterrichtsschluss und den letzten vor Wiederaufnahme (wie vorhandene Anbieterzeilen); abweichende Samstagsstundenpläne bleiben getrennt.

| Zeitraum | Gebiete | Art |
|---|---|---|
| 05.07.–31.08.2026 | GP, BL, MF | Sommer |
| 18.10.–02.11.2026 | GP, BL, MF | Allerheiligen |
| 20.12.2026–03.01.2027 | GP, BL, MF | Weihnachten |
| 07.–21.02.2027 | GP, BL, MF | Karneval |
| 04.03.2027 | GP, MF | Mi-carême (nicht BL) |
| 26.03.–11.04.2027 | GP, BL, MF | Ostern |
| 07.05.2027 | GP, BL, MF | ausdrücklicher schulfreier Tag |
| 03.07.2027 | GP, BL, MF | Unterrichtsende, kein erfundenes Sommerende |

Keine gesetzlichen Feiertage (Abschaffung der Sklaverei, Christi Himmelfahrt, Pfingstmontag) zu Schulferien umklassifiziert. Die bestehenden historischen Zeilen bleiben vollständig erhalten; dort bereits vorhandene Überlappungen werden nicht als hier gelöst ausgegeben. Keine Freigabe der 2027/28-Daten. Die Einzeltage 04.03. und 07.05. sind in der bestehenden School/Regional-Konvention erfasst, EndOfLessons getrennt. Die bestehenden Gebietscodes werden nicht erweitert.

Tatsächlich geprüft: 93/147 vorher, 147/147 nachher; 7/7 Mutationen erkannt. Originalpräfix und BOM unverändert, lokale UUID-Eindeutigkeit, Sprachfelder, exakte Termine und Scope, Start-/End-/Nachbargrenzen sowie Kontext-Hunk vorwärts/rückwärts bytegleich in kontrolliertem V8-Host (kein git apply, kein Node-Prozess). [Patch](guadeloupe-school-860.patch), [Prüfer](audit.cjs), [Ergebnisse](results.json). Repro auf isolierter Datenkopie: git apply --check, git apply, anschließend node audit.cjs ORIGINAL.csv PATCHED.csv. Globale UUID-Kollisionsprüfung, tatsächlicher .NET-/PostgreSQL-Import, öffentliche API-Abdeckung, Produkt- und native Abnahme offen. Keine Anbieteränderung oder Magnolie-Produktfreischaltung.
