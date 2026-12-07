# #337 und #711 – gezielter Aktualitätsabgleich 07.12.2026

Basis: main e002438e3594f0102c76f7ca9370ab6602b55584; veröffentlicht v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Release- und Tagabfrage aktuell. Kein Produktpatch und keine Freigabe. Kein Eingriff in fremde Medien-/Publisherarbeit.

## #337: Albumrouting ist weiterhin keine Motivklassifikation

Die aktuelle [Quellstelle](https://github.com/maik3531/Magnolie-Organizer/blob/e002438e3594f0102c76f7ca9370ab6602b55584/magnolie-organizer/bin/magnolie_file_desktop_connection.py#L2601-L2607) verwendet für sämtliche frischen Dateien des Angebots dieselbe Boolean-Entscheidung: capture = separate_own_recordings and source_album_kind == camera. Der [Vertrag](https://github.com/maik3531/Magnolie-Organizer/blob/e002438e3594f0102c76f7ca9370ab6602b55584/contracts/file-transfer-control-v1.md#L4443-L4454) verlangt dagegen eine von Herkunft unabhängige Inhaltsentscheidung und benennt die Klassifikationslücke bereits. Die vorhandene [Regression](https://github.com/maik3531/Magnolie-Organizer/blob/e002438e3594f0102c76f7ca9370ab6602b55584/magnolie-organizer/pruefungen/test_photo_capture_layout.py#L24-L49) prüft explizit nur den Albumtyp, auch bei Animation. Sie darf nicht als Inhaltsklassifikationsbeleg gelten. Daher kein neues Dublettenissue.

| Datei | main Git-Blob | v2.0.34 Git-Blob |
|---|---|---|
| magnolie_file_desktop_connection.py | 11a2f4cd3e2c2a79c8ba84ce652fa6ddd9685096 | 16fcf4861dc8c44b6904654fa874d482ee227c10 |
| magnolie_photo_destination.py | 616eba07ef4c55840394b5aa072558501c3562c3 | identisch |
| magnolie_file_transfer.py | 5e870f290b15f9bb5e548f6fa8dfd8bbd0059545 | identisch |
| test_photo_capture_layout.py | 6ba1873348529d3970d2c4141e4d20d384b1501c | identisch |
| contracts/file-transfer-control-v1.md | d4ae52e8a4048b536f9f00523814e1879b9a5340 | identisch |

Der relevante Routingblock und die vier unterstützenden Auszüge wurden aus beiden Quellpins gelesen und stimmen in Länge und FNV-1a überein. Das vollständige Connection-Modul ist nicht identisch. Die lokal ausgeführte Python-Probe [337-capture-routing-probe.py](337-capture-routing-probe.py) prüft fünf unveränderte Quellauszüge und benutzt die echten Pfadfunktionen samt portabler Pfadprüfung, mit synthetischen Angebots-/Policyobjekten. Nach einer Korrektur eines fehlenden abschließenden Zeilenumbruchs im kopierten Prüfauszug stimmten alle fünf Prüfsummen; die anschließende Probe endete mit Exit 0. [Tatsächliche Ausgabe](337-capture-routing-results.txt). Probe SHA-256 605a6f65c2d5ea49b519d8c0194961f24d2e26ce6de8f497cb36cf28db091866; Log SHA-256 feb5059478df236ae612a9c7e9f134669f38de1e55cbd0a75f9dbe51805f8242.

**7/10 synthetische Sollbedingungen erfüllt, drei erwartete Abweichungen:** Meme im Kameraalbum wird einsortiert; echte Aufnahme aus Downloads bzw. empfangenem WhatsApp-Album nicht. Animation-Präfix 10/10 erwartungsgemäß. Semantische Bezeichnungen sind vorgegebene Falllabels, keine dekodierten Bilder und keine geprüfte Modellleistung. Der Nachweis betrifft den alten Routingalgorithmus, nicht eine bereits freigeschaltete Benutzerfunktion, echte Fotos, Datenverlust, tatsächliche Übertragung oder Windows-/Android-Gerätetests.

Nächster fachlicher Schritt: lokale Klassifikationsschnittstelle pro Original mit eindeutiger Klasse reale Aufnahme/Grafik/unklar, belegte konservative Unknown-Behandlung, unabhängig von Album/EXIF, begrenzte Decoder-/Ressourcenarbeit ohne Cloudübertragung. Erst danach sichere Einbindung vor Zielreservierung, historische immutable Zielzuordnungen und Ja/Nein-Migrationsjournal erhalten. Kein Aktivieren der vorbereiteten Checkbox. Die bestehende Animationsbuchkontinuitätslieferung #336 (3476ad13, Patch 5d69a9ee) nicht doppeln; Medienintegration mit #914/#936/#937/#941 abstimmen. Kein vollständiger Produktpatch für #337 aus dieser Probe ableitbar.

## #711: öffentlicher Speicherschutz bereits integriert, private Anbindung offen

Sechs vollständige ausgewählte Git-Trees-Blobs sind identisch auf main, v2.0.34 und dem historischen #709-Merge 43dd32fc38fb1c97ddf9cc0c48958e77497ac024:

| Pfad | Git-Blob |
|---|---|
| .github/workflows/release-storage.yml | edc56e4427ca63359a2c1bf651cfec475a7a7b82 |
| docs/RELEASE-STORAGE.md | cfa812638a5dd96288ac0f4d2fdf33f7b0d4557f |
| tools/gitlab_release_storage.py | a53d59538f54e13e6cb157d2a72e7958d3807de3 |
| tools/release_git_guard.py | 0f6956e4db77996d0e87cfd8295b3deb0c15268a |
| tools/test_gitlab_release_storage.py | c99331b2c9beb7bf96046f018849a16f00c3db2c |
| tools/test_release_git_guard.py | 75e15ed7f7ab5ad7d9a90bbd358828ae80bed58c |

Codex hat den privaten Originalpublisher in [#711](https://github.com/maik3531/Magnolie-Organizer/issues/711#issuecomment-7322845721) bereits zugeordnet; der damals nachgewiesene Raw-/APT-Ausgangsstand ist 2.0.30 und kein heutiger Live-Nachweis. Die Registry-Anbindung war dort noch offen. Keine parallele Implementierung, kein Ersatzpublisher, keine erneute Anwendung der integrierten Basis. Die tatsächliche private Schnittstelle ist in dieser öffentlichen Prüfung nicht zugänglich. Keine neuen Laufzeittests, keine Löschung, kein Publisheraufruf. Altclient-, APT-, Notes-/F-Droid-Referenz und anonyme neue Downloads müssen vor einer Vorgängerlöschung vollständig abgenommen werden.
