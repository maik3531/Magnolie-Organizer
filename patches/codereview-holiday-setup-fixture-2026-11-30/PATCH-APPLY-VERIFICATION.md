# #877 – regulär anwendbarer Ferien-Hosttestpatch

30.11.2026. **Für die Übernahme `setup-provider-fixture-877-v2.patch` verwenden.**
Diese Datei ersetzt die bisherige Patchdatei; sie ergänzt sie nicht. Der Testinhalt
ist bytegleich zum bereits geprüften Kandidaten. Der aktuelle Prüfkandidat liegt
auf `review/holiday-hosttest-877-patch-20261130`, ausgehend von `main`
`a8c9d346d901c9ad2eda4df7a47239be3668ceaf`. Keine Übernahme in `main`.

## Bestätigte Ursache und Korrektur

Die ursprüngliche Testfixture extrahiert echte Abruffunktionen, stellt ihnen aber
einen veralteten eigenen Namensraum bereit. Dadurch scheitern die Fälle DE-SN,
AT-9 und CH-ZH bereits mit `NameError: re`. Der Testpatch verwendet den bestehenden
AST-Testhost `product_functions()` aus `test_holiday_fetch_coverage.py`. Dieser
liefert die benötigten Module und die echten Hilfsfunktionen, ohne die Anwendung
oder Hostdienste zu starten.

Geprüft werden beide HTTPS-Endpunkte, sämtliche Länder-, Regions-, Sprach- und
Jahresparameter, die Abbildung AT-9 auf AT-WI, leere Einträge und Abrufbereiche,
deaktivierte Schulferien sowie die Zurückweisung einer fremden Region vor dem
ersten Abruf. Die Antworten sind kontrollierte Offline-Fixtures.

Bei der erneuten Übergabeprüfung fiel ein zusätzlicher Verpackungsfehler auf:
Die bisherige Patchdatei enthält in beiden Hunks keine Kontextzeilen. Ihr im
früheren Bericht genannter Standardbefehl `git apply --check` scheitert deshalb
auch auf dem unveränderten Ausgangsblob. `--unidiff-zero` akzeptiert sie, behebt
aber nicht die fehlerhafte dokumentierte Übergabe. V2 wurde als regulärer
`git diff --full-index --binary` mit Kontext neu erzeugt und lässt sich mit
normalem `git apply` anwenden. Keine Änderung der geprüften Testlogik erforderlich.

## Neu ausgeführte Prüfung

Die [Protokolldatei](patch-apply-results.log) enthält Befehle, Rückgabecodes und
Ausgaben. Umgebung: Linux, Python 3.12.14, pytest 9.2.0.

| Prüfung | Ergebnis |
| --- | --- |
| Alter Patch, Standard-`git apply --check` | Fehler reproduziert |
| V2 rückwärts prüfen und anwenden | Erfolgreich, ursprünglicher Blob wiederhergestellt |
| V2 vorwärts prüfen und anwenden | Erfolgreich, geprüfter Kandidatenblob wiederhergestellt |
| `git diff --check` für den Quelldiff | Erfolgreich |
| Drei betroffene Providerfälle aus dem regulär angewandten V2-Patch | 3 bestanden, 61 andere Fälle abgewählt |

Die normale Anwendung und Rücknahme wurden tatsächlich ausgeführt, nicht nur
aus dem Diff abgeleitet. Ein unabhängiges Quellreview bestätigte sowohl den
fehlenden Patchkontext als auch die passende Wiederverwendung des Testhosts.

## Bereits vorhandene, unveränderte Prüfnachweise

Die ursprüngliche Basis war `aba20ee63732c63432a19b6f55961fde9edf3cb7`, der geprüfte
Testkandidat `542ea7c743e1383f5865c4639444bbe0e77cfd7c`. Die betroffene Testdatei vor
der Korrektur, die gesamte Produktdatei, der gemeinsame Provider-Testhost, die
Setup-UI und -Zustandsverwaltung sowie die relevanten Sprachkataloge sind gegenüber
der damaligen Basis auf dem jetzt geprüften `main` unverändert. V2 erzeugt wieder
exakt denselben korrigierten Testblob. Die folgenden CI-Nachweise sind bestehende
Läufe und wurden nicht als neue Vollprüfung wiederholt:

| Vorhandener Lauf | Nachweis |
| --- | --- |
| [CI 46476346246](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46476346246) | 3 ursprüngliche Fehler reproduziert; 3 korrigierte Providerfälle und 36 Provider-Coverage-Tests bestanden |
| [CI 46483297580](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46483297580) | Regulärer GNU-gettext-Katalogbau erfolgreich; 1 Katalogprüfung und 60 echte GTK3-Fälle unter Xvfb/D-Bus bestanden; 244 DeprecationWarnings |

Der Status beider CI-Jobs wurde bei dieser Übergabe erneut als `completed/success`
abgerufen. Die 64 Fälle des Setup-Moduls sind damit über die vorhandenen beiden
CI-Läufe belegt; die drei betroffenen Fälle zusätzlich aus dem neuen Patch erneut.
Der [GTK-/Katalogbericht](https://github.com/maik3531/Magnolie-Organizer/blob/6a3998870d638dc0bac89e91fd3dafe4da53cbcf/patches/codereview-holiday-setup-fixture-2026-11-30/GTK-CATALOG-VERIFICATION.md)
bleibt als historischer Prüfnachweis gültig; seinen alten Patchlink ersetzt V2.

## Identität und Übernahme

| Artefakt | Kennung |
| --- | --- |
| Ausgangs-Testblob | `c238d876cd4124de16a11ae6b46e93196a4b7fe5` |
| Ergebnis-Testblob | `2c81adc10f5a1685adc8709167aea3a9a59f0abb` |
| Alter Patchblob | `8a5773b26f4cca9ec6acd7471cdb911d1b36e1c0` |
| V2-Patchblob | `93b79bed7a17bbb3e5196c3757588c124064d2d1` |
| V2 SHA-256 | `8a83f938d200bd0a4f52cb0e16713e0e2e2be6ec8648a9fe692d10420676a7df` |

Im Zielcheckout, nach Bereitstellung der V2-Patchdatei:

```sh
git apply --check setup-provider-fixture-877-v2.patch
git apply setup-provider-fixture-877-v2.patch
python3 -m pytest -q magnolie-organizer/pruefungen/test_setup_holidays.py -k test_actual_provider_url_and_empty_availability
```

Wenn der Ergebnis-Testblob bereits vorhanden ist, den Patch nicht erneut anwenden.
Der Einzelpatch enthält ausschließlich `test_setup_holidays.py`; Bericht,
Protokoll und Arbeitsstand gehören zur Übergabe und sind kein Produktfix.

Nächster Schritt: Codex übernimmt den Einzelpatch nach frischem Abgleich mit dem
Zielzweig. Das Issue bleibt bis zur Übernahme offen. Keine Produktänderung, kein
Release und keine Live-Provider-, Paket- oder Geräteabnahme. #860 bleibt separat.
