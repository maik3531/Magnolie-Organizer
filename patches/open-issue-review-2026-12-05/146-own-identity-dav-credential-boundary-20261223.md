# #146 – Credentialwechsel zwischen nativer DAV-Auswahl und Bestätigung (23.12.2026)

Basis: main a4a251c755c5932cd89ffca81baa2ba1d8c39ee0; neun unveränderte Vorpatches in der Reihenfolge des [Bestätigungsberichts](146-own-identity-dav-confirm-20261223.md). Eigene Teilreservierung 7982958359.

## Reproduktion und Änderung

Im noch nicht aktivierten Kandidaten verglich die native Bestätigung zwei vollständige CardDAV-Beobachtungen vor und nach dem Dialog. Die lokale Kontogeneration bleibt bei einer externen Credentialänderung im synthetischen Secret-Service unverändert; jede einzelne Beobachtung prüft ihre eigene prozesslokale Credentialrevision, gibt sie aber nicht an den Vergleich zurück. Identische Principal-/UID-/ETag-/Digest-Antworten erlaubten deshalb die Bestätigung über einen beobachteten Credentialwechsel hinweg.

Der additive Patch übernimmt die ohnehin berechnete, prozesslokal HMAC-gebundene Revision in NativeDavObjectEvidence (repr=False). Die bestehende Dataclass-Gleichheit vergleicht sie bei der nativen Bestätigung. Keine neue Netz- oder Keyring-Abfrage, keine Abfrage unter der Buchsperre, kein Secret, keine dauerhafte Credential-Revision in der privaten Ablage und kein neues Schreibrecht. Unveränderte Credentials bleiben bestätigbar.

## Prüfungen

[CI-only Commit](https://github.com/maik3531/Magnolie-Organizer/commit/6ede123cb73f0079318398faf5fbbdfa28f30fbf), [Originaljob 158374738758](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51270764099/job/158374738758), success. Exakte neun Vorpatchblobs geprüft, Git-Apply-Checks/-Anwendungen; neuer Test allein vor Produktänderung: **1 failed, 1 deselected**, 1.29 s, ausdrücklich DID NOT RAISE PermissionError. Nach vollständigem Zusatzpatch Git-Apply, Diffcheck, py_compile und **99 passed in 5.72 s** (2 neue + 97 vorhandene Tests: Bestätigung, Auswahl, Objekt). Neuer Patchblob ca80791ab6466106a628f3c5a617778bf865e102, SHA-256 383d69ca65b0ce3dbfaee9cf96b0ae161110fc190538c72afee68179615056f9. [Separater Guard](https://github.com/maik3531/Magnolie-Organizer/actions/runs/51270764049) storage und windows-update success am CI-only Baum, kein Windows-Paritätsnachweis. Lokaler Git-DNS-Fehler, Checkout-Node-20-DeprecationWarning. CI-only Workflow nicht übernehmen.

## Grenzen / Fortsetzung

Synthetischer Providertransport und Secret-Service, echte native Hostmethode und private Ablage; keine produktive Aktivierung oder reale Konten. Kein Nachweis für unbemerkte A-B-A-Wechsel oder dauerhafte Credentialkontinuität über Neustarts. Prozessrevision darf nicht als persistenter Herkunfts-Pin missbraucht werden. Nächster Teil: tatsächlichen nativen Provenienz-Pin mit expliziter Zustandsgrenze und verlässlich belegter Credentialkontinuität anbinden; wenn diese nicht nachweisbar ist, Identitätsnutzung halten statt unbemerkt freigeben, gewöhnliche Speicherung/Sync unverändert. Kein Keyring/Netzwerk unter Buchsperre; keine Pflichtbestätigung für gewöhnlichen Abgleich. Konkrete GTK-Auswahl, Restore-/Export-/Paketgate, Windows und persönliche Erinnerungsprojektion offen. Kein Fehler in veröffentlichtem Paket behauptet, keine vollständige #146-Lieferung, kein main-Merge, kein Release.
