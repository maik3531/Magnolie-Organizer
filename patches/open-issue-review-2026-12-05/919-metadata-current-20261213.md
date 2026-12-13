# #919 / #911 – Aktualitätsnachweis 13.12.2026

Geprüfter main `bd5d285841b9bc1d40a71e674e1a391e9df90f69`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Neuer main `ae099641c8a45a4493daa141823a7dac2fe6f8cd` enthält anschließend ausschließlich Website/Arbeitsstand (#1196), keine Desktop-Webpfade geändert; Compare gelesen, kein erneuter Test. [Fachnachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/919#issuecomment-7679286921), rückgelesen. Geschlossener #911 und Kommentare geprüft; keine passende offene PR-Suchantwort; privater kumulativer Codex-Commit 3d78952346dfc6581e24e0975f35f08b0af5279f öffentlich API 422. Keine Konkurrenz.

## Tatsächlich ausgeführte V8-Prüfung

Unveränderte Funktionen probe/patchSource/edits aus [Originalharness](https://github.com/maik3531/Magnolie-Organizer/blob/aac87e9e918176c03d66749f9afada4c9ab4df71/patches/calendar-metadata-911-20261205/metadata-regression.cjs), Blob 36771e4fd5c6e4e1db2273c8956b627da48d6582, via Function geladen; nur CLI-Dateizugriff ersetzt durch vollständige gepinnte GitHub-Webdateien. Original-IIFE ohne Startblock, UTC/Eventdoubles, synthetische Buchdaten. Kein Node-CLI, keine echte GUI oder native Speicherung.

| Pfad | Gitblob | Vorher | Nach engem vorhandenem Patch | Rücknahme |
|---|---|---:|---:|---|
| magnolie-organizer/web/anwendung.js | 02405db081f5221aa63aa41a4ce550f9e66de08d | 7/15 | 15/15 | exakt |
| magnolie-organizer-windows/app/web/anwendung.js | b7d016c7a121abe6c6f31d57ed02ae28700d9d41 | 7/15 | 15/15 | exakt |

Acht rote Bedingungen je Desktop: eigene spezielle Objektschlüssel, primitive spezielle Schlüssel, Arrayobjekte, Normalisierungs-/JSON-Roundtrip, Merge eigener rechter Schlüssel, spezielle Namespace-Schlüssel, Sync-Merge und Ganzbuch-Roundtrip. Alle 15 nach Patch grün, darunter gewöhnliche Merge-Konfliktpriorität, Secretfilter, Schlüssel-/Namespace-/Tiefen-/Arraygrenzen, getrennte Terminidentitäten, unveränderte Prototypen. Original-Patchblob ee06017e2a34fdfa02d49d2cf8254cb61bf4a382: vier Kontext-Hunks je eindeutig, Rückrekonstruktion beider vollständigen Texte exakt. Kein lokaler Git-Apply (DNS blockiert). SHA256 des ursprünglichen Patches laut alter Übergabe 53d99e636db2422b0f72656526eeb2d069dcddfba98b38c48224a261bb42e0c8, nicht neu berechnet.

Weitere bekannte Sync-Konsumenten weiterhin Object.assign: Linux Zeilen 7376/35611, Windows 7145/34319; heute nur statisch gelesen. Tag-Quellen enthalten die ursprünglichen Anker; ältere Releaseproben nicht wiederholt. **Nicht den engeren Teilpatch zusätzlich zum kumulativen Fix anwenden.** Keine neue Produktpatchvariante. Codex muss den vollständigen kumulativen Fix auf aktueller Basis integrieren; #919 native Paket-/SaveACK-/Reopen-Prüfung offen. Keine persönliche Datenmutation oder tatsächlicher Nutzerverlust nachgewiesen.
