# #503 – Native Webcam: Threadstart im bestehenden Cleanup-Bereich (07.12.2026)

P1-Teilbefund (Ressourcenfreigabe/Stabilität) im weiterhin offenen P2-Gesamtissue. Bei Ressourcenmangel kann Python Thread-Erzeugung oder Thread.start() mit Ausnahme abbrechen. NativeWebcamSession und WebcamReceiveRun bereiten Ausgaben bzw. den Originalsocket und READY vor, erzeugen/starten ihre Threads aber NACH dem try/except-Cleanup. Der kontrollierte Fehler überspringt deshalb die bestehende Cleanup-Routine; bei unbestätigter Ausgabeentladung fehlt auch deren ursprünglicher Exception-Owner. Kein tatsächlicher Host-Ressourcenmangel, keine real verbliebene Kamera oder Pulse-Quelle nachgewiesen.

Der isolierte [Patch](503-webcam-thread-start.patch) verschiebt nur die beiden Thread-Erzeugungs-/Startpaare in die bereits vorhandenen try-Blöcke. Bestehende Guard-/READY-/SEND-Reihenfolge, Freigaben, Fristen, Stop- und #504-Cleanup-Owner-Semantik bleiben unverändert. Keine Freischaltung, kein automatisches Wiederholen. Weitere Fehler beim Socket-Close selbst, vollständiger Worker-/Monitor-Drain und End-to-End-Abnahme sind nicht Gegenstand dieser engen Korrektur.

## Quellenbindung
main e002438e3594f0102c76f7ca9370ab6602b55584, v2.0.34 a70e3f2ee2cdaf3480757d9c871b3ac7f060820b. Beide vollständigen Produktdateipaare identisch:
- magnolie_phone_webcam.py Git-Blob 8fb1d5cb5317b1a65306f85f9423050c7ee4c5db
- magnolie_phone_camera_receiver.py Git-Blob 559f1a9940c508d6fa93a66e0b6b5150fee5f212

Die drei manuell entnommenen Methoden (NativeWebcamSession.__init__/close, WebcamReceiveRun.__init__) wurden auf ASCII-Bytezahl und FNV-1a-64 gegen den entnommenen Remote-Text abgeglichen (1915/ec920820c4275662, 306/fd380a2b5242a494, 2232/c8ef4765113728e5). Lokale SHA-256 siehe Protokoll. Beide Patchhunks vollständig gegen beide identischen Datei-Pins textuell vorwärts/rückwärts geprüft. Git-DNS blockiert, kein vollständiger Checkout oder git apply.

## Tatsächlich ausgeführt
Python-Hostprobe mit entnommenen Produktmethoden, echten Lock/Event-Objekten, FakeThread (Ausnahme beim Konstruieren oder Start vor Threadlauf), kontrollierten Ausgaben und Socket. 4/14 vorher, 14/14 nachher. Audio- und Stumm-Varianten, normale Starts, ursprünglicher Cleanup-Owner bei kontrolliertem Cleanup-Fehler, READY und Dataguard. [Protokoll](503-webcam-thread-start-results.txt); [Reproduktion](503-webcam-thread-start-probe.py) verwendet denselben Testkörper, angepasst für Extraktion aus einem unveränderten vollständigen Checkout (diese CLI-Variante hier nicht separat ausgeführt). Keine echten nativen Worker/Monitor-/Socket-/Pulse-/V4L2-/Android-/Windows-/OBS-/Pakettests, keine CI. Kein behaupteter Windows/Notes-Parallelfehler: deren Lebenszyklus separat prüfen. Keine #504-Dublette (dort ursprünglicher Owner aus fehlgeschlagenem Pulse-Konstruktor), #517/#597 sind bereits in #503 konsolidiert. #536/#538 sowie Geräte-/Installationspausen bleiben erhalten.
