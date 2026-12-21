# Optionale Ortssuche im Kontaktfeld

Eine native Anbindung kann `window.MagnoliePlaces` bereitstellen, sobald sie
Anfragen bearbeiten kann. Das Objekt muss für die Sitzung stabil bleiben.
Ohne aufrufbares `search` erscheint keine Option unter Einstellungen → Adressen.
Die ausgelieferte Oberfläche bindet keinen Anbieter ein. Der optionale
[Linux-Client](../../port-adapters/place-client.mjs) bleibt außerhalb des Webpakets.

```ts
type Anschrift = {
  strasse?: string; // einschließlich Hausnummer
  plz?: string;
  ort?: string;
  land?: string;
};

type Ortstreffer = Anschrift & {
  name?: string;
  postanschrift?: Anschrift & { name?: string; grossempfaenger?: boolean };
  besucheranschrift?: Anschrift;
  telefon?: string;
  website?: string;
  email?: string;
  lat?: number;
  lon?: number;
  entfernungMeter?: number; // ungerundet ab dem Suchmittelpunkt
  oeffnungszeiten?: string; // Zeilen durch LF, CRLF oder CR getrennt
};

type Suchauftrag = {
  kategorie: string;
  suchbegriff: string;
  ort: string;
  ortExplizit: boolean;
} & (
  | { erweitert?: false; radiusKm?: never }
  | { erweitert: true; radiusKm: 1 | 5 | 10 | 25 | 50 | 100;
      position?: { lat: number; lon: number } }
);

interface Places {
  readonly preferences?: PlacePreferences;
  readonly hasDefaultPlace?: boolean;
  readonly online?: boolean;
  addEventListener?(event: "connectivitychange", fn: EventListener): void;
  removeEventListener?(event: "connectivitychange", fn: EventListener): void;
  locate?(optionen: { signal: AbortSignal }): Promise<{ lat: number; lon: number }>;
  search(auftrag: Suchauftrag, optionen: { signal: AbortSignal }): Promise<Array<string | Ortstreffer>>;
}

type Radius = 1 | 5 | 10 | 25 | 50 | 100;
type PlaceState = { enabled: boolean; radiusKm: Radius; revision: string };
interface PlacePreferences {
  read(options: { signal: AbortSignal }): Promise<PlaceState | null>;
  enable(revision: string | null, options: { signal: AbortSignal }): Promise<PlaceState | null>;
  setRadius(revision: string, radiusKm: Radius, options: { signal: AbortSignal }): Promise<PlaceState>;
  revoke(): Promise<PlaceState>;
}
```

## Optionale Gerätefreigabe in Linux und Windows

Nur ein vertrauenswürdiger Host darf `window.MagnoliePlaces.preferences` mit
allen vier Methoden bereitstellen. Anbieter und Schnittstelle bleiben über
die Sitzung identisch. Fehlt eine Methode, gilt wie bisher die Freigabe für
die Sitzung. Ein Fehler einer vollständigen Schnittstelle erlaubt keinen
Wechsel zur Sitzungsfreigabe. Ohne Bootstrap bleibt die Schnittstelle unbesetzt.

Der Host übersetzt den nativen, versionsgeprüften Stand in genau drei Felder.
`revision` ist die unveränderte native Revision (96 kleine Hexzeichen). Die
Webseite darf sie nur zurückgeben. Sie beweist weder eine Benutzerentscheidung
noch die Berechtigung zu einer Suche. Der Host prüft die Freigabe selbst vor
und während jeder Suche und Ortung. Er übernimmt keine Zustimmungsflags,
Kontakte, Orte, Suchbegriffe oder Koordinaten in die Präferenzen.

* `read` liest lokal nach dem Entsperren, auch offline. Bei erstmalig fehlender
  Datei bedeutet `null` aus/10 km ohne Revision. Ein unsicherer oder ungültiger
  Stand darf nie eine Freigabe ergeben. Beim Laden weder `prepare()` noch eine
  Bestätigung, Suche oder Ortung auslösen. Ein bestätigtes `enabled: true`
  stellt ausschließlich die Verfügbarkeit des Globus und den Radius wieder her.
* `enable` läuft nur beim bewussten Anhaken. Für `null` zunächst nativ
  `prepare()` ausführen; nur einen gültigen ausgeschalteten Stand verwenden.
  Für bereits vorhandene Revisionen nie stillschweigend den aktuellen Wert
  einsetzen. `PlacePreferences.enable(revision)` holt die **einzige** lokale
  Bestätigung ein. Bei Ablehnung `null` liefern, bei Fehler oder Konflikt das
  Promise ablehnen. Erst nach erfolgreicher Speicherung den neuen Stand mit
  `enabled: true` und unverändertem Radius liefern. Ein Haken während der
  Bestätigung erlaubt bereits das Abwählen, aber noch keine Online-Suche.
* `setRadius` verwendet `set_radius` mit der zuletzt bestätigten Revision.
  Die Webansicht fasst `input` und `change` sowie Zwischenwerte während
  eines laufenden Schreibens zusammen. Sie sendet den letzten Wunsch erst
  mit der neuen Revision. Ein ausgeschalteter Rückgabestand sperrt sofort.
  Nach Schreibfehler bleibt die Suche gesperrt, bis `read` die bisherige
  Freigabe mit identischer Revision und identischem Radius bestätigt.
