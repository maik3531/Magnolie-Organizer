# #146 – native CardDAV-Auswahl am gespeicherten Buchstand (23.12.2026)

Basis: main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0; native Hostdatei Blob 6b2054baa53937e0eb2bd18e5a45b9c8f9514c9a. Reservierung 7980004425. Kein neuer Fachbefund am veröffentlichten Produkt behauptet; fehlendes Integrationsglied der begonnenen Eigenidentitätsarbeit.

## Quellbeleg und Umsetzung

Der native Linux-Host pflegt syncMetadaten.nextcloud.adressbuecher[Quelle].etags mit Original-UID -> Href/ETag. Die zusammengeführte lokale UID ist nicht zwingend diese Original-UID. _dav_syncquelle_setzen bindet Objekt-Href, ETag, Inhaltsformat und Digest, nicht separat die Original-UID. Der neue Auswahlpfad nutzt den tatsächlich bestätigten gespeicherten Buch-/Primärstand, eindeutige Kontakt-/Quellbindung, genau einen passenden Original-UID-Eintrag, starken ETag und bekannte Inhaltsbaseline. Veraltete oder mehrdeutige Metadaten, Konflikte, unpassende Quell-ID/Sammlung und fremde Objekte werden abgewiesen. Keine Ausweichwahl über lokale UID oder alte DAV-Felder.

Native Methoden _eigenidentitaet_dav_auswahl_lesen und _eigenidentitaet_dav_auswahl_pruefen: lesende Objektbeobachtung außerhalb der Buchsperre, anschließende erneute lokale Prüfung von Buch, authentifiziertem Primärstand und Kontogeneration unter Sperre ohne Netzwerk-/Keyring-Abfrage. Keine implizite Kontogeneration, kein Schreibrecht, keine neue Renderer-Schnittstelle. Fehlende oder alte Quellmetadaten verlangen vorhandenen regulären Abgleich bzw. Klärung, keine erratene Bindung. Noch keine Benutzerbestätigung oder Speicherung.

## Anwendung und Nachweis

In genau dieser Reihenfolge auf die angegebene Basis anwenden (unveränderte Vorpatches):
1. 146-native-own-identity-store-local-epoch-20261222.patch – 3943c657dd4714aa11204ab82a973820c4e6714c
2. 146-own-identity-dav-generation-20261223.patch – 74e1884f9c8408691d11837503b3bf9cb2d0e9f3
3. 146-own-identity-dav-generation-status-20261223.patch – a903a6a2d6ce8754251149f0bdf5c5c9b871e9cf
4. 146-own-identity-dav-principal-20261223.patch – 2eee53cdc1cc0a7473bd0f96c152c14792cd6549
5. 146-own-identity-dav-object-20261223.patch – e0e389e6fae80e4bc9f5c14e36a07edff352f798
6. [Neuer Einzelpatch](146-own-identity-dav-selection-20261223.patch) – Blob ac81b70d79b72bb27eb9a1e3af915439f6fc8281, SHA-256 18f30815cd7ae3c8340569bd04747e308f7a9bdc7a39f7ad04b25852f656181e.

[Finaler CI-Originaljob](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51252265969/job/158314237454), CI-only Commit c13d8d702a52e21e470c6fda33f5ca34143f13f4. Alle sechs Blob-/Git-Apply-Checks und Anwendungen, Diffcheck, py_compile grün. 27 neue Auswahltests in 3,37 s und 93 bestehende Objekt-/Saved-Book-/Epoch-Tests in 4,60 s, insgesamt 120 bestanden. Erstlauf 51252005160 scheiterte bei Testimport (sys.path); korrigiert nur Testfixture/Import, kein Produktcodewechsel. [Separater Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51252265992) 2/2 success (windows-update und storage am CI-only Baum, nicht Windows-Paritätsnachweis). CI-only Workflow nicht übernehmen. Lokaler Git-Zugriff scheiterte an DNS, GitHub-API/CI verwendbar.

## Grenzen und Folge

Native Python-Hostpfade mit synthetischem Provider und verschlüsselter Primärdatei; neuer Auswahltest nutzt synthetisch gesetzten nativen Saved-Book-Beobachter, bestehende Saved-Book-Tests prüfen Writer. Keine echte Provider-/Geräte-/Paketabnahme, kein separater Vorher-Negativtest für die neu eingeführte API. Noch keine Aktivierung und keine dauerhafte Entscheidung. Nächster Teil: ausdrückliche native Auswahlbestätigung und Bindung an SaveACK/privaten Speicher; endgültige Revalidierung und Verbrauch unter derselben Buchsperre, kein Netzwerk/Keyring darin. Externer Credentialwechsel über Neustart und nicht beobachtete A-B-A-Grenzen, Restore/Export/Paketgate, Windows-Parität und persönliche Erinnerungsprojektion offen. Kein main-Merge, kein Release.
