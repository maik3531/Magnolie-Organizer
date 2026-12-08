# CalDAV #441 – Identität von Kontaktgeburtstagen

## Ergebnis und Übernahme

Der Identitätstest ist entwickelt und auf zwei Produktständen ausgeführt.
**Die Produktlücke bleibt reproduzierbar: 20 neue Sicherheitsanforderungen
scheitern, vier neue positive Kontrollen bestehen.** Es gibt weder `xfail`
noch `skip` noch eine Umdeutung des fehlerhaften Erfolgs zum Sollverhalten.

Der reine [Testcommit `a014e4f9`](https://github.com/maik3531/Magnolie-Organizer/commit/a014e4f9fd7b6094edfbdcde5ab4e9efe239fa60)
enthält ausschließlich [test_nextcloud_birthday_identity.py](test_nextcloud_birthday_identity.py).
Er basiert auf `main` `70a604472e15420cc06be216391fb8e9c52ca368` und liegt
auf dem Zweig `work/441-contact-identity-test-20261208`. Er ist ein reproduzierbarer
Testpatch für die offene Arbeit in [#441](https://github.com/maik3531/Magnolie-Organizer/issues/441),
kein Laufzeitfix und noch kein grüner Übernahmekandidat für `main`.

Die Veröffentlichung über die GitHub-Anbindung erzeugt eine neue Commit-ID.
Der Quellbaum `0e4009aae3c40f609f39a2fd1e64f6f51392d7b4` ist identisch mit
dem tatsächlich geprüften lokalen Testcommit
`4b60481f8497bb0d2c871ead2e777f2350a17005`; Testdatei und Testprotokolle
bleiben bytegleich. Die Zuordnung ist in `results.json` festgehalten.

Der frühere Teilguard
[`52376279`](https://github.com/maik3531/Magnolie-Organizer/commit/52376279bfe714863da8586dcdff91d01e134b5b)
wurde nur zum Vergleich mit `git apply` auf die aktuelle Basis angewendet.
Er ist **nicht** Bestandteil dieses Testpatches. Seine zusätzlichen 14
Regressionen bestehen weiterhin. Die vollständige DAV-Methode des angewendeten
Teilguards ist textgleich mit der Methode im ursprünglichen Kandidaten;
DAV-Adapter, Cleanup-Modul und bestehendes Test-Harness haben auf beiden
Basen dieselben Git-Blobs.

## Was der Test nachweist

Der echte ICS-Parser liefert die Legacy-Ressourcen als `jahrestage`.
Die Linux-DAV-Orchestrierung lässt sie bei vorhandenen lokalen
Kontaktgeburtstagen durch, obwohl ihre Identität nicht passend belegt ist.
Der Kalendermerge verarbeitet anschließend nur das Terminarray. Eine
unterlassene Dublettenlöschung bedeutet deshalb nicht, dass der Geburtstag
übernommen oder mit dem richtigen lokalen Datensatz abgeglichen wurde.

In allen 20 neuen Negativfällen wurde tatsächlich beobachtet:

- kein `NextcloudError`;
- `ok=True` und ein Aufruf von `App.syncFertig`;
- initialisierte bzw. fortgeschriebene Kalenderzustände im Rückgabewert;
- keine entsprechende Verarbeitung des unbelegten Geburtstags.

Beim bereits initialisierten Kalender werden zusätzlich die übergebenen
Kalendermetadaten verändert. Dies ist ein Befund am Rückgabe-/Eingabezustand
des getesteten Backendaufrufs, kein Nachweis dauerhaft gespeicherter Buchdaten.

Der Zweikalenderfall zeigt die praktische Grenze der Vorabprüfung:

| Erster Kalender | Zweiter Kalender | Beobachtung auf beiden Ständen |
| --- | --- | --- |
| Ausstehender neuer Termin | Fremder Legacy-Geburtstag | Ein tatsächlicher Aufruf von `dav.put`, anschließend Erfolg für den gesamten Lauf. |
| Zwei korrekt belegte Kontaktgeburtstagskopien | Fremder Legacy-Geburtstag | Eine Dublette wird im synthetischen Provider gelöscht; ein verschlüsseltes Cleanup-Archiv entsteht und die lokale Kopie wird auf `original` umgebunden; anschließend Erfolg. |

Die Löschung betrifft die **korrekt belegte Dublette im ersten Kalender**.
Es wird keine Löschung des fremden Geburtstags und kein tatsächlicher
Anwenderdatenverlust behauptet. Der Fehler ist die bereits ausgeführte
Kalendermutation trotz des unbehandelten zweiten Bereichs.

## Testmatrix

Die ersten acht Varianten laufen jeweils als Erstimport und bei bereits
initialisiertem Kalender, insgesamt 16 Fälle:

| Variante | Fehlender oder widersprüchlicher Identitätsnachweis |
| --- | --- |
| Anderer Kontakt | Andere logische UID und anderes Datum. |
| Gleicher Name und Geburtstag | Trotzdem eine andere logische UID. |
| Andere Kalenderquelle | Gleiche UID und gleiches Datum gehören zu einer anderen Quelle. |
| Passender DAV-href | Die lokale logische UID widerspricht der geparsten Remote-UID. |
| Zufällig UID-förmige Ressourcenreferenz | Keine passende logische Quellenbindung; abweichende lokale UID. |
| Anderer Tag | Das vorhandene lokale Datum repräsentiert den Remote-Geburtstag nicht. |
| Anderes bekanntes Jahr | Gleicher Monat/Tag genügt nicht zum Verwerfen des Geburtsjahrs. |
| Zwei Kontaktbesitzer | Dieselbe Quellen-/UID-Bindung wird von zwei Kontakten beansprucht. |

Dazu kommen vier einzelne Negativfälle: dieselbe UID in zwei Ressourcen;
gebundener und fremder Geburtstag zusammen mit VEVENT/VTODO in einer
Ressource; sowie die beiden beschriebenen Zweikalenderfälle.

Jede `kontaktId` hat einen tatsächlichen synthetischen Eintrag in `kontakte`.
Die Varianten testen daher keine versehentlich verwaisten Kontakt-IDs.
Gleichnamigkeit und Datumsabweichungen werden nicht als Beweis einer
tatsächlich falsch identifizierten Person ausgegeben.

Die vier positiven Kontrollen prüfen jeweils Erst- und Wiederholungslauf:
eindeutig gebundener Einzelgeburtstag, umgezogener href bei gleicher
Quelle/UID, jahrfreier `--02-29` und gewöhnlicher jährlicher Termin ohne
Kontaktbindung. Sie erhalten lokale Identität, Typ, Datum und persönliche
Felder und erzeugen keine Schreib-/Löschaufrufe. Der href-Fall verlangt
keine unveränderten alten Ressourcenmetadaten und beweist auch noch keine
Neubindung von href oder ETag.

## Tatsächlich ausgeführte Prüfungen

Linux, Python 3.12.16, pytest 9.2.0, cryptography 50.0.0,
`TZ=Europe/Berlin`, automatische zusätzliche Pytest-Plugins deaktiviert.

| Produktstand | Neue Identitätsfälle | Bestehende Kontrollen | Gesamtlauf |
| --- | --- | --- | --- |
| `main` `70a60447` | 20 rot, 4 grün | 52/52 grün | 20 fehlgeschlagen, 56 bestanden; Exit 1 |
| Dieselbe Basis + Teilguard `52376279` | 20 rot, 4 grün | 66/66 grün | 20 fehlgeschlagen, 70 bestanden; Exit 1 |

Die angrenzenden fünf Testdateien prüfen die Jahrestagssperre,
DAV-Geburtstagsbereinigung, Dublettenplanung, verschlüsselte
Wiederherstellung und Nextcloud-Geburtstagskodierung. Die bekannten
jahrlosen Cleanup-/Recovery-Regeln bleiben als Gegenproben erhalten.

Unveränderte vollständige Ausgaben und maschinenlesbare Quellenbindung:

- [main.log](../../pruefnachweise/caldav-contact-identity-441/main.log)
- [previous-guard.log](../../pruefnachweise/caldav-contact-identity-441/previous-guard.log)
- [results.json](../../pruefnachweise/caldav-contact-identity-441/results.json)

Testdatei: Git-Blob `91f96ad8ce192c6fb1f40c57a7fbcd1fe24fc191`,
SHA-256 `5c256fee664095ce11393f4243de0788a5d91bcacc40ede1850b26b46ee571dc`.
Die Ergebnisse wurden nach der unabhängigen Durchsicht und Korrektur der
Testorakel mit diesen Dateibytes erzeugt. Die abschließende Quelländerung
betrifft keine Produktdatei.

## Wiederholung und nächster Implementierungsschritt

Auf dem Testzweig, mit pytest und cryptography in einer isolierten
Python-Umgebung, vom Repositorywurzelverzeichnis aus:

```bash
TZ=Europe/Berlin PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q --tb=short \
  magnolie-organizer/pruefungen/test_nextcloud_birthday_identity.py \
  magnolie-organizer/pruefungen/test_nextcloud_anniversary_scope.py \
  magnolie-organizer/pruefungen/test_dav_birthday_cleanup.py \
  magnolie-organizer/pruefungen/test_calendar_birthday_dedup.py \
  magnolie-organizer/pruefungen/test_calendar_birthday_cleanup.py \
  magnolie-organizer/pruefungen/test_nextcloud_ics_birthdays.py
```

Für den isolierten Vergleich des vorherigen Guards:

```bash
identity_root=$(mktemp -d)
git worktree add --detach "$identity_root/guard" a014e4f9fd7b6094edfbdcde5ab4e9efe239fa60
git show --format= --binary 52376279bfe714863da8586dcdff91d01e134b5b > "$identity_root/previous-guard.patch"
git -C "$identity_root/guard" apply --check "$identity_root/previous-guard.patch"
git -C "$identity_root/guard" apply "$identity_root/previous-guard.patch"
```

Im so vorbereiteten Arbeitsverzeichnis denselben Pytest-Befehl ausführen.
Exit 1 ist der nachgewiesene aktuelle Produktbefund; er darf nicht mit
`xfail`, `skip` oder einer pauschalen Fehlerunterdrückung verdeckt werden.

Der nächste Quellpatch muss für jeden Legacy-Geburtstag seine belegte
Repräsentation innerhalb der aktuellen Kalenderquelle prüfen, bevor einer
der ausgewählten Kalender mutiert oder Erfolg meldet. Ein pauschaler
Aufruf von `plan_birthdays()` reicht nicht: Ein gültiger Einzelgeburtstag
erzeugt dort keinen Dublettenplan. Jahrlose Kopien, Ressourcenbewegungen
und bestehende Archiv-Recovery benötigen ausdrücklich erhaltene Regeln.
Sichere zusätzliche REPORTs oder bekannte UID-Mehrdeutigkeitsfehler sind
zulässig. Bei späterer vollständiger typisierter Synchronisation sind die
Blockier-Erwartungen durch ebenso strenge Import-/Merge-Erwartungen zu
ersetzen, die jeden Remote-Jahrestag erhalten und seine Identität belegen.

## Grenzen und andere Editionen

Parser, DAV-Orchestrierung und Cleanup laufen als tatsächlicher Produktcode.
Transport, Zugangsdatenzugriff, Fenster-/Snapshot-Callbacks, Speicherpfad
und Verschlüsselungsschlüssel sind synthetisch. Der PUT-Nachweis zeigt den
Writer-Aufruf; der Testprovider persistiert den Upload nicht als vollständigen
Serverzustand. DELETE verändert dagegen seinen synthetischen Bestand.
Ein dauerhafter Buch-SaveACK, echte Konten, native GUI-/Paketabnahmen und
eine Serverabnahme gehören nicht zu diesem Prüfnachweis.

Die Windows-Quellgegenprüfung fand einen getrennten typisierten Pfad:
`NextcloudCalendarSync.SyncAsync` verarbeitet Termine und Jahrestage,
prüft ihre UIDs und führt beide Arrays durch `MergeArray`. Daraus wird
weder derselbe Linux-Fehler noch eine bestandene Windows-Abnahme abgeleitet.
Der vollständige Linux-Jahrestagsmerge einschließlich ETags, Baselines,
Konflikten, Tombstones und dauerhaftem SaveACK bleibt in #441 offen.
