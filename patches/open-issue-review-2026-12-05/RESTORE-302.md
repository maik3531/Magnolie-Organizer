# #302 – Quellgebundene Neubewertung 05.12.2026

[Issue-Nachtrag](https://github.com/maik3531/Magnolie-Organizer/issues/302#issuecomment-7442302964). Ausschließlich statischer aktueller Quellenabgleich; keine neue Testausführung. Alte Testergebnisse nicht als neue Ergebnisse zählen.

## Pins
- historische Prepare-Basis 351f216b687ea68802ee0c734718a16b1a5eac8d
- Desktop v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b
- main f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7
- Notes-Direkt-APK 1.0.22 aus v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a

## Vollständige Python-Methoden
Auf historischer Basis, Release und main jeweils exakter gleicher Text (Zeilenextraktion vom Methodenkopf bis zum nächsten Klassenelement, abschließender Whitespace entfernt). Keine Behauptung identischer Gesamtdateien.

| Pfad unter magnolie-organizer/bin | Methode | Zeichen |
|---|---|---:|
| magnolie_hintergrund.py | _phone_actor_historical_prepare_operation | 5248 |
| magnolie_hintergrund.py | prepare_personal_actor_historical_restore_save | 5287 |
| magnolie_telefon.py | review_personal_actor_historical_restore | 4207 |
| magnolie_telefon.py | prepare_personal_actor_historical_restore_save | 9340 |
| magnolie_telefon.py | check_personal_actor_historical_restore_save | 1373 |
| magnolie_telefon.py | write_personal_actor_historical_restore_save | 975 |
| magnolie_telefon.py | confirm_personal_actor_historical_restore_save | 6001 |
| magnolie-organizer | _telefon_actor_historisch_speichern | 1419 |

Acht auf allen drei Pins identische Git-Blobs in magnolie-organizer/pruefungen/:
- test_personal_actor_historical_confirm.py e8d90d12e8bfc8df290336109268853cfed1efff
- test_personal_actor_historical_file_writer.py a8a2ae1844e954c351c5e193bd060e84218533b1
- test_personal_actor_historical_prepare.py 177578cf75091ca4d9ca020f36473fec84157a3c
- test_personal_actor_historical_prepare_ipc.py 6a7c4f0e1386da8e1e91d3cffce0e4ffd2ebbdf3
- test_personal_actor_historical_prepare_projection.py 2fc87292e0545d88e4b2f65856b89be92c3f4140
- test_personal_actor_historical_review_ipc.py 283bfa6813c87af8d9b0a6f2b10f46f1bb103673
- test_personal_actor_historical_writer_gate.py bb40361e79483e5a88740cbc7f1edbd1ae3e4b1e
- test_personal_actor_producer_ipc.py 1695b250d1c694bd43f7559f3bf1b63205af6754

Windows TelefonCoordinator.Actor.cs release/main 493cc1088d737a0115493049f68a63b68e96b80e; native CandidateProof 6e98001575b5b67a894fc58517258447b3cfe227, WriterInvocation 66447d27a2aab43ddf93197f07d61738cfa9d92d, SourceObservation dcc68a75bd8b14fa9c078185ab1af7b9092626b3 auf allen drei Pins identisch. Linux Writer fcf7b0a53a6dd091be85eca2e498513dd82e2c05 ebenfalls. Notes-Release/main Claim 06a13f77f551166aad6addc3299887f61a615c46, ClaimTest 7cf3f1420f2b7e8f4cbaa400e80d95170863608d, WriterTest a5c122d623443078f492eea85daa2c5d7e614417.

## Konkrete offene Grenzen
- [Linux GUI-owner](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer/bin/magnolie-organizer#L27385-L27403): privater Speichereingang, fehlender öffentlicher/IPC-Aufrufer ausdrücklich dokumentiert, Remote-Daemon braucht eigenen Broker.
- [Linux Daemon-Dispatch](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer/bin/magnolie_hintergrund.py#L2095-L2098): historische Review und Prepare; keine entsprechende historische Write-/Confirm-Operation im geprüften Dispatch.
- [Windows MCP-Dispatch](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer-windows/TelefonCoordinator.Actor.cs#L100-L150): HistoricalReview/SourceReview, aber keine historische Save-/Confirmaktion. [Private Bridge-Prepare](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer-windows/BridgeDispatcher.cs#L1132-L1150) vorhanden.
- [Linux Sourceproof](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer/bin/magnolie_personal_actor_restore_source.py#L83-L100) und [Windows Sourceproof](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer-windows/PersonalActorHistoricalRestoreSourceObservation.cs#L73-L86): genau eine passende lokale Papierkorbquelle, globale Eindeutigkeit der Papierkorb-ID. #310 nicht erneut patchen. Originalquellenrest ohne Papierkorb offen.
- [Mixed-Readiness False](https://github.com/maik3531/Magnolie-Organizer/blob/f3f6ed3d84d8dc2a720e3caab80fcfa5ef4cf3e7/magnolie-organizer/bin/magnolie_telefon.py#L3364). Nicht aktivieren.
- #300 Vorgänger, #310 kollidierende Papierkorb-ID, #311 Fractional-Zeichnung, #312 lokale Bereitstellung, #327 Paketlisten separat geschlossen. #302 weiterhin fachlich eigenständig und offen, keine neue PR/Implementierungsreservierung. Physische Gesamtabnahme weiterhin offen.

Nächster freier Teil: Geschützten Daemon-Prepare → einmaligen tatsächlichen Writer → SaveACK/Confirm-Handoff mit stabilen Owner-/Book-/Target-/Source-/Payloadbindungen und GUI-Mutationsgrenze vervollständigen; Originalquelle ohne Papierkorb und historische Ziel-only-Autorität bleiben offen. Keine Freigabe aus Helpertests. Kein neuer Patch, keine native Laufzeit-/Telefon-/AES-/GUI-Prüfung in diesem Lauf; keine Produktänderung.