* `revoke` hat Vorrang, auch vor einem offenen Dialog oder einer laufenden
  Speicherung. Der Host ruft sofort `block()` und `stop()` auf, bricht auch
  Ortungen ab und führt `revoke()` im Hintergrund aus. Erst den dauerhaft
  ausgeschalteten Stand mit neuer Revision zurückgeben. Der Widerruf hat
  kein Abbruchsignal und läuft über einen Sitzungswechsel hinweg weiter.
  Bei einem Fehler bleiben Suche und erneutes Laden über dieselbe Schnittstelle
  gesperrt. Der Host muss die Sperre beibehalten und den Widerruf wiederholen.

Der Host muss Abbruchsignale bis zur nativen Entscheidung weitergeben, die
Auftragsgültigkeit vor der Veröffentlichung prüfen und alte Bestätigungen
bei Sperre oder Anbieterwechsel entwerten. Die Webansicht ignoriert verspätete
Antworten und verwirft den bisherigen Zustand beim erkannten Wechsel. Das
Ersetzen einer globalen JS-Eigenschaft löst selbst kein Ereignis aus. Ein Host
muss daher vor einem Austausch die alten Aufträge selbst stoppen.

## Verfügbarkeit und Standort

Die Freigabe bleibt bei einem Netzausfall erhalten. `navigator.onLine`
und die Ereignisse `offline`/`online` wirken unabhängig vom Anbieter. Dieser
kann zusätzlich `online` bereitstellen und nach jeder Änderung ein
`connectivitychange` auslösen. Bereits ein negatives Signal sperrt den Globus.
Ein **bestätigter** Netzausfall bei `search` oder `locate` kann auch als
Ablehnung mit `{ code: "OFFLINE" }` gemeldet werden. Die Sperre gilt dann
bis zu einem Online-Ereignis des Browsers oder einer positiven Statusmeldung
des Anbieters; ein weiterhin negatives Signal hat Vorrang. Leere Listen,
Einzelfehler und verweigerte Ortung gelten nicht als Netzausfall.

Offline werden laufende Anfragen und Ortungen abgebrochen, Treffer entwertet
und die lokalen Kontakte mit demselben Suchtext angezeigt. Bei Wiederverbindung
wird nur der Globus freigegeben. Es gibt keine aktiven Netzwerkproben.
`navigator.onLine` allein garantiert keine Erreichbarkeit des Dienstes.
Beim Entfernen der Ansicht werden die Listener abgemeldet.

`hasDefaultPlace: true` erlaubt die Suche ohne manuelle Ortseingabe. Beim
Linux-Client bedeutet das zunächst eine syntaktisch geeignete Absenderzeile.
Die endgültige Auflösung erfolgt lokal im Worker. Fehlt der Standardort,
öffnet der Globus die Erweiterung und fokussiert Ort/PLZ.
Solange diese automatisch geöffneten Felder keine manuelle Ortseingabe oder
erfolgreiche Ortung erhalten haben, darf der normale Parser einen ausdrücklich
genannten Ort übernehmen, etwa `Arbeitsamt Bautzen`. Ohne Ort, bestätigten
Standardort oder einmalige Position bleibt die Anfrage lokal.

Nur bei vorhandenem `locate` gibt es eine Schaltfläche für die einmalige
Ortung. Nur ihr Klick darf die Ortung anfordern. Keine IP-Ersatzortung und
keine Berechtigungen aus anderen Funktionen übernehmen. Der Anbieter muss
Abbruch und Ablehnung respektieren. Bei Ablehnung oder ungültigen Werten
bleibt die manuelle Eingabe möglich. Die Oberfläche übernimmt ausschließlich
endliche Zahlen in den Bereichen ±90° und ±180°. Erst Enter übermittelt
`position` für genau eine Suche mit leerem `ort`. Die Position verfällt auch
bei manueller Ortseingabe, Zuklappen oder Verlassen des Online-Modus.
Die hinterlegte Adresse bleibt unverändert.

## Suchtext, Ort und Umkreis

Nur im Online-Modus erscheint das Zahnrad im Kontakt-Suchfeld. Es klappt
darunter Ort/PLZ und Umkreis auf. Auf schmalen Seiten stehen die Felder untereinander.
Der Fokus wechselt ins Ortsfeld. Escape in einem der beiden Textfelder
klappt die Optionen wieder zu und fokussiert das Zahnrad. Nur ein bewusstes
Enter im Such- oder Ortsfeld startet eine Anfrage. Die Bestätigung einer
IME-Eingabe, das Tippen, die Radiuswahl und das Umklappen starten keine Suche.
Änderungen verwerfen laufende Anfragen, Treffer und ihre Aktionen.

- **Eingeklappt:** `ortsSuchauftrag(feld.value)` bleibt unverändert. Die Felder
  `erweitert` und `radiusKm` fehlen im UI-Auftrag. Für einen abweichenden
  gespeicherten Geräteradius ergänzt der Linux-Client ausschließlich an der
  Worker-Kopie `erweitert: true` und `radiusKm`. Sonst würde der Provider
  eingeklappt immer 10 km verwenden.
