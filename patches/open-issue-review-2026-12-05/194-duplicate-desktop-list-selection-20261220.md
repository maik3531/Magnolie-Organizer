# #194 – Revisionsgebundenes Rücklesen der Listenentscheidungen

Basis: b46c9c3238e030b5c5a628ca3eb0c72bf4177b96; kumulativer JS-Patch 1970056002b082cdc6eff5dfd7e8c854c1ab009b, danach Registrierung 4477e242909ae9cbb332280b3fa6ad91135f81e2. Native Journalpatches weiterhin zwingend; nicht produktiv freigeben.

Befund am unveröffentlichten Kandidaten: read gibt Aktions-/Feldentscheidung und Listenzähler zurück, list_read jedoch nur source/target, nicht die tatsächlichen gespeicherten Listenentscheidungen. Nach verlorener decide-Antwort kann der Client die Ersetzungen nicht eindeutig rücklesen. Bei Wechsel von merge auf keep zeigt read zudem offene Adressentscheidungen, obwohl der Auftrag entscheidungsbereit ist. Korrektur: bestehendes begrenztes list_read um side=selection erweitern (Index→gespeicherte Wahl, leere Werte = offen, fehlende Indizes = keine aufgezeichnete Wahl; bei nicht aktivem merge leeres Objekt); aktive offene Zähler nur für merge. Keine neue Aktion, keine Mutation/Freigabe/Änderung der Zusammenführungslogik, Ausgabeformat unverändert. Die bereits vorhandene Inhaltsrevision schützt auch diese Chunks; Rücklesen nach geändertem Inhalt erfordert neue Revision.

Tatsächlich ausgeführt: beide Produkt-JS aus aktuellem main mit 8+3 exakten Hunks je Root rekonstruiert, vollständiger V8-Parser vor/nach, Zusatzdiff vorwärts exakt rekonstruiert. Probe verwendet echte Produktvorbereitung, normalisierte Telefon-/Mail-/Adresslisten, kanonischen Vergleich, Entscheidungs-, Status-, Owner-/Paar- und öffentliche Listenlesefunktionen, tatsächliche Outputschema-Funktion; synthetisches Buch, Konfliktinhalt-/Index-/Zeit-/Kontext-/Setter-Doubles. Unicode über Prozent-UTF8-/Base64-Shim mit kleinen Bytechunks (auch über Mehrbytegrenzen), Digest simuliert, kein kryptographischer Nachweis; direkter Wrapper-Aufruf, kein neuer vollständiger JSON-RPC-/DOM-/IPC-/Native-/GUI-/CI-/Paketnachweis. Ausführbarer Node-CLI-Probe nutzt realen TextEncoder/TextDecoder/WebCrypto/Buffer, dieser Node-Lauf hier nicht ausgeführt.

- magnolie-organizer/web/anwendung.js: 13/20 vorher, 20/20 nachher.
- magnolie-organizer-windows/app/web/anwendung.js: 13/20 vorher, 20/20 nachher.

Offen: Gesamt-Toolkatalog und native Freigabegrenzen, Handbuch/20 Sprachen, Windows-Brücken- und abschließender End-to-End-Nachweis. Kein Produkt-main-Merge/Release.
