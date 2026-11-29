# Vollständige Einzelbewertung – 29. November 2026

Ausgangsbasis `e7175d169afd62c094214363602397866f769608`. Nachträge auf `ce3c79ef78d9e4dd36f608ea2b692b0c7022d2f0` sind separat gebunden; frühere Tests wurden nicht auf spätere Quellen umetikettiert.

Jedes der 77 offenen Issues erscheint genau einmal. „Native Abnahme“ beschreibt den geprüften vorhandenen Umfang und ist keine Freigabe der im Issue zusätzlich genannten Restkriterien.

## [#53](https://github.com/maik3531/Magnolie-Organizer/issues/53) – TuxedoOS: Absturzmeldungen und längere Hänger mit Organizer-DEBs 2.0.19/2.0.23

**Einordnung:** Konkrete Diagnose offen

**Aktueller Stand:** Der DEB-/TuxedoOS-Absturz bleibt ein historisch gemeldeter, hardwareabhängiger Befund.

**Patchbewertung:** Kein offener fertiger Quellpatch. Der aktuelle optionale Grafik-Kompatibilitätsweg wird nur bei MAGNOLIE_GRAPHICS_COMPAT aktiviert; keine pauschale Rendererabschaltung.

**Verbleibend:** Symbolisierter physischer GPU-/Abortnachweis und anschließend identischer korrigierter Paketpfad.

**Nächster konkreter Schritt:** Nicht aus dem alten VM-Erfolg einen Hardwarefix ableiten; vorhandene Diagnosegrenze beibehalten.

### Belege

- magnolie-organizer/bin/magnolie-organizer
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/53#issuecomment-5891005232)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#64](https://github.com/maik3531/Magnolie-Organizer/issues/64) – Google-Tasks- und Microsoft/EAS-Aufgabenadapter anbinden – Folge #39

**Einordnung:** Implementierungsrest

**Aktueller Stand:** VTODO-Quellwahl besteht; die aktuelle verwaltete Bridge meldet Google Tasks und EAS-Aufgaben ausdrücklich als unavailable.

**Patchbewertung:** Kein vollständiger Patch für die beiden geforderten Aufgabenadapter vorhanden. Alte VTODO-Zuordnung nicht erneut implementieren.

**Verbleibend:** Provider-eigene, erlaubte Aufgaben-Datenwege, Persistenz, bidirektionale Änderungen und Löschungen; echte Anbieterprüfung.

**Nächster konkreter Schritt:** Als Implementierungsrest führen; vorhandenen VTODO-Teil belassen und nur neue providergebundene Aufgabenpfade entwickeln.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Capabilityprojektion statisch geprüft.
- managed-account-adapter.js und managed-source-folders.js bestanden; sie prüfen keine Google-/EAS-Aufgabendaten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/64)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/api.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/account-bridge/tbsync-managed.mjs)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#75](https://github.com/maik3531/Magnolie-Organizer/issues/75) – Wunsch: Doppelte Erinnerungen anderer Programme optional zugunsten von Magnolie unterdrücken

**Einordnung:** Externe / historische Klärung

**Aktueller Stand:** Die vorhandenen Reminder erzeugen eigene Meldungen und berücksichtigen eigene Gruppenausschlüsse; ein belegter universeller Unterdrückungspfad fremder Reminder liegt nicht vor.

**Patchbewertung:** Kein Quellpatch enthalten; die technische Machbarkeit ist noch Teil des Auftrags.

**Verbleibend:** Unterstützte fremde Quell-/Benachrichtigungsschnittstelle und eindeutige Ereignisidentität zuerst nachweisen; Rücknahme bei Magnolie-Ausfall.

**Nächster konkreter Schritt:** Keine kosmetische Option als Erledigung anbieten. Einen belegten konkreten Provideranschluss auswählen, danach kleinen Patch samt Wiederherstellungstest liefern.

### Tatsächliche Prüfung / Nachweisgrenze

- Thread und native Reminder-Einstiege statisch geprüft.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/75)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ReminderScheduler.cs)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#113](https://github.com/maik3531/Magnolie-Organizer/issues/113) – Nächster Gesamtkandidat: Restpunkte, private Testlieferung und Paketabnahme

**Einordnung:** Gesamtabnahme

**Aktueller Stand:** Leitissue für den Gesamtkandidaten; zahlreiche historische Patchserien sind bereits durch Übernahmen/neuere Übergaben ersetzt.

**Patchbewertung:** 34 direkte Patchdateien des Root-Umfangs syntaktisch gelesen; historische Serien nicht erneut als Gesamtpatch anwenden. Vollständige 77-Issue-Matrix folgt als maßgebliche aktuelle Übergabe.

**Verbleibend:** Endgültige Paket-/Geräteabnahmen sowie konkrete offene Fachumfänge; keine pauschale Releasefreigabe.

**Nächster konkreter Schritt:** Neue enge Test-/Dokumentationspatches verwenden; bestehende fertige Quellstände erhalten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/113#issuecomment-7228548201)
- ARBEITSSTAND.md

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#121](https://github.com/maik3531/Magnolie-Organizer/issues/121) – Nach Gesamtabnahme: macOS- und Android-Organizer auf Funktions- und Darstellungsparität bringen

**Einordnung:** Neuer enger Folgepatch

**Aktueller Stand:** Die Mac-/Tablet-Grundserien sind im aktuellen Quellbaum vorhanden. Der Gesamtauftrag enthält weiterhin echte Integrations- und native Abnahmereste.

**Patchbewertung:** 24 Mac-Originalpatches samt komprimiertem Patch sind gegen ihr Manifest bytegenau geprüft. 9 vollständige Tablet-Kommentarlieferungen mit 8 unterschiedlichen Patchinhalten sind rekonstruierbar und hashgleich. Alter Patchindex ist historische Wiederherstellung, keine erneute Übernahmeliste. Ein zusätzlicher enger Mac-Prüffix ist als d91913d9 vorbereitet. Öffentliche Übernahme: Commit 6a7f13bb890b719cd7a5e63f1ef0364bbf49f9a0 beziehungsweise 01-macos-occurrence-oracle.patch; d91913d9 bezeichnet ausschließlich den ursprünglichen identischen Prüffix auf der Testbasis.

**Verbleibend:** 40/40 vertrauenswürdige Touchwechsel, physische IME/TalkBack/Stifteingabe, Mac-Picker/TCC/Provider/Geräte sowie die separaten funktionalen Restissues und Produktionssignierung bleiben offen. Die inzwischen belegte API-35-Storage-, Druck- und Rechteentzugsmatrix nicht erneut als fehlend führen.

**Nächster konkreter Schritt:** Nur den neuen Prüffolgepatch übernehmen; historische Gesamtserien nicht erneut anwenden. Für echte Restarbeiten jeweils das fachliche Einzelissue verwenden. Den veröffentlichten Commit 6a7f13bb beziehungsweise 01-macos-occurrence-oracle.patch nur einmal übernehmen.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Tablet-Projektion und --check erfolgreich.
- 195 Tablet-Webprüfungen und 46 Systemimport-/Anhangsprüfungen bestanden.
- Mac-Basislauf: 34/35 Hostgruppen bestanden; konkrete veraltete Erwartung im Ausnahmeidentitätstest reproduziert.
- Neuer enger Prüffix: gezielte Hostgruppe einschließlich 29 Mac-UI-Prüfungen sowie vollständige Mac-Suite 35/35 auf e7175d1 plus d91913d9 bestanden.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/tests/test_host.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/macos-issue-publication-2026-11-26/manifest.json)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7209209612)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7234950643)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7243357820)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#128](https://github.com/maik3531/Magnolie-Organizer/issues/128) – Notes: automatischen Abgleich auf freigegebene aktive Transporte erweitern

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Acht verlinkte ältere Einzelpatches sind durch aktuelle Produktlösungen ersetzt; die laufende Voll-/Import- und Verbindungsautomatik bleibt ein eigenständiger, noch nicht freigegebener Rest.

**Patchbewertung:** Alle acht Artefakte erneut geladen, gehasht und mit git apply --numstat/--check/-R geprüft. Keines ist auf der heutigen Basis direkt einzuspielen. linux-128-grouped-attachment-manifest.patch ist darüber hinaus syntaktisch beschädigt (Hunk vor Zeile 22); sein exakter Gitblob e61bd39a… ist belegt. Die gültige Lösung steht bereits in 6e2550d1, ergänzt in fbce472e. Ersatzzuordnung aller acht Patches steht in review-notes-patches.json.

**Verbleibend:** Codex arbeitet am vollständigen Voll-/Import-Vertrag einschließlich leerem Lauf, Rückantwort/Report, ursprünglichem Writer und Linux-GUI-/Daemon-Broker; installierte Paare und Funk bleiben offen. Im Thread privat gesicherte neuere Commits sind nicht ohne Nachweis Teil des öffentlichen e7175d1.

**Nächster konkreter Schritt:** Alte acht Patchdateien als überholt kennzeichnen und nicht erneut reparieren/einspielen. Aktuellen Codex-Owner weiterarbeiten lassen; nächsten Übergabestand mit dessen genauem öffentlichen Quellstand und Prüfgrenzen abgleichen.

### Tatsächliche Prüfung / Nachweisgrenze

- NEU: 37/37 Python-Produkt-/Store-Regressionen auf e7175d1 bestanden: Anhangsmanifest, atomarer Initiallauf bei INSERT-Fehler, Actor-Postfachfortschritt. Python 3.12.14, pytest 9.2.0; Netzwerk/Gegenstellen im Harness kontrolliert.
- Notes-/Windows-Ersatzpfade im aktuellen Quellstand bestätigt; deren zitierte 134/139 Release-JVM- und native Windows-Gruppen sind historische Codex-Belege, kein neuer Lauf dieses Audits.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_telefon.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_personal_attachment_manifest.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_personal_sync.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_telefon_outbox_actor_fairness.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/TelefonWerk.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/TelefonDatenbank.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/BridgeDispatcher.Sync.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235367704)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235390657)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235444303)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235493381)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235531591)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235555516)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7235705633)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7244280576)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/128#issuecomment-7252915289)

**Bearbeitungskoordination:** Aktiv: letzter sichtbarer Bearbeitungsvermerk 29.11.2026 08:06:28 UTC, Ergebnis 08:08:47 UTC (7252915289); lokale Linux-Originalbestätigung privat e5b26e20. Keine parallele Implementierung vorgenommen.

## [#146](https://github.com/maik3531/Magnolie-Organizer/issues/146) – Eigenprofil: automatische Quelle, bestätigte Eigenidentität und optionale medizinische Angaben vervollständigen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Separate Eigenprofilkarte und öffentliche Android-Profilabfragen sind implementiert. Medizinische MIME-Namen sind ausdrücklich nur Metadaten; Windows-Geburtstagsansprache bleibt generisch.

**Patchbewertung:** Die historischen Karten-/Profilreaderfixes sind im aktuellen Quellstand vorhanden; keine neue vollständige Lieferung für automatische blockierte Samsung-Quelle oder persönliche Geburtstagsidentität.

**Verbleibend:** Öffentlich zugängliche OEM-Quelle; bestätigte quellenübergreifende Eigenidentität; persönliche Geburtstagsmeldung; separat optionale medizinische Felder.

**Nächster konkreter Schritt:** Erledigte Profil-UI nicht nachbauen. OEM-Zugriffsblocker und noch implementierbare Eigenidentität getrennt abarbeiten; kein VCF-Ersatz gegen Nutzerwunsch.

### Tatsächliche Prüfung / Nachweisgrenze

- Reader-Guards IS_USER_PROFILE sowie capability-only-Kommentar und AnniversaryNotice statisch abgeglichen.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/146)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ReminderScheduler.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/ContactReadAndroid.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/146#issuecomment-6133017029)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/146#issuecomment-6132227146)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#153](https://github.com/maik3531/Magnolie-Organizer/issues/153) – KDE Connect: Ferneingabe, Präsentationsmodus und konfigurierte Befehle abschließen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Maus-/Tastaturempfang und Besitz-/Widerrufslogik vorhanden. Presenter-Paketkonstante/Parser ist kein produktiver Paketdispatch; Runcommand-Laden/ID-Auslösen fehlt weiter.

**Patchbewertung:** Kein vollständiger übernehmbarer Implementierungspatch im offenen Thread. Der aktuelle Quellenbestand bestätigt getrennte bereits vorhandene Ferneingabe und noch offene Presenter-/Befehlsaktionen.

**Verbleibend:** Konfigurierte KDE-Befehls-IDs, Presenter-Capability/Dispatch, Lebenszyklus und GUI/Handbuch ergänzen; vorhandene Linux/Wayland/Windows-Systemrechte und isolierte Eingabeziele nativ prüfen.

**Nächster konkreter Schritt:** Ferneingabe nicht erneut bauen. Presenter und Runcommand als zwei eng abgegrenzte noch fehlende Anschlüsse behandeln; kein universeller Shellersatz.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuellen Linux-Identity-/Dispatchpfad und Windows-KdeInputState gelesen: Digitizer/Input vorhanden, Presenter-Konstante allein kein aktiver Anschluss. Kein neuer nativer Eingabetest.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_kdeconnect.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_hintergrund.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/KdeInputState.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/153#issuecomment-6114310038)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#156](https://github.com/maik3531/Magnolie-Organizer/issues/156) – Native Online-Konten: Providerfähigkeiten und Google-Rückabgleich tatsächlich prüfen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** EDS-SourceRegistry und echte EDS/Akonadi-Schreibfunktionen sind vorhanden; historische positive Adapterläufe sind nicht automatisch der ursprüngliche Google-Fall.

**Patchbewertung:** Kein zusätzlich anzuwendender Patch und kein neuer bestätigter Adapterfehler im Issue.

**Verbleibend:** Konkrete installierte Anbieterquellen, Rechte, Save/Sync/Provider-Rücklesen; ursprünglicher Google-Rücksyncbericht bleibt unbestätigt.

