# #441 – Desktop-Frontend-Identität, 08.12.2026

[Fachübergabe](https://github.com/maik3531/Magnolie-Organizer/issues/441#issuecomment-7528905304); [Drei-Dateien-Patch](https://github.com/maik3531/Magnolie-Organizer/blob/84093703fb322cb3f20d44e43dd6839ec953f7ac/patches/review-441-anniversary-frontend-20261208/441-frontend-candidate.patch); [CI](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48144100265/job/147753254658) @ da0d75664df60dcaa8911b6db8b2d2f987409b03. Produktbasis main 70a604472e15420cc06be216391fb8e9c52ca368, Release v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Patchblob d0b7be63141708b865b85ffa3f44002931ae9f2f, SHA-256 21a5372cda0660ab93f999e3f7ed27c4c8d533eba8c19658e396f4e755aa71b8.

## Befund und Korrektur

Originalmethoden syncSammlungenAbgleichen und jahrestageStarkIdentisch je Plattform auf Release/main textidentisch. Linux Blobs main a00934c27315e2629cbde28ea9ecad9fcdcf03dd / Release f61b99afa2011f57b0d504378ef008bb3cbe2bd3; Windows cf164c65c01d030362318268bafff98186797510 / 234660842c215f55f3374da28e3821bf12de8b7f. Gleiche Jahrestags-UID aus verschiedenen Kalendern konnte Einträge bei Normalisierung und Syncabschluss zusammenfallen lassen. Patch qualifiziert Identität nach Kalenderquelle, trennt UID und lokale ID, erhält lokale Änderungen und lokale Löschung im laufenden Sync, lehnt Mehrdeutigkeit vor Mutation ab. Kontakt-only unveränderte Kalenderdaten; tatsächlicher Linux-Providervertrag erlaubt neue ungebundene Kontaktgeburtstage. Keine neue Dialogpflicht. Ergänzt den Python-Vorabguard aus Kommentar 7525891189, ersetzt ihn nicht; Reviewworkflow nicht übernehmen. #826 nicht wiederholen, #958 separater reservierter ETag-Clientumfang.

## Tatsächlich ausgeführte Prüfungen

- CI 48143122832: fehlende generierte Zeitzonendatei, keine Produktreproduktion.
- CI 48143432291: Original 62/80, Kandidat 80/80, beide Birthday-Display-Läufe grün, 160 Windows-Web-Kontaktprüfungen grün; Zusatztest Linux fehlender generierter i18n/de.js.
- Endlauf 48144100265: Original 62/80 (18 neue rote Fälle), Kandidat 80/80 (24 neue und 56 bisherige Fälle); beide Birthday-Display-Läufe, contact-copy-birthday.js 160 je Webquelle plus eine gemeinsame Prüfung, JSON 321/321, nativeHostAcceptance false. Beide node --check; Git apply/check --whitespace=error, reverse check, diff check; Repositoryguard 48144100351 2/2 success. Vorhandene Produktgeneratoren für beide Zeitzonendateien und deutschen Linux-PO-Katalog verwendet; keine Tests entfernt, Patchblob unverändert. Logauszug: [441-frontend-48144100265.log](441-frontend-48144100265.log).

## Grenzen und Folge

Ubuntu-JSDOM mit tatsächlichen Webquellen und kontrollierter Bridge; keine native Windows-/Linux-Geräte-/Paketabnahme, kein Live-DAV, keine vollständige Jahrestags-Tombstone-/ETag-/SaveACK-Implementierung. Keine Serverlöschung aus lokaler Löschprobe ableiten. Eigene Teilreservierung 7526595550 beendet, vollständiger typisierter bidirektionaler Sync bleibt offen. Kein Produkt-main-Merge oder Release.

## Frischer Gesamtstand

108 offene Issues exakt mit Inventar abgeglichen, sechs offene PRs #960/#959/#957/#953/#952/#951; 94 mindestens teilweise fachlich bewertet, 7 Nachfolgezuordnungen, 7 Einzelprüfungen offen. GitHub-Release v2.0.34 (05.12., 10:18:36 UTC) Linux/Windows/KDE/Handbuch 2.0.34; Mac/Tablet 1.0.1 Beta unter gleichem Tag, keine stabile Mac-Freigabe daraus ableiten. Notes 1.0.22 Direktrelease v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Quelltag notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. F-Droid 1.0.21 nur zuletzt indexierter offizieller Stand, Store/Play nicht frisch verifiziert. Main unverändert. #912 erneut vier exakte Vollquell-Hunk-Vorwärts-/Rückwärtsprüfungen 4/4: beide Desktopquellen Release/main weiterhin ohne Fix; bestehender Patch b48504de unverändert anwendbar, private Integration und Linux-Nachweis aus #912 gültig getrennt, Rest #917. Keine erneute Implementierung oder Schließung. #691 Budgetfix integriert, #128 WLAN-Vertrag ohne Magnolienbaum beachten, #958 nicht doppeln. Keine Gesamtpause, #860 und Gesamtbestand offen.
