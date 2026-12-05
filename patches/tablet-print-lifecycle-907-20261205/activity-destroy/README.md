# #907 – Folgepatch Activity-onDestroy, 05.12.2026

**Abhängigkeit:** zuerst den ursprünglichen [print-lifecycle.patch](../print-lifecycle.patch) auf main-Basis `2bdf0e1b3757e158254981260944d58af51bd861` anwenden, dann [activity-destroy.patch](activity-destroy.patch). Kein Ersatz für den ersten Patch. Releasepin `3d3a968241b0abc693689f03de3ac16aecbdbd8a`; onDestroy und printDocument sind in beiden Originalquellen identisch. Mainblob `cade731ba3f1c8520385497ecfd6089cee149bc1`, Releaseblob `a5613f8843ec8bd6f897471722ec01b86a74cb41`.

## Befund und Korrektur

Der erste Kandidat schützt verspätete Callbacks anhand printViews. Activity-onDestroy zerstört die Druck-WebViews, lässt sie jedoch in dieser Liste und setzt printing nicht zurück. Kontrollierte späte onPageFinished, Ladefehler, Renderer- und Adaptercallbacks können daher noch zerstörte Instanzen benutzen, doppelt zerstören oder eine Fehlerantwort an die beendete Activity veranlassen. Der Zusatzpatch entzieht **vor** der Zerstörung die Eigentümerschaft per Listensnapshot/clear und setzt printing zurück; alle anderen Teardown-Schritte bleiben unverändert. Kein Eingriff in Haupt-WebView-Renderer-Recovery, Druckdaten oder Druckfreigaben.

Tatsächlich ausgeführter Kotlin/JVM-Methodentest (1.9.0, JRE 21.0.12.1), erster Kandidat + originales onDestroy: **2/7**, Exit 1; mit Zusatzpatch **7/7**, Exit 0. [Baseline-Log](base.log), [Kandidatenlog](fixed.log). Beide positiven Gegenkontrollen (regulärer abgeschlossener Druck und Teardown ohne Druck einschließlich Worker/Requests/Activity-Supercall) blieben grün. Die negativen Callbackfolgen sind bewusst injiziert; keine Aussage über tatsächliche Android-Reihenfolge oder Häufigkeit. Die früheren zehn Fälle wurden nicht erneut ausgeführt.

## Wiederholung

Isolierten Worktree auf obiger Basis verwenden, keine fremden Änderungen patchen. PATCHDIR absolut auf dieses Unterverzeichnis, TREE auf Worktree. Die vorhandenen unveränderten os.kt/print.kt im übergeordneten Paket werden wiederverwendet.

```bash
src=Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt
tmp=$(mktemp -d)
git -C "$TREE" apply --check "$PATCHDIR/../print-lifecycle.patch"
git -C "$TREE" apply "$PATCHDIR/../print-lifecycle.patch"
extract() {
  python3 - "$TREE/$src" "$1" "$2" <<'PY'
from pathlib import Path
import sys
s = Path(sys.argv[1]).read_text()
a = s.index("    private fun printDocument(")
b = s.index("    override fun onPause()", a)
d = s.index("    override fun onDestroy()")
Path(sys.argv[2]).write_text(s[a:b])
Path(sys.argv[3]).write_text(s[d:s.rindex("}")])
PY
}
extract "$tmp/print-base.kt" "$tmp/destroy-base.kt"
git -C "$TREE" apply --check "$PATCHDIR/activity-destroy.patch"
git -C "$TREE" apply "$PATCHDIR/activity-destroy.patch"
extract "$tmp/print-fixed.kt" "$tmp/destroy-fixed.kt"
cmp "$tmp/print-base.kt" "$tmp/print-fixed.kt"
sha256sum "$tmp/"*.kt
for mode in base fixed; do
  cat "$PATCHDIR/head.kt" "$tmp/print-$mode.kt" "$tmp/destroy-$mode.kt" "$PATCHDIR/tail.kt" > "$tmp/Harness.kt"
  kotlinc "$PATCHDIR/../os.kt" "$PATCHDIR/../print.kt" "$tmp/Harness.kt" -nowarn -include-runtime -d "$tmp/$mode.jar"
  java -jar "$tmp/$mode.jar" # base Exit 1 expected; fixed Exit 0
done
```

SHA-256 der lokal ausgeführten Methoden und Dateien:
- printDocument erster Kandidat: 66735eb42cb940f3d42c32e7fd8e46c73811bfcc8bfc87b4032b5ef7f1b6a641 (identisch zum früheren README)
- onDestroy alt: d1c756d25474acedc16e42bfb18f7633b137ec710e63a3cd99f64721e5ea3113
- onDestroy korrigiert: b64d472ee91c3849fa1fb30d62cff64366f3872a193ddc14cb0ef41dae3e6099
- head.kt: 62f5e7c0f3b876b15f72d4c3cef007c3520f4be1437f5b1a18ee6af3a2b3b179
- tail.kt: 7cb1f9f4214609d5395fa3b02914d22c28b783c56870e2f4cc790e7edeea0d01
- os.kt: 8d3bbad16c6dd56774cccfa2432dd0600ad9c80e8a13cc0d51690e77e3e42087
- print.kt: 1c1714950954e4dc8393b55986e06a8ff5b8569cf6cb9872bc0e4ebf5c76b105
- base.log: ca87ca111354f792cca33c543291177969597689ab58164115975b2c283006c5
- fixed.log: 610693a6d91849173d3fb91c3cd4bee58dfcfaa6b30e88ca387c03dcf210d0e6
- activity-destroy.patch: 1cd2c607074130c8e9145b82f23273953d9c36bf7aec0be83b385976e15a8d31

Patch: tatsächlicher git apply --check, Anwendung, Rückwärtscheck und Rückanwendung auf lokaler Kontextfixture bestanden. Original-Hunk aus Remote-Quelldatei einschließlich Dateiende abgeglichen. Kein vollständiger Checkout (DNS github.com lokal nicht auflösbar). Kein Android-SDK/adb/sdkmanager im Container; kein Android-Bau, echter Renderer-Kill, PrintManager/PDF, Save/Reopen oder Activity-/Geräteabnahme. Nächster Schritt: diese realen Lifecycle-Folgen auf geeigneter nativer Testumgebung prüfen, auch gemeinsamer Renderer und bereits laufende asynchrone Layout-/Write-Operationen. Keine Crash-URL im Produkt. Kein main-Merge, kein Release.