- **Manuell aufgeklappt:** `suchbegriff` enthält den vollständigen Inhalt des Suchfelds
  einschließlich Leerzeichen und Schreibweise. Der Parser liefert nur die
  Kategorie. Der Anbieter muss den Suchtext wörtlich verwenden und darf daraus
  keinen Ort abtrennen. Ein ausgefülltes Ortsfeld hat Vorrang. Bleibt es
  leer, gilt bei Gerätepräferenzen eine Einmalposition oder der ausdrücklich
  im Suchtext genannte Ort vor dem Standardort. Für einen Standardort bleiben
  `ort: ""` und `ortExplizit: false`.

### Linux: lokaler Standardort

Der Linux-Bootstrap reicht die optionale Lesefunktion `getDefaultPlace()`
an den Client weiter. Der Client fragt sie für die Verfügbarkeit und während
einer darauf angewiesenen Suche ab. Sie gilt nur im entsperrten Buch mit
aktiver Gerätefreigabe. Der Client speichert keine Kopie in Buch,
Gerätepräferenzen oder Browser-Speichern. Andere Anbieter erhalten diese
Funktion nicht über die Suchschnittstelle.

`ortsStandardort()` vergleicht das Ergebnis der reinen Textfunktion
`wetterOrtAusAbsender()` mit einer einzelnen vollständigen Zeile
`PLZ Ort` (fünf Ziffern außer `00000`, insgesamt unter 120 Zeichen).
Kein Wetterdienst. Mehrere Kandidaten, Inline-Text vor der PLZ, zusätzliche
Ziffern, Steuerzeichen, widersprüchliches Such- oder Heimatland und andere
Nachträge als eine einzelne Zeile `DE`, `Deutschland` oder `Germany` sperren
den Vorschlag. Es wird kein Ort aus anderen Kontakten abgeleitet.

Bei Enter erhält nur der lokale Worker die gefilterte Zeile als `standardOrt`.
Ausdrückliche Ortsangaben und Positionen erhalten dafür `""`. Die GTK-Brücke
erhält weder Absender noch Ortsangabe, Suchtext oder Position als Suchparameter.
Bei Text- oder Standardort ist die DE-Tabelle über `start`/`table` erforderlich. Ohne
eindeutige Übereinstimmung (z. B. `02619 Bautzen`) endet der Auftrag mit
`stop` vor jedem `range`. Das Ortsfeld erhält den Fokus, solange die Suche
noch fokussiert ist. Bis zur Änderung bzw. nächsten Sitzung wird der fehlende
Standardort nicht erneut versucht. Keine Suche startet automatisch.
`defaultChanged()` verwirft laufende Standardortsuchen und die Oberfläche
entfernt ihre Treffer. Bei Profilwechsel und Sperre gilt der Sitzungsreset.

Beispiele für zwei unterschiedliche Suchaufträge:

```json
[
  {"erweitert":true,"kategorie":"augenarzt","suchbegriff":"Augenarzt Thomas Köln","ort":"Bautzen","ortExplizit":true,"radiusKm":10},
  {"erweitert":true,"kategorie":"augenarzt","suchbegriff":"Augenarzt Thomas","ort":"Köln","ortExplizit":true,"radiusKm":25}
]
```

Der Umkreis startet bei 10 km. Ohne Gerätevertrag bleibt er nur im Arbeitsspeicher
und wird bei Widerruf, Sperre oder Buchwechsel zurückgesetzt. Bei Gerätefreigabe
wird der native Umkreis bei der nächsten Freigabe wieder verwendet. Ein
Anbieter muss den Umkreis um den Suchmittelpunkt anwenden. Der
eingegebene Freitext kann selbst persönliche Angaben enthalten. Der Anbieter
sollte bei Abbruch die Arbeit einstellen und eigene Zeit- und Antwortgrenzen
durchsetzen. Die Ansicht prüft die ersten 100 Einträge und zeigt nach der
Sortierung höchstens 30 davon an. Bisherige
Texttreffer bleiben auf 500 UTF-16-Codeeinheiten begrenzt. Leere und unbrauchbare
Einträge entfallen. Ein leeres Array steht für keine Treffer, ein abgelehntes
Promise für einen Fehler.

Bei `BUDGET` zeigt die Oberfläche keine Teilliste. Sie schlägt vor, den
Suchbegriff zu präzisieren oder den Umkreis zu verkleinern. Bei 1 km bleibt
nur der erste Vorschlag. Der gespeicherte Radius gilt auch bei geschlossenem
Zahnrad. Erst erneutes Enter startet die nächste Suche, ohne die bestehende
Freigabe erneut abzufragen.

## Trefferliste und Entfernung

Der Anbieter liefert die tatsächliche Entfernung zum gemeinsamen Suchmittelpunkt
in Metern, soweit bekannt. Ohne Mittelpunkt oder Messwert lässt er das Feld weg.
Die Oberfläche sortiert endliche, nichtnegative
Zahlen aufsteigend und rundet erst die Anzeige auf ganze Meter. Null Meter sind
gültig. Fehlende Werte, `null`, negative Zahlen, `NaN`, Unendlich und Zeichenketten
stehen ohne Entfernungsangabe am Ende. Bei Gleichstand und unbekannten Werten
bleibt die Reihenfolge des Anbieters erhalten.