**Nächster konkreter Schritt:** Vorhandene Providerimplementierung weiterverwenden und ausschließlich konkrete native Matrixreste nachweisen; nur bei reproduziertem neuen Fehler patchen.

### Tatsächliche Prüfung / Nachweisgrenze

- SourceRegistry.new_sync, eds_event_anlegen und eds_event_aendern statisch bestätigt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/156)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#161](https://github.com/maik3531/Magnolie-Organizer/issues/161) – Schulferien: keine täglichen Erinnerungen, optional einmal pro Zeitraum

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Native Feiertagsobjekte sind getrennt von Terminen; der Reminder-Terminscope besitzt noch keinen durchgehenden quellengebundenen Ferienzeitraumvertrag.

**Patchbewertung:** Kein Patch im Issue. Die Kalenderanzeige allein erfüllt weder optionale Einmalmeldung noch Quellenbindung importierter Ferien.

**Verbleibend:** Default ohne Ferienerinnerung und optionale exakt einmalige Zeitraumbenachrichtigung für tatsächlich bestätigte Ferienquellen, auch nach Restart.

**Nächster konkreter Schritt:** Kleine gemeinsame Quellen-/Zeitraumdefinition vor Scheduleränderung festlegen. Keine Ferienerkennung allein über Titeltext oder das Abschalten normaler Termine.

### Tatsächliche Prüfung / Nachweisgrenze

- erinnerungsdaten_auswaehlen und faellige_erinnerungen sowie Windows-Reminder statisch gelesen.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/161)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ReminderScheduler.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#168](https://github.com/maik3531/Magnolie-Organizer/issues/168) – KDE-Kopplung: Zeichenblatt bei erster und erneuter Kopplung automatisch bereitstellen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Organizer annonciert Digitizer-Session/Event bereits. Der gemeldete Unterschied erster/erneuter Kopplung zwischen Windows und Linux ist noch nicht nativ eingegrenzt.

**Patchbewertung:** Kein neuer konkreter Patch im Thread. Vor einem Fix tatsächliche Linux-Identity/Plugin-Initialisierung mit Windows vergleichen; der historische Android-Default erklärt den späteren Nutzervergleich nicht vollständig.

**Verbleibend:** Erstkopplung/Wiederkopplung auf den konkret verwendeten KDE-Connect-Versionen mit unveränderten persönlichen Paarungen prüfen; tatsächlichen Linux-/Windows-Unterschied belegen.

**Nächster konkreter Schritt:** Zuerst Identity-/Capability-Nachweis am bestehenden Testpaar; keine erfundene Fernaktivierung des Android-Plugins und kein pauschaler Desktopfix ohne Reproduktion.

### Tatsächliche Prüfung / Nachweisgrenze

- Quellprüfung: Linux-Identity enthält DIGITIZER_SESSION und DIGITIZER_EVENT, eingehender Dispatch und aktuelle Verbindungs-/Berechtigungsprüfung existieren. Keine frische Geräte-/Kopplungsprobe.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_kdeconnect.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/KdeInputState.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/168#issuecomment-6145370122)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/168#issuecomment-6461548726)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#192](https://github.com/maik3531/Magnolie-Organizer/issues/192) – MCP: verbleibende Telefon-/KDE-Kommunikation, Empfangsvorgaben und Geräteaktionen anbinden

**Einordnung:** Neuer enger Folgepatch

**Aktueller Stand:** Call-Tools sind bereits vorhanden. Zusätzlich sind Kommunikationspräferenzen lesbar und die lokale SMS-Anzeigedauer änderbar; die alte Coverage-Übersicht grenzt dies noch unvollständig ab.

**Patchbewertung:** Alter Patch 02-192-correct-mcp-coverage.patch ist bereits in a7853a28 übernommen und gegen e7175d1 nicht erneut anwendbar. Neuer enger Dokumentationspatch 192-194-mcp-coverage-current.patch stellt die zwei bereits vorhandenen Präferenztools dar und präzisiert die weiterhin offenen Änderungen.

**Verbleibend:** Routingänderungen und übrige Benachrichtigungsvorgaben, SMS-Senden/Verlauf/Planung sowie noch nicht angeschlossene KDE-Aktionen bleiben Implementierungsreste; reale Geräteabnahme getrennt.

**Nächster konkreter Schritt:** Nur den neuen 3.587-Byte-Dokumentationspatch verwenden; alte Call-Korrektur nicht erneut anwenden. Bereits existierende Read-/SMS-Dauer-Tools nicht noch einmal implementieren.

### Tatsächliche Prüfung / Nachweisgrenze

- NEU: Dokumentationsdiff whitespace-fehlerfrei und auf e7175d1 mit git apply --check anwendbar. Toolnamen und Semantik gegen beide tatsächlichen Kataloge und den aktuellen MCP-Vertrag geprüft.
- Patch verändert keinen produktiven Handler; keine neue native Telefon-/SMS-Abnahme behauptet.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/mcp-coverage.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/mcp.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/192#issuecomment-7228326297)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/192#issuecomment-7233982667)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#194](https://github.com/maik3531/Magnolie-Organizer/issues/194) – MCP: verbleibende Produktwerkzeuge und Einstellungen verbinden – Rest #170

**Einordnung:** Neuer enger Folgepatch

**Aktueller Stand:** Der lesende native Medienstatus ist seit 6ebaaaed verbunden; übrige Utilities und echte Kontakt-/Profil-/Medientransfers bleiben gesondert.

**Patchbewertung:** Kein alter direkter Patch in diesem Thread. Derselbe neue Dokumentationspatch wie #192 ergänzt organizer_phone_media_status_read und seine echten Grenzen in der Coverage-Liste.

**Verbleibend:** Kontaktduplikat-Assistent, Wetter-/Medikamentensuche, Diagnostikvorgaben, Thunderbird-Setup und übrige Support-/Transferaktionen pro tatsächlichem Handler weiter abgleichen.

**Nächster konkreter Schritt:** Neuen gemeinsamen Dokumentationspatch nur einmal übernehmen. Read-only-Medienstatus nicht als fertig implementierten Transfer oder native Gerätefreigabe behandeln.

### Tatsächliche Prüfung / Nachweisgrenze

- NEU: Drei dokumentierte Toolnamen jeweils im Vertrag und in beiden Desktopkatalogen vorhanden; Inhalte gegen tatsächliche Projektionen geprüft. Patchanwendung und Whitespace geprüft.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/mcp-coverage.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/mcp.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/194#issuecomment-6928754174)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#242](https://github.com/maik3531/Magnolie-Organizer/issues/242) – Korrekturkandidat: verbleibende persönliche Live- und Finalpaketnachweise – Rest implementierter Fixes

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Implementierte ältere Kontakt-/KDE-/Konto-/Medienkorrekturen sind vorhanden; Issue verfolgt ausdrücklich finale persönliche Livepfade.

**Patchbewertung:** Kein eigenständiger noch einzuspielender Patch im offenen Issue.

**Verbleibend:** Identische finale Paket-/APK-Bytes mit den benannten Konten/Geräten und Quellen passend prüfen.

**Nächster konkreter Schritt:** Bestehende Fachprüfungen wiederverwenden; kein erneuter Sammelfix.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/242)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#243](https://github.com/maik3531/Magnolie-Organizer/issues/243) – OR6: verbleibende Overrides, Metadaten und Originalkontexte – Rest #222

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Direkte OR6-Reader enthalten verifizierte Kalender-Slots, Inhaltsausnahmen und sichere Blockierung unbekannter Meeting-/Busy-Felder.

**Patchbewertung:** Kein neuer vollständiger Patch für noch unbekannte Formate; Ausgangsliste nennt verschobene Vorkommen noch allgemein, spätere Kommentare und aktueller Code belegen den engen #614/#616-Teil bereits.

**Verbleibend:** Unabhängige synthetische Sollbelege zu verbleibenden Meeting-/Container-/Metadatenvarianten, Anhängen und Formatierung.

**Nächster konkreter Schritt:** Nicht erneut bekannte verschobene Slots reparieren; genau die zurückgehaltenen unbekannten Felder separat belegen. #611/#615-Guards erhalten.

### Tatsächliche Prüfung / Nachweisgrenze

- 11/11 OR6-Ausnahmeprüfungen auf aktueller Basis bestanden.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/243)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_or6.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_or6_appointment_overrides.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/243#issuecomment-6867933825)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#245](https://github.com/maik3531/Magnolie-Organizer/issues/245) – Bildschirm: Spiegelung und echten Zweitmonitor auf Telefon oder Tablet ergänzen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Handybild-Viewer, getrennte Screenkanäle und private Desktop-Sendebausteine vorhanden. Der zusätzliche KWin-Ausgang besitzt vorbereitete Bindungs-/Entfernungsprüfer, aber keinen allgemein abgenommenen Produktanschluss.

**Patchbewertung:** Keine direkte .patch-Datei im Thread. Historische private Paket-/Folgequellen sind keine automatische Anwendungsempfehlung auf den aktuellen Hauptstand; die jüngste Sessiondiagnose bleibt als offene konkrete Ursache erhalten.

**Verbleibend:** Installerpaar selbst bedienen, desktop_session-Ursache bestimmen; tatsächliche Portalroute, neuer Monitor und Entfernung der ursprünglichen Registry-Instanz nachweisen.

**Nächster konkreter Schritt:** Vorhandene Quellenbausteine weiterverwenden; virtuelle Monitorfreigabe nicht aus Socket/Name/Geometrie ableiten. Codex muss zuerst präzisen privaten Paket-/Quellenstand übernehmen, nicht die ganze Historie rückportieren.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Witness-/Admission-Quellen und Vertrag geprüft. Historischer Debian-/Android-Updatebeleg bleibt getrennt; kein neuer Screenshot-, Lock-, Portal- oder Fensterbewegungsnachweis.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_desktop_screen_output.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_desktop_screen_admission.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/desktop-screen-send-v1.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/245#issuecomment-7122935650)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/245#issuecomment-7209239429)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/245#issuecomment-7216893749)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#258](https://github.com/maik3531/Magnolie-Organizer/issues/258) – Zeitzonenmanagement: IANA/iCalendar-konforme Technik mit einfacher seniorengerechter Oberfläche

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Normative Zeitzonen und SaveACK→native CAS→SaveACK existieren. Die Managementoberfläche bietet weiterhin mehrere technische Bereiche/Quellen; die geforderte einfachere Normalansicht ist ein UX-Rest.

**Patchbewertung:** Kein separater Übernahmepatch; bestehende Zeittechnik nicht nochmals ersetzen.

**Verbleibend:** Einfache automatische Normalansicht, standardmäßig geschlossene Sonderregeln, 20 Sprachfassungen und native Bedienprüfung.

**Nächster konkreter Schritt:** UX-Patch auf aktueller Quelle aufsetzen und bestehende TZID-/Instant-/CAS-Regeln erhalten.

### Tatsächliche Prüfung / Nachweisgrenze

- time-zone-settings.js: 12/12 Fälle beider Desktopquellen bestanden (MCP, Savefehler, Quellenwechsel, GUI, fehlerhafte/verzögerte Statusabfrage).

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/258)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/port-adapters/timezones/README.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/time-zone-settings.js)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#269](https://github.com/maik3531/Magnolie-Organizer/issues/269) – Telefondateisystem als benanntes Netzlaufwerk mit korrekten Speicherwerten darstellen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Linux mountet weiterhin SSHFS in einem eigenen Ordner. Windows verwendet bereits volname und verifiziert das Volume-Label; ein korrekt benanntes Sidebar-Laufwerk und belegte Telefonkapazität folgen daraus nicht.

**Patchbewertung:** Kein übernehmbarer Komplettpatch. Aktuelle Quellen zeigen eine teilweise vorhandene Windows-Labelbasis, aber keinen abgeschlossenen plattformübergreifenden Kapazitäts-/Dateimanageranschluss.

**Verbleibend:** Telefonname/Modelllabel, GVfs/Nemo/Explorer-Eintrag und echte statt SSHFS-Ersatz-Kapazität nativ zuordnen.

**Nächster konkreter Schritt:** Windows-Labelmechanik erhalten; echte Kapazität zuerst vom Android/SFTP-Protokoll ableiten. Ohne gültigen Wert unbekannt anzeigen statt 1000-GiB-Ersatz als Telefonbelegung ausgeben.

### Tatsächliche Prüfung / Nachweisgrenze

- Quellprüfung der Linux-SSHFS-Argumente und Windows-GetVolumeInformation/volname. Keine neue native Mountprobe, keine persönlichen SSH- oder Dateidaten geöffnet.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_kde_filesystem.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/KdeFilesystem.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/269#issuecomment-6470412890)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/269#issuecomment-6570825986)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#272](https://github.com/maik3531/Magnolie-Organizer/issues/272) – Internetkonten: integrierte Konto-Erweiterungen zusammen mit der Laufzeit automatisch aktualisieren

**Einordnung:** Implementierungsrest

**Aktueller Stand:** EnsureAvailableAsync verwendet eine schon passende Laufzeit sofort und bereitet nur bei fehlender Kompatibilität einen Ersatz vor; Paket-PrepareProfile ist kein periodisches Update eines gemeinsamen Sets.

**Patchbewertung:** Kein vollständiger automatischer Laufzeit-/Provider-Updatepatch im Issue.

**Verbleibend:** Regelmäßiger zusammenpassender Laufzeit-/integrierter Provider-Updatepfad mit Offline-/Rollback-/Readinessnachweis.

**Nächster konkreter Schritt:** Vorhandene Resolver- und Staginglogik erweitern; nicht rohe Upstream-XPIs über die Magnolie-Adapter kopieren.

### Tatsächliche Prüfung / Nachweisgrenze

- Existing()-Frühreturn, worker/retry und Providerkompatibilitätsbindung statisch geprüft.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/272)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ManagedAccountRuntimeUpdater.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ManagedAccountRuntimeResolver.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ManagedInternetAccounts.cs)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#273](https://github.com/maik3531/Magnolie-Organizer/issues/273) – Thunderbird-Quellen beim Import wahlweise dauerhaft synchronisieren

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Die Thunderbird-Bridge exportiert stabil gebundene DAV-Quellen; der Kontaktassistent führt Thunderbird weiterhin unter einmaligem Import, permanente Quellen gesondert.

