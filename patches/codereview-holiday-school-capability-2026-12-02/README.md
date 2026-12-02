# #860 – Host-Capability-Kandidat (02.12.2026; nicht freigegeben)

Frischer main 9863b4871ca1a15f865ce2ee5c8955d805e2b72a. Eigene Reservierung 7336727336, GUI-Reservierung 7322773501 unangetastet. Alle vier Hostteilpatches müssen vor diesem Patch angewendet werden, einschließlich macOS-Ferienflag-Folgepatch und Regionalbasis 77f27ea4ae0e344c73db819f9ae7eef6a7900af9. **Nicht separat auf Produkt-main übernehmen.** Keine neue Quelle, kein neuer Abruf, keine Persistenz-/GUI-/Setupänderung.

Einheitliches Boolean-Feld `holidaySchoolScopesV1` in den echten entsperrten Init-Umschlägen: Linux Erststart und Entsperrung, Windows InitializeWithPlainTextAsync, Mac initialize (false bei locked), Android bereit nach erfolgreicher Vault-Sitzung. Tablet-Projektion übergibt ausschließlich striktes true; andere Werte/fehlendes Feld sind false. Mac-Projektion bleibt unverändert. Dieses Merkmal allein ist keine Abruffreigabe; gemeinsamer Empfänger-/Sendegate und Reset bei erneutem Init noch offen. Keine Datenänderung.

## Tatsächlich ausgeführte Quell-/Transportprüfungen

Sechs neue Hunks in fünf Dateien auf unverändertem main vorbereitet; textueller Vorwärts-/Rückwärtsvergleich erfolgreich (kein git apply). Die zuvor gelesenen plattformspezifischen Patches greifen nicht in die Init-Anker ein, vollständige Komposition auf der Regionalbasis steht aber aus. Original-Gitblobs:

- magnolie-organizer/bin/magnolie-organizer: 09e085b14437ebf4e3bbb50eb0a16654dc6b82e3
- magnolie-organizer-windows/BridgeDispatcher.cs: 6eb734b484afc101a58a8e6397e12dc1ead77926
- Magnolie-Organizer-macOS-Beta/Sources/MacBeta/main.swift: 021e83464a859f3449f99599b3262168362b0759
- Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt: a5613f8843ec8bd6f897471722ec01b86a74cb41
- Magnolie-Organizer-Android-Tablet-Beta/web/tablet.js: d7d072dff75fd1336e3b2b3c16230281453e877b
- Magnolie-Organizer-macOS-Beta/Projection/macos-beta.js: ff3a240e72d59bcaf45b41d4cf21280720a48407

Ausführung der tatsächlichen aus dem Quelltext extrahierten Tablet-initialize- und Mac-receive-Funktionen mit kontrollierten Browser-/Hostdoubles im JS-Isolat (kein installiertes WebView). Reproduktionsskript projection-probe.cjs erwartet alte und neue Tablet-Projektion sowie unveränderte Mac-Projektion:

- Tablet before: true native capability lost (reproduced)
- Tablet after true => true
- Tablet after false => false
- Tablet after undefined => false
- Tablet after null => false
- Tablet after 1 => false
- Tablet after true => false
- Tablet after [object Object] => false
- Tablet after  => false
- Mac projection preserves native payload true
- Mac projection preserves native payload false
- Mac projection preserves native payload undefined

Keine native Kompilierung, keine vollständige Bridge-Fixture-/Sende-/Empfangsprüfung, keine installierte Abnahme, kein Quellenregister geändert. Vor Freigabe müssen vollständige Git-Anwendung, native Builds, Projections-/Fixture-Prüfungen und Empfänger-/Sendegate folgen. Nicht als abgeschlossene Patchlieferung zählen. Keine neuen Issues, kein main-Merge, kein Release. Monitoring bleibt aktiv.

## 02.12.2026 – CI-Basis korrigiert (noch nicht geprüft)

