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