**Patchbewertung:** Kein vollständiger Patch für die verlangte Wahl im Thunderbird-Importdialog vorhanden.

**Verbleibend:** Bewusste Import-/Synchronisieren-Wahl mit Persistenz erst nach erfolgreicher Vorschau/SaveACK und vorhandenem Quellvertrag.

**Nächster konkreter Schritt:** Bestehende Bridge/DAV-Engine wiederverwenden; den fehlenden Dialog-/Bindungsschritt ergänzen und stale/read-only/Abbruch prüfen.

### Tatsächliche Prüfung / Nachweisgrenze

- Quelle sources() und Kontaktassistent zeigeStart/zeigeAdressbuecher statisch geprüft.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/273)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/api.js)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#275](https://github.com/maik3531/Magnolie-Organizer/issues/275) – Internetkonten: Offlinebetrieb, erforderliche Anmeldung und Providerfehler einheitlich führen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Silentstart und credentialfreie Statusprojektion vorhanden; ein vollständiger normierter Offline/Auth/Provider-Statusvertrag fehlt in der öffentlichen Projektion weiterhin.

**Patchbewertung:** Historischen Warmstartfix nicht nochmals entwickeln. Kein vollständiger Folgepatch für den noch offenen einheitlichen Kontenablauf.

**Verbleibend:** Offline/DNS/Timeout von erforderlicher Anmeldung unterscheiden; echte Teilproviderbereitstellung/Abbruch/Wiederverbindung/Readback.

**Nächster konkreter Schritt:** Nur den verbleibenden Zustandsvertrag weiterentwickeln; erfolgreiche Helferbereitschaft und vorhandenes Teilkonto nicht als komplette Datenbereitstellung behandeln.

### Tatsächliche Prüfung / Nachweisgrenze

- managed-account-adapter.js bestanden: Caller-Scope, provider-eigene Anmeldung und credentialfreier Status.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/275)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ManagedInternetAccounts.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/background.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/api.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/275#issuecomment-6499051270)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/275#issuecomment-6541946900)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#276](https://github.com/maik3531/Magnolie-Organizer/issues/276) – Telefonkontakte: allgemeine Schreibfreigabe und automatischer bidirektionaler Providerabgleich

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Aktueller Code enthält bereits automatisches Schreiben von Telefon- und E-Mail-Werten (Protokoll v19), Gruppenpfade sowie Hintergrundrücklesen. SaveACK, Prepare/Apply, Owner und echter Report werden geprüft.

**Patchbewertung:** Der alte Kommentar „noch kein Transport-/GUI-Aufrufer“ ist überholt. ContactValueWrite.FIELDS begrenzt v19 ausdrücklich auf telefone/emailEintraege; vollständiger beliebiger Kontaktwrite ist damit nicht erledigt.

**Verbleibend:** Weitere Kontaktfelder/Fotos, allgemeine quellübergreifende Abgleichkoordination und native Provider-/Fallbackabnahme.

**Nächster konkreter Schritt:** v19-Pfad und Gruppenfixes übernehmen als bestehenden Stand; nur Restfelder/Quellenkoordination ergänzen. Unbekannte Basis oder fehlende Schreibfähigkeit nicht freigeben.

### Tatsächliche Prüfung / Nachweisgrenze

- contact-value-write.js auf beiden aktuellen Desktopquellen bestanden: Metadaten, Rücklesen, 11 Automatikvarianten, 16 Transport-/Reportvarianten je Root sowie Eingabe- und Capability-Negative. Keine echte Android-Providerabnahme.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/276)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/ContactValueWrite.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/ContactValueWriteAndroid.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/contact-value-write.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/276#issuecomment-6515264816)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/276#issuecomment-6523656016)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#278](https://github.com/maik3531/Magnolie-Organizer/issues/278) – Windows: nativer Sync-Commit bestätigt gespeicherten erfolgreichen Providerabgleich nicht

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** ContainsSavedResult normalisiert den genau gebundenen eigenen Fortschrittsmarker; Inhalts-/Quell-/Epoch- und dauerhafte Nachweisprüfungen sind weiterhin vorhanden.

**Patchbewertung:** Quellfix a8fce8fa und sieben negative Regressionen sind vorhanden; kein neuer Quellpatch erforderlich.

**Verbleibend:** Neuer tatsächlich installierter GUI-Produktlauf mit native_commit_confirmed=true und identifizierten Paketbytes.

**Nächster konkreter Schritt:** Keinen erneuten Markerfix oder Journalreset ansetzen. Paketgebundene End-to-End-Bestätigung protokollieren.

### Tatsächliche Prüfung / Nachweisgrenze

- Quellprüfung von ContainsSavedResult und allen sieben negativen Varianten; keine neue C#-Ausführung in dieser Linux-Umgebung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/278)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ContactSyncModels.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/SyncCommitProjectionTests.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/278#issuecomment-6541809090)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#290](https://github.com/maik3531/Magnolie-Organizer/issues/290) – EDS: Provider-Schreibbeleg und historischen Cache-Auslöser nachverfolgen – Rest #285

**Einordnung:** Externe / historische Klärung

**Aktueller Stand:** Wiederherstellung und Prävention sind laut Thread erledigt; aus dem alten Cachezustand lässt sich der exakte historische Aufruf nicht ableiten.

**Patchbewertung:** Kein ausstehender reproduzierter Quellfehler/Quellpatch in diesem Nachweisissue.

**Verbleibend:** Legitim beauftragter tatsächlicher Providerwrite mit Rücklesequittung sowie erreichbare historische Verursachernachweise.

**Nächster konkreter Schritt:** Als Nachweisrest führen. Keine Blindwrites, Konten-/Quellen-/Cache-Resets oder neue historische Ursachenzuschreibung.

### Tatsächliche Prüfung / Nachweisgrenze

- Vollständigen Restauftrag und historische Belege gelesen; keine privaten Original-/Kontodaten berührt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/290)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/290#issuecomment-6861501441)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/290#issuecomment-6549838106)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#292](https://github.com/maik3531/Magnolie-Organizer/issues/292) – Microsoft-Internetkonten: tatsächliche Kontakt-/Kalenderdatenpipeline abschließen – Rest #29

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Verwalteter EAS-Ordnervertrag/prepare-enable-inspect vorhanden; der generische Quellenexport akzeptiert weiterhin CardDAV/CalDAV und belegt keinen vollständigen EAS-Datenabgleich.

**Patchbewertung:** Kein vollständiger Kontakt-/Kalenderdatenpipelinepatch im Issue. Ordnerauswahl und provider_sync_confirmed=false sind ausdrücklich von Datenabnahme getrennt.

**Verbleibend:** Echte Outlook/M365-Lese-/Schreibpipeline, Quellen-/Ordnerbindung, vollständiger Rücklauf, Offline/Rechte und Plattformbelege.

**Nächster konkreter Schritt:** Bestehenden Ordnervertrag verwenden; Kontoanzeige nicht erneut implementieren oder als Datensync ausgeben. Keine eigene OAuth-App/Fremdtoken als Abkürzung.

### Tatsächliche Prüfung / Nachweisgrenze

- managed-source-folders.js bestanden: stabile Quelle, prepare/enable/inspect, Einmal-Ticket/TTL, verlorener Rücklauf und kein falscher Provider-Sync-Beleg.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/292)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/api.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/background.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/ManagedEasSourceFolderTests.cs)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#294](https://github.com/maik3531/Magnolie-Organizer/issues/294) – Windows: Readonly-Kalenderfix paketgebunden übernehmen und echten Feiertagsfeed prüfen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Bridge sources() übernimmt Readonly-CalDAV weiterhin mit readOnly=true; Aufgabenfähigkeit bleibt auf beschreibbare Quellen begrenzt. Nutzer hat später die allgemeine Kalenderanzeige bestätigt.

**Patchbewertung:** Quellfix ist vorhanden. Alter Satz „noch nicht persönlich installiert“ ist durch spätere Anzeigeprobe teilweise überholt; spezieller Live-Readonly-/Save-/Readbackrest bleibt.

**Verbleibend:** Exakte korrigierte Paketbytes sowie ausgewählter echter Feiertagsfeed, dauerhafter Save/Readback und sichtbare Kalenderwoche.

**Nächster konkreter Schritt:** Kein zusätzlicher Readonly-Quellpatch. Anzeigeprobe als Teilbeleg erhalten und nur verbleibenden Live-Feed-/Paketnachweis ergänzen.

### Tatsächliche Prüfung / Nachweisgrenze

- Readonlyprojektion und erhaltene Quellenauswahl statisch geprüft.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/294)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/thunderbird/api.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/294#issuecomment-6571272814)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#295](https://github.com/maik3531/Magnolie-Organizer/issues/295) – Diagnose: ungeklärte persönliche Datenprüfsummenänderung während isolierter Windows-Probe

**Einordnung:** Konkrete Diagnose offen

**Aktueller Stand:** Historische persönliche Hashänderung ist kausal nicht abschließend rekonstruiert. Zufällige Peer-Cipherbytes sind von authentifiziertem Inhalt getrennt.

**Patchbewertung:** Lesender Fingerprint-/Diagnoseweg bereits dokumentiert; keine neue Patchdatei zu übernehmen.

**Verbleibend:** Vorhandene private Belege rein lesend korrelieren; keine persönliche Wiederholungsmutation.

**Nächster konkreter Schritt:** Keine Datenreparatur ohne belegte Ursache; Befund mit Nachweisgrenze offen halten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/295#issuecomment-6572427765)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#302](https://github.com/maik3531/Magnolie-Organizer/issues/302) – Notes/Organizer: geschützter Restore ohne Papierkorb, historische Zielrechte und physische Gesamtabnahme – Rest #300

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Große Teile der nativen Review-/Prepare-/Save-/Receipt-Kette sind vorhanden. Produktive historische GUI-Schreibanbindung/IPC-Handoff und physische Mixed-Gesamtabnahme sind nicht vollständig.

**Patchbewertung:** Keine direkte Patchdatei im Thread. Frühere Source-Meilensteine sind schon Codebasis, kein Paket aus 33 alten Kommentaren zum erneuten Einspielen. Restore ohne nachgewiesene Quelle bleibt ausdrücklich gesperrt.

**Verbleibend:** Geschützter Restore ohne Papierkorb, historische Zielautorität, ActualSave/Confirm und vollständiger GUI-/Daemon-Handoff, vertiefte Fault-/Kapazitätsfälle und echtes gekoppeltes Telefon.

**Nächster konkreter Schritt:** An der ausdrücklich letzten Prepare-/Writergrenze weiterarbeiten; keine Readiness-/Markerfreigabe allein aus vorhandenen Helpertests, keine wiederholten Initialmutationen.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Quellprüfung bestätigt restore_unavailable und die private historische Writer-/Prepare-Grenze. Keine neue Mixed-/Geräteabnahme.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_personal_actor_restore_source.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_personal_actor_store.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_personal_actor_writer.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/302#issuecomment-6567071919)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/302#issuecomment-6567344558)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/302#issuecomment-6569846243)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#306](https://github.com/maik3531/Magnolie-Organizer/issues/306) – Notes-Zeitübersicht: native GUI- und physische Sync-Abnahme nach #304

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Zeitübersicht, Start-/Pausenmodell und UI-Aktionszeile sind implementiert; offene Aufgabe ist native Notes-/Sync-Abnahme.

**Patchbewertung:** Keine noch anzuwendende Patchdatei im Thread. Die angegebenen #304/#307/#308-Quelländerungen nicht als offene Implementierung erneut bauen.

**Verbleibend:** Echte kleine Anzeige/große Schrift, 12h/24h/Zeitzone, Pause/Neustart und physischer verschlüsselter Rundlauf bei fehlender/explizit falscher Zeitfreigabe.

**Nächster konkreter Schritt:** In konkrete Paketabnahmematrix einordnen; keine Ersatzpatches für bereits implementierte Anzeige schreiben.

### Tatsächliche Prüfung / Nachweisgrenze

- UI-/Testquellen gegen aktuellen Checkout vorhanden und gelesen. Die im Issue genannten Compose-/Robolectric-Erfolge werden als historische Hostbelege erhalten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/Zeit.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/ZeiteintragAktionen.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/test/java/io/gitlab/maik3531/magnolienotes/ui/ZeiteintragAktionenUiTest.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/306#issuecomment-6565015330)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/306#issuecomment-6565123252)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#322](https://github.com/maik3531/Magnolie-Organizer/issues/322) – Notes-Monatsdruck: physische WLAN-Drucker- und Handyabnahme nach #320

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Monatsdruck und Druckererkennung sind umgesetzt. Offener Rest ist der echte WLAN-Drucker-/Handynachweis.

**Patchbewertung:** Kein fehlender Quellpatch im Thread. Historischen erfolgreichen Bau nicht mit aktueller Hardwareabnahme verwechseln.

**Verbleibend:** Druckersichtbarkeit bei Erreichbarkeit/Verlust, ausgewählter Monat/Name/Tage, Immer-anzeigen/PDF und schmale Bedienung am identifizierten Kandidaten.

**Nächster konkreter Schritt:** Als Hardwareabnahme behandeln; kein erneuter Druckimplementierungspatch erforderlich.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle UI-/Testquellen vorhanden. Keine neue physische IPP/IPPS-Probe und kein Druckauftrag.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/ZeitMonatsDruck.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/DruckerSuche.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/test/java/io/gitlab/maik3531/magnolienotes/ui/ZeitMonatsDruckUiTest.kt)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#326](https://github.com/maik3531/Magnolie-Organizer/issues/326) – Windows-native Abnahme: GUI-Läufe unter eigenem eingeschränktem Testkonto von persönlicher Laufzeit trennen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Quellseitige Testprofilabgrenzung ist dokumentiert; eigene eingeschränkte native Windows-GUI-Sitzung bleibt das Abnahmeziel.