Bei mehreren Treffern zeigt die linke Seite kurze Auswahlzeilen. Pfeil ab
wechselt vom Suchfeld in die Liste, Pfeil auf und ab bewegen den Fokus, Escape
führt zurück zum Suchfeld. Klick, Enter oder Leertaste wählen eine Zeile aus.
Die Detailkarte mit Öffnungszeiten und Aktionen erscheint rechts. Im kompakten
Tablet-Modus übernimmt `Tablet.openBookDetail` den Seitenwechsel. Ein einzelner
Treffer öffnet sich direkt. Auch in der kompakten Desktopansicht wird das
Detailblatt sichtbar, ohne einen lokalen Entwurf zu speichern oder zu
verwerfen. Das Alphabetregister und die Blätterecken bleiben
erhalten. Beim Wechsel zur lokalen Suche erscheint die bisherige Kontaktansicht.

## Teiltreffer und Aktionen

Alle Felder sind freiwillig. Schon ein Name, eine Teiladresse, eine gültige
Rufnummer, ein Koordinatenpaar oder Öffnungszeiten allein reichen aus.
Die Ansicht verwendet nur Textknoten. Sie ignoriert zusätzliche Felder wie
URLs, Befehle und Programmzuweisungen. Die Suchanfrage ergänzt keine fehlenden
Trefferdaten. Öffnungszeiten sind Anbietertext (maximal 1200 UTF-16-Codeeinheiten,
bis zu 14 nichtleere Zeilen ohne Steuer- oder Formatzeichen). Die Ansicht
berechnet keinen Öffnungsstatus.

Beispiel mit synthetischer Anschrift und Beispielzeiten, ohne Telefonnummer:

```json
{"name":"Bahnhof Bautzen","strasse":"Beispielplatz 1","plz":"02625","ort":"Bautzen","oeffnungszeiten":"Mo–Fr 08:00–18:00\nSa 09:00–12:00"}
```

- Eine Straße mit Nummer und ein Ort ermöglichen je nach Kontakteinstellung
  **Karte** oder **Route**. Erst der Klick startet die bestehende Kartenaktion.
  Sie verwendet wie bei Kontakten den konfigurierten Dienst und für Routen
  die eigene Anschrift als Startpunkt. Eine postalische Prüfung findet nicht statt.
  Auf dem Tablet steht wie bei Kontakten nur die Karte zur Verfügung.
  Fehlt eine kartentaugliche Anschrift, etwa bei einer Straße ohne Hausnummer,
  kann der angezeigte WGS84-Punkt das Ziel sein. Beide Werte müssen endliche
  Zahlen sein (Breite −90…90, Länge −180…180). Telefon und Name sind optional.
  Ein Postziel wird dafür nie als Besucheranschrift interpretiert.
- `website` erlaubt HTTPS mit ASCII-Domain und einfachem Pfad ohne
  Zugangsdaten, Port, Query, Fragment oder Prozentkodierung. `email` ist
  eine einzelne einfache Adresse ohne `mailto:` oder Header. Nur die Domain
  wird kleingeschrieben; der Lokalteil bleibt bis zur Mailaktion unverändert (RFC 5321).
  IP-Literale
  und bekannte lokale Namensräume werden verworfen. Ohne DNS-Abfrage
  lässt sich eine private Zieladresse hinter einer Domain nicht ausschließen.
  Bei erkannten Behörden entfallen diese Felder und die Telefonnummer.
  Nur ein Klick auf der aktuellen Linux-/Windows-Karte löst `sozial/custom`
  bzw. `mail` aus. Kein Link, kein Vorabruf. Auf Mac und Tablet nur Text.
- Für Anrufe möglichst internationale Nummern mit `+` liefern. Auch `00` und
  nationale Nummern mit führender Null werden nach den vorhandenen Telefonregeln
  normalisiert. Erlaubte Trenner zwischen Zifferngruppen sind Leerzeichen,
  Bindestrich und Schrägstrich. Die Prüfung umfasst Ländervorwahl, Länge und
  regionales Nummernmuster. Sie belegt weder Inhaber noch Erreichbarkeit.
  Unter Linux und Windows übergibt erst der Klick auf **Anrufen** die angezeigte
  normalisierte Nummer an die vorhandene Anrufzuweisung mit deren Berechtigungsprüfung.
  Auf macOS und dem Android-Tablet bleibt die Nummer als Text sichtbar. Beide
  bieten auf der Trefferkarte weder Anruf noch Brief an. macOS unterstützt wie
  auf der lokalen Kontaktkarte auch Routen.
- Neue Eingaben, Moduswechsel, Deaktivierung und Sperren verwerfen die laufende
  Anfrage. Alte Schaltflächen können keine weiteren Aktionen auslösen.

## Koordinatenziel der Kartenaktion

Für einen Punkt sendet erst der Klick das vorhandene Kommando `karte`, z. B.
`{"cmd":"karte","kontakt":{"position":{"lat":51.17,"lon":14.42}},"land":"","dienst":"auto","route":false,"absender":""}`.
Die äußeren Nachrichtenfelder einschließlich der Tablet-Sitzungsbindung
bleiben gleich. Der Punkt ist die einzige Angabe in `kontakt`. Die nativen
Pfade prüfen beide Zahlen erneut, verwerfen Mischformen und formatieren
mit Dezimalpunkt und acht Nachkommastellen. Kein Name, keine Straße, kein
Land und keine vom Treffer vorgegebene URI werden an den Punkt angehängt.

