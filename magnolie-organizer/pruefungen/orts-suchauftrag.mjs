// bun magnolie-organizer/pruefungen/orts-suchauftrag.mjs (auch mit Node.js)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import portGermanLocalityResolver from "../../port-adapters/german-locality.js";

const standard = "01067 Dresden";
const faelle = [
  ["Arzt", "arzt", "Arztpraxis"],
  ["Ärzte hier", "arzt", "Arztpraxis"],
  ["aerztin bei mir", "arzt", "Arztpraxis"],
  ["Hausärzte in der Nähe", "hausarzt", "Hausarzt"],
  ["Zahnaerztin in meiner Naehe", "zahnarzt", "Zahnarzt"],
  ["Augenarzt", "augenarzt", "Augenarzt"],
  ["Hautarzt", "hautarzt", "Hautarzt"],
  ["Hautaerzte in Köln", "hautarzt", "Hautarzt", "Köln"],
  ["Dermatologe", "hautarzt", "Hautarzt"],
  ["Bäcker", "baeckerei", "Bäckerei"],
  ["Baeckereien in Bad Tölz", "baeckerei", "Bäckerei", "Bad Tölz"],
  ["Bäckerei Müller", "baeckerei", "Bäckerei Müller", "", false],
  ["TIERA\u0308RZTE in Mu\u0308nchen", "tierarzt", "Tierarzt", "München"],
  ["tieraerzte bad neuenahr-ahrweiler", "tierarzt", "Tierarzt", "bad neuenahr-ahrweiler"],
  ["Tierarzt 02625 Bautzen", "tierarzt", "Tierarzt", "02625 Bautzen"],
  ["Augenärzte, 1010", "augenarzt", "Augenarzt", "1010"],
  ["Apotheken in 01067", "apotheke", "Apotheke", "01067"],
  ["Apotheke in der Nähe von Bad Tölz", "apotheke", "Apotheke", "Bad Tölz"],
  ["Museum", "museum", "Museum"],
  ["Museen  frankfurt  am main", "museum", "Museum", "frankfurt am main"],
  ["Arbeitsamt", "arbeitsagentur", "Agentur für Arbeit"],
  ["Arbeitsamt Bautzen", "arbeitsagentur", "Agentur für Arbeit", "Bautzen"],
  ["Amt für Arbeit und Soziales Bautzen", "arbeit_soziales", "Amt für Arbeit und Soziales", "Bautzen"],
  ["amt fuer arbeit und soziales", "arbeit_soziales", "Amt für Arbeit und Soziales"],
  ["Einwohnermeldeamt Bautzen", "einwohnermeldeamt", "Einwohnermeldeamt", "Bautzen"],
  ["agentur fuer arbeit bautzen", "arbeitsagentur", "Agentur für Arbeit", "bautzen"],
  ["Agentur für Arbeit in Bad Homburg", "arbeitsagentur", "Agentur für Arbeit", "Bad Homburg"],
  ["Job Center", "jobcenter", "Jobcenter"],
  ["Sozialamt bautzen", "sozialamt", "Sozialamt", "bautzen"],
  ["Bu\u0308rgerbu\u0308ro", "buergerbuero", "Bürgerbüro"],
  ["buergeramt", "buergerbuero", "Bürgerbüro"],
  ["Bahnhofstraße", "freitext", "Bahnhofstraße", "", false],
  ["Ärztehaus", "freitext", "Ärztehaus", "", false],
  ["Praxis Müller", "arzt", "Praxis Müller", "", false],
  ["Tierarztpraxis Bautzen", "tierarzt", "Tierarzt", "Bautzen"],
  ["Tierarztpraxis am Park", "tierarzt", "Tierarztpraxis am Park", "", false],
  ["Tierarztpraxis Müller", "tierarzt", "Tierarztpraxis Müller", "", false],
  ["Tierarztpraxis in Bad Elster", "tierarzt", "Tierarzt", "Bad Elster"],
  ["Arzt Müller in Berlin", "arzt", "Arzt Müller", "Berlin"],
  ["Bahnhof in Neustadt in Holstein", "bahnhof", "Bahnhof", "Neustadt in Holstein"],
  ["Zahnarzt Dr. Weiß", "zahnarzt", "Zahnarzt Dr. Weiß", "", false],
  ["Tierarztpraxis am Park in Köln", "tierarzt", "Tierarztpraxis am Park", "Köln"],
  ["Café Blau in Halle (Saale)", "freitext", "Café Blau", "Halle (Saale)"],
  ["Alte Mühle", "freitext", "Alte Mühle", "", false],
  ["Eiscafé bei mir", "freitext", "Eiscafé"],
  ["Museum in 01067 Dresden", "museum", "Museum", standard, true]
];

// Synthetische Ortsdaten mit erfundenen Kreisschlüsseln und Koordinaten.
const aufloesen = portGermanLocalityResolver([
  ["01067", "Dresden", "11111"], ["50667", "Köln", "22222"],
  ["01945", "Tettau", "33333"], ["96355", "Tettau", "44444"]
].map(([plz, ort, kreis]) =>
  ["DE", plz, ort, "Land", "XX", "", "00", "Kreis", kreis, 51, 13, 4].join("\t")
).join("\n"));
assert.equal(aufloesen("", standard).name, "Dresden");
const ortsproben = [
  ["Arbeitsamt 01945 Tettau", "01945 Tettau", "ok", "01945"],
  ["Einwohnermeldeamt in Ko\u0308ln", "Köln", "ok", "50667"],
  ["Arzt in Tettau", "Tettau", "ambiguous"],
  ["Apotheke in 99999", "99999", "not_found"]
];

let vorlage;
for (const pfad of ["../web/anwendung.js", "../../magnolie-organizer-windows/app/web/anwendung.js"]) {
  const quelle = readFileSync(new URL(pfad, import.meta.url), "utf8");
  const block = quelle.match(/^  function ortsSuchauftrag\([^\n]*\n[\s\S]*?^  }$/m)?.[0];
  assert.ok(block, pfad);
  vorlage ??= block;
  assert.equal(block, vorlage);
  const parse = Function(`"use strict"; ${block}; return ortsSuchauftrag;`)();
  for (const [text, kategorie, suchbegriff, ort = standard, ortExplizit = ort !== standard] of faelle) {
    assert.deepEqual(parse(text, standard), { kategorie, suchbegriff, ort, ortExplizit }, text);
  }
  assert.equal(parse("   "), null);
  assert.equal(parse("Arzt").ort, "");
  assert.equal(parse("Arzt", "Name\nStraße 1\n01067 Dresden").ort, "");
  for (const [text, ort, status, plz] of ortsproben) {
    const auftrag = parse(text, standard);
    assert.equal(auftrag.ortExplizit, true, text);
    assert.equal(auftrag.ort, ort, text);
    const treffer = aufloesen(auftrag.ort, standard);
    assert.equal(treffer.status, status, text);
    assert.equal(treffer.postalCode, plz, text);
  }
  console.log(`${pfad}: ${faelle.length + 3 + ortsproben.length} OK`);
}
