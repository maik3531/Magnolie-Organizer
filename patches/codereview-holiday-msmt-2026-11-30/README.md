# #860 – Direkter MŠMT-Kalender als zweite verwaltete Schulferienquelle

## Stand

Geprüfte amtliche Quelldaten und Integration in die vier tatsächlichen Abrufpfade. Der vollständige Prüfstand, die gebundenen Kandidaten und die Grenzen stehen in [proof/VERIFICATION.md](proof/VERIFICATION.md). Keine Produkt-main-Übernahme und kein Release.

Die Nutzerpriorität bleibt verbindlich: mehrere passende Quellen verwalten und ausschließlich den jeweils geprüften Umfang verwenden. Dieser Patch ergänzt einen direkten Ministeriumskalender, ohne Ferienwerte des bisherigen Onlineanbieters nachträglich zu korrigieren. Feiertage bleiben ein getrennter Abruf.

## Verhalten

- CZ erhält 76 konkrete Bezirke und zwei explizite Prager Schulferiengruppen. Nur eigene Gebiete erscheinen bei der Länderauswahl; Sprachwahl verändert ihre Identität nicht.
- Die amtlichen Prager Gruppen enthalten genau die veröffentlichten 20 beziehungsweise 37 Stadtteile. Auswahlhilfe erklärt die Zugehörigkeit nach dem Sitz der Schule. Die Nummern 11–22 werden nicht pauschal einer Gruppe zugerechnet.
- Public-Anfragen für beide Prager Schulgruppen nutzen die echte Verwaltungskennung CZ-PR. Schulferien und deren Quellen-/Cache-Identität bleiben an die gewählte Gruppe gebunden. Diese Public-Zuordnung ist keine Elternbeziehung für Schulferien.
- Uneindeutige alte CZ-PR-Schulzeilen bleiben erhalten und werden keinem der neuen Gebiete automatisch zugeordnet. Unbelegte neue Ferienantworten erhalten keine Quellenfreigabe.
- Die separat gelieferte Schulbereichsprüfung aus #860/7275547936 ist vollständig im Generator integriert. Gleichzeitig freigegebene exklusive Scopes dürfen denselben Regions-/Jahresabruf nicht durch Quellenreihenfolge entscheiden.

## Fachlicher Umfang

Direkte Quelle: MŠMT, https://msmt.gov.cz/organizace-skolniho-roku, Schuljahre 2026/27 und 2027/28. Profil `cz-msmt-general`, Scope `general-school-calendar`, 78 Gebiete und 23 veröffentlichte Intervalle. Quellenrevision `311c2e2bd724c7c25d82ba70b0c0ac4be37e9c8d7c88fca3eb42b79ecadb63f1`.

2026 enthält nur Herbst und Weihnachten; 2028 nur veröffentlichte Zeiträume bis 3. September. `schoolCoverage` bleibt leer. Individuelle Schultage, genehmigte Abweichungen, Kindergärten und außerhalb des Profils liegende Schularten werden nicht vollständig erfasst. Das Profil betrifft Grundschulen, weiterführende Schulen, grundlegende Kunstschulen und Konservatorien nach der amtlichen Veröffentlichung. Kulturwasserzeichen bleiben eigenständig.

Die Quelle und die 76 Kompatibilitätskennungen sind in [sources/msmt/README.md](sources/msmt/README.md) dokumentiert. Rohes HTML/PDF und vollständige Dokumenttexte sind nicht Teil der Veröffentlichung. HTML und PDF sind zwei Formate derselben Behörde; wiederholte Abrufe sind keine zweite unabhängige Behörde.

## Anwendung und Bindung

Produktbasis: `8b319a8fa90a59f3124554b5275a3b340b1cdc62`. Aufsetzpunkt ist zuerst der unveränderte Regionalpatch `8ba24948…`, danach der Mehrquellenpatch `b8b62602…`. Dieser zusätzliche Patch enthält den Schulbereichsschutz bereits; dessen Einzelpatch nicht nochmals anwenden.

`verification/apply-review.py --proof /path/to/proof` rekonstruiert beide gebundenen Vorgänger, prüft alle Dateihashes und führt deren unveränderte MEN-Quellen-/Generatorprüfer vor der CZ-Erweiterung aus. Danach prüft und appliziert es den MŠMT-Patch. Die unveränderten Vorgängerprüfer werden nicht an das neue Ergebnis angepasst.

Drei sehr große generierte Quelldateien haben absichtlich keinen Diff-Kontext. Deshalb ist `git apply --unidiff-zero` nur zusammen mit den vollständigen Vorher-/Nachher-Hashes im Manifest vorgesehen. Alle übrigen vorhandenen Dateien behalten normalen Patchkontext.

Zusatzpatch: 24 Dateien, SHA-256 `b7969665a3445081e4b9f745877b1e6599bd94d3507d867b51d59be105e0f442`.

## Wiederholbare Quellenprüfung

Der gespeicherte MŠMT-Snapshot wurde aus den offiziellen HTML- und PDF-Veröffentlichungen abgeleitet. Die Anwendung verwendet diese geprüften Fakten lokal; ein neuer Abruf in der Oberfläche lädt nicht ungeprüft eine inzwischen veränderte Ministeriumsseite nach. Quellenänderungen müssen neu geprüft und als neue Revision aufgenommen werden. Zwei erneute Abrufe der vier Originalressourcen waren identisch; beide Formate stammen weiterhin von derselben Behörde.

## Offener Gesamtauftrag

Das Paket ist ein begrenzter weiterer Quellenumfang. Die komplette Abdeckung aller 71 Länder, Regionen, Schularten/-gruppen, Jahrgänge und Kulturregeln sowie sichere Altbestandskorrekturen bleiben in #860 und im bestehenden Monitoring offen. Keine allgemeine Fehlerfreiheit eines Anbieters oder vollständige Kalenderjahresabdeckung aus positiven Einträgen ableiten. Keine installierte Geräte-, GUI- oder APK-Abnahme aus Service-/DOM-Tests ableiten.
