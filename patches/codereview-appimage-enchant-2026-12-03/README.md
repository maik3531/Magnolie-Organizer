# #897 — Enchant-Relokationsprobe (03.12.2026)

Basis: 7a449cba5c168cc2c25cb509ce5ff299d288955c. Ausschließlich Prüfdateien; kein AppImage-Bau und keine Produktänderung. Der bereits integrierte Diagnosepatch wird nicht wiederholt.

Der tatsächliche Upstream-Quellcode [Enchant v2.3.2, src/lib.c](https://github.com/rrthomas/enchant/blob/v2.3.2/src/lib.c) lädt Module aus dem über enchant_relocate abgeleiteten PKGLIBDIR und implementiert enchant_set_prefix_dir nur bei ENABLE_RELOCATABLE. ENCHANT_CONFIG_DIR betrifft die Benutzerkonfiguration, nicht den Modulpfad. [Jammy-Paket](https://packages.ubuntu.com/jammy/libenchant-2-2) 2.3.2-1ubuntu2. Ein gesetztes ENCHANT_CONFIG_DIR oder vorhandenes Prefix-Symbol ist daher allein kein Beleg. Für die spätere Produktkorrektur müssen die exakt zusammengehörigen Broker-/Providerbytes, der Modulpfad, Abhängigkeiten sowie das Python-Modul und der tatsächliche WebKit-/Organizer-Pfad geprüft werden.

## Reproduktion

```sh
python3 -B patches/codereview-appimage-enchant-2026-12-03/enchant_relocation_probe.py /usr/lib/x86_64-linux-gnu/libenchant-2.so.2 /usr/lib/x86_64-linux-gnu/enchant-2 /usr/share/hunspell
```

Drei separate Prozesse: regulärer Host, private Kopie des tatsächlichen Brokers und sämtlicher vorhandenen Provider plus en_US-Wörterbuch, private Kopie ohne Provider. Keine Systemdateien verändert. Nur bei korrekten Wörtern, privatem Modulpfad und fehlendem Fallback im Negativfall Exit 0; Exit 3 bedeutet gemessene fehlende/inkonsistente Relokation; andere Fehler sind kein Relokationsbeleg. Temporäre Pfade und Wörterbuchkonfiguration sind isoliert. Die Probe testet nicht, ob alle transitiven Bibliotheken vollständig paketintern liegen oder ob WebKit den richtigen Broker bereits vor Python geladen hat.

## Tatsächlich ausgeführt

Debian 13, tatsächlicher Enchant 2.8.2 (Umgebungsdateien, kein dpkg-Installationsnachweis): Host 3 Provider, private Kopie 3 Provider ausschließlich unter privatem Prefix, leerer privater Modulordner 0 Provider und kein Wörterbuch. Korrektes Wort = 0, Tippfehler = 1 im Host/privat. Prozessstatus 0. Originalausgabe: debian-2.8.2.json. SHA-256 des Prüfskripts 14b41e939804ecf61bdf05eaaf33f3662e537ebad2f7e07cce62aa1701187be4; Ergebnisdatei 45bf0129008d8ee8b03dbbfb44aa4e4947e52e8e8ebc2a4ed509004d3dffc08f.

## Noch offen

Der neue isolierte Workflow misst dieselbe Probe auf der tatsächlich installierten Jammy-Enchant-2.3.2-Paketversion (nicht der Debian-Kontrolle). Ergebnis noch nicht bestätigt. Kein Schluss auf Relokation im exakten AppImage oder Jammy bis zum tatsächlichen Test. Kein Produktfix: fehlende Python-Anbindung, ABI-Closure, WebKit/Editor und native installierte Abnahme bleiben offen. Keine neuen Issues, kein Merge/Release.
