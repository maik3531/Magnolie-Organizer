# #146 – Native Bestätigungstransaktion für gespeicherte DAV-Auswahl (23.12.2026)

Basis: main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0; native Hostdatei Blob 6b2054baa53937e0eb2bd18e5a45b9c8f9514c9a. Eigene Teilreservierung 7981427454.

## Umsetzung
Native-only Methode `_eigenidentitaet_dav_auswahl_bestaetigen` im tatsächlichen Linux-Host. Vor der ausdrücklichen Entscheidung erstellt der vorhandene private Store ein einmaliges Auswahl-Token auf dem tatsächlich gespeicherten Buch-/Primärstand. Der vertrauenswürdige native Aufrufer muss die konkrete Auswahl präsentieren und exakt True zurückgeben; kein Renderer-Boolean oder importierter Beleg. Kein Dialog und keine Netzabfrage unter der Buchsperre. Nach Zustimmung wird genau dieselbe CardDAV-Auswahl erneut lesend beobachtet und mit dem ursprünglichen Beleg verglichen. Unter Buchsperre nochmals lokale Revalidierung einschließlich Store-Objektidentität, danach Verbrauch des ursprünglichen Tokens (nicht eines neu ausgestellten). Abbruch, Ausnahme oder Kontextwechsel führen zur Tokenbereinigung, ohne neu zu speichern. Keine zusätzliche Schreibfreigabe. Primärbuch bleibt beim Bestätigen bytegleich.

## Anwendung
Auf genannte Basis in dieser Reihenfolge; erster Patch ersetzt die ältere Speicherfassung, alle anderen additiv:
1. 146-native-own-identity-store-local-epoch-20261222.patch – 3943c657dd4714aa11204ab82a973820c4e6714c
2. 146-own-identity-writer-20261222.patch – 4e95d060417528c9ff2893abfcee370ae40b2e7a
3. 146-own-identity-source-hold-20261223.patch – 91df1ce78f75e3eb0d59157f1eba62d1c7ba3e5e
4. 146-own-identity-dav-generation-20261223.patch – 74e1884f9c8408691d11837503b3bf9cb2d0e9f3
5. 146-own-identity-dav-generation-status-20261223.patch – a903a6a2d6ce8754251149f0bdf5c5c9b871e9cf
6. 146-own-identity-dav-principal-20261223.patch – 2eee53cdc1cc0a7473bd0f96c152c14792cd6549
7. 146-own-identity-dav-object-20261223.patch – e0e389e6fae80e4bc9f5c14e36a07edff352f798
8. 146-own-identity-dav-selection-20261223.patch – ac81b70d79b72bb27eb9a1e3af915439f6fc8281
9. [Neuer Teilpatch](146-own-identity-dav-confirm-20261223.patch) – Blob 74d319909ed788c4cc8c8336ec627ce69cd31262, SHA-256 affb34fa90e24e6ec6e0c7a25f996fe72d6b6c3a6e6b6f0964f8d5023d0bded1.

## Tatsächliche Prüfungen
[Originaljob 158342916572](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51261024276/job/158342916572) success, CI-only Commit 2ea00759dafdab26f805081089b57db7a691f0c5 direkt auf main. Alle neun Patchblob- und SHA-256-Ausgaben, git apply --check und Anwendung, diff --check und py_compile erfolgreich. **16 neue Tests in 2,35 s + 168 bestehende Tests in 6,99 s = 184 bestanden** (Auswahl, Objekt, Writer, temporärer Hold, lokale Epoche, Store, gespeicherter Buchstand). Separater [Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51261024082) 2/2 success am CI-only Baum, nicht Nachweis der Windows-Parität des Patches. Checkout-Node-20-DeprecationWarning. Kein separater Vorher-Negativtest; neue Methode existiert zuvor nicht. Lokaler Git-Zugriff DNS-Fehler, API/CI verfügbar. CI-only Workflow nicht übernehmen.

## Grenzen und Folge
Tatsächliche Hostmethode, verschlüsselte Primärdatei, privater Store und Native Save-Chain; synthetische Dialogantwort, native Provenienz-Pin-Callback und Providertransport. Noch keine konkrete GTK-Oberfläche oder Aktivierung im normalen Ablauf. Keine echte Provider-/Geräte-/Paketabnahme. Nächster Schritt: tatsächlichen nativen, nicht aus importierten Feldern abgeleiteten Provenienz-Pin und Lebenszyklus-/Startup-Anbindung einschließlich erneuter Credential-/Principalprüfung außerhalb Buchsperre (externe Credentialwechsel über Neustart und unbeobachtete A-B-A-Grenzen), dann explizite GTK-Auswahl und Restore-/Export-/Paketgrenzen, Windows-Parität und persönliche Erinnerungsprojektion. Keine neue Pflichtbestätigung für gewöhnlichen Abgleich. Keine vollständige Lieferung, kein main-Merge, kein Release.