**Patchbewertung:** Kein fehlender Produktpatch aus dem alten Testprofilbefund. Synthetischer Datenroot ersetzt keinen getrennten OS-Benutzer.

**Verbleibend:** GUI/Installed/Portable-Prüfungen im dafür vorgesehenen Konto mit tatsächlicher Zugriffstrennung und Cleanup.

**Nächster konkreter Schritt:** Mit #295/#113 abstimmen; vorhandene Isolationskorrektur nicht neu entwickeln.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/326#issuecomment-6861501477)
- magnolie-organizer-windows/tests/ManagedInternetAccountsTests.cs

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#330](https://github.com/maik3531/Magnolie-Organizer/issues/330) – Datei-/Foto-/Videosynchronisation: Aktivierung, native Integration und Gesamtabnahme

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Der im konsolidierten Body noch genannte Windows-!shared-Fallback ist bereits korrigiert. Manuelle Foto-/MP4-Wiederaufnahme und gemischter Windows-WLAN-Lauf sind in der aktuellen Quelle wesentlich weiter als der Body beschreibt.

**Patchbewertung:** Keine direkte Patchdatei im Thread. Als Übergabekorrektur konkrete aktuelle Funktionen und die tatsächlich noch fehlenden Recovery-/Originalrückwege herausheben; alte private Zwischenstände nicht erneut einspielen.

**Verbleibend:** Dauerhafter Buchzeuge für Windows-Abschluss nach Readback/Neustart, automatische bzw. gemischte Wiederaufnahme, sichere Änderung vorhandener Android-Originale, Löschbelege und installierte Paketpaare.

**Nächster konkreter Schritt:** Den !shared-Fallback aus dem offenen Programmierauftrag entfernen, da heutiger Code shared&&master.checked prüft. Geprüften Mischstart erhalten; nur die konkret verbliebenen Recovery- und Providergrenzen bearbeiten.

### Tatsächliche Prüfung / Nachweisgrenze

- NEU: 6/6 Windows-JSDOM-Wartefälle bestanden (kein Legacy-Edit, Wiederherstellung, Quellenwechsel während SaveACK, Stop erreichbar).
- NEU: bestehende vollständige Windows phone-media-ui.js-Suite bestanden. Kein nativer Windows-/Notes-Lauf in diesem Audit.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/app/web/phone-media.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/phone-media-wait-ui.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/DeviceFileUiCoordinator.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7234842183)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7241427908)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7242988889)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7244973275)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7246765521)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/330#issuecomment-7246930176)

**Bearbeitungskoordination:** Jüngste Arbeitsserie Codex bis Ergebnis 28.11.2026 22:42:58 UTC abgeschlossen; Kommentar 7246930176 belegt main-Übernahme. Vor Folgearbeit erneut aktuelle Reservierung abfragen.

## [#336](https://github.com/maik3531/Magnolie-Organizer/issues/336) – Animationen im Fotobereich belassen und optionalen Unterordner Animationen unterstützen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** GIF gehört bildseitig; geschützte lokale Umzugsbausteine existieren. Der schon bekannte Verlust des Buchzeugen nach selbst bytegleichem Save blockiert weiterhin den späteren Vergleich.

**Patchbewertung:** Keine neue Patchdatei offen. Die frühere Erfolgszahl des Blockertests bedeutet bestätigten HOLD, nicht behobene Funktion; die Umzugsfreigabe darf deswegen nicht aktiviert werden.

**Verbleibend:** Authentifizierte Kontinuität des nativen Buchs für lesende Vergleiche nach abgeschlossenem Umzug, getrennt von verbrauchten aktiven Bestätigungen; Windows-/Paketabnahme.

**Nächster konkreter Schritt:** Mit #330-Post-Readback-Buchzeuge abstimmen, damit dieselbe Persistenzgrenze nicht zweimal erfunden wird. Aktive Bestätigungen niemals pauschal über Save/Restore/Sperre verlängern.

### Tatsächliche Prüfung / Nachweisgrenze

- NEU: exakt folder_then_same_bytes_save auf e7175d1 erneut bestanden: nach bytegleichem Speichern HOLD photo_relocation_original_book_changed, Original/Mapping unverändert. System-Python 3.13.5 + GdkPixbuf 2.42.12, 1/1 in 6,23 s.
- Erster Lauf mit primärem Python 3.12 erreichte den Fall nicht, weil dort gi fehlt (animation_unproven). Mit vorhandenem System-GdkPixbuf behoben; kein Produktfehler daraus behauptet.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_relocation_owner.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_relocation_record.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_photo_version_workflow.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/336#issuecomment-7070328690)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/336#issuecomment-7077382378)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#337](https://github.com/maik3531/Magnolie-Organizer/issues/337) – Reale Foto- und Videoaufnahmen optional von Memes und Grafiken trennen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Routingoption und sichere Gruppierungs-/Originalzuordnungsbausteine existieren; eine verlässliche lokale Unterscheidung Aufnahme vs. Meme/Grafik und vollständige Migration sind nicht fertig.

**Patchbewertung:** Kein vollständiger direkt anzuwendender Patch im Thread. Historische EXIF-/eigene-Kamera-Annahmen wurden durch die Nutzeranforderung ersetzt und dürfen nicht als fertiger Klassifikator übernommen werden.

**Verbleibend:** Lokale nachvollziehbare Klassifikation mit unklar-Fall, fremde echte Kameraaufnahmen zulassen, bestehende Dateien nur nach bewusster Ja/Nein-Entscheidung verlustfrei verschieben; Recovery/PendingHead-/Windows-/Gerätegrenzen.

**Nächster konkreter Schritt:** Keine ungefragte KI-/Cloudanalyse, keine Alt-EXIF-Heuristik als Vollerfüllung. Implementierungsplan und bestehenden Journalpfad verbinden; keine bloße Checkboxfreischaltung.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Quellprüfung: separate_own_recordings ist geschützte Routingauswahl; EXIF-Kamerahinweis bleibt ein begrenzter eigener Metadatenfilter, kein semantischer Meme-Beweis.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_photo_metadata.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_photo_preferences.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_photo_destination.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/337#issuecomment-6605391034)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#338](https://github.com/maik3531/Magnolie-Organizer/issues/338) – Medien-Abgleichrichtung wie Notes wählen: Handy zu PC als Vorgabe, beidseitig nur mit sicherem Rückweg

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Gespeichertes two_way wird auf Linux/Windows/Notes erhalten, aber nicht für den unfertigen Rückweg freigegeben. Einseitige gemeinsame Testvektoren sind korrigiert.

**Patchbewertung:** Keine separate offene Patchdatei. HOLD-Korrekturen einschließlich bb967f45 und Vektorupdate 9b2feb7f sind aktuelle Basis; historische rote Windows-CI-Gruppe nicht erneut mit two_way-positive umgehen.

**Verbleibend:** Atomarer Android-Vergleich und Ersetzen derselben Galerie-ID, geprüfter Archiv-/Konfliktfall, typisierte dauerhafte Löschbelege und gebundene Löschrichtung/Opt-outs.

**Nächster konkreter Schritt:** HOLD beibehalten; neue Arbeit auf tatsächlichen Originalrückweg richten. Eigenen Android-Medienpapierkorb nicht wieder als Pflichtfeature einführen; Nutzer hat ihn aufgehoben.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Quellprüfung: dreiseitiger two_way-HOLD existiert; der Codec-Einstellungswert allein ist keine operative Erlaubnis. Kein neuer nativer Android-Originalschreibtest.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_transport.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/MediaSyncSettings.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/telefon/MediaSyncSettings.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/MediaOfferEnvelopeTests.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/338#issuecomment-7224505518)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/338#issuecomment-7225525873)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#375](https://github.com/maik3531/Magnolie-Organizer/issues/375) – Native Abnahme der Notes-Telefonoberfläche und bestätigten Sync-Anzeige

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Notes-Bereiche, Statusanzeige mit tatsächlichem letzten Erfolg und getrennte Faltgruppen sind implementiert; Paket-/Gegenstellenbedienung ist der verbleibende Auftrag.

**Patchbewertung:** Keine noch einzuspielende Patchdatei. Historische UI-/Compose-Erfolge sind Quellbelege; physische Notes-Abnahme bleibt offen.

**Verbleibend:** Installiertes WebKit/WebView2 mit physischer Notes-Verbindung, Falten/Fokus, Offline/Refresh, Fehler ohne Überschreiben des letzten Erfolgs, Gerätewechsel und unveränderte Grants.

**Nächster konkreter Schritt:** Zur finalen Paketabnahme vorhandene reguläre Übersetzungs-Bauvorbereitung ausführen; nicht die UI neu implementieren.

### Tatsächliche Prüfung / Nachweisgrenze

- Neuer Versuch der dualen phone-personal-status-ui.cjs-Probe startete, wurde bei fehlendem generierten Linux-Katalog web/i18n/de.js angehalten. Auch msgfmt fehlt für den regulären Generator; kein neuer Gesamterfolg und kein Produktdefekt daraus abgeleitet.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/phone-personal-status-ui.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/TelefonKopf.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/MedienSyncEinstellungen.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/375#issuecomment-6861509618)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/375#issuecomment-7058013529)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#380](https://github.com/maik3531/Magnolie-Organizer/issues/380) – Müllkalender: Feiertagsverschiebung und einzelne Ersatztermine ohne erfundene Abholdaten

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Kommunale EXDATE/RDATE werden erhalten; ein manuelles Wochenintervall verschiebt sich nicht automatisch wegen eines Feiertags.

**Patchbewertung:** Kein ungeprüfter Feiertagsfix nötig. Die vorhandene Autoritätsregression ist schon in main; manuelle Ausnahme-/Ersatzbedienung im separaten Müllkalender bleibt offen.

**Verbleibend:** Konkrete Kommune/Jahr/Quelle des Berichts und begrenzte Bedienung einer manuellen Müllserienausnahme.

**Nächster konkreter Schritt:** Keine Ersatzdaten erfinden. Bestehenden Importbeleg nicht wiederholen; nur bewusste Ausnahmeaktion mit Einzelfallidentität ergänzen.

### Tatsächliche Prüfung / Nachweisgrenze

- 6/6 aktuelle duale Desktopfälle bestanden: manuell, kommunaler Ersatz, EXDATE ohne Ersatz.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/380)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/waste-holiday-authority.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/380#issuecomment-6637726022)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#382](https://github.com/maik3531/Magnolie-Organizer/issues/382) – Termin-Einzellöschung: native Providerabnahme und alte Mehrfach-Uhrzeiten nach #379

**Einordnung:** Implementierungsrest

**Aktueller Stand:** terminVorkommenAusnahme sperrt Legacy-Mehrfachuhrzeiten ohne präzise Instanzidentität weiterhin; normale Einzel-/Serien-/Ersatzaktion ist vorhanden.

**Patchbewertung:** Kein aktueller vollständiger Patch für den Legacy-Mehrfachzeitrest; die historischen #379/#383-Teilfixes sind Quellbestand.

**Verbleibend:** Genau adressierbare Legacy-Instanzen, verlustfreier Papierkorb/Provider-Rückweg und native Quellen-/Paketabnahme.

**Nächster konkreter Schritt:** Bekannte sichere Einzelaktion nicht abschwächen; fehlende Instanzidentität zuerst modellieren, dann begrenzten Folgepatch liefern.

### Tatsächliche Prüfung / Nachweisgrenze

- Guard für icsZusatzTermine und erforderliche icsOccurrence statisch bestätigt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/382)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/appointment-occurrence-delete.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/appointment-replacement.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/382#issuecomment-6638434337)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#392](https://github.com/maik3531/Magnolie-Organizer/issues/392) – PC-Mediensicherungen: inhaltsbasierte Versionierung und geprüfte Leerlauf-Komprimierung

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Inhaltsbasierte Sicherung, geschützte Wiederherstellung und Linux-Leerlaufkomprimierung sind vorhanden. Windows-Archivabsichten vor Copy und Offline-Wiederherstellung besitzen bereits historische native Belege.

**Patchbewertung:** Keine offene direkte Patchdatei. Vorhandene Katalog-/Codec-/Idle-Bausteine sind die Basis; ein neuer Vollbackup-Patch würde erhebliche Arbeit doppeln.

**Verbleibend:** Versionsablauf/GC, Windows-Wartungsanschluss, Originalmapping/Senderechte für Rückübertragung und vollständige native Dialog-/Paketabnahme.

**Nächster konkreter Schritt:** Dedup/Kompression nicht neu erfinden. Nur fehlende Maintenance-/GC-/Rückweganschlüsse ergänzen; 0/Nie, unveränderliche Bytes und unterbrochene Versionen erhalten.

### Tatsächliche Prüfung / Nachweisgrenze

- Quellprüfung aktueller Linux-Idle-/Backup-Module; historische native Windows-Gruppen im Thread gelesen, nicht erneut als eigenes Laufresultat gezählt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_backup_codec.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_backup_idle.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_backups.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/392#issuecomment-6687016817)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/392#issuecomment-6687377658)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/392#issuecomment-6687745249)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#395](https://github.com/maik3531/Magnolie-Organizer/issues/395) – Linux 2.0.30: gemeldete UI-Trägheit auf Intel N100 unter Mint/Cinnamon untersuchen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Neuer Tray-Großbestands-/Langmodus samt Auswertung in main ce3c79ef78d9e4dd36f608ea2b692b0c7022d2f0 übernommen. Die sechs Python-Dateien entsprechen exakt dem geprüften Handoff; Anleitung und Arbeitsstand wurden um drei native Kurzpiloten fortgeschrieben.

**Patchbewertung:** Der während des Audits hinzugekommene direkte Patch ist vollständig und syntaktisch gültig, auf seiner Basis vorwärts und rückwärts geprüft und inzwischen integriert. Nicht erneut einspielen. Zusätzlicher kanonischer Patchstand: +1 (Gesamtregister damit 81 statt 80).

