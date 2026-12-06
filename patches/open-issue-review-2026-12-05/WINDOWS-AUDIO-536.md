# #536 – Windows-Audio: Aktualitätsprüfung 06.12.2026

## Basis und Koordination

Release Windows 2.0.34, v2.0.34 @ `a70e3f2ee2cdaf3480757d9c871b3ac7f060820b` (05.12.2026, 10:18:36 UTC); main `ae9d8123967ad2643b274294e0db1874d884b53d`. Neueste Release-/Assetliste, konkrete Tag-Commits, 93 offene Issues (Seite 2 leer), keine offenen PRs. Notes direkt 1.0.22 unter v2.0.31 @ `3d3a968241b0abc693689f03de3ac16aecbdbd8a`; Linux/KDE/Handbuch 2.0.34 und Mac/Tablet 1.0.1 aus v2.0.34. Store 2.0.34.0 laut [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7446985493); F-Droid/Play nicht separat neu verifiziert. Mac-Pakete nicht notarisiert laut Assetnamen. Keine Paketbyteprüfung.

[#536](https://github.com/maik3531/Magnolie-Organizer/issues/536) (offen, P1) vollständig gelesen: vier bisherige Kommentare, letzter [6789549840](https://github.com/maik3531/Magnolie-Organizer/issues/536#issuecomment-6789549840). Kein aktiver Implementierungsvermerk im gelesenen Thread; ausdrückliche Pause realer Audio-Startproben und des Eingabegerätedialogs bleibt. Timeline enthält nur den ursprünglichen referenzierten Vertrag 86dfd569 und verwandte Fachissues, keine PR-Übernahme eines Systemdienstfixes. #533 (Installation/Postboot) und #534 (begrenzte RAW-PCM-Probe) geschlossen, #486 Sammelrest umverteilt; nicht erneut implementieren. #503 produktiver AV-/OBS-Pfad und #538 isolierte VM-Abnahme bleiben getrennt offen. Keine eigene Implementierungsreservierung, reine Quellprüfung.

## Neuer Quellvergleich

15/15 vollständige ausgewählte Vertrags-, Produktions- und Testdateien auf Tag/main per Git-Blob identisch. Der 2.800 Zeichen lange Abschnitt „Subsequent processing-path and actual PCM evidence“ ist zudem exakt identisch mit 86dfd569, keine zwischenzeitliche Reparatur dieses Befunds in diesem Vertragsabschnitt.

| Datei | Blob SHA (beide Pins) |
|---|---|
| `contracts/phone-webcam-v1.md` | `c8d1610276f615f8afb4417a5095e6279ebe02de` |
| `magnolie-organizer-windows/native/phone-camera/PhoneCameraAudioRender.cpp` | `db70fe514ae5676598328411310b7295571a31d6` |
| `magnolie-organizer-windows/native/phone-camera/PhoneCameraAudioWorker.cpp` | `f17fa19bad1e85e6779a18ae0d590fea3b505910` |
| `magnolie-organizer-windows/native/phone-camera/PhoneCameraAudioParent.cpp` | `747d534dbaba49bd79b48fb19f556675d213b536` |
| `magnolie-organizer-windows/native/phone-camera/PhoneCameraRuntimeProcess.cpp` | `2b47a1223c84ba9be3b50762bb3759c59b52b6c3` |
| `magnolie-organizer-windows/native/phone-camera/PhoneCameraRuntimeStatus.cpp` | `65f5d2322e551a3a24fe2d4417f64c27e03cb99e` |
| `magnolie-organizer-windows/PhoneCameraAudioParentRuntime.cs` | `084b094be342b1a65899f5931acce88a645bae5d` |
| `magnolie-organizer-windows/PhoneCameraAudioSetup.cs` | `0885c96253fe14295b7900eedb5755e9128112ff` |
| `magnolie-organizer-windows/PhoneCameraNativeOutputs.cs` | `1c74cd9888529cea38e7db8b8e58742e031be254` |
| `magnolie-organizer-windows/BridgeDispatcher.DesktopWebcam.cs` | `06cc4614503b8a5db24afc95dc99084caa9e33af` |
| `magnolie-organizer-windows/tests/PhoneCameraAudioSetupTests.cs` | `8dcb77af31c94907f7f6a968723672a6244f255f` |
| `magnolie-organizer-windows/tests/PhoneCameraAudioParentRuntimeProbe.cs` | `5d349554e62b4adf8ee0a54129457dc26b6ba5f3` |
| `magnolie-organizer-windows/tests/native-phone-camera/PhoneCameraAudioRenderTests.cpp` | `9ec9b6d4d4bd7746105a84ed8897db435079f85d` |
| `magnolie-organizer-windows/tests/native-phone-camera/PhoneCameraRuntimeProcessTests.cpp` | `bf48086b142cde5fdd2e82d240a1818b19f3d6ba` |
| `magnolie-organizer-windows/tests/native-phone-camera/PhoneCameraAudioParentTests.cpp` | `9af656d9385d61d6973808e5674dc54ff03cf867` |

- `PhoneCameraAudioRender.cpp:219–274`: wählt ausschließlich eRender, exakt ein aktives topologisch eigenes Ziel; verlangt IAudioClient2 RAW, 48 kHz/Float-Stereo; kein normaler Capture-Client. Kein Init- oder Default-/Effekt-Fallback. RAW ist nur eigener Render-Stream und kein Fix für normale OBS-/Browser-Aufnahme.
- `PhoneCameraAudioWorker.cpp:180–219`: AudioRender::Open vor Ready, eigener Worker; tatsächliche Ausgabe erst nach SEND. `PhoneCameraAudioParent.cpp:145–185`: begrenzter ursprünglicher Kontrollkanal, WaitPrepared, aktuelle Child-/Lease-Prüfung.
- `PhoneCameraRuntimeProcess.cpp:124–149,165,196,222–240,242–255`: separater Guardian prüft Deadline; begrenzter eigener Job mit KILL_ON_JOB_CLOSE; Bootstrap 10 s, Operation 250 ms, Exitbestätigung bis 5 s; TerminateJobObject trifft eigenen Worker-Job, nicht Audiosrv/audiodg. `PhoneCameraRuntimeStatus.cpp:70–152`: begrenzte Statusrecords und Token. Das begrenzt den Magnolie-eigenen Hängerpfad, stellt keinen Windows-Systemdienst wieder her und garantiert nicht, dass die Betriebssystemseite nicht hängt. `PhoneCameraRuntimeProcessTests.cpp:186–193,271–290` enthält Deadline-/Stop-/Widerrufsregressionen; `PhoneCameraAudioRenderTests.cpp` nutzt kontrollierte COM-Implementierungen (FakeClient.Initialize E_NOTIMPL), kein echter normaler Capture.
- `PhoneCameraNativeOutputs.cs:5–80`: inert/default OFF bei Konstruktion, Originalauthority und geordneter Audio-/Video-Stop; #503-Gesamtzulassung nicht aus diesem Quellvergleich ableitbar.

## Historische Belege, nicht neue Tests

Im Originalthread sind drei Audiosrv-Hangtermine dokumentiert; spätere WER/SCM-Zeitlinie umfasst auch SystemSettings.exe-Warten auf Audiosrv. Zwei virtuelle RAW-Clients trugen synthetische PCM-Daten nur mit der separat vorab festgelegten 0,5/0,5-Zwei-Tap-Transformation (48.000/48.000 Signalframes nach 9.600 Stilleframes). Kein unveränderter Bitvergleich, kein gewöhnlicher Capture-/OBS-Nachweis. Normales Capture blieb trotz eines reversiblen eigenen Disable_SysFx-Property-Versuchs an 15 s hängen. Waves-APO-Zuordnung und Windows-Buildstände beweisen keine Alleinursache. Nicht als Produktfix erneut anwenden.

[#538](https://github.com/maik3531/Magnolie-Organizer/issues/538#issuecomment-6794250995): zuletzt isolierter VM-Lauf erreichte Sperrbildschirm, keine verifizierte Anmeldung/Desktop, keine Audio-IO. Vorheriger Temperaturabbruch und VM-Grenzen bleiben verbindlich; unveränderten Versuch nicht wiederholen. Keine Test-VM gestartet.

## Einstufung / nächster Schritt

**Historischer realer Systemdienstbefund; Fortbestand auf aktuellem Windows-/2.0.34-Paar nicht neu nachgewiesen; Produkt-Hängerbegrenzung vorhanden, normale Capture-Ursache und Abnahme offen.** Kein fertiger neuer #536-Patch. Keine Schließung, keine Behauptung, dass Magnolie den Systemdienst verursacht oder repariert. Keine Treiber-/Dienst-/Effekt-/Default-/Sicherheitsänderung. Erst geeigneter isolierter, angemeldeter Testdesktop unter unveränderten Wächtern (#538), dann exakt eigene normale Verbraucher-/Endpunktabnahme, kein physischer Alltags-PC-Test oder Geräteaktion. #503-Quellintegration unabhängig weiterverfolgen. Keine neue Windows-Laufzeit-/Kompilierprüfung in diesem Durchlauf; eine zusätzlich versuchte Datei PhoneCameraAudioParentRuntimeTests.cs nicht abrufbar, stattdessen vorhandenen Probe-/Native-Tests gelesen. Keine privaten Bilder, Logs oder Daten gelesen. Produkt-main und Pakete unverändert.
