# #336 – Folgeabgleich nach normaler Buchspeicherung

Geprüfter Quellpatch vom 6. Dezember 2026 für
[Issue #336](https://github.com/maik3531/Magnolie-Organizer/issues/336).

- Basis: `1621618ce8307cc862e476506546d058cfd73833`, aktueller `main` nach 2.0.34.
- Quellcommit: [`3476ad13b9a7877bc7dd274f44307445adb9febb`](https://github.com/maik3531/Magnolie-Organizer/commit/3476ad13b9a7877bc7dd274f44307445adb9febb).
- Arbeitszweig: `fix/336-book-save-continuity`.
- Vollständiger Mailpatch einschließlich Tests: [0001-336-book-save-continuity.patch](0001-336-book-save-continuity.patch).
- Einzelne Testergebnisse, Dateiprüfsummen und Übernahmeprüfung: [validation.json](validation.json).

## Fehler und resultierendes Verhalten

Nach einem vollständig belegten Animationsumzug verglich der Folgeabgleich
weiterhin die aktuelle Buchrevision mit der Revision der ursprünglichen
Bestätigung. Der normale Speicherpfad erzeugt jedoch bei jedem Save einen
neuen Nachweis, auch bei identischen Buchbytes. Dadurch endete der nächste
Abgleich mit `photo_relocation_original_book_changed`.

Der vorhandene Regressionstest wurde zuerst auf der unveränderten Basis
ausgeführt: ein bestandener Fall in 5,97 Sekunden bestätigte genau diesen
bisherigen HOLD-Zustand. Die beiden bisherigen Post-Save-Fälle verlangen mit
dem Patch einen erfolgreichen Folgeabgleich.

Nach einem normalen Save gleicher oder geänderter Buchbytes erkennt der
Organizer die bereits verschobene Animation am belegten Zielort. Er lädt sie
nicht erneut herunter und schreibt keinen neuen Saved-Beleg. Das funktioniert
auch nach Schließen und Neuaufbau der nativen Verbindung. Ein unabhängiges neues
Foto kann anschließend normal empfangen werden. Originalbytes, Datei-Inode und
historische Zuordnung bleiben erhalten.

## Umsetzung

Die ursprüngliche bestätigte Owner-Transaktion legt in der vorhandenen
geschützten `phone.db/meta` einen separaten Kontinuitätsanker an. Er bindet
DB-Identität, ursprüngliche Buchrevision und den konkreten bestätigten Vorgang
einschließlich seiner Paarungsidentität. Es bleibt bei einer begrenzten Zeile;
aufeinanderfolgende Saves erzeugen keine wachsende Revisionshistorie.

Der normale native Speicherpfad prüft vor der Pause, ob der bisherige
Dateinachweis und der Anker noch genau zur aktiven Revision gehören. Nur dann
wird die Fortsetzung an den neuen Save-Token gebunden. Nach erfolgreichem
Buchschreiben werden Retention-Revision und Kontinuität gemeinsam in derselben
SQLite-Transaktion veröffentlicht. Ein fehlgeschlagener oder überholter Save
unterbricht die Fortsetzung. Eine beschädigte optionale Kontinuitätszeile wird
beim normalen Speichern unverändert belassen; allein dieser Schaden verhindert
das Speichern des Buchs nicht.

Nur eine vollständig abgeschlossene `moved`-Auswahl darf diese Kontinuität zum
Lesen verwenden. Jeder Vergleich hält zusätzlich seine konkrete aktuelle
Revision fest. Ein Save während eines laufenden Vergleichs beendet deshalb
diesen Vergleich. Erst ein neuer Vergleich darf den neuen Nachweis verwenden.
Die lesende Wiederanlaufinspektion kontrolliert hierfür auch den unabhängigen
ursprünglichen Owner und dessen Checkpoint.

Die drei Produktänderungen betreffen:

| Datei | Änderung |
| --- | --- |
| `magnolie_media_retention.py` | Geschützter Anker, Pause vor Save und atomare Veröffentlichung der neuen Kontinuität. |
| `magnolie_media_relocation_owner.py` | Bindung im ursprünglichen Bestätigungsablauf; aktuelle Revision für vollständig abgeschlossene Lesevergleiche festhalten. |
| `magnolie_media_relocation_journal.py` | Terminale Wiederanlaufinspektion mit unabhängigem Owner-Nachweis auch nach normalem Save. |

## Erhaltene Grenzen

Die ursprünglichen Bestätigungen, Ordneranlagen und Dateiverschiebungen verlangen
weiterhin ihre exakte ursprüngliche Buchrevision. Verbrauchte Bestätigungen und
Versuche bleiben verbraucht. Unvollständige Auswahlen, einschließlich eines
Umzugs mit nur einem von zwei abgeschlossenen Mitgliedern, bleiben angehalten.

Eine Wiederherstellung derselben Buchbytes außerhalb des normalen Save-Pfads
unterbricht den Nachweis. Auch eine anschließende gewöhnliche Speicherung
verbindet ihn nicht wieder. Sperre beziehungsweise Widerruf, ein ersetzter
Ziel-Inode, ein neu versiegeltes Mapping, fehlende oder beschädigte Anker und
eine ersetzte native Datenbank werden weiterhin abgewiesen. Die bestehenden
Prüfungen auf Pfadkollisionen, Original-/Zielnamen und lokale Bildbearbeitungen
bleiben wirksam.

Ein älterer experimenteller Umzug ohne diesen Anker kann weiterhin nur unter
seiner unveränderten ursprünglichen Buchrevision gelesen werden. Leser und
gewöhnliche Saves rekonstruieren keinen fehlenden historischen Nachweis.
Der Patch aktiviert den bisher privaten Bestandsumzug nicht in der Oberfläche.

## Tatsächlich ausgeführte Prüfungen

System-Python 3.13.5, pytest 9.2.0 und vorhandenes GdkPixbuf 2.42.12; tatsächliche
Produktmethoden, geschützte Datenspeicher und synthetische Medien-/Verbindungsdaten.
Die integrierten Speicherfälle verwenden den echten nativen Speicherworker und
die echte Snapshot-Wiederherstellung jeweils mit unverschlüsseltem und
verschlüsseltem Buch.

| Testmodul | Bestanden | Durch Umgebung blockiert |
| --- | ---: | ---: |
| `test_media_book_continuity.py` | 23 | 0 |
| `test_media_relocation_continuity.py` | 5 | 0 |
| `test_media_retention_policy.py` | 39 | 0 |
| `test_media_relocation_journal.py` | 47 | 0 |
| `test_photo_version_workflow.py` | 19 | 0 |
| `test_photo_animation_layout.py` | 16 | 2 |
| `test_animation_target_routing.py` | 7 | 0 |
| **Summe unterschiedlicher Fälle** | **156** | **2** |

Der gemeinsame Lauf meldete `156 passed, 2 failed` in 220,17 Sekunden. Die beiden
unveränderten IPC-Adapterfälle konnten zunächst ihr vorausgesetztes temporäres
Verzeichnis nicht anlegen. Nach dessen Einrichtung wurden nur diese zwei Fälle
wiederholt; die Umgebung verweigerte nun die Erstellung lokaler Unix-Sockets
mit `PermissionError: [Errno 1] Operation not permitted`. Eine eng begrenzte
Freigabe für diese Ausführung wurde automatisch abgelehnt, weil diese Sitzung
keine Sandbox-Erweiterung erlaubt. Diese Fälle sind ausdrücklich nicht als
bestanden oder übersprungen gezählt. Der Testcode wurde dafür nicht verändert.

Alle neuen und angepassten Kontinuitätsfälle bestanden. Dazu gehören die echte
atomare Ersetzung des Buch-Inodes, Neustart nach Save, mehrere aufeinanderfolgende
Saves, Abbruch während eines Vergleichs, direkte terminale Beobachtung, echte
Restore-Grenzen, fehlgeschlagene und überholte Saves sowie Rückabwicklung beider
abgeleiteten Zeilen bei einem Veröffentlichungsfehler.

`git diff --check` ist ohne Befund. Der Mailpatch wurde gegen den unveränderten
Basisindex geprüft und angewendet. Der entstandene Git-Tree stimmt exakt mit dem
Quellcommit überein: `61e5fdcfe9daf5107dece72961d902dd8fa09f1e`.

Patch-SHA-256:
`eec640ca8375db8e1f6e5dc359ca2191bb009e2d75c058b953ec514159501431`.

## Übernahme und Reproduktion

Den Quellcommit mit sämtlichen Tests übernehmen:

```bash
git fetch origin fix/336-book-save-continuity
git cherry-pick 3476ad13b9a7877bc7dd274f44307445adb9febb
```

Alternativ den heruntergeladenen Mailpatch mit `git am` anwenden. Beide Wege
enthalten dieselben acht Quell- und Testdateien; den Patch nur einmal übernehmen.
Bei einer neueren Basis mögliche Konflikte prüfen und zwischenzeitliche Änderungen
erhalten.

Die fokussierte Suite benötigt Python mit pytest, cryptography und
GObject/GdkPixbuf. Die zwei vorhandenen IPC-Fixtures setzen außerdem das private
Testverzeichnis `/tmp/opencode` und eine Umgebung voraus, die lokale Unix-Sockets
zulässt. Ein vorhandenes fremdes Testverzeichnis nicht umkonfigurieren.

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /usr/bin/python3 -m pytest -q \
  magnolie-organizer/pruefungen/test_media_book_continuity.py \
  magnolie-organizer/pruefungen/test_media_relocation_continuity.py \
  magnolie-organizer/pruefungen/test_media_retention_policy.py \
  magnolie-organizer/pruefungen/test_media_relocation_journal.py \
  magnolie-organizer/pruefungen/test_photo_version_workflow.py \
  magnolie-organizer/pruefungen/test_photo_animation_layout.py \
  magnolie-organizer/pruefungen/test_animation_target_routing.py
```

## Plattform- und Paketumfang

Der konkrete Relocation-Owner und das zugehörige Journal existieren auf der
geprüften Basis nur im Linux-Organizer. Die betrachteten Windows-Komponenten für
Zielpfade, Fotovergleich und aktive Buch-Leases enthalten keinen entsprechenden
abgeschlossenen Bestandsumzug. Auch für macOS und Tablet wurde kein entsprechender
Umzugspfad gefunden. Der Patch beansprucht daher ausschließlich den hier geprüften
Linux-Quellumfang.

Eine Abnahme eines installierten Paketpaars oder physischer Geräte wurde hier
nicht durchgeführt. Die vorhandenen Geräteabnahmen in #914/#931/#933 bleiben
getrennt; der Quellpatch ändert deren Freigabestatus nicht. #336 bleibt für den
übrigen Bestandsumzug und seine Produktabnahme offen.