**Verbleibend:** 30 ununterbrochene aktive Tage benötigen einen dauerhaft verfügbaren isolierten Host; kein laufender Monatsversuch belegt. N100, Windows, Paketabnahme, Speicherstabilität und die im Prüfumfang ausgeschlossenen Transport-/Erinnerungs-/Suspend-/physischen Tray-/Monitorpfade bleiben getrennte Abnahmen.

**Nächster konkreter Schritt:** Patch als inzwischen übernommen kennzeichnen. Auf main fortsetzen; die Kurzpiloten nicht als Monats- oder Gesamtfreigabe ausgeben. Keine erneute Codeübernahme und keine wiederholten Werkzeugtests nur wegen des neuen Audit-Eintrags.

### Tatsächliche Prüfung / Nachweisgrenze

- Neu in diesem Nachtrag: exakte Patch-SHA-256 und Gitblob, Parse für 8 Dateien, isolierte Index-Anwendung/Rücknahme auf e7175d1 mit identischer wiederhergestellter Basis, Vergleich der sechs Python-Ergebnisblobs mit frisch abgerufenem Integrationscommit.
- Nicht erneut ausgeführt: 57 Werkzeugfälle und drei native Mint-22.3-Piloten (klein 30,553 s; 50.000 gesamt 30,569 s; 250.000 gesamt 30,147 s), belegt durch Übernahmekommentar und fortgeschriebene Anleitung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/395#issuecomment-7253010258)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/395#issuecomment-7253101459)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/commit/ce3c79ef78d9e4dd36f608ea2b692b0c7022d2f0)

**Bearbeitungskoordination:** Folgepatch übernommen; kein eigener laufender Monatsversuch belegt.

## [#441](https://github.com/maik3531/Magnolie-Organizer/issues/441) – Linux/CalDAV: typisierten Jahrestagsabgleich vollständig anschließen – Rest aus #440

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Aktueller Linux-DAV-Preflight blockiert explizit markierte sowie erkannte Nextcloud-Geburtstagsressourcen vor Schreiben/Erfolgscursor. Eigener typisierter Jahrestagssync ist noch nicht vollständig angeschlossen.

**Patchbewertung:** Kein vollständiger Jahrestags-Orchestrierungspatch im Issue. Die Sperre ist ein bereits integrierter Datenerhaltsfix, kein erfolgreicher Jahrestagsabgleich.

**Verbleibend:** Separater Scope mit UID/ETag/Baseline, Änderungen/Konflikten/Tombstones, Geschwistern derselben Ressource und durable SaveACK.

**Nächster konkreter Schritt:** Die aktuelle Sperre bis zum vollständigen geprüften Ersatz behalten; Parsererfolg nicht als Sync-Erfolg behandeln.

### Tatsächliche Prüfung / Nachweisgrenze

- 7/7 Annex-Scope-Prüfungen und 18/18 Nextcloud-ICS-Geburtstagsprüfungen bestanden; ausdrücklich synthetisch.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/441)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_nextcloud_anniversary_scope.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_nextcloud_ics_birthdays.py)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#449](https://github.com/maik3531/Magnolie-Organizer/issues/449) – Notizenimport: native Linux-/Windows-Abnahme des Anhangserhalts (Rest aus #445)

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Notizen-Anhangsvergleich und Ablehnung unvollständiger Listen sind implementiert; echte GTK-/WebView2-Rundläufe offen.

**Patchbewertung:** Kein fehlender Einzelpatch im offenen Restissue; vorhandene Quellkorrektur 1163fdf5 nicht doppeln.

**Verbleibend:** Echte Dateiauswahl, nativer SaveACK, Prozessneustart und Readback mit zwei unterschiedlichen PNG-/PDF-Inhalten.

**Nächster konkreter Schritt:** Nur die ausdrücklich fehlenden nativen Belege nachholen.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/449)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#454](https://github.com/maik3531/Magnolie-Organizer/issues/454) – Mac/Tablet: persistierte Sync-Epoche und Löschquarantäne bei Wiederherstellung ergänzen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Mac NativeBookRestore und Tablet Vault-Restore mit persistierter neuer Sync-Epoche und Schutz alter Sitzungen sind vorhanden.

**Patchbewertung:** c3fe0d99/535d2ee5 und Tablet 1196f3d2/38ce0e85 sind historische Implementierungsstände, deren Funktion im aktuellen Code steckt. Die ältere Formulierung einer fehlenden Vault-Integration ist überholt.

**Verbleibend:** Native Mac-Dateidialog-/Crashgrenzen und die verbleibende aktuelle OS-Fehlerinjektionsmatrix. API-35-SAF/Restore/Backup- und zwei Recovery-Belege in #121 sind bereits vorhanden; sie decken nicht automatisch sämtliche fünf historischen OS-Faultpunkte ab.

**Nächster konkreter Schritt:** Keinen alten Restorepatch erneut anwenden. Fehlende konkrete Faultpunkte und Plattform-/Paketbindung ausführen, ohne Epochenschutz zu lockern.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktueller Mac-Hostvertrag und 86 Recovery-/Regional-/Keyboard-Prüfaussagen bestanden.
- Tablet-Websuite prüft Restore-Sperren und verspätete Save-/Accountantworten; keine neue Android-OS-Ausführung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/MacBeta/main.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/NativeBookRestore.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/Vault.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/454#issuecomment-6732747019)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7229530663)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#458](https://github.com/maik3531/Magnolie-Organizer/issues/458) – Zeichenblatt: geringe Rasterabweichung nach Undo/Redo bei identischem Vektormodell untersuchen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Der gemeinsame Port-Renderer zeichnet nach abgeschlossenem Strich kanonisch nach; Modell- und strenge Bildanforderungen bleiben erhalten.

**Patchbewertung:** 61ad9ac6 ist bereits über drawing-finish-patch.json in beiden Projektoren wirksam. Der verbleibende Tablet-RGBA-Unterschied ist dadurch nicht abschließend erklärt.

**Verbleibend:** Unverändertes Modell und native RGBA-/PNG-Gleichheit auf aktuellem Mac ARM/Intel und Android sowie Latenz großer Zeichnungen nachweisen.

**Nächster konkreter Schritt:** Vorhandenen Renderer behalten. Kein erneuter pauschaler Patch oder gelockerter Pixelvergleich; gezielte native Restdiagnose.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktueller Mac-Projektionslauf und Tablet-Weblauf bestanden die Zeichenprüfung für zehn Werkzeuge, Abschluss/Undo/Redo und 200.000-Punkte-Grenze.
- Diese Prüfungen benutzen synthetische Pointer-/Canvas-Modelle, keine nativen Pixel.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/port-adapters/drawing-finish-patch.json)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/port-adapters/tests/drawing-finish.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/port-adapters/tests/drawing-replay-matrix.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/458#issuecomment-6728709345)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/458#issuecomment-6730343329)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#465](https://github.com/maik3531/Magnolie-Organizer/issues/465) – ICS-Ausnahmeidentität: Altkennungen, gespeicherte Doppelpaare und native Save-/Reopen-Abnahme

**Einordnung:** Neuer enger Folgepatch

**Aktueller Stand:** Mac erzeugt und übernimmt die strikt gebundenen transienten Android-Altaliasbelege. Tablet-Hostanbindung und Reparatur vorhandener Doppelpaare sind weiterhin eigene Restarbeiten.

**Patchbewertung:** Die früheren Mac-Teilpatches 52a22ff8/4e4de890 sind im aktuellen Code enthalten. Zusätzlich ist jetzt der enge Prüffolgepatch d91913d9 erforderlich: aktuelles leeres icsCalendarColor-Feld ausdrücklich erwarten und den seit #867 früher greifenden Brückenanker berücksichtigen. Historische Fixture bleibt unverändert. Öffentliche Übernahme: Commit 6a7f13bb890b719cd7a5e63f1ef0364bbf49f9a0 beziehungsweise 01-macos-occurrence-oracle.patch; d91913d9 bezeichnet ausschließlich den ursprünglichen identischen Prüffix auf der Testbasis.

**Verbleibend:** Der Prüffix repariert keine bereits gespeicherten Ausnahme-Doppelpaare. Ein exakter, bestätigter verlustfreier Paar-/Referenzpfad und die Tablet-Anbindung der vom Kotlin-Codec vorbereiteten Belege sowie native Save/Reopen-Abnahme bleiben offen.

**Nächster konkreter Schritt:** Neuen 1-Datei-Prüffolgepatch auf aktueller Basis anwenden. Alte Mac-Serien nicht erneut auflegen; ursprüngliche native/inhaltliche Abschlusskriterien erhalten. Den veröffentlichten Commit 6a7f13bb beziehungsweise 01-macos-occurrence-oracle.patch nur einmal übernehmen.

### Tatsächliche Prüfung / Nachweisgrenze

- Basis: test_occurrence_identity_current_ui_and_published_adapter_preserve_distinct_instances rot, fünf ausschließlich zusätzlich leere Farbmetadaten in zwei Fixtures.
- Nach Fix gezielte Gruppe mit 29 aktuellen Mac-UI-Prüfungen und vollständige Mac-Hostsuite 35/35 auf e7175d1 plus d91913d9 bestanden.
- 101 Mac-Altalias-UI-Prüfungen sowie 20 Importhelfergruppen bestanden.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/tests/test_host.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Projection/calendar-legacy-alias.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/port-adapters/tests/fixtures/distinct-rid-same-slot.json)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/465#issuecomment-7186474755)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#471](https://github.com/maik3531/Magnolie-Organizer/issues/471) – Tablet: Android beendet Organizer nach Ausfall des Google-Schriftanbieters

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Der Android-Prozess wurde durch den sterbenden Google-Fonts-Provider beendet; Herkunft der Abhängigkeit ist weiterhin ungeklärt.

**Patchbewertung:** Im Issue existiert kein fachlich belegter vollständiger Produktfix. Gebündelte Fonts oder erfolgreicher API-35-Lauf beweisen nicht die Beseitigung des API-34-Providerpfads.

**Verbleibend:** Mit gleichem gebundenem API-34-Kandidaten Herkunft/Entstehung der Providerbindung und Umgebungsdruck nachvollziehen; erst dann enger Produktfix oder belastbare Umgebungsabgrenzung.

**Nächster konkreter Schritt:** Keinen unbewiesenen Font-Workaround übernehmen und Google-Dienste nicht als Testabkürzung abschalten. API-35-Teilerfolge separat erhalten.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Tablet-Projektion verwendet weiterhin lokale Windows-Schriftdateien; 195 Webprüfungen bestanden. Keine neue GMS-/ActivityManager-Ausführung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/MainActivity.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/471#issuecomment-7229360641)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7229530663)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#500](https://github.com/maik3531/Magnolie-Organizer/issues/500) – Fortsetzung #497: zugelassene Windows-Zielgenerationen mit rückrollfestem aktuellem Auswahlowner

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Authentifizierte Zielgenerationszulassung und historische Originalbelege sind implementiert; aktive Zielumschaltung ist ausdrücklich noch gesperrt.

**Patchbewertung:** Kein fertig angeschlossener Laufzeitpatch. ReadNativeMediaDestination delegiert auf ReadOriginalLegacyDestination; bloße Witness-/Stage-Daten erteilen keine IO-Befugnis.

**Verbleibend:** Aktiver Auswahlowner, dauerhaft ungültige alte Livekontexte, IO-Drain und tatsächlicher Root1-Datenlebenszyklus.

**Nächster konkreter Schritt:** Vorhandene Zulassungs-/Recoverybausteine weiterverwenden; Getter nicht allein auf Witness.Head umstellen.

### Belege

- magnolie-organizer-windows/DeviceFileStoreDestinations.cs
- magnolie-organizer-windows/DeviceFileDestinationAdmissions.cs
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/500#issuecomment-6754692015)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#503](https://github.com/maik3531/Magnolie-Organizer/issues/503) – Webcam: produktiver Kamera-/Mikrofonpfad, kombinierte Einrichtung und native OBS-Abnahme

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Kamera-/AV-Transport, native Outputbausteine und private Bestätigungsoberflächen vorhanden. Der kombinierte Windows-Setup-Aufrufer und tatsächliche FrameServer-/OBS-Abnahme fehlen als Gesamtfunktion.

**Patchbewertung:** Keine direkte .patch-Datei im Thread. Historische Quellmeilensteine besitzen Teilbelege; aus internem kombinierten Wire/Journal wird noch keine fertige Ein-Klick-Einrichtung.

**Verbleibend:** Linux einmalige Polkit/PackageKit-Freigabe und nächster Boot; Windows ursprünglicher kombinierter Source+Mikrofonsetup-Aufrufer, normale FrameServer-Adoption, synchrones echtes Bild/Ton, Stop/Widerruf/Neustart.

**Nächster konkreter Schritt:** Produktanschluss zuerst vervollständigen; native-/Audio-/Gerätepausen und ursprüngliche Systemautoritäten erhalten. Vorhandene AV-Bausteine nicht erneut implementieren.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktueller Webcam-Vertrag und Setup-/Outputquellen geprüft. Kein Audio-/Kamera-/OBS-Start und keine neue Installation vorgenommen.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/phone-webcam-v1.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_phone_camera_install.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_phone_camera_setup.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/PhoneCameraVideoParentRuntime.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/PhoneCameraNativeOutputs.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/503#issuecomment-7048211963)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/503#issuecomment-7057769033)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/503#issuecomment-7073925831)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#511](https://github.com/maik3531/Magnolie-Organizer/issues/511) – Fortsetzung #455: opaque Unicode-JSON-Schlüssel verlustfrei bis zum nativen Mac-Buch erhalten

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Der Schutz gegen Unicode-Schlüsselverlust ist verschärft und meldet die Foundation-Darstellungsgrenze präzise.

**Patchbewertung:** 55a31270 ist ein integrierter Schutzteilfix, kein vollständiger Verlustfreiheitsadapter. Aktuelles Contract.swift nutzt OpaqueUTF8Identity für No-loss-Vergleiche und weist gleichzeitig vorhandene kanonisch äquivalente Schlüssel vor Foundation weiterhin zurück.

