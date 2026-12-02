# #860 – Windows-Schulbereichsauswahl: geprüfter Teilpatch, 02.12.2026

**Endübergabe:** C#-Quellhost geprüft, keine Produktübernahme oder installierte Windows-Abnahme. Kandidat `f2a14e1fafb0e5def349eaebc2b8a1b112ac6ebd`, Patch-Gitblob `e914377ed875903908b2660a7defc1abf7437702`, SHA-256 `3a5b558bb9ec7ad4370997918feb0d09e8e1d7d0cb7af5087436c761bb1a872f`.

- [CI 46816902753, Job 143240691365](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46816902753/job/143240691365): completed/success, Kandidat exakt gebunden; [Originalauszug](./ci-original-excerpt.log) von den fünf erfolgreichen Regionalhash-Prüfungen bis einschließlich Generatorcheck.
- Vorher zwei getrennte kompilierte 0/1-Reproduktionen: Parser lehnt `schoolScopes` mit „Bridge-Feld ungültig.“ ab; direkt aufgerufener Worker wählt `synthetic-de-sn` anstelle des ausdrücklich gewählten zweiten Profils. CI fordert genau diese Fehlermeldungen, die erwarteten Exitcodes und JSON-Ergebnisse.
- Nachher 161/161 beschriftete Prüfgruppen, null Fehler, .NET-Laufzeit 8.0.34; alle fünf neuen Gruppen bestanden (Parser/Worker, direkter Worker, ungültige Requests, unverfügbare/benachbarte Schulbereiche, Legacy/endlicher Katalog). Alle drei Builds ohne Warnungen und Fehler. Tatsächliche C#-Methoden auf Linux-Quellhost mit Offline-HTTP, keine installierte Windows-/WinForms-/WebView-Abnahme.
- Alle fünf Regionalpatch-Hashes, Patchanwendung und Rückwärtscheck, unverändertes Quellenregister und Generatorprüfung (36 Katalogländer, 3028 Einträge, 10 generierte Dateien) bestanden. Die vorhandene Host-Prüfgruppe der 20 UI-Sprachen ist grün; kein neuer visueller oder installierter Sprachnachweis. Kein Nachweis vollständiger 71-Länder-Abdeckung.
- [Repositoryguard 46816902746](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46816902746): completed/success, beide Jobs grün, gleicher Kandidat.
- Keine neue Quellenfreigabe, keine Löschautorität, keine reale verschlüsselte Speicherung oder Live-Quellenabnahme. Schulbereichsprofile der Regression synthetisch, nicht Produktdaten. Abhängigkeit von fünf Regionalpatches aus `77f27ea4ae0e344c73db819f9ae7eef6a7900af9` unverändert, insbesondere `04-csharp.patch`.

Eigene Reservierung 7335829717 endet mit der Fachissue-Übergabe; GUI-Reservierung 7322773501 bleibt unangetastet. Kein neues Issue, kein main-Merge, kein Release. Nächster Schritt nach frischem Zuständigkeitsabgleich: gemeinsame Capability-Verhandlung, tatsächliche Speicherung, Fixture-Projektion, GUI/Setup/20 Sprachen, sichere Altbestandsablösung und vollständige Länder-/Kulturabdeckung. Vier getrennte Hostteilpatches sind nun geprüft, kein Beleg eines gemeinsam integrierten Endstands.

## Historische Kandidatenbeschreibung (vor CI)

# #860 – Windows-Schulbereichsauswahl (CI-Kandidat; nicht freigegeben)

Frisch main `9863b4871ca1a15f865ce2ee5c8955d805e2b72a`; Basis `77f27ea4ae0e344c73db819f9ae7eef6a7900af9` plus die fünf gebundenen Regionalpatches aus patches/review-regional-integrated-860 (insbesondere 04-csharp.patch, Gitblob e35e5530d5f1e273ec9af665465b1490c0bb4e4b). Die fünf betroffenen Ausgangsdateien sind auf main und Basis blobgleich. {
  "magnolie-organizer-windows/BridgeDispatcher.cs": "6eb734b484afc101a58a8e6397e12dc1ead77926",
  "magnolie-organizer-windows/OfficialHolidayCatalog.cs": "13db8c42ecbcf6efea3216831d06aafa48ad83f8",
  "magnolie-organizer-windows/BridgeDispatcherContract.cs": "482fb85a3d6cfd2a7a34cf80409b7be2ab1d799c",
  "magnolie-organizer-windows/tests/holiday-fetch-coverage.cs.txt": "12e7a369ce886d06f472a477e4a74fd9049613dc",
  "magnolie-organizer-windows/tests/holiday-fetch-coverage.py": "55dead6292a56b052a7879c3dddc79b219a4c781"
}

Quellbefund: Der tatsächliche BridgeDispatcherContract weist schoolScopes als unbekanntes Feld ab; der direkte Worker ignoriert die explizite Wahl und der Router nimmt das erste passende Profil. Kandidat: enger optionaler v1-Request pro tatsächlichem Zielgebiet, explizites Ferienflag und korrelierte Request-ID; genaue geprüfte Profilwahl, negative Quellenbelege ohne ungebundene Schul-HTTP-Ausweichquelle, unabhängige Feiertage und unveränderte Legacy-Antwort. Finite Alt-Kataloge haben keine bestätigte Schulbereichsautorität. Keine neue Quelle oder Löschfreigabe. Drei Produktdateien und zwei Dateien des vorhandenen C#-Testhosts.

Fünf neue beschriftete Gruppen prüfen tatsächlichen Parser/Worker/Router mit synthetischen Profilen und kontrollierten HTTP-Antworten. CI verlangt zwei exakt bezeichnete Vorher-Fehler (Parser und direkter Worker), danach vollständigen C#-Quellhost-Test und unverändertes Register/Generator. Hier nur Quellanker, Gitblob-Gleichheit und textueller Vorwärts-/Rückwärtsvergleich im JS-Isolat bestätigt; noch kein C#-Compiler-/Test-/CI-Erfolg behauptet. Keine installierte Windows-/WebView-/verschlüsselte Speicher-/Live-Quellenabnahme. Reservierung 7335829717, GUI-Reservierung 7322773501 bleibt unberührt. Keine main-Übernahme, kein Release, kein neues Issue.

Nächster Schritt: CI-Originalprotokoll lesen, gegebenenfalls Kandidaten korrigieren, erst nach tatsächlichem Vorher/Nachher-Nachweis und vollständiger Suite Endübergabe. Danach gemeinsame Capability-Verhandlung und tatsächliche Speicherung, GUI/Setup/20 Sprachen, Altbestandsablösung sowie 71-Länder-/Kulturabdeckung.
