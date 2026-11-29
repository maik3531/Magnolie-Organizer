# #860 – Martinique: Schulferien und zwei getrennte Osterperioden

29.11.2026. Externer Datenpatch, OpenHolidays API / OpenPotato (ODbL-1.0), nicht auf Magnolie-main anwenden. Anbieterbasis a42b397470b265d3f588fe4d8ec59db04e1e9678, Originalblob e4b24f84ee8b1e45aa99ab16c3b9c5f5376b2386, Datei src/fr/holidays/holidays.school.mq.csv. Aktueller Anbieterzweig lieferte identischen Blob.

Amtliche Quellen: [Académie de Martinique, Kalender 2025/26 (modifiziert 18.11.2024) und 2026/27](https://www.ac-martinique.fr/le-calendrier-scolaire-121727), [Service-Public-Simulator](https://www.service-public.gouv.fr/simulateur/calcul/Dates_Vacances_Scolaires), [Ministeriumsübersicht](https://www.education.gouv.fr/calendrier-scolaire-toutes-les-dates-des-cours-et-des-vacances-100148?annee=8&zone=17). Die regionale Quelle und Service-Public belegen zwei getrennte Osterperioden; die Ministeriumsübersicht lässt die erste aus. Regionale Quelle belegt ausdrücklich schulfreie 7./8. Mai (nicht den gesetzlichen 6. Mai als separaten Schulferientag). Wie vorhandene Anbieterzeilen erster voller Ferientag nach Unterrichtsende, letzter vor Wiederbeginn; abweichende Samstagsstundenpläne getrennt. Keine gesetzlichen Feiertage geändert.

Bestehende Osterferien 2026: Anbieter 28.03.–12.04., regionaler aktualisierter Kalender Unterrichtsende 02.04., Wiederaufnahme 20.04.; korrigiert auf 03.–19.04., gleiche UUID und übrige Felder. Alle anderen Altzeilen unverändert. Der Bestand endet bisher mit Unterrichtsende 04.07.2026.

| Erster voller Tag | Letzter voller Tag | Typ |
|---|---|---|
| 2026-07-05 | 2026-08-31 | FR Vacances d'été (School) |
| 2026-10-21 | 2026-11-02 | FR Vacances de la Toussaint (School) |
| 2026-12-20 | 2027-01-03 | FR Vacances de Noël (School) |
| 2027-02-07 | 2027-02-21 | FR Vacances de Carnaval (School) |
| 2027-03-25 | 2027-03-31 | FR Fêtes pascales (School) |
| 2027-04-21 | 2027-05-02 | FR Vacances de Pâques (School) |
| 2027-05-07 | 2027-05-08 | FR Pas de cours (School) |
| 2027-07-03 | — | FR Fin des cours (EndOfLessons) |

Kein erfundenes Sommerferienende 2027. Keine Einordnung bloßer gesetzlicher Feiertage als Schulferien. Keine Gebietscodeänderung.

Prüfung im kontrollierten V8-Host: 100/112 Basis (fehlende Zeilen und abweichendes Osterintervall), 120/120 Kandidat; 467 tägliche Vergleichsfälle einschließlich der Unterrichtslücke zwischen den Osterperioden, 7/7 Negativmutationen erkannt, exakter Kontext-Hunk-Rundlauf. Die Anzahl der Einzelprüfungen wächst wegen neuer Zeilen. Kein Node-Prozess, Git-apply, globaler UUID-Kollisionscheck oder .NET-/PostgreSQL-/Live-/Produktlauf. [Patch](martinique-school-860.patch), [Prüfer](audit.cjs), [Ergebnisse](results.json). Repro: isolierte Originalkopie, git apply --check, git apply, node audit.cjs ORIGINAL.csv PATCHED.csv. Erst nach Anbieterimport und echter API-Scopeprüfung Produktfreischaltung erwägen. Keine Anbieteränderung oder Produktmerge.