**Verbleibend:** Verlustfreie Repräsentation gleichzeitig vorhandener NFC/NFD-Schlüssel über Parser, native Validierung, Save/Readback/Restore/DAV und Export; echte identische Schlüssel weiter ablehnen.

**Nächster konkreter Schritt:** Schutzteilfix nicht wieder anwenden und Scanner nicht isoliert lockern. Für die vollständige Unterstützung fehlt noch ein Ende-zu-Ende-Quellpatch.

### Tatsächliche Prüfung / Nachweisgrenze

- 20 Prüfungen am tatsächlichen projizierten UI bis zur nativen Übergabe bestanden. Keine Swift-/Foundation-Ausführung in diesem Audit.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/Contract.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/JSON-IDENTITY-511.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/511#issuecomment-7186477162)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#536](https://github.com/maik3531/Magnolie-Organizer/issues/536) – Windows-Audio: Audiosrv hängt an audiodg AudioClientRpc und wird beendet

**Einordnung:** Konkrete Diagnose offen

**Aktueller Stand:** Windows-Audiodienst-/Einstellungen-Hänger ist durch damalige Ereignisse belegt, konkrete Ursache nicht abschließend bestimmt.

**Patchbewertung:** Kein belegter universeller Magnolie-Fix/noch offener fertiger Patch.

**Verbleibend:** Isolierte Ursachen-/Normalverbraucherabnahme gemäß #538; keine verändernden Alltags-PC-Proben.

**Nächster konkreter Schritt:** Historische Dienstbelege und Produkt-Capturepfad #503 getrennt halten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/536#issuecomment-6789549840)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#538](https://github.com/maik3531/Magnolie-Organizer/issues/538) – Windows-Audio zuerst isoliert in ressourcenbegrenzter Test-VM prüfen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Ressourcenbegrenzte Windows-VM-Vorbereitung ist beschrieben; letzte v10-Probe erreichte keinen nutzbaren angemeldeten Testdesktop.

**Patchbewertung:** Kein neuer Produktpatch. Alte VM-Versuche ergeben weder Audiofreigabe noch nachgewiesene thermische Verbesserung.

**Verbleibend:** Nutzbarer isolierter Testdesktop, Baseline und echte virtuelle PCM-/Normalmodusprüfung.

**Nächster konkreter Schritt:** Vorhandenen isolierten Ablauf fortsetzen, keine Alltags-PC-Audioprobe daraus ableiten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/538#issuecomment-6794250995)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#566](https://github.com/maik3531/Magnolie-Organizer/issues/566) – Windows: gemeldete Kontakt-Importkonflikte mit Linux-Verhalten vergleichen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** CSV-Rollen-/Adressfix und Sammelaktion Neue-Kontakte-für-alle sind auf aktueller Basis vorhanden. Der ursprüngliche installierte Windows-OR6-Konfliktbericht bleibt getrennt offen.

**Patchbewertung:** Alle vier verlinkten CSV-/Sammelpatchdateien erreichbar und syntaktisch gültig. Letzter CSV-Einzelpatch SHA af54f87b… vollständig reverse-check auf e7175d1; erneutes Vorwärtsanwenden scheitert erwartbar an bereits vorhandenem Code. Alte Generationen nicht stapeln.

**Verbleibend:** Historischer konkreter Paketstand, isolierter Zielbestand, exakte Sammelentscheidung und native Windows-Reproduktion.

**Nächster konkreter Schritt:** Keinen CSV-Patch nochmals übernehmen/rebasen. Als verbleibenden Auftrag ausschließlich die konkrete installierte Sammelaktion nachweisen; frühere Quellbelege gelten nicht als persönliche Gesamtursache.

### Tatsächliche Prüfung / Nachweisgrenze

- 8/8 Python-CSV-Vektoren mit je drei vCard-Rundläufen bestanden.
- 12/12 aktuelle duale DOM-Sammelimportfälle bestanden.
- Letzter kompletter Einzelpatch: git apply --reverse --check Exit 0; veröffentlichter SHA-256 exakt bestätigt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/566)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ExchangeCodec.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/lotus-csv-contact-fields.json)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/tests/contact-import-bulk-new.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/566#issuecomment-7228166168)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/566#issuecomment-7227710237)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/566#issuecomment-7218612878)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#569](https://github.com/maik3531/Magnolie-Organizer/issues/569) – Lotus-Jahrestage: separaten ICS-Export samt Wiederholung und Zielbereich prüfen

**Einordnung:** Externe / historische Klärung

**Aktueller Stand:** Original-Lotus-Synthetik belegt Exportverlust der jährlichen Checkbox bereits vor Magnolie; jährlich und einmalig sind bis auf UID/DTSTAMP identisch. Direkter OR6-Import bleibt der verifizierte Jahresregelweg.

**Patchbewertung:** Kein belastbarer Magnolie-Regelfix oder vollständiger neuer Patch; konkrete LCS/ICS-Eingabe des Berichts fehlt.

**Verbleibend:** Konkrete tatsächliche LCS/ICS-Eingabe, Importpfad und Serien-Hinweiszeile des Nutzerfalls.

**Nächster konkreter Schritt:** Keine jährliche Regel aus CATEGORIES:ANNIVERSARY erfinden; vorhandene Vergleichsbelege nicht erneut ausführen.

### Tatsächliche Prüfung / Nachweisgrenze

- Gesamten Originalexport-Gegenbeleg und fehlende Eingabe geprüft; keine privaten Dateien gelesen.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/569)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_or6.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/569#issuecomment-6862703283)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/569#issuecomment-6866510540)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#571](https://github.com/maik3531/Magnolie-Organizer/issues/571) – Windows: berichteten fehlgeschlagenen In-App-Wechsel 2.0.29 auf 2.0.30 eingrenzen

**Einordnung:** Konkrete Diagnose offen

**Aktueller Stand:** Allgemeine Bitte-warten-Anzeige und Doppelstartschutz sind inzwischen im gemeinsamen Desktopcode vorhanden; ursprünglicher individueller Updatefehler bleibt ungeklärt.

**Patchbewertung:** Kein neuer Patch für den bereits implementierten Wartezustand nötig. Vor SaveACK kein Download; Fehler geben die UI wieder frei.

**Verbleibend:** Konkrete alte Updateumgebung/Logs für den ursprünglichen Bericht sowie finale native Updateabnahme.

**Nächster konkreter Schritt:** Warteanzeige nicht nochmals bauen; ursprüngliche Fehlerdiagnose getrennt weiterverfolgen.

### Tatsächliche Prüfung / Nachweisgrenze

- Erneut ausgeführt: update-waiting.js, 8/8 DOM-Fälle auf e7175d1; beide aktuellen Desktopquellen; Save-, Download-, Installfehler und Erfolg. Kein Installer-/UAC-Lauf.

### Belege

- magnolie-organizer-windows/tests/update-waiting.js
- magnolie-organizer-windows/app/web/anwendung.js
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/571#issuecomment-6851815436)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#578](https://github.com/maik3531/Magnolie-Organizer/issues/578) – OR6: bereitgestellte Original- und Exportdatei auf weitere unbemerkte Übernahmefehler prüfen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Mehrere historische OR6-Teilbefunde sind bereits eigene implementierte Fixes; noch offene Semantikreste werden in #243/#569/#611/#615 konkretisiert.

**Patchbewertung:** Kein neuer kompletter 100%-OR6-Patch. Alte Teilaufgaben in Kommentaren sind nicht automatisch noch unbehoben.

**Verbleibend:** Unabhängige Sollwerte für wirklich verbleibende Quellinformationen sowie native Gesamtmigration; ausgeschlossene private Rubriken bleiben ausgeschlossen.

**Nächster konkreter Schritt:** Vorhandene Parserfortschritte und Restissues verwenden; keine alten Kontakt-/Datum-/Statusfixes erneut implementieren oder 100%-Import aus Readerparität behaupten.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle 11 OR6-Ausnahme- und 2 gewöhnliche Bereichslöschungsfälle bestanden; begrenzte Teilabdeckung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/578)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie-organizer)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_or6.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/578#issuecomment-6866773323)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/578#issuecomment-6863158630)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#595](https://github.com/maik3531/Magnolie-Organizer/issues/595) – Distribution: veröffentlichten Windows-PAD bei Softwareportalen einreichen und Aufnahme prüfen

**Einordnung:** Verbreitung / kein Codepatch

**Aktueller Stand:** Offenes Verbreitungs-/Portalissue mit PAD und Aufnahmebestätigungen.

**Patchbewertung:** Kein Quellpatch im aktuellen Umfang zu übernehmen. Portalantworten sind keine Softwaretests.

**Verbleibend:** Noch ausstehende Portalaufnahmen/Antworten im bestehenden Verbreitungsauftrag.

**Nächster konkreter Schritt:** Aus der Codex-Patchwarteschlange herauslesen; keine neue Einreichung durch diesen Codeaudit.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/595)
- pad/magnolie-organizer-windows.xml

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#611](https://github.com/maik3531/Magnolie-Organizer/issues/611) – OR6: aktive Bereichs-/Containerbindung getrennt von gewöhnlicher Rubriklöschung verifizieren

**Einordnung:** Externe / historische Klärung

**Aktueller Stand:** Normale synthetisch bestätigte Rubriklöschung bleibt abgesichert. Allgemeine aktive-aber-unerreichbare Root-/Containersemantik ist weiterhin nicht unabhängig belegt.

**Patchbewertung:** Kein bestätigter Produktfehler für einen pauschalen Rootfilter; kein spekulativer Patch erforderlich.

**Verbleibend:** Gezielter synthetischer Include-/Detach-/Erreichbarkeits-Sollfall mit nativen festen Referenzen.

**Nächster konkreter Schritt:** Keine Filter nach sichtbarem Tabnamen/Namespace und kein Auflösen privater externer Buchpfade. Bestehende gewöhnliche Löschung nicht neu reparieren.

### Tatsächliche Prüfung / Nachweisgrenze

- 2/2 bestehende gewöhnliche Remove-/Reopen-Fälle bestanden; keine behauptete allgemeine Bereichsabnahme.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/611)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_or6.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_or6_section_removal.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/611#issuecomment-6891656309)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/611#issuecomment-6866738543)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#615](https://github.com/maik3531/Magnolie-Organizer/issues/615) – OR6: Pencil-in und natives Busy-Feld getrennt von Serien-Overrides abbilden

**Einordnung:** Externe / historische Klärung

**Aktueller Stand:** Pencil-in entspricht belegter Vorläufigkeit. Die native $Busy/ICS-TRANSP-Zuordnung ist weiterhin nicht unabhängig bewiesen; unbekannte Busy-Differenz bleibt geschützt.

**Patchbewertung:** Kein belegbarer universeller Verfügbarkeitsfix. Der frühere Blocker unlesbare Originalhilfe wurde bereits beseitigt, Semantikrest bleibt.

**Verbleibend:** Kontrollierter synthetischer Offline-Verfügbarkeitsvergleich oder unabhängiger Feld-/Exportnachweis.

**Nächster konkreter Schritt:** Kein TRANSPARENT aus Pencil-in ableiten. Nur die noch fehlende unabhängige Semantik prüfen; den Hilfetext nicht erneut dekodieren.

### Tatsächliche Prüfung / Nachweisgrenze

- OR6-Override-Suite 11/11 inklusive genuine_pencil_busy_difference_remains_guarded bestanden.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/615)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_or6.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_or6_appointment_overrides.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/615#issuecomment-6891647632)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#641](https://github.com/maik3531/Magnolie-Organizer/issues/641) – Notes: belegtes Gegenstellenprofil, Bedienaktion und bedingter Neustart – Rest #640

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Native Desktop-Vorbereitung vorhanden; Android originalEmpfang bleibt produktiv null, nur die interne Testfactory setzt einen Empfänger. Keine echte Profil-/Providerzulassung nachgewiesen.

**Patchbewertung:** Kein vollständig übernehmbarer Aktivierungspatch. Ein einfacher Empfänger-/Flagwechsel wäre falsch und würde die ausdrücklich offenen Gegenstellenrechte überspringen.

**Verbleibend:** Belegtes System-/Gegenstellenprofil, tatsächliche Anwendungsaktion, bedingter Neustart mit unabhängigem Journalschlüssel, native CAS-/Readback-/SaveACK- und Provider-/Rechtematrix.

**Nächster konkreter Schritt:** Desktophelfer erhalten; keine reine Aktivierungsänderung liefern. An der konkret vorhandenen Profil-/Berechtigungsgrenze wieder einsteigen.

### Tatsächliche Prüfung / Nachweisgrenze

- Quellprüfung auf e7175d1 bestätigt originalEmpfang=null, contact_original_return_not_enabled und alleinige Zuweisung in fuerOriginalRueckwegTest.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/baum/Baumwerk.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/contact-original-return.md)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#647](https://github.com/maik3531/Magnolie-Organizer/issues/647) – Windows: reale Magnolie-Signatur-, Deinstaller- und Nested-Payload-Paketabnahme – Rest #560

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** NSIS-Deinstaller-/Signatur-/Inventarhooks sind in der Quelle; reale Magnolie-Signatur und finale Paketabnahme bleiben offen.

**Patchbewertung:** Kein neuer Hook-Patch nötig. Veralteter Hinweis auf ungemergten PR561 ist überholt: PR561 wurde am 27.11.2026 gemergt.

**Verbleibend:** Tatsächliche Publisher-, Deinstaller- und verschachtelte PE-/MSI-Prüfung an freigegebenen finalen Kandidaten.

**Nächster konkreter Schritt:** Auf aktuellen kanonischen Hooks aufbauen; alte F-Droid/CI-Voraussetzung nicht erneut bearbeiten.

### Belege

