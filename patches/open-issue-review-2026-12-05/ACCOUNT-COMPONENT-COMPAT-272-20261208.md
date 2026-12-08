# #272 – Upstream-Komponentengrenze und gemeinsamer Updatevertrag (08.12.2026)

Status: **Quell-/Release-Befund, kein neuer Produktpatch, keine Übernahmefreigabe.** Priorität P1 bleibt. Basis main `70a604472e15420cc06be216391fb8e9c52ca368`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Der kumulative [XPI-Recovery-Patch](https://github.com/maik3531/Magnolie-Organizer/blob/18288780549dcfc1ea9e6061ff41f9f72f345e7d/patches/codereview-272-locked-target-2026-12-08/272-extension-recovery.patch) bleibt separat maßgeblich; keine neue Anwendung oder erneute CI für unveränderten Umfang.

## Neue belegte Upstream-Differenz

| Komponente | In Magnolie gepinnt (Quellstand) | Öffentlich neueste Version | Zulässigkeit |
|---|---|---|---|
| Thunderbird | 158.0.1 | 161.0 laut [Mozilla-Metadaten](https://product-details.mozilla.org/1.0/thunderbird_versions.json) | 161.0 außerhalb alter **und** neuer Providergrenzen |
| TbSync | 5.3.8, integriert 5.3.8.4 | [5.3.9](https://github.com/jobisoft/TbSync/releases/tag/v5.3.9), 21.11.2026 17:20 UTC, nicht prerelease | Upstream 153.0–160.* |
| EAS | 5.3.11, integriert 5.3.11.2 | [5.3.13](https://github.com/jobisoft/EAS-4-TbSync/releases/tag/v5.3.13), 21.11.2026 19:44 UTC, nicht prerelease | Upstream 153.0–160.* |
| Bridge | 1.2.6, min. 140.0 | Magnolie-eigene Quellprojektion | Kein explizites Maximum; allein keine Freigabe |

Tatsächlich gelesene Upstream-Manifeste: [TbSync](https://github.com/jobisoft/TbSync/blob/v5.3.9/src/manifest.json) Blob a0b1e611fe483c836f9ebee83d162ea45bd2a4bd; [EAS](https://github.com/jobisoft/EAS-4-TbSync/blob/v5.3.13/src/manifest.json) Blob f240b1f5833cc1ce6fed8600e71d9b6f9fb7bfee. Beide erlauben **160.***, nicht 161.0. Laut Releasebeschreibungen wurden u.a. Erhaltung lokaler Änderungen bei fehlgeschlagener Migration/Anmeldung und EAS-Serientermin-Synchronisation verbessert; keine Behauptung, dass Magnolie diese Fehler konkret reproduziert hat. Upstream verlangt zusammenpassende Provider. Neue Releases sind stabil markiert, obwohl die XPI-Dateinamen weiter beta enthalten.

Release-API-Assetdigest (keine eigenen Binärdownloads): TbSync tbsync_5_3_9_beta.xpi SHA-256 576f53a3131ff5cad8fbf7391d55790b8cefdd5a71e9d165c47d6c6c311bc0f0; EAS eas-4-tbsync_5_3_13_beta.xpi SHA-256 44225e7fe914dadf3e56e528d2d016c753d379d238a1c2470ec55670b3fdd3ad. Offizielles [Mozilla-Archiv](https://archive.mozilla.org/pub/thunderbird/releases/) listet 160.0 und 161.0. 160.0 ist ein möglicher isolierter Integrationskandidat, **nicht** das aktuellste Thunderbird und **nicht** für Anwender freigegeben. Keine automatische Rückstufung auf ESR/160 nach Profilöffnung mit neuerer Version.

## Konkrete Quellbefunde

Sieben Produktblobs zwischen beiden Pins exakt identisch:
- account_runtime.py ad5a1e3f2ae5b11085c4898a591b073fbc914a1e
- ManagedAccountRuntimeUpdater.cs ee8c8d1829032cb4c3f150efa73d99e23d69611d
- ManagedAccountRuntimeResolver.cs 615e9b2110f7f7bf0bd9719038f6a92e2479e058
- ManagedAccountRuntimePolicy.cs ca8285629549b3cd78be7251df6fe23c6bf28dbc
- ManagedInternetAccounts.cs ff95f4af7c1cb2ad1074fb3fb6689d3a518d5078
- app/thunderbird/manifest.json 143b63714b6f783969e697cd1f01389a2f3a272d
- app/thunderbird/background.js 486c77a581758d7cc8fca80e2e339601b8df829e

1. Der Build verlangt upstream exakt min 153.0/max 157.*; erweitert bewusst ausschließlich den geprüften alten Satz auf 158.*. Ein bloßer Austausch der Versions-/URL-/Hash-Pins auf die neuen Provider würde am bestehenden Manifestguard abgewiesen. Das ist eine statische Schlussfolgerung aus Originalcode und Originalmanifesten, kein tatsächlich ausgeführter Python-Build.
2. Alle drei bisherigen textuellen Integrationsanker (TbSync openManagerTab, focusManagerTab und EAS setupPath) sind in den aktuellen **Tagquellen** jeweils genau einmal vorhanden. Gelesene Blobs: TbSync src/background.mjs 0a744b35b2b71a0a9b4e7c9b919ae9400bbd687d; EAS src/modules/eas-provider.mjs 0dd2a4461e8c61a0a79b62e8eab3dcc194e621c6. Keine Aussage über die heruntergeladenen XPI-Inhalte oder weitergehende Adapter-API-Kompatibilität.
3. `EnsureAvailableAsync` kehrt bei vorhandenem kompatiblem Kandidaten vor Metadatenabruf zurück. `UpdateVersion` wählt bei zu neuer Latest-Version nur das bekannte Profil-/Paketminimum, nicht automatisch die jüngste kompatible Archivversion. `StageAsync` aktualisiert die Runtimebeschreibung, die Provider bleiben Paketquellen. `EnsureStartedAsync` übernimmt eine bereits bereite Gegenstelle ohne Komponentenversionsabgleich. Der vorhandene Recovery-Patch löst diese Vertragslücken nicht. Der derzeitige 161-Ausschluss ist korrekt; ihn nicht umgehen.
4. Beta-Manifeste beider Upstream-Tags enthalten update_url, die Magnolie-Integration entfernt diese bewusst. Unveränderte Upstream-XPIs dürfen nicht installiert werden (Adapter/verwalteter Login/Quellenbindung). #210/#256 geschlossen und weiterhin nicht doppeln; #275 separat; #64 EAS-Aufgabenadapter reserviert, keine Änderung dieser Schnittstellen.

## Nächster konkreter Liefervertrag (Vorschlag, noch nicht implementiert)

- Ein vom Organizer-Vertrauenspfad authentifiziertes **vollständiges** Set mit Generations-ID, explizitem Thunderbird-Release/Build/Signatur, beiden tatsächlich integrierten XPI-Versionen/IDs/Digests, Bridge-Digest/Version, unterstützten Grenzen und Adapter-/Protokollversion. Upstream-Digest ist nicht der Digest des umgebauten XPI. Keine bloße unabhängige Latest-Abfrage je Komponente, kein automatisches Akzeptieren einer älteren Profilversion. Generationsmetadaten gegen die exakten Kandidatenbytes prüfen.
- Zuerst 160.0 + TbSync 5.3.9/EAS 5.3.13 als isolierten **Bau-/Integrationsprüfkandidaten** prüfen, nach frischem Upstreamabgleich. Nur nach Download-Hash, echter XPI-Manifest-/Adapter-/Provider-API-Prüfung, signierter Runtime und bestandener nativer isolierter Matrix darf ein Set in den bestehenden Updatekanal aufgenommen werden. Neuere passende Versionen haben bei späterem Lauf Vorrang. Kein Aufweichen der Grenzen, keine unbewiesene Abkündigung des vorhandenen Sets.
- Prüfen/Herunterladen mit laufender funktionierender Kombination getrennt halten; Offline-/Fehlerzustand lässt bisherige Version und Anmeldungen nutzbar und meldet nicht fälschlich aktualisiert. Aktivierung erst am sicheren Profil-/Prozessübergang; ein Worker je Profil/Generation, generationengebundener Lock und Recovery vor Start, keine Beendigung fremder Thunderbird-Prozesse. Profilversion, ungesendete Änderungen und Datenmigration beachten: XPI-Rollback allein darf nach irreversibler Profilmigration keinen Runtime-Downgrade auslösen. Keine Löschung oder Neuanmeldung als automatischer Migrationsersatz.
- Nativer Soll-/Ist-Readback: tatsächlicher Prozess/Profilowner, Runtimeversion und Build, geladene Add-on-IDs/-Versionen/Aktivität und Bridge-Protokoll; mit vorab verifizierter XPI-Digest-/Generationbindung kombinieren. Provider-Ping oder HTTP-Erfolg alleine genügen nicht. Fehlende alte Readbackfelder als nicht bestätigt behandeln, nicht als Erfolg. Separate Adapterprüfung für #64 ohne konkurrierende Umsetzung.
- Abnahmematrix: aktuelles altes Set + Offline, gültiges vollständig neues Set, 161 mit beiden alten und neuen Providergrenzen (Ablehnung), falsche Version/Hash/ID, fehlender Provider, alte Bridge, neue Runtime/alte XPI und umgekehrt, abgelaufene/unterbrochene Aktualisierung, zwei Prozesse, Wiederholung, Anmeldestatus und ungesendete Daten, Neustart vor/nach Commit, Profil-Floor und nicht rückrollbare Migration. Verifizierte Source-/CI-/Paketnachweise separat, kein echter Accountzugriff ohne passende autorisierte Umgebung.

## Tatsächlich geprüft / Grenzen

Frischer GitHub-Release-, Tag- und main-Abgleich, 7/7 Produktblobidentität, 2/2 aktuelle Upstream-Manifestbereiche und 3/3 Quellanker textuell exakt kontrolliert, zwei Release-Assetdigests aus API und Mozilla-Release-Metadaten unabhängig gelesen. Kein C#/Python-Lauf, keine Binär-/XPI-Downloadverifikation, kein nativer Providerstart, keine neue Implementierung oder Freigabe. Lokales git ls-remote scheitert an DNS (Could not resolve host: github.com); dotnet nicht verfügbar. Eine isolierte spätere CI-Integration ist nicht generell ausgeschlossen. Nächster Schritt: tatsächliche XPI- und Runtime-Integrationsprüfung auf isoliertem CI-Runner, danach enger Set-Vertrag-Patch; bestehende funktionsfähige Generation nicht verändern. Keine Produkt-main-Übernahme, keine Releases, keine Gesamtpause.
