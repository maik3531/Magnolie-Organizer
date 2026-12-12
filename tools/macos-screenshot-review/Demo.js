(() => {
  const date = offset => {
    const day = new Date();
    day.setDate(day.getDate() + offset);
    return [day.getFullYear(), day.getMonth() + 1, day.getDate()]
      .map(value => String(value).padStart(2, "0")).join("-");
  };
  const today = date(0);
  const strokes = [
    {tool: "rectangle", color: "#31566f", width: 7, points: [[.25, .48, 1], [.72, .85, 1]]},
    {tool: "triangle", color: "#a3523b", width: 7, points: [[.19, .23, 1], [.78, .48, 1]]},
    {tool: "rectangle", color: "#31566f", width: 5, points: [[.43, .64, 1], [.55, .85, 1]]},
    {tool: "rectangle", color: "#4b7757", width: 5, points: [[.29, .55, 1], [.39, .66, 1]]},
    {tool: "rectangle", color: "#4b7757", width: 5, points: [[.59, .55, 1], [.68, .66, 1]]},
    {tool: "ellipse", color: "#ba811f", width: 7, points: [[.75, .12, 1], [.86, .24, 1]]},
    {tool: "pen", color: "#4b7757", width: 7, points: [[.12, .85, 1], [.38, .85, 1], [.75, .85, 1], [.88, .85, 1]]}
  ];
  const book = {
    einstellungen: {
      allgemein: {handbuchHinweisGezeigt: true, entwicklermodus: true,
        customTab: {enabled: true, name: "Projektmappe"}},
      regional: {language: "de", timeZone: "Europe/Berlin"}
    },
    termine: [
      {id: "demo-appointment", titel: "Werkstattbesprechung", datum: today,
        zeit: "10:00", endZeit: "11:00", ort: "Musterwerkstatt",
        notiz: "Skizzen vergleichen und den nächsten Entwurf besprechen.", akzentFarbe: "#346d80"},
      {id: "demo-appointment-next", titel: "Entwurf vorstellen", datum: date(2), zeit: "14:00",
        akzentFarbe: "#97713e"},
      {id: "demo-holiday", titel: "Beispiel-Schulferien", datum: date(5), ganztags: true,
        icsQuelleId: "demo-holidays", icsQuelleName: "Ferienkalender (Beispieldaten)"}
    ],
    aufgaben: [
      {id: "demo-task", titel: "Materialliste ergänzen", faellig: today, prio: 1,
        notiz: "Papier, Bleistift und Lineal bereitlegen."},
      {id: "demo-task-next", titel: "Entwurf abgleichen", faellig: date(2), prio: 2},
      {id: "demo-task-done", titel: "Projektmappe anlegen", erledigt: true, prio: 3}
    ],
    kontakte: [
      {id: "demo-contact", vorname: "Ada", nachname: "Aster", firma: "Musterwerkstatt",
        strasse: "Beispielweg 12", plz: "12345", ort: "Musterstadt",
        email: "ada@example.invalid", notiz: "Fiktiver Kontakt für die Ansicht."},
      {id: "demo-contact-next", vorname: "Tom", nachname: "Abel", firma: "Beispielatelier"}
    ],
    notizen: [
      {id: "demo-note", titel: "Projektideen", geaendert: today,
        html: "<h2>Projektideen</h2><p>Eine kleine Lesewerkstatt im Grünen.</p><ul><li>Fenster zur Südseite</li><li>Stauraum für Papier und Skizzen</li><li>Entwurf im Zeichenblatt der Projektmappe</li></ul>"}
    ],
    jahrestage: [
      {id: "demo-anniversary", name: "Gründung der Werkstatt", datum: `2020-${today.slice(5)}`, typ: "other"}
    ],
    gesundheit: {
      vitalwerte: [0, -2, -4].map((offset, index) => ({id: `demo-vital-${index}`,
        datum: date(offset), zeit: "08:00", systolisch: 119 + index,
        diastolisch: 78 + index, puls: 68 + index, notiz: "Beispielmessung"}))
    },
    customOrganizer: {
      version: 3,
      modules: [
        {id: "demo-checklist", type: "tasks", page: "left", title: "Werkstattprojekt",
          items: [{id: "demo-custom-task", title: "Grundriss vorbereiten", date: today},
            {id: "demo-custom-task-next", title: "Fenster und Tür einzeichnen"}]},
        {id: "demo-drawing", type: "drawing", page: "right", title: "Zeichenblatt · Werkstattskizze",
          drawing: {version: 4, width: 840, height: 680, autoSize: false, strokes}}
      ]
    }
  };

  window.MacBeta.receive("init", {daten: book, neu: false, echterErststart: false,
    gesperrt: false, kennwort: false, trayVerfuegbar: false, handbuchInstalliert: true,
    regional: book.einstellungen.regional});
  const state = window.OrganizerTest.zustand();
  state.aufgaben.bearbeiteId = "demo-task";
  state.adressen.auswahlId = "demo-contact";
  state.notizen.auswahlId = "demo-note";
  window.MacBeta.receive("baumBriefkastenStatus", {
    kontoArt: "generic-dav", davAktiv: false, briefkastenAktiv: false
  });
  return true;
})();