- magnolie-organizer-windows/installer/MagnolieOrganizer.nsi
- magnolie-organizer-windows/build/Verify-AuthenticodePayload.ps1
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/pull/561)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#680](https://github.com/maik3531/Magnolie-Organizer/issues/680) – Zeitzonen: aktuelle native Linux-/Windows-/Mac-/Tablet-Abnahme und Benachrichtigungszustellung

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Normative Zonenquelle, typisierte UTC/floating/named-Zeitkontexte und die gemeinsamen UI-/Workerpfade sind vorhanden.

**Patchbewertung:** Historische Gaza-/Sentinelkorrekturen sind im aktuellen Code; kein weiterer isolierter Quellpatch aus dem Issue erforderlich. Die aktuelle vollständige installierte Plattformmatrix bleibt offen.

**Verbleibend:** 37 unabhängige Uhren mit aktueller Paketbindung, Save/Restore/getrennter Neustart, echte Mac-Notification-Zustellung und Windows-Datei-Speichern/Reimportdialog. Bereits vorhandene Tablet-#839-Zustellung nicht erneut als fehlend bezeichnen.

**Nächster konkreter Schritt:** Bestehende Quellkorrekturen beibehalten und ausschließlich die präzise native Restmatrix abarbeiten.

### Tatsächliche Prüfung / Nachweisgrenze

- 20 Importhelfergruppen einschließlich normativer TZif-/Zeitreferenzprüfung bestanden.
- Aktueller Mac-Editorvertrag in drei Hostzonen und Tablet-Webvertrag bestanden; keine neue OS-Benachrichtigung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/CalendarTimeContext.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/ICalendarImport.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/port-adapters/timezones/provenance.json)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/680#issuecomment-7219686050)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/680#issuecomment-7223554317)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#682](https://github.com/maik3531/Magnolie-Organizer/issues/682) – Kalenderanhänge: echte HTTPS-/Clipboard-Handler und native Portmatrix – Rest #651

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Mac-Anhangspolicy und Tablet-Intentpfad sind vorhanden; Android öffnet nur bewusst gewählte gespeicherte HTTPS-Anhänge mit passender Sitzung/Buchrevision.

**Patchbewertung:** Der vierteilige Tabletpatch ist in #682 und #791 identisch gespiegelt; beide rekonstruieren SHA256 888234d3e2d3716267fb132e4e7678d9e0c1070bb659b9d1b2174023eb52897c und gehören nur einmal zur historischen Serie.

**Verbleibend:** Echter externer HTTPS-Handler einschließlich fehlendem Handler, bewusste Systemzwischenablage und aktuelle installierte Port-Formular-/Save-/Reopen-Matrix.

**Nächster konkreter Schritt:** Spiegelpatch nicht doppelt anwenden. Keine OS-/Clipboard-Abnahme aus einem erfolgreichen Bridge-Request ableiten.

### Tatsächliche Prüfung / Nachweisgrenze

- 46 Android-Import-/Anhangsprüfungen und Mac-Kommunikations-Hostprüfungen bestanden. Handler-/Saveantworten dort synthetisch.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/CommunicationLaunchPolicy.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/web/system-import.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/tests/system-import.test.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/682#issuecomment-7188890106)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#683](https://github.com/maik3531/Magnolie-Organizer/issues/683) – CalDAV: echter Testserver, Legacy-Baselines und Konfliktmatrix nach installierter Farbformularabnahme – Rest #652

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Mac-DAV-Farbcodec, Fingerprints, Planer und Legacy-Baseline-Guards existieren auf aktueller Basis. Der historische Patch ist kein vollständiger Live-DAV-/persistierter Gesamtbeleg.

**Patchbewertung:** Öffentlicher Originalpatch 0c367735 ist erreichbar (94.541 Bytes, SHA 1b828c9e…). Syntaktisch gültig, 5/8 Dateidiffs exakt reverse-check; drei Dateien wurden inzwischen weiterentwickelt. Den alten Achtdateienpatch nicht erneut auf main anwenden.

**Verbleibend:** Tatsächliche portbezogene DAV-Koordination/Serverabnahme, If-Match/412, Legacy-Baselines, parallele Remoteänderung, dauerhafter Save/Neustart.

**Nächster konkreter Schritt:** Bestehenden Planer/Farbcodec behalten; fehlende Live-/Koordinationsreste separat erfüllen. Android-Providerkopie ist keine DAV-Abnahme.

### Tatsächliche Prüfung / Nachweisgrenze

- Originalpatch heruntergeladen; git apply --numstat Exit 0; pro Datei reverse-check ausgewiesen.
- Aktuelle Farbfingerprints und Parameter-/Legacy-Guard-Tests statisch bestätigt. Hier keine neue Swift-/DAV-Serverausführung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/683)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/DAVSyncBaseline.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/DAVSyncPlanner.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Tests/BetaCoreTests/DAVSyncPlannerTests.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/683#issuecomment-7186479357)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#689](https://github.com/maik3531/Magnolie-Organizer/issues/689) – Windows-Kontaktautomatik: korrigiertes Paket und echte Schlüssel-/Konto-/WLAN-/Monitorabnahme – Rest #681

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Aktuelle Source-Approval-Save-Kette enthält native Writer-Witnesses, Key-/Generation-/Bookbindung und Cancel/Revoke-Schutz; historischer #688-Quellfix ist vorhanden.

**Patchbewertung:** Kein neuer Patch im Nachweisissue. Vorhandener synthetischer SaveACK-Nachweis beweist keine echte DPAPI-/Konto-/Monitor-/Paketabnahme.

**Verbleibend:** Identifizierter korrigierter Paketstand und echte Schlüssel-/ACL-/Konto-/Netz-/Monitor-/Schutznegative samt Providerupdate-/Readback-/SaveACK-Kette.

**Nächster konkreter Schritt:** Vorhandene Einwilligungs-/Savefixes nicht nachbauen. Konkrete native Paketmatrix ausführen und Grenzen ausdrücklich erhalten.

### Tatsächliche Prüfung / Nachweisgrenze

- Operationlokale SaveWitness/PrepareCurrentSave/RecognizesSaved-Kette statisch geprüft; keine Windows-DPAPI-Ausführung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/689)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ContactSourceApprovalSave.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ContactSourceApprovalStore.cs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer-windows/ContactSourceAutomation.cs)

**Bearbeitungskoordination:** Im vollständig ausgelesenen Thread zum Audit-Snapshot kein aktueller offener Codex-Bearbeitungsvermerk erkennbar. Ältere Arbeitsankündigungen sind durch spätere Ergebnisse oder ihren zeitlichen Kontext eingeordnet; vor neuer Beauftragung den Live-Thread erneut prüfen.

## [#691](https://github.com/maik3531/Magnolie-Organizer/issues/691) – Notes: target37-/LAN-Manifestmigration und native Upgrade-/Gerätematrix – Rest #672

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Expliziter Target-37-Validierungskandidat und LAN-Manifest existieren; normales targetSdk35/minSdk26 bleiben bewusst. LAN-Wartequotenkorrektur ist in a2db1de5 integriert.

**Patchbewertung:** Verlinkter notes-691-outbox-route-quota.patch hat den bestätigten SHA-256 dd760e07…ff3b, ist historisch und auf aktuellem Baumwerk nicht direkt anwendbar. Aktueller Wartespezialzweig erstattet nur den LAN-Versuch. Keine erneute Übernahme.

**Verbleibend:** Frischen Ziel37-Kandidaten mit WorkDatabase_Impl-Konstruktor in genau dessen DEX prüfen; native LAN-/Upgrade-/ältere-Android-Matrix und danach produktiven Zielwechsel/signierten Artefaktnachweis.

**Nächster konkreter Schritt:** Alten Quotenpatch nicht erneut einspielen. Ziel35 nicht ungeprüft hochsetzen; mit korrigiertem aktuellen Validierungsartefakt an nativer Matrix fortsetzen.

### Tatsächliche Prüfung / Nachweisgrenze

- Artefaktparse/hash/Anwendungscheck ausgeführt; integrierten LAN-Wartezweig und separate Ziel37-Manifest-/Proguard-Regeln im heutigen Code gelesen. 46/46 Release-JVM sind Codex-Beleg vom 28.11., kein neuer eigener JVM-Lauf.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/build.gradle.kts)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/proguard-rules.pro)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/target37/AndroidManifest.xml)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/baum/Baumwerk.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/contracts/notes-691-target37-migration.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/691#issuecomment-7057311658)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/691#issuecomment-7228161134)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/691#issuecomment-7244204389)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#711](https://github.com/maik3531/Magnolie-Organizer/issues/711) – Rest #707: GitLab-Speicherschutz an bestehenden Publisher anbinden und live abnehmen

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Speicherwächter und Registry-Clientvorbereitung sind integriert; ursprünglicher Publisheranschluss bleibt offen.

**Patchbewertung:** Kein offener Patch für die bereits übernommene Basis. Der im Issue noch laufend genannte Windows-Workflow44653520089 ist tatsächlich erfolgreich beendet.

**Verbleibend:** Bestehenden privaten Publisher anbinden, Altclient-/APT-Übergang und echten Veröffentlichungswechsel getrennt abnehmen.

**Nächster konkreter Schritt:** Keine zweite Releaseimplementierung erfinden. Erfolgreichen historischen Workflow als erledigt markieren, nicht als heutige Paketfreigabe.

### Belege

- tools/gitlab_release_storage.py
- tools/release_git_guard.py
- docs/RELEASE-STORAGE.md
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/actions/runs/44653520089)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#721](https://github.com/maik3531/Magnolie-Organizer/issues/721) – Mac/iPhone: AirPlay-Bildschirmspiegelung mit UxPlay integrieren und nativ prüfen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** UxPlay-Empfänger, native Start/Stop/PIN-Anbindung, Abhängigkeitsbündelung und getrennte Apple-Kopieranschlüsse sind im aktuellen Mac-Quellbaum.

**Patchbewertung:** 25c5a849 und nachfolgende Kalender-/Kontakte-/Erinnerungspatches sind historische integrierte Quellen. AirPlay selbst transportiert Bildschirm/Ton; die Datenschnittstellen bleiben getrennt.

**Verbleibend:** Aktuelle ARM/Intel-Bundles mit echtem iPhone: Kopplung/PIN, Bild/Ton, Rotation, Unterbrechung/Neuverbindung; Signierung und Paketabnahme separat unter #810.

**Nächster konkreter Schritt:** Vorhandenen Empfängerpatch nicht wieder anwenden. Alte Formulierung „Swift noch nicht kompiliert“ durch spätere gebundene #104-Teilnachweise einordnen, ohne heutige Geräteabnahme zu behaupten.

### Tatsächliche Prüfung / Nachweisgrenze

- 27/27 AirPlay-Bündel-/Toolvertragsprüfungen bestanden.
- Aktuelle Mac-Hostgruppen für Kalender-, Kontakte-, Notes- und Erinnerungskopien bestanden. Keine echte iPhone-Gegenstelle in diesem Audit.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/AIRPLAY.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/tools/airplay_bundle.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/MacBeta/main.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/721#issuecomment-7186480066)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7194448337)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#749](https://github.com/maik3531/Magnolie-Organizer/issues/749) – Medienabgleich: Originalformate über JPEG/PNG und MP4/MOV hinaus, einschließlich iPhone

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Statisches WebP und die begrenzte 24-Bit-BMP-Variante sind inzwischen produktiv erkannt; der anfängliche Issuebody beschreibt hier einen alten Stand. TIFF/WebM/MKV/AVI/HEIC/HEIF besitzen gezielte private Empfangsproben, keine Vollformat-/Sender-/Macfreigabe.

**Patchbewertung:** Kein noch anzuwendender direkter Patch. Vorhandene WebP/BMP-Korrekturen nicht erneut schreiben oder als weiterhin fehlend melden; Formatmatrix präzise auf Sender/Empfänger/Variante/Gegenstelle begrenzen.

**Verbleibend:** Weitere konkrete Varianten in regulären Sende-/Empfangspfaden, native Windows/Mac/iPhone-Fähigkeiten und bytegleiche Übertragung/Restore; animiertes WebP bleibt im normalen Sender bewusst abgewiesen.

**Nächster konkreter Schritt:** WebP/BMP als umgesetzt kennzeichnen, Tests weiterverwenden. Private Linux-Empfangsnachweise nicht in allgemeine Formatunterstützung oder iPhone-Hintergrundsync umdeuten.

### Tatsächliche Prüfung / Nachweisgrenze

- NEU: 13/13 WebP-/BMP-Produktprüfungen auf e7175d1 bestanden: echte dekodierte Bytes, Metadaten-/Byteerhalt, Größen-/Dimensions-/Containernegative. Keine neue vollständige Übertragungs- oder physische iPhone-Probe.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/bin/magnolie_media_mime.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_media_original_webp.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/pruefungen/test_media_original_bmp.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/749#issuecomment-7060389173)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/749#issuecomment-7060424783)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/749#issuecomment-7070497209)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/749#issuecomment-7070519335)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/749#issuecomment-7186480800)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#785](https://github.com/maik3531/Magnolie-Organizer/issues/785) – Mac-Importparität: aktuelle OR6-/Dateiparser und vollständige native Importwege anbinden

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Klassische Dateiimporte einschließlich OR6, isolierter privater Parserprozess, Sprach-/Zeitkontext und UI-/Speicherübergabe sind vorhanden.

**Patchbewertung:** Die verlinkten Parser-/Runtime-/Hostpatches sind integriert; aktuelle Importhelferprüfung ist grün. Bridgeinventar benennt gesamtarchiv_waehlen und import_lokal weiterhin ausdrücklich als nicht unterstützt.

**Verbleibend:** Vollständiges .magnolie-Gesamtarchiv mit Kennwort/Integrität/Recovery und tatsächliche lokale Mac-Quellwahl; native Picker/Save/Reopen sowie Monterey-/ARM-/Intel-Paketmatrix.

**Nächster konkreter Schritt:** Keine alten Importdateien über aktuelle Parserprojektion legen. Die beiden noch unsupported Bridgebefehle gezielt implementieren; gebundelte aktuelle Parserbasis erhalten.

