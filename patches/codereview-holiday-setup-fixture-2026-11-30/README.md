# #877 – Reparatur der Linux-Hosttest-Fixture (kein Produktpatch)

Basis: aba20ee63732c63432a19b6f55961fde9edf3cb7. Geprüfter Kandidat: [542ea7c743e1383f5865c4639444bbe0e77cfd7c](https://github.com/maik3531/Magnolie-Organizer/commit/542ea7c743e1383f5865c4639444bbe0e77cfd7c) auf review/holiday-setup-fixture-877-20261130. Testdatei vor/nach Git-Blob: c238d876cd4124de16a11ae6b46e93196a4b7fe5 / 2c81adc10f5a1685adc8709167aea3a9a59f0abb. Der Einzelpatch enthält ausschließlich die Testdatei, nicht den zusätzlichen Review-CI-Workflow. Vorwärts-/Rückwärtsrekonstruktion anhand der vollständigen gelesenen Dateien bytegleich. Keine Änderung der Produktpfade, Kalenderdaten, Freigaben oder Anbieter.

## Befund und tatsächliche Prüfung

[CI 46476346246](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46476346246), Job 142051432067 erfolgreich: unveränderter Baseline-Test 3 Fehler (DE-SN, AT-9, CH-ZH, NameError re); korrigierter Test 3 bestanden, jeweils 61 abgewählt. Bestehende Provider-Coverage-Suite 36 bestanden. Protokollauszug aus dem tatsächlichen Job: results.log.

Wiederverwendung des bestehenden AST-Testhosts statt eigener lückenhafter Funktionsumgebung. Exakte HTTPS-Endpunkte, Länder-, Regions-, Sprach- und Jahresparameter einschließlich AT-9 -> AT-WI, keine Abrufbereiche bei leerer Antwort, kein Schulferienabruf bei deaktivierter Auswahl und keine Anfrage bei fremder Region. Kontrollierte Offline-Antworten, keine Aussagen über tatsächliche amtliche Termine oder Löschautorität. Die übrigen 61 GTK-/Katalogtests wurden nicht ausgeführt; insbesondere regulärer MO-Katalogbau und GTK-Abnahme bleiben offen. Release-Storage-Guard beim Abruf noch laufend, nicht als bestanden behauptet.

Reproduktion im Checkout: `git apply --check setup-provider-fixture-877.patch` (Patchpfad entsprechend), dann `git apply`; `python3 -m pytest -q magnolie-organizer/pruefungen/test_setup_holidays.py -k test_actual_provider_url_and_empty_availability` und `python3 magnolie-organizer/pruefungen/test_holiday_fetch_coverage.py`. Keine Produkt-main-Übernahme. #860 bleibt mit Länder-/Regions-/Schulbereichs-/Kulturabdeckung sowie SaveACK und sicherem Altbestandsabgleich offen.
