# #75 – Externe doppelte Erinnerungen: Machbarkeit (08.12.2026)

Basis: main `e002438e3594f0102c76f7ca9370ab6602b55584`, Release v2.0.34 `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b`. Fachübergabe [#75](https://github.com/maik3531/Magnolie-Organizer/issues/75#issuecomment-7503637271). Kein allgemeiner Programmfehler nachgewiesen; ausdrücklich bedingter Funktionswunsch. #927 geschlossen; #928 interne Deduplizierung separat durch Codex.

## Originaldateien

| Pfad | Main-Blob | Tag/main gleich |
|---|---|---|
| magnolie-organizer-windows/app/thunderbird/manifest.json | 143b63714b6f783969e697cd1f01389a2f3a272d | ja |
| magnolie-organizer-windows/app/thunderbird/schema.json | 2d81fc84316c2bfb0ffa9aaee2a6f6a50ba16c53 | ja |
| magnolie-organizer-windows/app/thunderbird/background.js | 486c77a581758d7cc8fca80e2e339601b8df829e | ja |
| magnolie-organizer-windows/app/thunderbird/api.js | 3eebb043adcf7a2a1b939525d645d8d34daa5100 | ja |
| magnolie-organizer-windows/ThunderbirdCalendarImporter.cs | 9f963d1e049a77449474df16788d179fc01d3141 | ja |
| magnolie-organizer-windows/THUNDERBIRD.md | ea942d0a081c68876b423faa3002bc5baa1b913d | ja |
| magnolie-organizer-windows/ReminderScheduler.cs | 087b0a8148d415c986e762655269bcbbbdcae76d | nein |
| magnolie-organizer/bin/magnolie_hintergrund.py | 7cc2f228c193e953aecb87762612a6d387381307 | nein |
| magnolie-organizer/bin/magnolie_akonadi.py | 1491bc3fe3d32103cecec0eaf93951025ecb7232 | ja |
| magnolie-organizer/native/akonadi-helper/main.cpp | ab25e9f6e176a83548c7681ce74d9aa73f676127 | ja |

8/10 Blobpaare identisch; für die beiden abweichenden Dateien Detailaussagen nur auf main. ThunderbirdCalendarImporter.cs 141–172: ReadOnly und Alarmimport. api.js 333–355: Quellen/DAV, bedingte Mutation, kein Alarm-Handoff im Dispatcher. THUNDERBIRD.md 18–26: privates und verwaltetes Profil getrennt. Akonadi main.cpp 605–646: Objektbefehle, kein Alarm-Handoff. NativeNotifications.show/withdraw 3197–3280: eigene Objekte; Annahme durch Dienst ist keine Sichtbarkeitsgarantie. ReminderScheduler.cs 328–359: persistierter lokaler Beleg vor show, keine externe Zustellbestätigung.

## Schnittstellen / Quellen

- [freedesktop 1.3](https://specifications.freedesktop.org/notification/latest-single/): CloseNotification nach Anzeige; keine standardisierte Vorab-Arbitration mit Kalenderidentität.
- [Windows Notification Listener](https://learn.microsoft.com/en-us/windows/apps/develop/notifications/app-notifications/notification-listener): Nutzerberechtigung, Lesen/Entfernen bereits vorhandener Toasts; keine generische Vorabunterdrückung mit Ereignis-ID. Direct/Store-Lauffähigkeit nicht getestet.
- [Thunderbird](https://support.mozilla.org/en-US/kb/changing-calendar-preferences), [Evolution](https://gnome.pages.gitlab.gnome.org/evolution/help/de/calendar-alarms-and-reminders.html): ganzer Kalender, keine sichere automatische Einzelfallauswahl.
- [Outlook](https://support.microsoft.com/de-de/outlook/calendar/add-or-delete-notifications-or-reminders-in-outlook), [Graph v1.0](https://learn.microsoft.com/en-gb/graph/api/event-update?view=graph-rest-1.0): Ereignis-Erinnerung veränderbar, aber kein flüchtiger lokaler Handoff. Persistente Provideränderungen, globales Stummschalten und globale Notification-Lese-/Löschrechte nicht verwenden.

## Nächster konkreter Schritt

Thunderbird als Pilot im isolierten Testprofil, erst echte Alarmservice-Schnittstelle der mitgelieferten Version und sicheren Ausfallrückfall belegen. Expliziter Opt-in, stabile Quellen-/Ereignis-/Instanz-/Alarm-/Zeitidentität. Vorab-Arbitration nur bei bestätigter Übernahme; bei Fehler oder Unklarheit fremden Alarm belassen. Keine permanente VALARM-/Graph-/Akonadi-Änderung. Drei-Quellen-Geburtstag, anderer gleichnamiger Termin, absichtlich abweichende Vorlaufzeit, Serieninstanz, Fremdmail, Neustart, Sperre, Entzug, fehlende Verbindung und Crash zwischen Handoff/Anzeige gezielt prüfen. Wenn keine sichere Kooperation möglich ist, Kombination als nicht unterstützt ausweisen. Keine Produktänderung, keine native Ausführung, kein Patch; Entscheidung für Thunderbird als erster Prüfkandidat ist Reviewentscheidung, keine Nutzervorgabe.
