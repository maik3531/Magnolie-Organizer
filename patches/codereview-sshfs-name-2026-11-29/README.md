# #269 – SSHFS-Mountquellenname und Kapazitätsgrenze (Teilpatch)

Stand 29.11.2026, Basis main 4c93c2fd9d12807fe896c8e3657570bf19dfece7. Kein Produktmerge.

## Befund und Umsetzung
Der Linux-Produktpfad über SshfsBrowser.open erhielt bisher keinen Gerätenamen. Der kontrollierte Test am Originalmodul reproduziert den fehlenden fsname. Der Patch übergibt den vorhandenen authentifizierten identity.deviceName und setzt beim neuen Mount ein begrenztes, bereinigtes fsname-Argument. Ohne geeigneten Namen bleibt das bisherige Verhalten. Der Name ist reine Anzeige-Metadaten, nicht Peer- oder Mount-Identität. Hostkey, Endpoint, Passwortkanal, Widerruf, Cleanup und Wiederverwendung bestehender Mounts bleiben unverändert. Umbenennung wirkt erst auf einen neuen Mount. Keine neue Freigabe. fsname garantiert weder Nemo-Seitenleiste noch ein eigenes Laufwerk.

## Kapazität
[SSHFS-Quelle, statfs](https://github.com/libfuse/sshfs/blob/ba33bab77006cfb81cbd6ecc44a8fc2728d24793/sshfs.c#L3591-L3608): Ohne statvfs-Erweiterung setzt SSHFS 1000 GiB und bei 4096 Byte Blockgröße genau 262144000 Blöcke, mit identischen freien und verfügbaren Blöcken. Das entspricht dem im Issue geschilderten Wert. Kein Nachweis, dass genau diese Erweiterung auf dem konkreten Telefon fehlte; keine echte Kapazitätsmessung. [Argumentreihenfolge](https://github.com/libfuse/sshfs/blob/ba33bab77006cfb81cbd6ecc44a8fc2728d24793/sshfs.c#L4662-L4669): Default-fsname vor den übergebenen FUSE-Optionen. Native Wirksamkeit separat prüfen.

## Prüfung
Originalmodul exakt per Git-Blob gebunden; realer Python-Produktpfad mit temporären Dateien, RSA-Schlüssel und Prozess-/Mount-/GUI-Doubles. Vorher 2/6, nachher 6/6. Namen, Unicode, Begrenzung, Optionstrennung, fehlende Namen, Widerruf, Wiederverwendung, Hostkey und Cleanup. Backend-Aufruf als exakter Quelltextwechsel vorwärts/rückwärts geprüft, kein vollständiger Backend-Lauf. Siehe results.json und Testdatei im Patch. Reproduktion nach Anwendung: python3 magnolie-organizer/pruefungen/test_kde_filesystem_mount_label.py (cryptography erforderlich).

## Grenzen / Rest
Kein sshfs und kein /dev/fuse im Testhost; Git-Checkout per DNS nicht erreichbar. Kein nativer Mount, keine Nemo-/Explorer-Abnahme, keine Android-statvfs-Messung. Windows KdeFilesystem.cs unverändert: zufälliges Volume-Label dient aktuell auch der Mount-Bereitschaft/Identität, daher nicht blind durch Anzeigenamen ersetzen. Mac-/Tablet-Pfade nicht als geprüft behauptet. Nächster Schritt: echte statvfs-Antwort eines authentifizierten Android-SFTP-Servers und dessen Volume-Bezug feststellen; unbekannte Größe klar darstellen statt Ersatzwert als Kapazität. Danach native Linux-/Windows-Anzeige getrennt von Identitätswächtern prüfen. Teilpatch, #269 insgesamt noch offen.