Erster Lauf [46842898262](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46842898262): alle drei Jobs vor Hash-/Produktprüfungen in der ersten Vorbedingung fehlgeschlagen (Originalprotokolle gelesen). Regionalpin 77f27ea4ae0e344c73db819f9ae7eef6a7900af9 und Reviewcommit 40343825281d31023ea0f7f0e27b5b60e876bc3b sind divergente Historien, gemeinsamer Vorfahr 862de4bbd3f7077e529c3262e3b623b5aa2cf246. Die Vorbedingung war für einen reinen Artefaktzweig falsch. Korrektur: separater sauberer detached Git-Worktree auf exakt dem Regionalpin; Capability und Probe aus der Workflowrevision, beide blobgebunden. Regionalmanifest und Desktop-Composer zusätzlich blobgebunden; bestehende Patchhashes und Apply-/Reverse-Prüfungen bleiben. Alle drei Produkttestschritte wechseln ausdrücklich in denselben Worktree; Kotlin erwartet dessen Regionalpin statt der Workflowrevision. Keine Änderungen an Produktpatches, Datenquellen oder Tests. Die Prüfung gilt für die gebundene Regionalbasis, nicht für den aktuellen Produkt-main. Ein neuer CI-Erfolg ist erst nach tatsächlichem Lauf belegt. Keine GUI-Übernahme, kein main-Merge, kein Release.

## 02.12.2026 – gemeinsame Komposition erfolgreich (Teilnachweis)

[CI 46855039598](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46855039598), Reviewrevision `4528fc6dd12f7451d85061d0b78f23b5d4e95dfa`, Regionalbasis `77f27ea4ae0e344c73db819f9ae7eef6a7900af9`. Alle drei Jobs completed/success, fünf Regional- und fünf Hostpatch-Dateihashes einschließlich Mac-Ferienflag jeweils OK; Capability-Patchblob `c712b1552ce8311dcc2bc54f2ba47f54c1b699c3` unverändert, Apply-/Reverse-Prüfungen gemäß compose.sh, unverändertes Quellenregister und tatsächliche Node-Projektionsprobe auf allen drei Hosts. Originalprotokolle gelesen, ausgewählte Originalzeilen in composition-ci-excerpt.log. Keine erneute Produktausführung durch diesen Dokumentationslauf.

| Job | Ergebnis |
|---|---|
| [Desktop 143369295650](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46855039598/job/143369295650) | Python 92/92; C# 161/161, .NET 8.0.34 auf Linux-Quellhost, Build ohne Warnungen/Fehler; Kataloggenerator 36 Länder/3028 Einträge/10 Dateien |
| [macOS 143369295017](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46855039598/job/143369295017) | MacBeta-Zielbau, Apple Swift 6.1.2 ARM64; 7/7 Scope, 57/58 Kalender (1 optionaler Live-Skip, 0 Fehler). Warnung in SystemReminderImportHost.swift:282:30 zur Actor-Isolation, kein nachgewiesener Kalenderregressionsfehler. |
| [Tablet 143369295653](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46855039598/job/143369295653) | Kotlin/JVM 78/78 ohne Fehler/Skips, sourcesUnchanged=true. Kein MainActivity-/Android-SDK-/APK-Bau. |
| [Guard 46855039597](https://github.com/maik3531/Magnolie-Organizer/actions/runs/46855039597) | 2/2 Jobs success auf gleicher Reviewrevision |

**Abgrenzung:** Dies ist die gemeinsame gepinnte Patchkomposition, keine vollständige Prüfung des aktuellen main (`59412ec6c6024e245cf24bea26d0c2ec9ad58c81`), kein nativer Windows-/Tablet-Init-Nachweis und keine installierte Abnahme. Empfänger-/Sendegate strikt an frisches Host-true binden, auch bei erneutem Init/Lock/Legacy/ungültigen Werten. Vollständige Bridge-Fixture, tatsächliche Speicherung/Wiederöffnung und plattformübergreifende Endintegration bleiben offen. Eigene Reservierung 7336727336 bleibt aktiv; Codex GUI-Reservierung 7322773501 bleibt unberührt (Bestätigung 7341644026). Keine neue Quelle, keine Jahres-Löschautorität, keine neuen Issues, kein main-Merge, kein Release. Vollständige 71-Länder-Abdeckung offen; Monitoring nicht pausieren.
