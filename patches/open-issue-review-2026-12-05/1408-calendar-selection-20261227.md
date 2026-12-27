# #1408 – Kalenderauswahl erhält temporär fehlende Quellen, 27.12.2026 20:52

Eigenständiger Funktionsfehler bei #273-Vorprüfung; neue Fachzuordnung #1408 (nicht mit #273 gleichsetzen). Main `e49dbe8f35e4fa51f216a639839cde1cb2ab12e9`, zwei Mediencommits seit 0e0aff66, aktuelle Release-/Tagprüfung: 17 Releases; Organizer/Handbuch 2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`, Notes APK 1.0.22 aus v2.0.31 @ 3d3a968241b0abc693689f03de3ac16aecbdbd8a / notes-v1.0.22 @ 0a3a981a7b9461c09794a171e6f2c204a41f0a6c, macOS/Tablet 1.0.1 Beta im v2.0.34-Release. Offizieller GitHub-Release/Tag/Asset-Abgleich; sekundäre Webtreffer veraltet. 122 offene Fachissues/1 PR, aktuelle Metadateninventur (nicht abgeschlossene Einzelneubewertung). Tags-Listenendpoint verweigerte Abruf; drei einzelne Tagrefs erfolgreich gelesen.

## Reproduktion und Fix

Bei vorübergehend fehlendem A und sichtbarem B ersetzt der tatsächliche GUI-Checkbox-Handler die gespeicherte Auswahl durch die sichtbaren angehakten Inputs. Beim Hinzufügen von B geht A verloren, einschließlich Primär-ID. Abwahl von B kann sämtliche Kalenderbindungen entfernen. Kein Nachweis gelöschter Termine oder Providerwrites. Betroffen sind beide Desktops und Releasequellen. Die Normalisierung der Buchdaten hält kalenderUid/kalenderUids konsistent (Linux 9856–9863, Windows 9566–9573). Die gezielte Änderung baut auf dem aktuellen Auswahlbestand auf und fügt ausschließlich die bewusst angehakte ID hinzu bzw. entfernt nur die bewusst abgewählte ID. Sie erhält Reihenfolge, Primärwahl und Adressbuch; kein Berechtigungs-, Konto-, Auth-, Provider- oder sonstiger Sync-Vertragswechsel. Fehlende Kalender werden dadurch nicht plötzlich als erreichbar angezeigt; explizite Abwahl einer nicht sichtbaren Quelle erfordert weiterhin deren erneute Sichtbarkeit oder eine separate UI-Lösung. Keine zusätzliche Komfortfunktion beauftragt. Getrennte Frage, ob der native Abgleich andere erreichbare Quellen trotz fehlender Quelle fortsetzt: nicht Gegenstand dieses Patches.

## Tatsächlich ausgeführte Nachweise

```json
[
  {
    "path": "magnolie-organizer/web/anwendung.js",
    "mainBefore": 5,
    "mainAfter": 12,
    "release": 5,
    "line": 38026,
    "mainBlob": "b9bcdc6e1d802b335483b604990741333bbf104c",
    "releaseBlob": "f61b99afa2011f57b0d504378ef008bb3cbe2bd3"
  },
  {
    "path": "magnolie-organizer-windows/app/web/anwendung.js",
    "mainBefore": 5,
    "mainAfter": 12,
    "release": 5,
    "line": 36484,
    "mainBlob": "abd1aa7af085f2268ada90e60a82e78225d0a7f1",
    "releaseBlob": "234660842c215f55f3374da28e3821bf12de8b7f"
  }
]
```

12 verschiedene Fallbedingungen, Originalfunktionen aus den vier gepinnten Webblobs extrahiert und in V8 mit synthetischen DOM-/Speicheraufruf-Doubles ausgeführt: je Desktop 5/12 auf Release, 5/12 auf main, 12/12 mit Patch. 24/24 Grünfälle, 14 von 24 vorher fehlgeschlagene Fälle; zwei davon je Desktop Reihenfolge/Primärwahl, weitere Offline-Auswahlfälle. Exakte Rückrekonstruktion beider vollständigen Originaldateien nach Ersetzung; je genau ein Patchanker und 3 Kontextzeilen. Node-CLI-Skript stellt dieselbe ausgeführte Probe bereit, nicht separat als CLI gestartet; kein git apply in lokalem Git-Checkout, kein echter DOM-/WebView-/SaveACK-/nativer Provider-/Paketlauf. Nur synthetische IDs, keine persönlichen Konten oder Daten. Der Patch ist ein isolierter Vorschlag, nicht Produktübernahme; keine Freigabe/Veröffentlichung.

## #273 – Anschluss

Vorherige enge Reservierung 8129100034 endet mit Übergabe. #273 bleibt offen: Windows ContactSourcesAsync (BridgeDispatcher.Sync.cs 133–189) projiziert persönliche und verwaltete Ressourcen; SelectedThunderbirdSourcesAsync 114–129 und 651, 730–800 verwenden UID, vorhandene Clients und Rechte. GUI fuelleEdsAuswahl speichert kalenderUids/adressbuchUid über wendeSyncEinstellungenDatenAn/planeSpeichern; diese Settings sind noch keine importgebundene Livequellen-Vorschau oder native Bindungsquittung. Echte Bindung erst nach passender Vorschau und SaveACK, stabile Ressourcen-/Profilidentität, Read-only, Gruppen und Abbruch. Keine konkurrierende #275-Kontostatusarbeit. Nächster ältester freier Schritt #273: explizite Livequellenwahl und transaktionale Bindung in den aktuellen Importjob integrieren; #1408 als unabhängigen Patch mit Codex abstimmen. Gesamtabschluss nicht erreicht, kein eigener main-Merge/Release, keine Pause.