Für Karten nutzen GNOME Maps und Android `geo:`, Apple Karten `ll`,
OpenStreetMap `mlat`/`mlon` und Google Maps die Koordinatensuche.
Windows verwendet bei automatischer Auswahl wie bisher Google Maps.
Nur bei einer Desktop-Route wird der Absender mitgegeben. Die vorhandenen
Routenparameter erhalten `Breite,Länge` als Ziel. Das Tablet lehnt Routen ab.
Dieser Klick übergibt das gewählte Ziel an die Kartenanwendung bzw. den
Kartendienst; er ist unabhängig von der Einmalposition als Suchmittelpunkt.
Lokale Kontaktkarten verwenden weiterhin die vorhandene Anschriftauswahl.

## Brief und Besucheranschrift

Auf Linux und Windows gilt die Kontakteinstellung **Brief** unabhängig von
Karte und Telefon. Ohne besondere Zweckangabe kann die normale Anschrift
beiden Aktionen dienen. Der Anbieter muss reine Besucheradressen ausdrücklich
als `besucheranschrift` liefern. Sie dienen nur Karte und Route. Sobald eine
der beiden besonderen Anschriften angegeben ist, kommt für den Brief nur
`postanschrift` infrage. Auch ein leerer oder fehlerhafter Wert sperrt den
Rückgriff auf die allgemeine Anschrift. Für die Karte hat `besucheranschrift`
Vorrang vor der allgemeinen Anschrift; die Postanschrift ist nie Ersatzziel.
Die Ansicht mischt keine Adresszeilen verschiedener Anschriften.

Beispiel mit getrennten Zielen:

```json
{
  "name": "Agentur für Arbeit Bautzen",
  "postanschrift": {
    "grossempfaenger": true, "plz": "02619", "ort": "Bautzen"
  },
  "besucheranschrift": {
    "strasse": "Neusalzaer Str. 2", "plz": "02625", "ort": "Bautzen"
  }
}
```

Der Empfängername kommt aus `postanschrift.name`, falls angegeben, sonst aus
`name`. Für einen Brief braucht es einen Namen, Ort, passende PLZ und eine
Straße mit abschließender Hausnummer. Nur `postanschrift.grossempfaenger: true`
erlaubt eine fehlende oder leere Straße und schließt eine gleichzeitig gelieferte
Straße aus. Das Merkmal muss aus der Quelle stammen. Die Prüfung deckt deutsche
PLZ (fünf Stellen) sowie österreichische und schweizerische PLZ (vier Stellen)
ab. Ohne Land wird das konfigurierte Adressland herangezogen. Postfächer und
Adresszusätze sind in dieser Stufe keine unterstützten Briefziele. Eine
Zustellbarkeit kann die Oberfläche nicht überprüfen.

Erst ein Klick übergibt den bereinigten Anzeigenamen und genau eine Anschrift
an `schreibeBrief`. `briefNutzlast` ergänzt den lokalen Absender und das
gewählte Layout. Es gibt keinen Kontaktimport und keinen Versand. Die übliche
Dokumenterstellung bleibt erhalten: Linux öffnet eine temporäre FODT-Datei,
Windows bietet einen ODT-Speicherdialog an. Beide Formatierer lassen leere
Straßenzeilen weg und behalten ihre Platzgrenzen für das Anschriftfeld.

Sperren, Initialisieren und Wiederherstellen eines Buchs verwerfen den
Sitzungszustand. Die native Geräteentscheidung bleibt unabhängig davon.
Jede neu gezeichnete Kontaktseite startet lokal. Die Suche speichert keine
Treffer in Kontakten oder Einstellungen.

## Ausgewählten Treffer als neuen Kontakt prüfen

Im Online-Modus ersetzt **Neuer Eintrag** unter der ausgewählten Karte
die Schaltfläche **Neu** für einen leeren Kontakt. Nur benannte, strukturierte Treffer mit einem Buchstaben
und ohne HTML-Klammern, URL-Schema mit `://` oder Ersatzzeichen bieten die Aktion.
Die Auswahl allein öffnet keinen Entwurf. Auf dem Tablet öffnet die Aktion
auch in der Kompaktansicht die Detailseite. Beide Desktop-Webquellen und
die Projektionen verwenden den lokalen Editor und dessen Änderungsdialog.
Abbrechen im Dialog erhält den bisherigen Entwurf. Ein neuer Entwurf zählt
bereits vor der ersten Eingabe als geändert; Verwerfen entfernt ihn.

Der sichtbare Name kommt ungeteilt in **Firma**. Übernommen werden die
geprüfte Telefonnummer, Website und E-Mail. Würde der lokale Mailnormalisierer
den Lokalteil ändern, bleibt die Adresse als beschriftete Notiz erhalten.
Nur eine allgemeine, brieftaugliche Adresse kommt in die Anschriftfelder.
Das lokale Adressbuch nutzt dieselbe Adresse für Brief und Karte. Daher
bleiben besondere Post- und Besucherziele ausschließlich als getrennte
Notizzeilen erhalten. Für Postziele gilt weiterhin die Briefprüfung.
Für die Besucherzeile und unvollständige allgemeine Anschriften werden
Straße, PLZ, Ort und Land einzeln geprüft. So bleibt etwa der Ort erhalten,
wenn die Straße fehlt oder eine URL enthält. Eine Straße ohne Hausnummer
darf in der Notiz stehen. Das Programm ergänzt keine fehlenden Adressteile.

