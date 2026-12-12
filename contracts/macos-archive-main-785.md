# Mac #785: Integration der 14 Archivpatches

Stand: 12. Dezember 2026. Auftrag: vollständige geprüfte Patchserie auf `main`
integrieren. Diese Änderung betrifft den vorbereiteten Archivteil, nicht die
vollständige Freigabe des Gesamtarchivimports.

## Quellbindung und Übernahme

- Serie: [14610a2b5b97ab6925e22272265f4e9533f01b31](https://github.com/maik3531/Magnolie-Organizer/tree/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212).
- Ursprüngliche Prüfbasis: `015d720604b99f6b7e25e6e08abf5a941f0157c4`.
- Aktuelle Integrationsbasis: `1e015f5cb9d02a2902d8873c2d406e9e813ad2e9`.
- 95 zusätzliche Main-Commits seit der ursprünglichen Basis; keine Überschneidung
  mit den 22 Patchpfaden. Dieser Vergleich ersetzt keine Integrationsprüfung.
- Alle 14 Patches bytegleich und in der angegebenen Reihenfolge übernommen.
  Reguläres `git apply --index --check`, Anwendung, vollständige Rücknahme,
  sauberer Checkout, erneute Anwendung und `git diff --cached --check` bestanden.
- Produktbaum unmittelbar nach der unveränderten Serie, vor dieser Dokumentation:
  `d07c922c7e20dc7fb07ba030153c4a467e727bd8`.
- 22 Produkt-/Testpfade, 1.731 Ergänzungen und 27 Löschungen. Historische
  Prüfworkflows und die angehängte Diagnose werden nicht nach `main` übernommen.

## Originalpatches

| Nr. | Patch | Gitblob |
| --- | --- | --- |
| 1 | [01-archive-payload-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/01-archive-payload-785.patch) | `056c6deb0bd39a5d578b8fc05a2fb1a3f38b3eb3` |
| 2 | [02-archive-encryption-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/02-archive-encryption-785.patch) | `b8228450c210b7d77e9e3c6d5efd64482a481e73` |
| 3 | [03-archive-helper-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/03-archive-helper-785.patch) | `8cf74d362741f0f57eb7ee4f0d463f6c22f5d1a3` |
| 4 | [04-archive-native-protocol-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/04-archive-native-protocol-785.patch) | `78cbebf2ec54553773ee44e4ff89ead304ffd8bc` |
| 5 | [05-archive-pipe-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/05-archive-pipe-785.patch) | `136b8d6c444c73e1dd40e9e08e6857beafd58dde` |
| 6 | [06-archive-selection-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/06-archive-selection-785.patch) | `0bb17c5a4db7d9d85fbb519c70f7c20c18082b80` |
| 7 | [07-archive-device-settings-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/07-archive-device-settings-785.patch) | `c4d79bbb7793b6605ef98211653b777226dd26e6` |
| 8 | [08-archive-task-graph-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/08-archive-task-graph-785.patch) | `0a453bb3999dff79a9e55e82787de7d3b32dd9d9` |
| 9 | [09-archive-normalization-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/09-archive-normalization-785.patch) | `505bf260663598a8f3d0b76327bb86f4ae12f10f` |
| 10 | [10-archive-exact-book-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/10-archive-exact-book-785.patch) | `6d83d5fbfb01f8ff0a19da11c402193cb9ca775d` |
| 11 | [11-archive-exact-receipt-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/11-archive-exact-receipt-785.patch) | `4471a22dbfab6387d76d155647b6ebe21b27948b` |
| 12 | [12-archive-kind-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/12-archive-kind-785.patch) | `b0f659567eeb18b5e4cb64703c5aa6c853376c3d` |
| 13 | [13-archive-exact-representability-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/13-archive-exact-representability-785.patch) | `74918c68c2ceffeeaa28964a0e157fc71477d07b` |
| 14 | [14-archive-native-number-roundtrip-785.patch](https://github.com/maik3531/Magnolie-Organizer/blob/14610a2b5b97ab6925e22272265f4e9533f01b31/patches/review-785-archive-integrated-20261212/14-archive-native-number-roundtrip-785.patch) | `da4da8d828a46169d67b25260397f02ed8d4d5a1` |

## Prüfung auf der aktuellen Integrationsbasis

Die beiden regulären Python-Suiten wurden mit Python 3.12.16 ausgeführt:
`tests/test_archive_payload.py` 12/12 und
`tests/test_archive_exact_book.py` 10/10; keine Fehler oder Skips. Die Tests
verwenden die tatsächliche Desktop-Closure und die vorhandenen Originalfixtures.
Die native Intel-/ARM-Prüfung dieses integrierten Standes wird vor der
Main-Übernahme ergänzt.

Historischer Vergleich: [CI 48933493286](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48933493286)
bestand je Architektur 26 Tests auf der ursprünglichen Basis. Darin enthalten
waren 24 neue Produkt-XCTest-Methoden, ein vorhandener DAV-Archivtest und eine
zusätzlich vom Prüfworkflow angehängte Zahlendiagnose. Der reguläre Produktlauf
`swift test --filter Archive` umfasst deshalb 25 Fälle. Die Diagnose wird
nicht allein zum Erhalt der historischen Anzahl in das Produkt aufgenommen.

## Ergebnisumfang und offene Grenzen

Übernommen werden getrennte Validatoren für gewöhnliche Archive und Windows-
ExactBook, die private Helperanbindung, native Protokolle und Dateiauswahl,
Archiventschlüsselung, Gerätefeldschutz, Aufgabenstruktur und Dokumentnormalisierung.
Patch 14 akzeptiert längere, numerisch gleiche Foundation-Zahlendarstellungen;
Rohpräzisions-, Ganzzahl-, Unter-/Überlauf- und ExactBook-Minusnullprüfungen bleiben.

Der vorbereitete Host hat weiterhin keinen produktiven Dispatcheranschluss.
Die Oberfläche gibt Gesamtarchive noch nicht frei. Recoverypunkt, neue Sync-Epoche,
Speicherquittung und tatsächlicher Restore, lokale Quellenautorität sowie die
Abnahme eines installierten Pakets bleiben in [#785](https://github.com/maik3531/Magnolie-Organizer/issues/785)
offen. Die native Eingabegrenze bleibt 32 MiB. Eine Quellübernahme ist keine
Paket- oder Veröffentlichungsfreigabe.
