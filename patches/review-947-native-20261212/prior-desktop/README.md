# ICS #947 – erhaltene Desktop- und Helper-Belege

Diese Belege stammen aus tatsächlich abgeschlossenen Prüfungen. Sie werden mit ihren ursprünglichen Quellständen erhalten und wurden für die neue Tablet-Dateiprüfung nicht erneut ausgeführt. Die aktuelle native Dateiabnahme und ihre Grenzen stehen im [übergeordneten Bericht](../README.md).

## Vorhandene Desktop- und Tablet-Prüfungen

| Bereich | Tatsächlich belegtes Ergebnis | Lauf / Originaljob |
| --- | --- | --- |
| Linux | **225/225 Prüfungen bestanden**, zusätzlich Import-/Exportvertrag; 8,49 Sekunden für die 225 Fälle. | [48884713035 / 150335314393](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48884713035/job/150335314393), [gesicherter Originalprotokollauszug](https://github.com/maik3531/Magnolie-Organizer/blob/c7227219e7afa8b0879026c5e5cd8da730d0e109/patches/open-issue-review-2026-12-05/947-linux-48884713035.log). |
| Windows | **7/7 Testgruppen bestanden**, Release-Build ohne Warnungen oder Fehler; einschließlich der vorhandenen DAV-Testregistrierung. | [48884713035 / 150335313786](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48884713035/job/150335313786). |
| macOS | ARM und Intel jeweils unter UTC und Europe/Berlin: **vier Läufe mit jeweils 13 bestandenen Fällen, einem bewussten Oracle-Skip und null Fehlern**. Der #947-Dateiroundtrip bestand in allen vier Läufen. | [ARM: 150335314379](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48884713035/job/150335314379), [Intel: 150335314210](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48884713035/job/150335314210). |
| Ursprüngliche Tablet-JVM-Prüfung | **434 bestanden, null Fehler und null Skips**; darin Import 15/15 und Export 17/17 einschließlich des markierten Dateiroundtrips. | [48901848926 / 150394613566](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48901848926/job/150394613566). |

Der Desktoplauf prüfte `e592df58320dacb86b3e4d133d286d0cd6f516bb` auf Basis `c1e37727c8241102e1f6c8054413a8ef08a66ac0`. Der ursprüngliche Tablet-JVM-Lauf prüfte `f582e03db36403ba83a7b86c9f6fc6f73fc3cf7d` auf Basis `2e673c7cb663b0c5ebbf45c32e08b75990761732`. Die abgeschlossenen Auswertungen sind im [Desktop-Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/947#issuecomment-7637764371) und im [Tablet-JVM-Abschluss](https://github.com/maik3531/Magnolie-Organizer/issues/947#issuecomment-7640571300) dokumentiert.

Die vier Mac-Läufe sind **52 bestandene Ausführungen derselben 13 Fälle**, nicht 52 unterschiedliche Tests. Der aktuelle [Lauf 48975549340](https://github.com/maik3531/Magnolie-Organizer/actions/runs/48975549340) auf `b6e3f5addac7287e513f1d3b3602e7e1ab06796e` enthält **449 JVM-Fälle in 51 XML-Suites**, null Fehler und null Skips. Diese 449 bestehen aus den ursprünglichen 434 sowie zehn Fixture- und fünf Checkpoint-Testmethoden; 434 und 449 werden nicht addiert. Die Zählung wurde ausschließlich aus den bereits vorhandenen XML-Ergebnissen gelesen.

## Drei zusätzliche Prüfungen des tatsächlichen Importhelpers

Die Archivintegration #785 änderte den Mac-Importhelper, der auch den Linux-ICS-Parser verwendet. Im vorbereiteten Baum `46fee0c5e75c7144299669748e1f72ed6ec8d6b1` wurden deshalb eng begrenzt **drei Hostprüfungen mit zwölf tatsächlichen isolierten Helper-Prozessen** ausgeführt: zwei vorhandene Testmethoden und eine zusätzliche #947-Fixtureprüfung. Alle bestanden ohne Fehler oder Skips. Die beiden vorhandenen Methoden benötigten zusammen 7,635 Sekunden, die zusätzliche Prüfung 4,786 Sekunden. Jeder Helper wurde tatsächlich mit `python3 -I -S -B` über Stdio gestartet; Exitstatus, stderr und Parser-Manifestbindung wurden geprüft.

Die #947-Datei liefert genau drei getrennte Termine, keine Jahrestage oder Aufgaben. Masterregel, zwei EXDATE-Slots, verschobene Instanz mit Unicode-Notiz, Alarm und unbekanntem Parameter sowie die Absage bleiben erhalten. Die aus der tatsächlichen Helperantwort berechnete Vorschau enthält **05.12.2026, 07.12.2027 und 05.12.2029**; der ursprüngliche verschobene Slot und die abgesagte Instanz erscheinen nicht.

Die drei folgenden Dateien sind unveränderte Kopien der Originalbelege:

- [helper-existing-cases.log](helper-existing-cases.log): die beiden vorhandenen Testmethoden.
- [helper-fixture-check.log](helper-fixture-check.log): die zusätzliche #947-Dateiprüfung mit tatsächlichem Helperaufruf.
- [helper-fixture-result.json](helper-fixture-result.json): strukturiertes Dateiergebnis mit ursprünglicher Baum-, Fixture- und Parserbindung.

Fixture-SHA-256: `bd433aa2f57ce13883d83b789f54d86fc510a65c7a882b2ea774727478e93e5a`. Parser-Manifest-SHA-256: `5fc8ef7e3451a418c47de3c886f2bbd8056e19b3075d20a723e9e9bcf429ec76`. Das verwendete gepinnte Wheel `phonenumbers-9.0.38-py2.py3-none-any.whl` hat SHA-256 `f3cbeb1a42bf226060c60fc6277f5431755d325eddc23fbf2c72ef7e156113c6`.

## Exakte Quellenbindung am aktuellen Kandidaten

[input-bindings.json](input-bindings.json) enthält alle **51 geprüften Eingaben** mit Pfad, Dateimodus, vollständigem Git-Blob, Bytezahl und SHA-256. Der ursprüngliche Eingabesatz besteht aus 37 Projektionsinputs plus 13 weiteren Inputs: dem Testharness, `port-adapters/timezones/build-tzif.py`, zehn Golden-Fixtures und der #947-Fixture. `magnolie-organizer/bin/magnolie_timezone.py` ist als zusätzlicher 51. Pfad getrennt aufgeführt; er ersetzt `build-tzif.py` nicht.

Alle 51 Inputs stimmen nach Dateimodus, Blob und tatsächlichen Bytes zwischen dem ursprünglichen Helper-Prüfbaum und dem aktuellen Kandidaten [`b6e3f5addac7287e513f1d3b3602e7e1ab06796e`](https://github.com/maik3531/Magnolie-Organizer/commit/b6e3f5addac7287e513f1d3b3602e7e1ab06796e) überein. Der Kandidatenbaum ist `a2f0f9d9d17889990463bf7063814dcc59b3ed3b`; die zugrunde liegende Main-Basis ist [`721f8915e4d7a1b129694dba5cd081fdfed4d9e8`](https://github.com/maik3531/Magnolie-Organizer/commit/721f8915e4d7a1b129694dba5cd081fdfed4d9e8). Die materialisierten Dateien im vorbereiteten Integrationsworktree wurden ebenfalls byte- und modusgleich gelesen. Dieser Vergleich ist kein erneuter Helperlauf.

Der [ursprüngliche kumulative 13-Dateien-Patch](https://github.com/maik3531/Magnolie-Organizer/blob/f582e03db36403ba83a7b86c9f6fc6f73fc3cf7d/patches/review-947-tablet-20261212/947-roundtrip-current.patch) ist unverändert 52.085 Bytes groß und hat SHA-256 `1be625a1cac0b7d54334fa0b6fbe0ce27174936616851ca606eb7610d7cd9126`. Alle 13 resultierenden Produkt-/Testpfade in `b6e3f5ad` sind nach Modus und Blob identisch mit dem bereits geprüften Helperbaum. Main `721f8915` enthält für diese Änderung weiterhin dieselben zehn vorhandenen Präimage-Dateien wie die Anwendungsbasis `1e015f5cb9d02a2902d8873c2d406e9e813ad2e9`; die drei neu hinzukommenden Pfade fehlen dort weiterhin. Diese 13 Vorher-/Nachher-Bindungen stehen ebenfalls vollständig im Manifest. Damit wird ausdrücklich zwischen Main vor Anwendung und dem Kandidaten mit angewendetem Patch unterschieden. Ältere #947-Patches dürfen nicht zusätzlich angewendet werden.

Die Helperprüfung ist ein Hostnachweis des echten Python-Prozesses. Sie ist keine neue macOS-AppKit-/Paketabnahme. Die ursprünglichen 434 JVM-Tests enthalten keine SAF- oder Geräteabnahme und keinen APK-Bau. Keiner dieser Vorbelege allein belegt eine installierte Geräte-/GUI-Abnahme, Signierung oder Releasefreigabe. Die Ergebnisse behalten ihre ursprünglichen Quellstände; eine Quellenübernahme wird nicht als neuer Lauf gezählt.