Fehlt ein kartentaugliches Anschriftziel, enthält die Notiz auch das
angezeigte WGS84-Paar **des Treffers**. Die Einmalposition der Suche wird
dafür nie ausgelesen. Es gibt keine Rückübersetzung der Notiz in ein Karten-
oder Briefziel. Öffnungszeiten werden nur als vollständiger sichtbarer
Block mit einfachen Wochentags- und Zeitspannen übernommen, etwa
`Mo–Fr 08:00–18:00` oder `Sa 9–12`. Freitext, Steuerzeichen oder mehr
als 14 nichtleere Zeilen schließen den ganzen Zeitblock aus.
IDs, Fotos, Berechtigungen und Synchronisationsangaben bleiben ausgeschlossen.

Vor der Übernahme und beim Speichern wird der aktuelle Bestand geprüft.
Übereinstimmende Telefon- oder Mail-Schlüssel aus `dublettenSchluessel`
sperren auch bei gemeinsam genutzten Anschlüssen die direkte Übernahme.
Gleiche Firma bzw. gleicher Anzeigename mit gleicher Straße und PLZ
(ersatzweise Ort), gleicher Website oder identischer Notiz ist ebenfalls
ein Konflikt, ebenso ein reiner Namenstreffer ohne weitere Unterscheidung.
Eine ergänzte Teilnotiz allein hebt den Schutz eines gleichnamigen
Altbestands ohne Anschrift und Notiz nicht auf.
Der Hinweis nennt die Anzahl und bis zu drei Namen. Die Prüfung ist
heuristisch; es gibt keine automatische Zuordnung oder Zusammenführung.
Für tatsächlich verschiedene Kontakte bleibt **Neu** im lokalen Modus.
Erst **Kontakt anlegen** bzw. ausdrückliches **Speichern** im Guard nutzt
die normale Neuanlage mit eigener ID und den üblichen Speicher- und Sync-Regeln.

DOM-Probe: `node port-adapters/tests/place-draft-dom.cjs` mit denselben
Voraussetzungen wie `orts-suche-dom.cjs`.

## Gerätelokale Freigabe der Umgebungssuche

`PlacePreferences` speichert in `places.json` nur Version, Freigabe, Radius und
Revision. Die Datei (0600) liegt im privaten Konfigurationsverzeichnis (0700),
nicht im Buch. Suchtexte, Ortsangaben und Ergebnisse werden nicht gespeichert.
Der Import des Moduls startet weder eine Suche noch eine Standortbestimmung.

* `read_checked()` unterscheidet den ersten Aufruf von einem Speicherfehler.
  Es legt keine Datei an. `read()` liefert bei einem Fehler den gesperrten
  Standardzustand. `active(revision)` prüft die Freigabe für einen Auftrag.
* Nur bei bewusster erstmaliger Aktivierung einen fehlenden Eintrag mit
  `prepare(missing_only=True)` anlegen. `enable(revision, valid=...)` benötigt
  die ausdrückliche Zustimmung im nativen Dialog. Bei bereits erteilter Freigabe
  auch nach Neustart oder Netzrückkehr **nicht** erneut `enable` aufrufen.
* `set_radius(revision, km, valid=...)` übernimmt die bestehende Freigabe.
  Zulässig sind 1, 5, 10, 25, 50 und 100 km. Eine neue Revision macht ältere
  Aufträge ungültig. Bei `PlaceSettingsChanged` neu lesen, nicht überschreiben.
* Beim Widerruf sofort `block()` und am laufenden Prozess `stop()` aufrufen.
  Danach `revoke()` im Hintergrund ausführen. Bei einem Speicherfehler bleibt
  diese Instanz gesperrt. Den Fehler melden und den Widerruf erneut versuchen:
  Die alte Freigabe kann bei unzugänglichem Speicher auf der Platte bleiben.

Die Verzeichnissperre koordiniert kooperierende Schreiber, auch beim atomaren
Ersetzen. Sie wird während des Dialogs nicht gehalten. Die Revision schützt
nicht vor absichtlicher Manipulation durch denselben Betriebssystemnutzer.
Die vorbereitete Fensteranbindung ist im ausgelieferten Quellstand deaktiviert.

Prüfung im Linux-Quellverzeichnis mit temporären Profilen:
`python3 -IB pruefungen/test_place_preferences.py`

## Linux: vorbereiteter nativer Host

`bin/magnolie_place_host.py` koordiniert Freigabe, Ortung und Transport.
Der Launcher enthält dafür die passive Klasse `OrtssucheNetz`. Sie beobachtet
`Gio.NetworkMonitor` und meldet nur bei verfügbarem Netz und Konnektivität
`FULL` einen Onlinezustand. Ein Fehler gilt als offline. Sie ruft keine
Testadresse auf. Das Fenster erzeugt hier noch keinen Host oder Monitor.

Für die Einbindung gilt:

* `host.unlock()` liefert eine Sitzung. `session.read()` liest die lokale
  Entscheidung. Bei bestehender Zustimmung ist keine Rückfrage erforderlich.
  Nur eine ausdrücklich gewünschte Aktivierung über `session.enable(revision)`
  führt zur lokalen Bestätigung. Beim ersten Einrichten ist die Revision
  `None`. `session.set_radius(revision, km)` behält die Freigabe bei.
  `session.revoke()` sperrt sofort und schreibt den Widerruf auch nach
  `host.close()` zu Ende.
