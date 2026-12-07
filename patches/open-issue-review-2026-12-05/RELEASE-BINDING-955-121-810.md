# Review #955 / #121 / #810 — 07.12.2026

Lesender Teilabgleich, keine Produktänderungen. Produkt-main e002438e3594f0102c76f7ca9370ab6602b55584. Release v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b, Notes v2.0.31 3d3a968241b0abc693689f03de3ac16aecbdbd8a, Notes-Quelltag 0a3a981a7b9461c09794a171e6f2c204a41f0a6c. Aktuelle Release-Metadaten und offene Issue-/PR-Seiten via GitHub API gelesen. Alle 106 Issues gegen Inventar abgeglichen.

## #955 — tatsächlicher Quellversionsvergleich
| Ref | Gradle-Blob | versionName | versionCode |
|---|---|---|---|
| main | 7e6f31a728f732c394019f51c6688c1c16fd685d | 1.0.21 | 21 |
| v2.0.34 | 0e64ebe501a15f2ad8b079a1196f624bf50651b3 | 1.0.22 | 22 |
| v2.0.31 | 0e64ebe501a15f2ad8b079a1196f624bf50651b3 | 1.0.22 | 22 |
| notes-v1.0.22 | 0e64ebe501a15f2ad8b079a1196f624bf50651b3 | 1.0.22 | 22 |

Alle vier App-ID io.gitlab.maik3531.magnolienotes. Tatsächlich ausgeführte Extraktion der einfachen Gradle-Literalzuweisungen aus vollständigen Dateien (kein Gradle-Lauf). Öffentlicher Katalog 1.0.21/21. MR !60603 und master-Metadaten nicht abrufbar, keine erneute Verifikation der älteren Reviewer-Diff-Auswertung; fdroid-CLI nicht vorhanden, git ls-remote DNS-Fehler. Keine Signierung oder Veröffentlichung; keine eigene Updateinstallation. [Fachkommentar](https://github.com/maik3531/Magnolie-Organizer/issues/955#issuecomment-7494790235).

## #121 — tatsächlicher Zeilenblockvergleich
Original 01-macos-occurrence-oracle.patch von Artefaktcommit 8958db80204c9783766240668ec7afcc3075dc84 geladen. Per JavaScript die zwei Unified-Diff-Hunks in exakte Vor-/Nachzeilen und zusammenhängende Plus-/Minusblöcke zerlegt; vollständige Dateien je Ref per GitHub API. Vorkommen pro Block durch exakten Vergleich aller Zeilen, keine ungeprüfte Teilstringannahme.
| Ref | Blob tests/test_host.py | Plusblöcke (7/2/3 Zeilen) | Minuszeilen | vollständige Postimage-Hunks |
|---|---|---|---|---|
| 6a7f13bb | edf3fd2cace133f3844a67b5745949dca8f8bcef | 1/1/1 | 0/0 | 2/2 |
| v2.0.34 | a1e3bc2a2e29511f95aedf9e5eb8ab5f934ce2c1 | 1/1/1 | 0/0 | 2/2 |
| main | e751ad62255c4b1814b965410690bcb2eef1b4d2 | 1/1/1 | 0/0 | 0/2 |

Main-Kontext erweitert: published_commit und Handbuchpin, auf Release/Original Hunk-Kontext unverändert. Alle fachlichen Plusblöcke erhalten. Vergleich 117d02f4...main ahead 138/behind 0. Kein git apply oder Host-/native Test ausgeführt. Historischer 35/35-Nachweis in #121; #465 private Reparatur nicht doppeln. #461/#816 geschlossene Nachfolge, native Restmatrix offen. [Fachkommentar](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7494790882).

## #810 — Release-Metadaten und tatsächlicher Quellabgleich
| Asset | SHA256 aus GitHub Release | Fremdbericht |
|---|---|---|
| macOS arm64 DMG | d28f7b27dca53bee828f44d9eac93c9ab9b3729c5bde15c9d405688cea09f87b | vollständig gleich #7434202816 |
| macOS Intel DMG | 28849165295dfa0cd92e7a8a1ef3f76b65a30699895a46d3f70e21b5f1801304 | vollständig gleich #7434202816 |
| Tablet APK | 10c4ce5deaca197dc53f2441cdb291560d6ee51ce030b9c7a3e0715c89f06313 | Präfix 10c4ce5d… gleich #7435822914 |

Kein eigener Paketdownload/-hash. Mac ad hoc/nicht notarisiert. Quellenprüfung mit tatsächlich gelesenen vollständigen Dateien:
| Pfad unter Tablet | Tag-Blob | Main-Blob | überprüfter Unterschied |
|---|---|---|---|
| web/tablet.css | a3cb9b8b9efa8c4ccfd31685348e260f017b6677 | d45cbce27640b0609c93f51b1883d5152794fb9a | 48px Mindesthöhe/Scrollregeln fehlen nur am Tag |
| app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt | a5613f8843ec8bd6f897471722ec01b86a74cb41 | 318a6b489c416b6652a39ade325d9d3b2d0cd779 | FrameLayout-IME-Neumessung nur main; alter web.setOnApplyWindowInsetsListener nur Tag |
| tests/tablet-layout-browser.cjs | 4b1c792ca9cbc009de9d7dd0eade812fadaab2d0 | dc5da14527e1276f5a2c18f6671a614ab8aaefcd | checkNoteTouch nur main |

Der Gesamttag divergiert mit main (86 ahead/32 behind bei Vergleich a70e3f2e...main). Tatsächliche APK-Quellbasis und Inhalt offen, keine Behauptung, dass veröffentlichte APK diese Fehler enthält. Diagnosepatch 5353c929 divergiert mit main (50 ahead/1 behind); vier neue Dateien tests/test_release_note_focus.py, tests/test_release_note_focus_state.py, tools/note_focus.py, tools/note_focus_state.py auf main 404; release-native.py bd4611e4 enthält keine diagnose-note-focus/note_focus-Symbole. Private Nachfolgediagnose vor neuer Implementierung abgleichen. #810 frühere Vorher/Nachher-Nativbelege nicht neu ausgeführt. [Fachkommentar](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7494791737).

## Grenzen
Keine neue Produktpatchlieferung, kein Merge/Release, kein CI- oder nativer Lauf; keine Paketdatei gelesen, kein F-Droid-Build, keine Store-Paketbindung neu verifiziert. Die Prüfungen waren gezielte statische Zeilen-/Blob-/Metadaten- und Commitvergleiche. Neue Befunde zu Quellbindung nicht mit installierten Fehlern verwechseln. Abschlussregel nicht erfüllt.
