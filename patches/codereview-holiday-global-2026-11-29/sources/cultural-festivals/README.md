# Gemeinsame Festidentitäten und regionale Festdaten — #860

Der Nutzer hat präzisiert, dass das **Fest selbst** das Wasserzeichen bestimmt:
Dasselbe Weihnachtsfest verwendet dasselbe Motiv, auch bei anderer Bezeichnung
oder einem anderen Datum. Diese dekorative Aussage ist unabhängig davon, ob der
Tag ein gesetzlicher Feiertag ist. Die eigene Registry enthält deshalb die
stabilen Identitäten `christmas` und `christmas-eve`; beide verwenden das bereits
im Produkt vorhandene, selbst gezeichnete `santa`-SVG. Es werden keine fremden
Bildmotive übernommen.

## Festdatum, Landesauswahl und Arbeitsfreiheit

Die 98 geprüften Regeln betreffen 52 Länder sowie ausdrücklich benannte
Geltungsbereiche. Neue Regeln sind auf 2026–2028 begrenzt; die aus konkreten
Jahresquellen übernommenen KRG-/PS-Regeln gelten zunächst nur 2026. Die bisherigen
sonstigen Länder- und Adventsmotive behalten ihre eigenen Grenzen.

| Beispiel | Festidentität und Anzeige |
|---|---|
| Russland, 6./7. Januar | Vorabend und Weihnachten, gemeinsames Weihnachtsmotiv; kein pauschales westliches Adventsschema |
| Ukraine, 24./25. Dezember | Aktuelle nationale sowie OCU-/UGCC-Datierung; die abweichenden Januarbräuche einzelner Gemeinden werden ohne eigene Wahl nicht zum Landesdefault |
| Libanon, 6. Januar und 25. Dezember | Beide ausdrücklich als Weihnachten bezeichneten Termine verwenden dieselbe Weihnachtsidentität |
| Japan, 24./25. Dezember | Dokumentierter säkularer Weihnachtsbrauch; das Motiv schafft keinen gesetzlichen Feiertag |
| Indien, 24./25. Dezember | Vom Tourismusministerium belegter Festbrauch; unabhängig vom engeren arbeitsrechtlichen Zentralregierungsprofil |
| Dänemark/Norwegen | `jul`/`juleaften` verwenden dieselbe Motivfamilie; die ausdrücklich bezeichneten zweiten Weihnachtstage behalten ihre eigene Datumsregel |
| US, 24. Dezember 2027 | Kulturell `christmas-eve`, obwohl der Bundes-Arbeitskalender an diesem Freitag bereits den Ersatzruhetag `Christmas Day` führt |
| GB/AU/NZ, 27. Dezember 2027 | Arbeitsfreier Ersatztermin ist kein zusätzliches Weihnachtsfest und erhält deshalb aus dieser Registry kein Weihnachtsmotiv |
| Irak/Kurdistan | 25. Dezember nur für die benannten KRG-Bereiche; zusätzlicher 26. Dezember ausschließlich für `IQ-KRG-CHRISTIAN` |

Ein Land wählt hier einen dokumentierten Brauch für die Darstellung. Daraus wird
weder die Religion einer Person noch eine Arbeits- oder Schulbefreiung abgeleitet.
Für China tragen die vorliegenden Belege konkrete christliche Gemeinschaften,
keinen allgemeinen Landesdefault. Das bedeutet nicht, dass dort niemand
Weihnachten feiert. Dasselbe Prinzip gilt für weitere nicht auswählbare
Gemeinschaftskalender.

## Bewusste Gegenbeispiele

Die Laufzeit verwendet **keine Übersetzungssuche und keine Provider-Namen**.
Insbesondere sind folgende Einträge kein automatischer Weihnachtsnachweis:

- `Nativity of Mary` am 8. September in LI/VA;
- `Christmas Day (Observed)` am 28. Dezember in Bulgarien;
- ein Weihnachts-Ferienzeitraum;
- `Boxing Day` oder `Proclamation Day` am 26. Dezember;
- ein beliebiger Bank-, Schulmarker- oder `Observance`-Datensatz;
- der regionale zweite Weihnachtstag in französischen Départements ohne dazu
  passende Auswahl — er wird nicht auf ganz Frankreich übertragen.

MD erhält aus seinem mehrtägigen Weihnachts-Ruhezeitraum nicht automatisch ein
zusätzliches Festdatum am 8. Januar. Ein allgemein vorhandenes Weihnachtsmotiv
aktiviert auch keine Adventsserie. Die vier Adventssonntage bleiben von einer
eigenen Regel abhängig.

## Quellen und Wiederholbarkeit

Die drei Gruppenberichte enthalten die jeweils geprüften staatlichen,
touristischen, musealen und kirchlichen Quellen, Originalhashes und
Geltungsbereichsentscheidungen. Der zusätzliche schwedische Beleg stammt von
Visit Sweden. Fremde Originalseiten und Bilder sind nicht enthalten.

Für alle 35 vorhandenen OpenHolidays-Länder wurde außerdem die echte
2026-PublicHolidays-Antwort gelesen. Die tatsächlich benannten Weihnachtsdaten
wurden **einzeln geprüft und anschließend als ausdrückliche Zuordnungen
festgeschrieben**. Der Recherchefilter ist keine Produktlogik. Die API ist der
Beleg für den jeweiligen Anbieter-Datensatz; das stellt keinen zusätzlichen
Primärrechtsnachweis für alle arbeitsrechtlichen Ansprüche dar.

Die 35 JSON-Antworten in `raw/` sind ausschließlich Daten des ausdrücklich unter
ODbL veröffentlichten OpenHolidays-Angebots. Quelle und Zuordnung stehen in
`openholidays-christmas-research.json`; Lizenz und Attribution stehen in
`OPENHOLIDAYS-DATA-LICENSE.txt` sowie den Produkt-Lizenzhinweisen. Es befinden
sich keine anderen Rohquellen in diesem öffentlichen Verzeichnis.

```sh
python3 -B build_reviewed_registry.py
```

Der öffentliche Builder vergleicht alle 35 enthaltenen API-Originale per SHA-256
und erzeugt aus den geprüften Zuordnungen bytegleich
`festival-identities.reviewed.json`. Er liest die übrigen Kultur-/Kirchenquellen
nicht neu und behauptet keine erneute Prüfung ihrer fehlenden Originalbytes.
Der übergeordnete Integrationsprüfer vergleicht diese Datei bytegleich mit
`contracts/holiday-festival-identities.json` im angewandten Produktpatch.

Der Produktgenerator schreibt denselben begrenzten Regelbestand in beide
`appearance.js`-Dateien. Die UI-Regression prüft unabhängig vorgegebene Termine,
beide Editionen, gemeinsame SVG-Identität, unveränderte Feiertags- und
Arbeitszeitdaten sowie SaveACK/Wiederöffnung.