* `session.search()` liefert ein an Sitzung und Revision gebundenes
  `PlaceSearch`-Objekt. `catalog()`, `german_localities()` und
  `worker_range(release, identifier, start, end)` verwenden den isolierten
  `PlaceProcess`. `verify_parts(release, identifier, metadata, trailer)`
  fügt die beiden nativen Footer-Teile im Hintergrund zusammen.
  Erst nach erfolgreicher Prüfung über `verify_parts` oder `verify_footer`
  akzeptiert `worker_ranges(release, identifier, ranges)` zwei bis vier
  aufsteigende, disjunkte Datenbereiche `[start, end)` derselben Datei vor
  dem Footer. Pro Bereich gelten 2 MiB, zusammen höchstens 8 MiB. Jeder
  Bereich zählt einzeln zum Prozessbudget. `handle.stop()` auch bei Erfolg
  aufrufen; das zurückgegebene Future meldet den Prozessabschluss.
* Nur auf ausdrücklichen Wunsch ruft `session.locate()` einmal GeoClue auf.
  Das Ergebnis enthält ausschließlich `lat` und `lon`. Zulässig sind gültige
  Koordinaten mit einem höchstens 120 Sekunden alten Zeitstempel bis zur
  Gegenwart. Es gibt keine Zeitzonenabfrage und keinen Ausweichversuch über
  IP oder Telefon. Der Host speichert die Position nicht.
* Während der Ortung überwacht der Host Freigabe und Frist (drei Sekunden).
  Bei Abbruch signalisiert er `Gio.Cancellable`. Für einen bekannten
  GeoClue-Client versucht er auch dann `Stop` mit eigener Frist von 300 ms
  ohne Dienststart. Wann ein blockierter Aufruf zurückkehrt, hängt von GIO ab.
* Auf dem GTK-Thread nie auf Futures warten. Antworten vor der Übergabe mit
  `reply.current()` und Suchergebnisse mit `handle.current()` prüfen.
  `reply.abort()` betrifft den zugehörigen Auftrag. `session.stop()`,
  Netzverlust und `host.lock()` beenden laufende Datenaufträge. Vor einem
  Buchwechsel die Sitzung sperren. Netzrückkehr startet keine neue Anfrage.

Synthetische Prüfung mit temporärem Profil, simuliertem Netzmonitor,
D-Bus-Ersatz und lokalen Socketpaaren: `python3 -IB pruefungen/test_place_host.py`.

## Linux: deaktivierte WebKit-Brücke

`_ORTSSUCHE_PAKETIERT = False` im Launcher lässt die Brücke auch nach
erfolgreichem Entsperren ausgeschaltet. Es gibt keinen Laufzeitschalter.
Die folgende Beschreibung gilt für die synthetische Prüfung der Anbindung
in `bin/magnolie_place_bridge.py`.

Nur eine vertrauenswürdige, entsperrte WebKit-Ansicht darf die Brücke
öffnen. Neuladen, Profilwechsel, Sperre und Fensterende entwerten die
Sitzung. Bei einem Schreibfehler mit unklarem Buchstand sperrt der
Schreibthread die Sitzung sofort. Vor Auslieferung im GTK-Hauptkontext
prüft das Fenster erneut, ob die Antwort noch gültig ist.

`window.MagnoliePlacesReply` erhält zunächst `ready`, danach bei Änderungen
`connectivity`, jeweils mit `token` (48 kleine Hexzeichen), `seq: 0`,
Ereigniszähler `status` und `online`. Mit `read` kann der Client die
gespeicherte Freigabe und den Radius übernehmen. Das erfordert keine neue
Bestätigung und startet weder Suche noch Ortung.

Eine Anfrage ist ein ASCII-JSON-Text bis 1024 Bytes mit `cmd: "places"`,
`token`, `seq`, `op` und genau den unten genannten Zusatzfeldern. Doppelte
Schlüssel sind unzulässig. `seq` beginnt bei 1 und steigt je Aufruf um
eins bis 2147483647. Nur `ack` verwendet dieselbe Nummer wie die Antwort.
Es ist jeweils ein Aufruf offen. `stop`, `abort` und `revoke` können
laufende Arbeit abbrechen. Ein angenommener Widerruf wird zu Ende geführt.

| `op` | Zusatzfelder | Funktion |
| --- | --- | --- |
| `read`, `revoke` | keine | Gerätestand lesen bzw. Freigabe widerrufen |
| `enable` | `revision` | Aktivierung bestätigen lassen, beim ersten Mal mit `null` |
| `setRadius` | `revision`, `radiusKm` | Radius speichern |
| `locate` | keine | einmalige, ausdrücklich angeforderte Ortung |
| `start` | keine | Katalog und neue Auftragskennung `job` liefern |
| `table` | `job` | optionale UTF-8-Ortstabelle einmal vor den Dateizugriffen abrufen |
| `range` | `job`, `release`, `id`, `start`, `end` | Einzelbereich `[start,end)` bis 4 MiB |
| `footer` | `job`, `release`, `id` | beide nativ empfangenen Footer-Teile prüfen |
| `ranges` | `job`, `release`, `id`, `ranges` | zwei bis vier Datenbereiche derselben geprüften Datei |
| `ack` | `job`, `index`, `receipt` | aktuellen Block quittieren |
| `stop` | `job` | Suchauftrag auch bei Erfolg beenden und Kindprozess einsammeln |
| `abort` | `target` | offenen Aufruf mit Sequenznummer `target` abbrechen |

