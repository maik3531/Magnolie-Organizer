# #1214 – Modelltest in reguläre Archivtests einbinden (14.12.2026)

Basis: Produktpatch `5581c4cc8087cfb766544b7f9a55a34bc8f26010` (main-Elternrevision `551e5f64c35245d341fbef74cc0d1a7e71abe2c5`). Originaljob [151360837680](https://github.com/maik3531/Magnolie-Organizer/actions/runs/49201796834/job/151360837680): 603/603 CoreTests, 155/157 Webprogramme; contact-person-editor.js PASS, contact-emergency-keys.js nicht aufgerufen. Zwei bekannte #161-Katalogfehler, keine neue Produktregression. Testregistrierung fehlte, reguläre Versionsargumente sind keine Pfade, Checkout-Pfad ist im Standalone-Archiv nicht vorhanden.

Nur Tests geändert: vorhandenen Modelltest registriert, keine Versionsargumente an ihn; tatsächlicher Checkout- oder Archiv-Sekundärroot, expliziter MAGNOLIE_WEB und manuelle Pfade bleiben möglich. Fehlender zweiter Root ohne explizite Auswahl führt zum Fehler. Keine Produktänderung.

V8-Prüfung mit tatsächlichen vollständigen Produktquellen, synthetischem fs/path/CLI, DE-Telefonregion; Syntax beider Dateien und Runner-Registrierung/Argumentausdruck geprüft. Ergebnisse:

```json
[
  {
    "mode": "checkout",
    "reads": [
      "/repo/magnolie-organizer-windows/app/web/anwendung.js",
      "/repo/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        10,
        17
      ],
      [
        10,
        17
      ]
    ],
    "exit": 1,
    "error": null
  },
  {
    "mode": "archive",
    "reads": [
      "/repo/magnolie-organizer-windows/app/web/anwendung.js",
      "/repo/magnolie-organizer-windows/shared/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        10,
        17
      ],
      [
        10,
        17
      ]
    ],
    "exit": 1,
    "error": null
  },
  {
    "mode": "checkout",
    "reads": [
      "/repo/magnolie-organizer-windows/app/web/anwendung.js",
      "/repo/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        17,
        17
      ],
      [
        17,
        17
      ]
    ],
    "exit": 0,
    "error": null
  },
  {
    "mode": "archive",
    "reads": [
      "/repo/magnolie-organizer-windows/app/web/anwendung.js",
      "/repo/magnolie-organizer-windows/shared/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        17,
        17
      ],
      [
        17,
        17
      ]
    ],
    "exit": 0,
    "error": null
  },
  {
    "mode": "archive",
    "reads": [
      "/repo/magnolie-organizer-windows/app/web/anwendung.js",
      "/repo/magnolie-organizer-windows/shared/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        17,
        17
      ]
    ],
    "exit": 0,
    "error": "Error: ENOENT /repo/magnolie-organizer-windows/shared/magnolie-organizer/web/anwendung.js"
  },
  {
    "mode": "archive",
    "reads": [
      "/repo/magnolie-organizer-windows/shared/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        17,
        17
      ]
    ],
    "exit": 0,
    "error": null
  },
  {
    "mode": "checkout",
    "reads": [
      "/repo/magnolie-organizer/web/anwendung.js"
    ],
    "counts": [
      [
        17,
        17
      ]
    ],
    "exit": 0,
    "error": null
  }
]
```

Vorher 40/68, nachher 68/68 in beiden Layouts kombiniert. Zwei explizite Einzelroot-Aufrufe je 17/17; fehlender Sekundärroot abgewiesen. Kein tatsächlicher Node-/Bun-/Windows-Archivlauf oder natives SaveACK, kein erneuter Gesamt-CI-Start wegen reserviertem #161. Lokaler Git-Remote DNS-Fehler. Codex-Editor-/Porttest unverändert, nicht ersetzt. Nächster Schritt: Testintegration genau einmal mit Produktpatch übernehmen und nach #161 regulär prüfen.
