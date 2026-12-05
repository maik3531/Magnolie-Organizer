import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";

const { boot, tick } = await import(pathToFileURL(process.argv[2]));
const date = "2026-12-06";
const rows = ["Nikolaustag", "Zweiter Advent"].flatMap((titel, index) =>
    ["one", "two"].map((source, shape) => ({
        id: `${index}-${source}`,
        uid: `observance-${index}@fixture.invalid`,
        datum: date,
        titel,
        sync: true,
        icsQuelleId: source,
        kalenderQuelle: { id: source },
        icsRoundtrip: ["TRANSP:TRANSPARENT", ...(shape
            ? ["DTSTART;VALUE=DATE:20261206", "DTEND;VALUE=DATE:20261207"] : [])],
    })),
);
const app = await boot(process.argv[3], Date.parse("2026-12-05T12:00:00Z"));
try {
    app.w.MacBeta.receive("init", {
        daten: { termine: rows, einstellungen: { ansicht: "day" } },
        neu: false,
        regional: { language: "en", timeZone: "UTC" },
    });
    const doc = app.w.document;
    app.t.zustand().kalender.tag = "2026-12-04";
    doc.querySelector('[data-fokus="kalender:tage-vor"]').click();
    assert.deepEqual(
        Array.from(doc.querySelectorAll("#inhalt-links .tages-ganztags .tt-titel"), node => node.textContent),
        ["Nikolaustag", "Zweiter Advent"],
    );
    assert.deepEqual(Array.from(app.t.daten().termine, row => row.id), rows.map(row => row.id));
    app.t.zustand().kalender.ansicht = "week";
    app.t.oeffneEinstellungen();
    doc.getElementById("einst-tab-ort").click();
    assert.equal(doc.getElementById("ort-motiv-bestaetigen"), null);
    const country = doc.getElementById("ort-land");
    country.value = "DE";
    country.dispatchEvent(new app.w.Event("change"));
    const sunday = doc.querySelector('.wo-tag[data-appearance-date="2026-12-06"]');
    assert.equal(sunday.querySelectorAll('[data-motif-part="advent-candle"]').length, 2);
    assert.ok(sunday.querySelector('[data-appearance-watermark="boots"]'));

    doc.getElementById("einst-tab-sync").click();
    assert.ok(doc.getElementById("macos-system-calendars"));
    const buttons = Array.from(doc.querySelectorAll("button"), button => button.textContent.trim());
    assert.ok(!buttons.includes("Original contact sources") && !buttons.includes("Revoke"));
    console.log("Packaged macOS UI: calendar rows, original records, two candles, boots and no extra contact action row.");
} finally {
    await tick();
    app.close();
}
