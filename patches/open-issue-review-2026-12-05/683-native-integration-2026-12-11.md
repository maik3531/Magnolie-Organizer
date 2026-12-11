# #683 – native Legacy-Absence-Integration, 11.12.2026

Basis main `a8bcac2376200a886537e0f38230f3ffcc6665f0`; Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (Mac-Asset 1.0.1 Beta). Originalpatch [c5e69ffd](https://github.com/maik3531/Magnolie-Organizer/commit/c5e69ffdcf5f1e390f7a1812354675565d217e09.patch), ursprüngliche Basis e002438e3594f0102c76f7ca9370ab6602b55584.
 
| Datei | Präimage alt und aktuell | Nachimage Original und Kandidat |
|---|---|---|
| DAVSyncPlanner.swift | e19a366f2516aae3bd594e600d135b5ad0051764 | a1c8649601333c270ffbf94eacc0c1098c32e477 |
| DAVSyncPlannerTests.swift | 5e1ec2d622eac21fa73e68e9eb00e9a66543f45c | c85d663e2834df0577f1db644a417e3dea908b75 |

Vollständige Dateiabrufe vor und nach Integration; identische Git-Blobs. [Kandidat](https://github.com/maik3531/Magnolie-Organizer/commit/d9fbc7760ba4b68e95700bfeac448cb55e99c6e3) auf `review/683-native-legacy-absence-20261211`, exakt ein Commit vor/0 hinter gepinnter Basis, drei Pfade im Compare (zwei Patchdateien, neuer Reviewworkflow). Workflowblob c5ff55ae86b5634c91d2384ecb50ad7803a57d20 exakt rückgelesen; Ref-Update mit erwarteter Elternrevision erfolgreich. Keine neue Produktlogik. Lokaler Git-DNS weiterhin nicht verfügbar (getent hosts github.com ohne Ergebnis); keine lokale git-apply-/Swift-XCTest-Ausführung behauptet.

[CI 48852582391](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48852582391) queued, [Guard 48852582309](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48852582309) in_progress beim Abruf. Soll: native DAVSyncPlannerTests auf Intel und ARM, TZ=UTC und Europe/Berlin, inklusive vollständiger Finalisierung. Keine neuen grünen Laufzeittests behauptet. Früherer Hostnachweis 30/48→48/48 separat. [Fachübergabe](https://github.com/maik3531/Magnolie-Organizer/issues/683#issuecomment-7631327032), Rücklesen bestätigt; eigene Teilreservierung aktiv bis CI-Auswertung. #958 ETag-Hunks nicht bearbeitet; kombinierte Revision, Live-DAV, autorisierter Koordinator und Paketabnahme offen. Reviewworkflow nicht übernehmen. Kein Produkt-main-Merge, Release oder echte Kontooperation.
