// Expected values from the proven Linux #661 cases and TZDB 2026egtz.
const embedded = [
  "BEGIN:VTIMEZONE", "TZID:Europe/Berlin", "BEGIN:STANDARD", "DTSTART:19700101T000000",
  "TZOFFSETFROM:+235959", "TZOFFSETTO:+235959", "END:STANDARD", "END:VTIMEZONE",
];
const cases = [
  { name: "date", start: "DTSTART;VALUE=DATE:20261025", duration: "P1D", wall: ["2026-10-25", ""] },
  { name: "floating", start: "DTSTART:20261025T023045", wall: ["2026-10-25", "02:30:45"] },
  { name: "embedded-seconds", start: "DTSTART;TZID=Europe/Berlin:20260328T100000", embedded,
    utc: ["2026-03-27T10:00:01Z"] },
  { name: "historic-seconds", start: "DTSTART;TZID=Europe/Berlin:18900101T120000",
    utc: ["1890-01-01T11:06:32Z"] },
  { name: "gap", start: "DTSTART;TZID=Europe/Berlin:20260328T023000", repeat: true,
    utc: ["2026-03-28T01:30:00Z", "2026-03-30T00:30:00Z", "2026-03-31T00:30:00Z"] },
  { name: "fold", start: "DTSTART;TZID=Europe/Berlin:20261024T023045", repeat: true,
    utc: ["2026-10-24T00:30:45Z", "2026-10-25T00:30:45Z", "2026-10-26T01:30:45Z"] },
  { name: "gaza-2074", start: "DTSTART;TZID=Asia/Gaza:20740715T123000", utc: ["2074-07-15T09:30:00Z"] },
  { name: "hebron-2074", start: "DTSTART;TZID=Asia/Hebron:20740715T123000", utc: ["2074-07-15T09:30:00Z"] },
];

try {
  check(window.MagnolieTime.identity.payloadSHA256 === expectedHash, "Wrong packaged timezone resource");
  const phases = ["UTC", "America/New_York", "UTC"], rows = [];
  for (const [phase, zone] of phases.entries()) {
    const records = cases.map(test => {
      const stamp = test.start.split(":").pop();
      const id = "synthetic-" + test.name + "-" + phase;
      const icsRoundtrip = [test.start, "DURATION:" + (test.duration || "PT0S")];
      if (test.repeat) icsRoundtrip.push("RRULE:FREQ=DAILY;COUNT=3");
      return {
        id, uid: id, titel: test.name, datum: stamp.slice(0, 4) + "-" + stamp.slice(4, 6) + "-" + stamp.slice(6, 8),
        zeit: stamp.includes("T") ? stamp.slice(9, 11) + ":" + stamp.slice(11, 13) : "",
        icsRoundtrip, ...(test.embedded ? { icsTimezones: [test.embedded] } : {}),
      };
    });
    initialize({
      daten: {
        notizen: [{ id: "untouched-note", titel: "Unrelated synthetic note", text: "retain" }],
        termine: records,
        einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, regional: { timeZone: zone },
                         erinnerung: { an: false }, update: { automatisch: false }, sync: { beimStart: false } },
      },
      neu: false, regional: { language: "en", timeZone: zone },
    });
    const book = T.daten();
    const notes = JSON.stringify(book.notizen);
    check(book.einstellungen.regional.timeZone === zone, "Display timezone did not apply");
    for (const [index, test] of cases.entries()) {
      const record = book.termine.find(item => item.id === records[index].id);
      check(record, "Synthetic normalized calendar record missing: " + test.name);
      const before = JSON.stringify(record);
      const anchor = Date.parse(test.utc?.[0] || test.wall[0] + "T00:00:00Z");
      const lower = anchor - 172800000, upper = anchor + 604800000;
      const worker = await expand(record, lower, upper, false);
      for (const [engine, values] of [["main", T.icsExpansion(record, lower, upper, false)], ["worker", worker]]) {
        const actual = test.utc ? values.map(value => value.icsStartUtc) :
          values.map(value => [value.datum, value.zeit || ""]);
        const expected = test.utc ? test.utc.map(value => Date.parse(value)) : [test.wall];
        check(JSON.stringify(actual) === JSON.stringify(expected),
              `${zone}/${test.name}/${engine}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
        rows.push({ phase, zone, case: test.name, engine });
      }
      check(JSON.stringify(record) === before, "Source metadata changed: " + test.name);
    }
    check(JSON.stringify(T.daten().notizen) === notes, "Unrelated notes changed");
  }
  check(rows.length === 48 && replies.size >= 24, "Incomplete main/Worker evidence");
  return { result: "pass", assertions: rows.length, rows, phases, nativeWorker: true,
           workerResponses: replies.size, payloadSHA256: expectedHash,
           scope: "packaged web assets in a dedicated native test host" };
} finally {
  window.Worker = nativeWorker;
  for (const worker of workers) worker.terminate();
}
