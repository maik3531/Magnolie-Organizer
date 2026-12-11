# #272 – Vertrauensgrenze der Komponentengeneration, 11.12.2026

Basis: öffentlicher main b4e12c4e37eb6bb0aae7b2e766820285fd86a912, v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, kumulativer Reviewstand 4bf97b781580a8eac6e0cf2e5b7d1e961d35e319. Main-Diff seit d44737f762d590e93cea52c7597b3d5580cefa14: ausschließlich Linux-Telefonquelle/Test und ARBEITSSTAND.md; keine Windows-Produktänderung. Keine erneute Anwendung der unveränderten Teilpatches.

## Tatsächlich gelesene Quellen
- ManagedInternetAccounts.cs main ff95f4af7c1cb2ad1074fb3fb6689d3a518d5078; kumulative Reviewquelle 7f5e8c4b1a0c693683658b690ad1f0a82a1d8a11. Der bereits geprüfte separate GENERATION-BOUND-STAGING.patch 4298f330e1a496456fc57c430e9bb34db3aed9a8 ist kein produktiver Aufrufer.
- MozillaCodeTrust.cs 0ec2747c8235df4efb1169e25bd23dac123a488e: vorhandene WindowsCodeTrust-Validierung prüft WinVerifyTrust und SimpleName, derzeit Mozilla. Nicht gleichbedeutend mit verbindlicher Magnolie-Herausgeber-/Paketidentität.
- Build.ps1 488d5323fc36128ac0c511b39152aa8d8c0c7cd8 und Signing.Common.ps1 9c93c8c6138a9a446aca78041ff2d859eb5673d2: offizieller Signierpfad bindet EXE und DLL an den vollständigen konfigurierten Herausgeber-Subject samt Zeitstempel. Hosted/Cross-Transport ist keine Signaturfreigabe. Der frühere GENERATION-BUILD-Teilpatch bindet die Erwartungsressource an die DLL, prüft sie vor/nach Signierung; die Ressource allein ist keine unabhängige Laufzeit-Vertrauensquelle.
- WindowsUpdateService.cs: signierte Update-Metadaten/Installer-Digest sind keine unmittelbare Authentifizierung der zur Laufzeit geladenen Assembly. ManagedAccountRuntimeUpdater: Mozilla-Signatur und MAR-Staging sind kein Provider-/Bridge-Vertrauensnachweis.

## Entscheidung / Grenze
Der tatsächliche Magnolie-Herausgebernachweis der ausgelieferten Direct-Assembly und der native Store-Paket-/Identitätsnachweis sind in [#647](https://github.com/maik3531/Magnolie-Organizer/issues/647#issuecomment-7491587100) noch nicht belegt. Keine privaten Signaturdaten abgefragt, kein Publisher geraten, keine beliebige gültige Signatur und kein frei konfigurierbarer Subject als Ersatz. Keine Aussage über die Signatur eines nicht untersuchten veröffentlichten Binaries. Keine neue Implementierungsreservierung oder Produktänderung in diesem Lauf.

## Nächster konkreter Schritt
1. Autorisierte, unabhängig gebundene Direct-Signeridentität bzw. tatsächlichen Store-Vertriebsweg/Paketidentität feststellen; Store-EXE und paketierte App nicht gleichsetzen. Unsigned Reviewfixtures strikt getrennt von Produktionsautorisierung.
2. Erwartungsressource ausschließlich aus authentifizierten, zur tatsächlich geladenen Assembly gehörenden Bytes lesen; Pfad-/Dateiaustausch und falsches Image abweisen. Validierung vor neuem Staging/Aktivierung, kein automatisch gelockertes Trust-Gate. Existierende funktionsfähige Kombination und Kontodaten erhalten.
3. Positivprobe mit tatsächlich authentifizierter Test-/Release-Identität und Negativfälle (fremder gültiger Herausgeber, gleichversioniger Byteaustausch, fehlende/falsche Ressource, nicht bestätigte Store-Identität), dann Aufruferbindung, Aktivierungs-/Readiness-/Rollback-Matrix und kumulativer Gegenlauf. Keine produktive Signatur oder Installation aus diesem Auftrag.
4. Vor Implementierung Zuständigkeit erneut im Fachissue prüfen. #647 bleibt eigenständig; dessen Abnahme nicht doppeln.

Der vorherige native Staging-Prüflog wurde inzwischen in der Inventarablage gespeichert und heute unter Blob b51601a021468b09e28029f27fb8c400aa44a1b0 rückgelesen: [Log](272-generation-bound-staging-48749608578.log), [CI](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48749608578/job/149861779660). Dieser Nachweis gilt nur für die frühere synthetische Erwartung/isolierte Staging-Prüfung. Keine neue Regression oder vollständiger Patch in diesem Lauf.