Der erste `range` einer Datei liest die letzten acht Bytes, der zweite
exakt die zum Pin gehörenden Metadaten. `footer` nimmt keine Bytes aus der
Ansicht an. Erst nach erfolgreicher nativer Prüfung sind Daten vor dem
Footer zulässig. `ranges` enthält aufsteigende, disjunkte `[start,end)`-Paare
bis je 2 MiB und zusammen höchstens 8 MiB. Jedes Paar zählt einzeln gegen
die Grenzen von 256 Abrufen und 64 MiB pro Suche. Es gibt keine Wiederholung
oder Teilliste bei einem Fehler.

Antworten tragen `token`, `seq`, `ok` und bei gebundenen Aufrufen `job`.
Bei Erfolg folgt `value`, bei Fehlern `code` (`OFFLINE`, `TIMEOUT` oder
`UNAVAILABLE`). Für `table`, `range` und `ranges` ersetzen `index` ab 0,
Gesamtlänge `length` in Rohbytes, `last`, `data` (Base64) und `receipt` den
Wert. Nur der erste Bereichsblock enthält `status: 206` und `headers` mit
Content-Length und Content-Range. Bei `ranges` steht dort pro Bereich eine
Headerliste in Auftragsreihenfolge. Die Körper folgen direkt aufeinander;
ein Block darf Bereichsgrenzen überschreiten.

Jeden Block von höchstens 192 KiB Rohdaten einschließlich des letzten
innerhalb von fünf Sekunden mit passender Sitzung, Sequenz, `job`, `index`
und `receipt` quittieren. `job` und `receipt` sind getrennte zufällige
Kennungen mit je 32 kleinen Hexzeichen. Die Gesamtfrist von 60 Sekunden
läuft während der Quittierungen weiter. Bei Abbruch oder Fristablauf
alle Fragmente verwerfen.

Prüfung mit simuliertem Fenster und lokalen Socketpaaren:
`python3 -IB pruefungen/test_place_bridge.py`.

## Lokale Prüfung

Mit Node 22, vorhandenem jsdom 26 und bereits erzeugtem `normative-timezones.js`
aus der Projektwurzel ausführen. Liegt die Zeitdatei nicht in beiden Webordnern,
`MAGNOLIE_TIMEZONES_JS` auf ihren absoluten Pfad setzen.

```sh
node magnolie-organizer/pruefungen/orts-suchauftrag.mjs
node magnolie-organizer/pruefungen/orts-suche-dom.cjs
node port-adapters/tests/compact-place.cjs
node port-adapters/tests/place-client-dom.mjs
node port-adapters/tests/place-contact.cjs
node port-adapters/tests/place-contact-dom.cjs
node port-adapters/tests/place-draft-dom.cjs
node port-adapters/tests/place-map-dom.cjs
```

Für bereits erzeugte Projektionen prüft die folgende Probe mit synthetischen
Kontakten und Suchtreffern die Aktionen bis zur simulierten nativen Schnittstelle.
`MAC_WEB` und `TABLET_WEB` bezeichnen die jeweiligen Ordner mit `index.html`.

```sh
node port-adapters/tests/places-projection.cjs macos "$MAC_WEB"
node port-adapters/tests/places-projection.cjs tablet "$TABLET_WEB"
```

Die DOM-Probe prüft mit synthetischen Antworten die getrennte Ortseingabe,
den unveränderten Suchtext, den Radius, Fokuswechsel, IME, Abbruch und den
unveränderten Browser-Speicher. Sie deckt auch die Freigabe, Antwortreihenfolge,
Textdarstellung, MCP und Sitzungswechsel ab.
Mit Gerätevertrag prüft sie zusätzlich Offline-Kaltstart, Bestätigung und
Ablehnung, konkurrierende Radiusänderungen, Abwahl während der Speicherung,
Widerruf über Sitzungsgrenzen, ungültige Antworten und Anbieterwechsel.
Mit simuliertem Anbieter prüft sie zusätzlich den Start ohne Adresse, die
einmalige Position, Ablehnung, ungültige Koordinaten, Offline-Start und
Netzwechsel, verspätete Antworten sowie das Entfernen der Status-Listener.
Für Teiltreffer prüft sie insbesondere die Karten- und Routennachrichten ohne
Telefonnummer, die Offline-Sperre und Systemzuweisung für Anrufe, Öffnungszeiten
und ungültige Daten. Sie prüft außerdem Sortierung, Auswahl, Pfeiltasten und
den Aufruf der simulierten Tablet-Schnittstelle. Die Briefproben prüfen die
getrennten Bautzener Ziele, normale Anschriften ohne Telefon, deaktivierte
Aktionen, unvollständige Postdaten und veraltete Schaltflächen. Die Testbrücke zeichnet
Nachrichten nur im Speicher auf.
Sie prüft weder das native Tastaturverhalten und Layout noch einen echten Dienst.