### Tatsächliche Prüfung / Nachweisgrenze

- 20/20 Importhelfergruppen auf aktuellen Quellen bestanden, einschließlich OR6/ZIP/ICS-Farben/Nextcloud-Geburtstage, manipulierter Quellen und Outputgrenzen.
- Aktueller Mac-Datei-/Kalender-/Alias-Hostvertrag bestanden; native Dialoge nicht ausgeführt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/BRIDGE-COVERAGE.md)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/tools/project_import_helper.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/MacBeta/main.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/785#issuecomment-7186492012)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7243357820)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#786](https://github.com/maik3531/Magnolie-Organizer/issues/786) – macOS-Systemkonten: echten Apple-Kalender-, Kontakt- und Erinnerungsabgleich anbinden

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Bewusst freigegebener manueller Dreiwege-Feldabgleich bestehender gebundener Apple-Datensätze samt verschlüsseltem Journal und unabhängigem Readback ist vorhanden.

**Patchbewertung:** d57ef304/a0714589 sind integrierte Teilumsetzung. systemAccountSyncImplemented bleibt für Vollparität zu Recht false; bestehende Kopierherkunft allein erteilt keine Schreibfreigabe.

**Verbleibend:** Geführte Recovery unsicherer Writes/Teil-ACKs und Freigabenverwaltung verschwundener Quellen; Create/Delete, neue lokale Einträge, Serien/Alarme/weitere Felder und Automatik. Echter Provider-/iCloud-/iPhone-Rundlauf separat. Apple Notes bleibt Textkopie.

**Nächster konkreter Schritt:** Vorhandene Teilpatches nicht doppelt anwenden. Restfunktion an gespeicherte Basis und Journal binden; keinen blinden Retry oder Journalverlust als Abkürzung.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle projizierte Transaktion: 107 EN/DE-Prüfaussagen bestanden, bewusst synthetische Provider- und Diskantworten.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/SystemAccountSync.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Sources/BetaCore/SystemAccountSyncLedger.swift)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/Projection/system-account-sync.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/786#issuecomment-7186492778)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#791](https://github.com/maik3531/Magnolie-Organizer/issues/791) – Android-Tablet: Kontakte und Termine direkt aus Android übernehmen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Direkter lesender Android-Kontakt-/Kalenderimport mit Herkunftsschema 2, SaveACK, Mengen-/Zeit-/Sitzungsgrenzen und Erhaltung lokaler Änderungen ist vorhanden.

**Patchbewertung:** Originalpatch identisch zu #682; fünfteiliger Provider-Testpatch vollständig und hashgleich. Direkte Kopie ist keine bidirektionale Providersynchronisation und benötigt Notes/KDE Connect nicht.

**Verbleibend:** Zweite Kontaktquelle/Isolation, ungesyncte lokale Serienausnahmen, Abbruch blockierter Binder-Abfragen und physische Bedien-/Datenmatrix.

**Nächster konkreter Schritt:** Vorhandenen Kopier-/Providerpatch nicht nochmals übernehmen. Bereits belegte READ/Widerrufstests nicht unnötig wiederholen; offene konkretere Providerfälle priorisieren.

### Tatsächliche Prüfung / Nachweisgrenze

- 46 aktuelle Systemimport-/Anhangs-Hostprüfungen und 195 Webchecks bestanden.
- API-35-READ-Dialoge und Entzug bei aktivem RawContacts-Cursor sind bereits in #121 dokumentiert; heute keine neue native Wiederholung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/src/main/java/io/gitlab/maik3531/magnolietabletbeta/AndroidSystemSources.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/web/system-import.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/src/androidTest/java/io/gitlab/maik3531/magnolietabletbeta/NativeSystemProviderSmoke.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/791#issuecomment-7191677800)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/121#issuecomment-7234950643)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#810](https://github.com/maik3531/Magnolie-Organizer/issues/810) – macOS und Android-Tablet: reproduzierbare signierte Pakete für den Gesamtrelease

**Einordnung:** Implementierungsrest

**Aktueller Stand:** Mac baut weiterhin ad-hoc-signierte Entwicklungsbundles; Tablet-Release-Tasks werden bewusst abgewiesen.

**Patchbewertung:** Die vorhandenen Quellen/Debugbelege enthalten keinen vollständigen Produktionssignierweg. Das ist ein offener Lieferumfang, kein durch erneutes Anwenden der früheren Kandidatenpatches lösbares Problem.

**Verbleibend:** Separate reproduzierbare Produktionspipeline: Developer-ID/Notarisierung und App-/Helper-Abschluss für beide Mac-Architekturen; beständiger eigener Tablet-Schlüssel/Upgradeidentität und Abnahme exakt signierter Bytes.

**Nächster konkreter Schritt:** Debug-/Ad-hoc-Nachweise nicht als Releasefreigabe übernehmen. Produktionsweg als begrenzten Folgepatch in diesem Issue fertigstellen, bevor finale Paketprüfung beginnt.

### Tatsächliche Prüfung / Nachweisgrenze

- Statische Signier-/Release-Gates sowie Mac-Hosttest zur Entwicklungsidentität geprüft. Keine Signatur erzeugt und kein Paket veröffentlicht.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/tools/build_dev.py)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/app/build.gradle.kts)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/810#issuecomment-7209720883)

**Bearbeitungskoordination:** Kein aktueller unabgeschlossener Codex-Bearbeitungsvermerk im gelesenen Thread.

## [#849](https://github.com/maik3531/Magnolie-Organizer/issues/849) – Notes-Kopfzeile: Bluetooth-Funk und Rechnerwechsel mit mehreren Paarungen abnehmen

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Notes-Kopfzeile und WLAN-Teilabnahme sind vorhanden; offene Kriterien betreffen echtes RFCOMM, zwei Rechneridentitäten und langsame/offline Fernziele.

**Patchbewertung:** Keine noch anzuwendende Patchdatei im Thread. Der zugehörige #148-Patch/Rotation ist bereits übernommen; echte Funk-/Mehrpartnerabnahme bleibt nötig.

**Verbleibend:** Echte RFCOMM-Geräte, isolierter Zwei-Rechner-Wechsel mit getrennten Warteschlangen und Fernziel-Rotation einschließlich Widerruf/Ablauf.

**Nächster konkreter Schritt:** Hardware-/Mehrpartnertestplan abarbeiten; manuelle Kopfzeile nicht nochmals bauen. Transportübergreifende Automatik bleibt getrennt in #128.

### Tatsächliche Prüfung / Nachweisgrenze

- Quellprüfung aktueller Kopf-/Fernroutenpfade. Keine neue Bluetooth-Funkprobe oder Änderung einer persönlichen Paarung.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/ui/TelefonKopf.kt)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/baum/Baumwerk.kt)

**Bearbeitungskoordination:** Kein neuer laufender Bearbeitungsvermerk im abgerufenen Thread. Ältere Implementierungsvermerke gelten nicht pauschal als aktuelle Reservierung.

## [#853](https://github.com/maik3531/Magnolie-Organizer/issues/853) – Internationale Festtagswasserzeichen: tatsächliche regionale Festtermine und neue Magnolie-SVG-Motive

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Zwölf-Länder-Testhandoff während dieses Audits in main89c82367 übernommen. Eigener Nachtrag bindet exakt die fünf geänderten Testdateien; Produktlogik unverändert.

**Patchbewertung:** Beide Testpatches zuvor geordnet auf e7175d1 anwendungsgeprüft, nun durch Codex bytegleich übernommen; nicht erneut einspielen.

**Verbleibend:** Installierte macOS-App, physisches Tablet und Produktionspakete sowie weitere ausdrücklich offene Festtagsumfänge.

**Nächster konkreter Schritt:** Aktuellen main mit bereits enthaltenem 89c82367 verwenden; Host-/native Handoffprüfungen als erledigt führen. Keine erneute Motivimplementierung.

### Tatsächliche Prüfung / Nachweisgrenze

- Eigene geordnete Anwendungsprüfung beider Handoffpatches auf e7175d1 bestanden.
- Codex-Nachweis7253009803: WKWebView102, Android102 nationale/29 kulturelle/7 Adventfälle; Host825/196. Nicht in diesem Audit selbst nativ ausgeführt.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/853#issuecomment-7252895564)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/853#issuecomment-7252921309)
- magnolie-organizer/web/appearance.js
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/853#issuecomment-7253009803)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#860](https://github.com/maik3531/Magnolie-Organizer/issues/860) – Internationale Feiertage und Schulferien: weitere Länder und amtliche Quellen prüfen

**Einordnung:** Externer Anbieter

**Aktueller Stand:** Produktguards und CZ-Landesauswahl einschließlich Mac/Tablet sind integriert. Externe Quellenkorrekturen und Anbieterimport bleiben separat. Guyane ist inzwischen zusätzlich durch Codex im echten lokalen Anbieterimport bestätigt (Kommentar 7253048619).

**Patchbewertung:** Sechs Datenpatches (PL/CZ/CO/GP/MQ/GY) gemeinsam auf exakt166 Anbieter-CSV-Blobs angewandt und byteidentisch zurückgenommen; 156 betroffene UUIDs kollisionsfrei, 36 gesetzliche Feiertagsdateien unverändert. API-CLI-Patch gehört in eigenes Repository.

**Verbleibend:** Öffentliche Anbieterübernahme/Deployment; vollständiger 36-Länder-Nachweis noch offen. Lauf 46241418516: Build und Import erfolgreich, Datenrückvergleich gescheitert trotz 13.931/13.931 UUIDs und keiner fehlenden/zusätzlichen Kennung; mindestens eine Wertabweichung muss getrennt geklärt werden. Die aktuell bereits begonnene Länder-/Spracherweiterung ist ein anderer Bearbeitungsumfang.

**Nächster konkreter Schritt:** Datenpatches nicht auf Magnolie-main anwenden. Vorliegende unabhängige kombinierte Prüfung für Übernahme verwenden.

### Tatsächliche Prüfung / Nachweisgrenze

- 166 aktuelle CSV-Gitblobbindungen zur Anbieterbasis a42b3974 geprüft.
- Sechs Datenpatches gemeinsam angewandt und vorwärts/rückwärts byteidentisch geprüft.
- PL83/83, CO49/49, GP147/147, MQ120/120, GY1312/1312.
- 156 betroffene UUIDs im gesamten CSV-Bestand jeweils einmal; 36 gesetzliche Feiertagsdateien unverändert.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7252777362)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7252923598)
- [Quelle](https://github.com/openpotato/openholidaysapi/pull/85)
- [Quelle](https://github.com/openpotato/openholidaysapi.data/pull/207)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7253048619)
- [Quelle](https://github.com/maik3531/openholidaysapi/actions/runs/46241418516)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#864](https://github.com/maik3531/Magnolie-Organizer/issues/864) – Polnische Schulferien 2026/27: OpenHolidays-Quelldaten mit falschen Regionen und fehlenden Zeiträumen

**Einordnung:** Externer Anbieter

**Aktueller Stand:** Polnischer Datenfehler und geprüfter CSV-Korrekturpatch bleiben beim externen Anbieter offen.

**Patchbewertung:** Patch ist auf der aktuellen geprüften OpenHolidays-Datenbasis anwendbar; unabhängiger Node-Prüfer erneut83/83, gemeinsame UUID-/Rücknahmeprüfung mit #860 bestanden.

**Verbleibend:** Korrigierte öffentliche Anbieterantwort und gebundene Produktabdeckung nachhalten.

**Nächster konkreter Schritt:** Bestehenden externen CSV-Patch verwenden; keinen zweiten Magnolie-Produktpatch dafür erfinden.

### Tatsächliche Prüfung / Nachweisgrenze

- PL83/83 und kombinierter Datenpatch-/UUID-/Rücknahmenachweis.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/864#issuecomment-7243093648)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/864#issuecomment-7243105335)

**Bearbeitungskoordination:** Dieser Review beansprucht keine parallele Implementierung. Aktuelle Issue-Vermerke vor Folgearbeiten lesen.

## [#872](https://github.com/maik3531/Magnolie-Organizer/issues/872) – Desktop-Festtagsmotive brauchen ein ausdrücklich gewähltes Kalenderland

**Einordnung:** Native / installierte Abnahme

**Aktueller Stand:** Ausdrückliche Kalenderland-/Regionsherkunft ist in Desktop und beiden Portprojektionen vorhanden; Anschrift, Sprache und Providerantwort setzen den Nachweis nicht.

**Patchbewertung:** Der Originalpatch ist am Basisindex e7175d1 exakt rückwärts anwendbar und daher bereits enthalten. Codex-Abschlüsse nennen Desktop f1a71439, Mac ca173cc4 und Tablet feb0cd17; kein fehlender Quellpatch.

**Verbleibend:** Installiertes macOS/WKWebView und physisches Tablet mit gebundenem Paket; keine fehlende Desktop-/Portquellübernahme.

**Nächster konkreter Schritt:** Originalpatch nicht noch einmal anwenden; nur die genaue native Restmatrix fortführen.

### Tatsächliche Prüfung / Nachweisgrenze

- Aktuelle Mac-/Tablet-Hostprojektionen prüfen bewusste Land-/Regionsauswahl; Tablet 195 Checks bestanden.
- Frühere API-35- und Linux-Save/Reopen-/PDF-Nachweise sind im Issue getrennt dokumentiert.

### Belege

- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/magnolie-organizer/web/anwendung.js)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-macOS-Beta/tests/recovery_regressions.mjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/blob/e7175d169afd62c094214363602397866f769608/Magnolie-Organizer-Android-Tablet-Beta/tests/web.test.cjs)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/872#issuecomment-7250159519)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/872#issuecomment-7250340516)
- [Quelle](https://github.com/maik3531/Magnolie-Organizer/issues/872#issuecomment-7250410344)

**Bearbeitungskoordination:** Mehrere Codex-Bearbeitungsvermerke sind jeweils durch anschließende Abschlusskommentare erledigt; letzter Tabletabschluss 29.11.2026 04:02:23 UTC.
