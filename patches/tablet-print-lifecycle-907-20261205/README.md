# #907 – Android-Druck-Lifecycle, hostgeprüfter Kandidat

Basis `2bdf0e1b3757e158254981260944d58af51bd861`; Releasepin `3d3a968241b0abc693689f03de3ac16aecbdbd8a`. Die Druckmethode ist in beiden identisch (51 Zeilen, 3122 Bytes). Die vollständigen Produktdateien haben verschiedene Gitblobs (main `cade731ba3f1c8520385497ecfd6089cee149bc1`, Release `a5613f8843ec8bd6f897471722ec01b86a74cb41`). Der alte PDF-Fix #848 bleibt erhalten; der separate Fontprovider-Prozesskill #471 wird nicht durch diesen Patch erklärt. Der aktuelle main beim Dokumentationsabgleich: `2bdf0e1b3757e158254981260944d58af51bd861`.

## Lieferung

- [print-lifecycle.patch](print-lifecycle.patch) – 8507 Bytes, Gitblob `beb43ea5dd4cc915f180060891b1f95661aa03ab`, SHA-256 `efe5c0dd26bce5a455ffcbb73736c23f044c818248a5782f67e88ac224b6fe98`. Ausschließlich `printDocument` verändert.
- [base.log](base.log) – 3/10; [fixed.log](fixed.log) – 10/10. Tatsächlicher Kotlin/JVM-Lauf, kein Android-Emulator. Die kontrollierten WebView-/PrintManager-Doubles sind [head.kt](head.kt), [tail.kt](tail.kt), [os.kt](os.kt), [print.kt](print.kt).
- Die erste Patchserialisierung hatte keinen Kontext, daher scheiterte normales git apply. Die endgültige Datei enthält drei originale Kontextzeilen vor/nach der Methode. Das vollständige alte Hunk (57 Zeilen ab 862) ist exakt gegen den entfernten Main-Blob abgeglichen; Vorwärts-/Rückwärts-Check und Anwendung mit git apply bestanden auf einer lokalen Kontextfixture. Kein vollständiger Checkout verfügbar. Endgültiger Remote-Patchblob stimmt mit lokalem Gitblob überein, alle vier Harnessdateien und beide Logs ebenfalls.

Die Baseline setzt printing vor der Konstruktion, fängt Konfiguration/Load-/Adapterfehler nicht lokal ab und hat keinen Renderer-Verlustcallback für die Druck-WebView. Der Kandidat setzt den Busy-Zustand erst nach Konstruktion, räumt bei Setupfehlern auf und behandelt den betroffenen Druckrenderer. Alte Adapter-Callbacks prüfen die Zugehörigkeit zur aktuellen printViews-Liste, Layout/Write werden bei verlorenem Renderer als Fehler quittiert, Finish räumt nur die eigene aktive View auf. Der Hauptclient, reguläre Dokument-/HTTP-Isolation, deaktiviertes JavaScript und bestehende App-Brücken bleiben unverändert.

Der [Android-API-Vertrag](https://developer.android.com/reference/android/webkit/WebViewClient#onRenderProcessGone(android.webkit.WebView,%20android.webkit.RenderProcessGoneDetail)) verlangt eine Reaktion für jede betroffene WebView. Der Harness verwendet dessen dokumentierte unhandled-Rückgabe im Double. Keine beobachtete native Rendererbeendigung oder App-Kill aus diesem Lauf; Fehlerereignisse sind gezielt injiziert. Doppelte Finish-Aufrufe sind eine Robustheitsprobe, keine nachgewiesene gewöhnliche Android-Callbackfolge. Keine native Drucker-/PDF-/SaveACK-/Activity-Zerstörungs-/gemeinsamem-Renderer-Abnahme. Kein vollständiger Android-Bau; GitHub-Netz/DNS fehlt im lokalen Testcontainer, dotnet nicht vorhanden. Keine Änderung der Pakete oder main.

## Wiederholung durch Codex

Isolierten Worktree auf obiger main-Basis verwenden (keinen Produktworktree mit fremden Änderungen patchen). Das Paketverzeichnis aus diesem Reviewzweig absolut als PATCHDIR setzen, Worktree absolut als TREE. Mit Kotlin/JVM 1.9.0 und JRE 21.0.12.1 tatsächlich ausgeführte Zusammenstellung der vier Doubles und der exakten jeweiligen Produktmethode:

```bash
src=Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt
tmp=$(mktemp -d)
extract() {
  python3 - "$TREE/$src" "$1" <<'PY'
from pathlib import Path
import sys
s = Path(sys.argv[1]).read_text()
a = s.index("    private fun printDocument(")
b = s.index("    override fun onPause()", a)
Path(sys.argv[2]).write_text(s[a:b])
PY
}
extract "$tmp/base.kt"
git -C "$TREE" apply --check "$PATCHDIR/print-lifecycle.patch"
git -C "$TREE" apply "$PATCHDIR/print-lifecycle.patch"
extract "$tmp/fixed.kt"
sha256sum "$tmp/base.kt" "$tmp/fixed.kt"
# Expected e8406062eea661769d6d0ecd57b8d827c8b51d7a243f22ce0e70424580bd7879
# and 66735eb42cb940f3d42c32e7fd8e46c73811bfcc8bfc87b4032b5ef7f1b6a641
for mode in base fixed; do
  cat "$PATCHDIR/head.kt" "$tmp/$mode.kt" "$PATCHDIR/tail.kt" > "$tmp/Harness.kt"
  kotlinc "$PATCHDIR/os.kt" "$PATCHDIR/print.kt" "$tmp/Harness.kt" -nowarn -include-runtime -d "$tmp/$mode.jar"
  java -jar "$tmp/$mode.jar" # base Exit 1 expected; fixed Exit 0
done
```

SHA-256 der tatsächlich ausgeführten lokalen Dateien:
- head.kt 97b9ab805c29ae52b8a5731f8de699e1d6bc006af204847ff8cd7cc854202c09
- tail.kt 9336d0d7ea235dc3f165630cfa0c9ff4ba95c98554fba2bdaf30194366b28b2a
- os.kt 8d3bbad16c6dd56774cccfa2432dd0600ad9c80e8a13cc0d51690e77e3e42087
- print.kt 1c1714950954e4dc8393b55986e06a8ff5b8569cf6cb9872bc0e4ebf5c76b105
- base.log 137ca9aada95a49c2333765fd6aa71c5033b56b7df422c0e1d284213b968d390
- fixed.log 22341a093d2d49d55fa410bdbaaac38aa169ef662923c4660bd267bd53209b7d

## Nächster konkreter Schritt

Native Testinstrumentierung auf isoliertem API-26+-Gast: kontrollierten Renderer-Verlust vor/nach Adapterübergabe auslösen (nur in Testcode), je nach gemeinsamer oder separater Rendererzuordnung Hauptview- und Druckview-Callbacks beobachten. Fehlerzustand, kein unbeabsichtigter neuer Printjob, verspätete Layout-/Write-/Finish-Callbacks, neue Druckanforderung, tatsächliches PDF und persistent gespeicherte Notiz nach Wiederöffnen prüfen. Zusätzlich den Activity-Zerstörungspfad getrennt prüfen: bestehendes onDestroy ist unverändert. Kein Eingriff in reale Drucker oder persönliche Daten. #322 betrifft Notes-Monatsdruck und physischen IPP/IPPS-Nachweis, nicht diese Tablet-Druckmethode. Linux/Windows/macOS verwenden andere native Hostpfade; keine Gleichartigkeit oder neue Prüfung dort behauptet. Kein main-Merge, kein Release.
