# #272 – kumulativer Integrationskandidat (09.12.2026)

Basis: main 63cfe4b374f519cf9bc8502e1bc1b47c8bb71d3e; letzter stabiler Release v2.0.34 @ a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Vergleich zum bisherigen main 70a604472e15420cc06be216391fb8e9c52ca368: ausschließlich sieben #75-Diagnose-/Arbeitsstanddateien, keine Produktquellen betroffen.

Die drei bereits gelieferten Teilpatches 8113d531d2a804047c99547df81809d467b4588d, 3ca3e7e24a53f6f292e0905d3f0e60379e693198, 713e4c8886b674a29fe756699b9a86085b471af0 werden hier ausschließlich als gemeinsame Testbasis kombiniert. Keine alte Workflow-/Arbeitsstanddatei übernommen. Jeder betroffene Basispfad ist auf altem und neuem main exakt blobidentisch bzw. in beiden nicht vorhanden. Einzige interne Pfadüberschneidung: tests/Program.cs; Recovery erweitert den Einstieg, Readback registriert eine Gruppe am anderen Ende. Der exakte unabhängige Readback-Einfügepunkt wurde zuerst gegen dessen vollständigen Postimage geprüft, danach auf Recovery-Postimage angewandt. Die weiteren Produkt-/Testblobs sind unverändert aus den jeweiligen Kandidaten übernommen.

Noch kein integrierter Testerfolg bei Erstellung. Die Review-CI prüft auf Windows den regulären CoreTests-Build, native synthetische Dateisperren/Recovery, 30 C#-Vergleichsfälle, den Node-Umgebungstest mit 28 kontrollierten Komponentenfällen und den Produktbuild. Kein Paketbau, keine Installation, keine Thunderbird-/Provider-/OAuth-Abnahme. Kein produktiver Aufruf von managed-components, keine native Prozess-/Profilownerbindung oder authentifizierte Soll-/Digest-/Aktivierungslogik. Drei bereits gelieferte Teilpatches bleiben fachlich maßgeblich; diese kombinierte Prüfbasis nicht zusätzlich dazu einspielen. Nur Produkt-/Teständerungen zur späteren Übernahme, Reviewworkflow und Bericht ausschließen.

Quell-/Testpfade:
- Paket 1: magnolie-organizer-windows/ManagedInternetAccounts.cs – ff95f4af7c1cb2ad1074fb3fb6689d3a518d5078 → 32e8921c6a79695ba05b350d9bf9323947fe661a
- Paket 1: magnolie-organizer-windows/tests/ManagedAccountComponentProcessTests.cs – neu → 0ddc1fae43af0fd83d9cb01acfc2a1d12650c543
- Paket 1: magnolie-organizer-windows/tests/ManagedAccountComponentRecoveryTests.cs – neu → 58112f57e2266cc20e6a1cd3b87ddfe05a3c7437
- Paket 1: magnolie-organizer-windows/tests/ManagedAccountComponentSetTests.cs – neu → e170973d7aea9305dc8f764a4a77b2ec429e1828
- Paket 1: magnolie-organizer-windows/tests/ManagedInternetAccountsTests.cs – 706e5cfe4af7de94a946b248a6620ebe674a3eaf → c723d671d8803e9fda24ab548ab40489c271c53c
- Paket 1: magnolie-organizer-windows/tests/ParentLockRecoveryProbe272.cs – neu → cd6e95224a7b2400ffd7d44b2d66183159c7b19f
- Paket 1: magnolie-organizer-windows/tests/Program.cs – c5c17b6e0cdc2fd4cf9dfe1a0392478d87d36b9d → 9a97ee75a4612d03e1f7babc0634b7a7e1932cf7
- Paket 2: magnolie-organizer-windows/app/thunderbird/api.js – 3eebb043adcf7a2a1b939525d645d8d34daa5100 → 6c12b1de7a7e412466ae6f73643b28afe120f76d
- Paket 2: magnolie-organizer-windows/tests/thunderbird-components.js – neu → 0ea29cebb623f0e4c01ce52b66427d9d302333fb
- Paket 2: magnolie-organizer-windows/tests/thunderbird-environment.js – bd8b4ddfa4c666767fd9ea4303164d38f887780d → c7f88b67185ce001c61e5d6c091ede6327d14311
- Paket 3: magnolie-organizer-windows/ManagedComponentReadback.cs – neu → 0198aa39bfb61c4249f2c3da14087ab513b9c393
- Paket 3: magnolie-organizer-windows/tests/CoreTests.csproj – a2f5eebde1e7318fd001b17ab2ada06c502707d0 → 27a6ac1a4be8584712a7b8560e7fa146f6536263
- Paket 3: magnolie-organizer-windows/tests/ManagedComponentReadbackTests.cs – neu → 283dd8f91d2ef1f6915dc322640d1af0503147a7
- Paket 3: magnolie-organizer-windows/tests/Program.cs – c5c17b6e0cdc2fd4cf9dfe1a0392478d87d36b9d → fd52ce7ae13fccc5c7643a8be79319f633265e77
