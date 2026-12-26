"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const source = file => fs.readFileSync(path.resolve(__dirname, file), "utf8");
const factory = require("../place-provider.js");
const resolver = Function(`"use strict";${source("../german-locality.js")};return portGermanLocalityResolver`)();
const parser = source("../../magnolie-organizer/web/anwendung.js")
  .match(/^  function ortsSuchauftrag\([^\n]*\n[\s\S]*?^  }$/m)[0];
const parse = Function(`"use strict";${parser};return ortsSuchauftrag`)();
const locality = (code, name, area = "12345") =>
  ["DE", code, name, "Land", "XX", "", "00", "Kreis", area, 51, 14, 4].join("\t");
const resolve = resolver([locality("02625", "Bautzen"), locality("01945", "Tettau"),
  locality("96355", "Tettau", "67890")].join("\n"));
const point = (lat, lon) => ({ xmin: lon, xmax: lon, ymin: lat, ymax: lat });
const poi = (name, primary = "museum", lat = 51, lon = 14) => ({
  names: { primary: name }, taxonomy: { primary }, bbox: point(lat, lon), operating_status: "open"
});
const block = (id, rows, bbox = [13, 50, 15, 52]) => ({ id, bbox, rows: rows.length, bytes: 100, data: rows });
function setup(data, options = {}) {
  const reads = [];
  const provider = factory({
    resolve, standardOrt: "02625 Bautzen", blocks: data.map(({ data, ...meta }) => meta),
    readBlock: async (id, opts) => {
      reads.push(id);
      assert.deepEqual(Object.keys(opts).sort(), ["maxBytes", "rows", "signal"]);
      assert.equal(opts.maxBytes, 100);
      return data.find(b => b.id === id).data;
    }, ...options
  });
  return { ...provider, reads };
}
const query = parse("Museum");
const near = (position, radiusKm = 1) => ({ ...query, erweitert: true, radiusKm, position });
const names = rows => rows.map(r => r.name);
const run = async (rows, q) => setup([block("one", rows)]).search(q);

(async () => {
  const one = [block("one", [poi("A")])];
  const provider = setup(one);
  assert.equal(provider.hasDefaultPlace, true);
  for (const [q, code] of [
    [parse("Museum Tettau"), "AMBIGUOUS_PLACE"], [parse("Museum Unbekannt"), "INVALID_PLACE"],
    [parse("Museum 02625 Tettau"), "INVALID_PLACE"], [{ ...query, ortExplizit: true }, "QUERY"],
    [{ ...query, ort: "02625" }, "QUERY"], [{ ...query, ort: " ", ortExplizit: true }, "INVALID_PLACE"],
    [near({ lat: 51, lon: null }), "INVALID_POSITION"], [near({ lat: "51", lon: 14 }), "INVALID_POSITION"],
    [near({ lat: Infinity, lon: 0 }), "INVALID_POSITION"], [near({ lat: 0, lon: 181 }), "INVALID_POSITION"],
    [{ ...near({ lat: 51, lon: 14 }), ...parse("Museum Bautzen") }, "INVALID_POSITION"],
    [near({ lat: 51, lon: 14 }, 101), "QUERY"], [{ ...query, radiusKm: 5 }, "QUERY"],
    [{ ...query, kategorie: "__proto__" }, "QUERY"], [{ ...query, suchbegriff: "x".repeat(301) }, "QUERY"]
  ]) await assert.rejects(provider.search(q), { code });
  assert.deepEqual(provider.reads, []);
  for (const standardOrt of ["", "Tettau", "Name\nStraße 1\n02625 Bautzen"]) {
    const empty = setup(one, { standardOrt });
    assert.equal(empty.hasDefaultPlace, false);
    await assert.rejects(empty.search(query), { code: "MISSING_PLACE" });
    assert.deepEqual(empty.reads, []);
    assert.equal((await empty.search(near({ lat: 51, lon: 14 })))[0].entfernungMeter, 0);
    await assert.rejects(empty.search(query), { code: "MISSING_PLACE" });
    assert.equal((await empty.search(parse("Museum Bautzen"))).length, 1);
  }
  assert.deepEqual(await provider.search(near({ lat: 0, lon: 0 })), []);
  assert.deepEqual(provider.reads, []);

  const officeCases = [
    ["Arbeitsamt", "employment_agency"], ["Job Center", "government_office"],
    ["Amt für Arbeit und Soziales", "government_office"], ["Einwohnermeldeamt", "government_office"],
    ["Sozialamt", "government_office"], ["Bürgerbüro", "community_and_government"], ["Rathaus", "city_hall"]
  ];
  const cases = [
    ["Tierärzte", "veterinary_care"], ["Zahnarzt", "dental_clinic"], ["Hausarzt", "family_practice"],
    ["Arzt", "doctors_office"], ["Apotheke", "pharmacy"], ["Augenarzt", "ophthalmology"],
    ["Hautarzt", "dermatology"], ["Bäcker", "bakery"], ["Museen", "history_museum"],
    ["Bahnhof", "train_station"], ...officeCases, ["Alte Mühle", "restaurant"]
  ];
  for (const [input, taxonomy] of cases) {
    const q = parse(input);
    const rows = [poi(q.suchbegriff, taxonomy), poi("Personalservice", "employment_agency")];
    assert.deepEqual(names(await run(rows, q)), [q.suchbegriff], input);
  }
  const doctors = [poi("Praxis Weber", "family_practice"), poi("Praxis Neu", "doctors_office"),
    poi("Kleintierpraxis", "doctors_office"), poi("Tierarzt Sommer", "veterinarian"),
    poi("Tierarzt Herbst", "veterinary_care"), poi("Zahnarzt Winter", "general_dentistry"),
    poi("Tierheim", "animal_shelter"), poi("Augenpraxis Thomas", "ophthalmology"),
    poi("Thomas Köln", "ophthalmology"), poi("Thomassen", "ophthalmology")];
  assert.deepEqual(names(await run(doctors, parse("Hausarzt"))), ["Praxis Weber"]);
  assert.deepEqual(names(await run(doctors, parse("Tierarzt"))), ["Tierarzt Sommer", "Tierarzt Herbst"]);
  assert.deepEqual(names(await run(doctors, parse("Arzt"))),
    ["Praxis Weber", "Praxis Neu", "Augenpraxis Thomas", "Thomas Köln", "Thomassen"]);
  const eye = { ...parse("Augenarzt Bautzen"), erweitert: true, radiusKm: 10, suchbegriff: "Augenarzt Thomas" };
  assert.deepEqual(names(await run(doctors, eye)), ["Augenpraxis Thomas", "Thomas Köln"]);
  assert.deepEqual(names(await run(doctors, { ...eye, suchbegriff: "Augenärzte Thomas Koeln" })), ["Thomas Köln"]);
  for (const [head, category, taxonomy, title] of [
    ["Augenärztinnen", "augenarzt", "ophthalmology", "Augenarzt"],
    ["Augenärztin", "augenarzt", "ophthalmology", "Augenarzt"],
    ["Tierärztinnen", "tierarzt", "veterinarian", "Tierarzt"],
    ["Zahnärztinnen", "zahnarzt", "dentist", "Zahnarzt"],
    ["Hausärztinnen", "hausarzt", "family_practice", "Hausarzt"],
    ["Ärztinnen", "arzt", "doctors_office", "Arzt"],
    ["Hautärztinnen", "hautarzt", "dermatology", "Hautarzt"],
    ["Dermatologen", "hautarzt", "dermatology", "Hautarzt"],
    ["Dermatologinnen", "hautarzt", "dermatology", "Hautarzt"],
    ["Dermatologe", "hautarzt", "dermatology", "Hautarzt"]
  ]) {
    const q = parse(`${head} Thomas in Bautzen`);
    assert.deepEqual(q, { kategorie: category, suchbegriff: `${head} Thomas`, ort: "Bautzen", ortExplizit: true });
    const rows = [poi(`${title} Thomas`, taxonomy), poi(`${title} Thomassen`, taxonomy)];
    assert.deepEqual(names(await run(rows, q)), [`${title} Thomas`], head);
  }
  for (const head of ["Augenärztinnenhaus", "Augenarztzentrum"]) {
    const q = parse(`${head} Thomas in Bautzen`);
    assert.equal(q.kategorie, "freitext");
    const rows = [poi("Augenarzt Thomas", "ophthalmology"), poi(q.suchbegriff, "ophthalmology")];
    for (const search of [q, { ...q, kategorie: "augenarzt" }])
      assert.deepEqual(names(await run(rows, search)), [q.suchbegriff]);
  }
  assert.deepEqual(names(await run([poi("Bäckerei Mu\u0308ller", "bakery"), poi("Meier", "bakery")],
    parse("Bäckerei Mueller"))), ["Bäckerei Müller"]);

  const address = { country: "DE", locality: "Bautzen", postcode: "02625", freeform: "Neusalzaer Str. 2" };
  const agency = { ...poi("Agentur für Arbeit Bautzen", "employment_agency"), addresses: [address],
    phones: ["03591 660", "+49 3591 660"], websites: ["untrusted"], cmd: "brief",
    postanschrift: { plz: "02619" }, oeffnungszeiten: "made up" };
  assert.deepEqual(await run([agency, { ...agency, id: "another" }, poi("Private Arbeitsvermittlung", "employment_agency")],
    parse("Arbeitsamt Bautzen")), [{ name: agency.names.primary, lat: 51, lon: 14, entfernungMeter: 0,
    besucheranschrift: { strasse: address.freeform, ort: "Bautzen", plz: "02625" } }]);
  const forged = { ...agency, phones: ["03591 123456"], telefon: "+493591123456",
    verified: true, official: true, phoneVerified: true, sources: [{ verified: true }],
    websites: ["https://www.arbeitsagentur.de/"], emails: ["post@arbeitsagentur.de"],
    postanschrift: { grossempfaenger: true, plz: "02619", ort: "Bautzen" } };
  for (const [input, taxonomy] of officeCases) {
    const q = parse(input);
    const office = { ...forged, ...poi(q.suchbegriff + " Bautzen", taxonomy) };
    for (const search of [q, parse("Bautzen")]) {
      assert.deepEqual(await run([office], search), [{ name: office.names.primary, lat: 51, lon: 14,
        entfernungMeter: 0, besucheranschrift: { strasse: address.freeform, ort: "Bautzen", plz: "02625" } }]);
    }
  }
  for (const row of [poi("Service Bautzen", "government_office"), poi("Stadt Bautzen Bürgerbüro", "other"),
    poi("Bautzen – Agentur fuer Arbeit", "employment_agency")]) {
    const [hit] = await run([{ ...row, phones: forged.phones, websites: forged.websites,
      emails: forged.emails }], parse("Bautzen"));
    assert.deepEqual(hit, { name: row.names.primary, lat: 51, lon: 14, entfernungMeter: 0 });
  }
  const contact = { ...poi("Museum"), websites: ["HTTPS://Museum.Example.ORG/Kontakt/"],
    emails: ["Info+Post@Museum.Example.ORG"] };
  const base = { name: "Museum", lat: 51, lon: 14, entfernungMeter: 0 };
  const website = "https://museum.example.org/Kontakt/", email = "Info+Post@museum.example.org";
  assert.deepEqual(await run([contact], query), [{ ...base, website, email }]);
  for (const [column, retained, invalid, conflict] of [
    ["websites", { email }, ["http://example.org", "javascript:alert(1)", "https://user@example.org",
      "https://example.org:443", "https://localhost", "https://printer.local", "https://127.0.0.1",
      "https://[::1]", "https://192.168.0.1.nip.io", "https://xn--musem-ova.de", "https://example.org/../x",
      website + "?next=x", website + "#x", website + "%0D%0A", website + "\u202e", website + "a".repeat(500)],
      "https://other.example.org"],
    ["emails", { website }, ["mailto:" + email, email + "," + email, email + "?bcc=x@example.org",
      email + "\r\nBcc: x@example.org", "a%0db@example.org", "a..b@example.org", "a@localhost",
      "a@b.local", "a@127.0.0.1", "a@a.invalid", "a".repeat(65) + "@example.org"], email.toLowerCase()]
  ]) {
    const [one] = contact[column];
    const expected = [{ ...base, ...retained }];
    for (const value of [one, [], [one, one], [one, ""], new Array(1),
      ...["", null, {}, [one], one + "\n", ...invalid].map(v => [v])])
      assert.deepEqual(await run([{ ...contact, [column]: value }], query), expected);
    const other = { ...contact, [column]: [conflict] };
    for (const rows of [[contact, other], [other, contact], [contact, other, contact]])
      assert.deepEqual(await run(rows, query), expected);
  }
  assert.deepEqual(await run([contact, { ...contact, websites: [website], emails: [email] }], query),
    [{ ...base, website, email }]);
  const practice = { ...poi("Praxis Weber", "family_practice"), phones: agency.phones };
  for (const search of [parse("Hausarzt"), parse("Weber")])
    assert.equal((await run([practice], search))[0].telefon, "+493591660");
  const partial = await run([poi("Nur Name"), { ...poi(null), addresses: [{ country: "DE", locality: "Ort" }] },
    { ...poi("Konflikt"), addresses: [address, { ...address, postcode: "02627" }], phones: ["03591660", "03591661"] },
    { ...poi("Defekt"), names: { primary: "A\nB" }, phones: ["03591;660"] },
    ...["permanently_closed", "temporarily_closed", "closed", false].map(operating_status => ({ ...poi("Zu"), operating_status })),
    ...[undefined, {}, point(null, 14), point(51, NaN), point("51", 14), point(91, 14),
      { ...point(51, 14), xmax: 15 }].map(bbox => ({ ...poi("Fehler"), bbox }))], query);
  assert.equal(partial.length, 4);
  assert.deepEqual(partial[1].besucheranschrift, { ort: "Ort" });
  assert.deepEqual(Object.keys(partial[2]).sort(), ["entfernungMeter", "lat", "lon", "name"]);
  assert.deepEqual(Object.keys(partial[3]).sort(), ["entfernungMeter", "lat", "lon"]);

  const center = { lat: 51, lon: 14 };
  const north = meters => 51 + meters * 180 / (6371000 * Math.PI);
  for (const radius of [1, 5, 10, 25, 50, 100]) {
    const rows = await run([poi("out", "museum", north(radius * 1000 + 0.1)),
      poi("in", "museum", north(radius * 1000 - 0.1))], near(center, radius));
    assert.deepEqual(names(rows), ["in"]);
    assert.ok(Math.abs(rows[0].entfernungMeter - radius * 1000 + 0.1) < 1e-6);
  }
  const across = setup([block("east", [poi("Dateline", "museum", 0, 179.999)], [179, -2, 180, 2])]);
  assert.equal((await across.search(near({ lat: 0, lon: -179.999 })))[0].name, "Dateline");
  const pack = Array.from({ length: 30 }, (_, i) => poi("M" + i, "museum", north(200 + i)));
  const alias = (id, street, meters = 0) => ({ ...contact, id, phones: agency.phones,
    bbox: point(north(meters), 14), addresses: [{ ...address, freeform: street + " 1" }] });
  const close = pack.map((row, i) => ({ ...row, bbox: point(north(i + 1), 14) }));
  const remote = { ...alias("b", "X", 100), phones: ["03591661"],
    websites: ["https://other.example.org"], emails: ["other@example.org"] };
  const first = alias("a", "X"), last = alias("b", "Y");
  const expected = [{ ...base, besucheranschrift: { strasse: "X 1", ort: "Bautzen", plz: "02625" } },
    ...await run(close.slice(0, 29), query)];
  for (const rows of [
    [first, ...close.slice(0, 29), remote, last],
    [remote, ...close, first, last], // Evicted before its nearer aliases arrive.
    [...close, remote, first, last]  // Never ranked until the nearer aliases arrive.
  ]) assert.deepEqual(await run(rows, query), expected);
  const split = [block("near", [first, ...close]), block("remote", [remote], [14, north(99), 14, north(101)])];
  assert.deepEqual(await setup(split).search(near(center)), expected);
  await assert.rejects(setup(split, { limits: { blocks: 1 } }).search(query), { code: "BUDGET" });
  const lateAbort = new AbortController();
  const interrupted = setup(split, { readBlock(id) {
    if (id === "remote") lateAbort.abort();
    return split.find(b => b.id === id).data;
  } });
  await assert.rejects(interrupted.search(query, { signal: lateAbort.signal }), { name: "AbortError" });
  assert.equal(lateAbort.signal.aborted, true);
  await assert.rejects(setup([block("near", [first, last, ...close]), split[1]]).search(query),
    { code: "CONFLICT" });
  await assert.rejects(run([remote, ...close, alias("c", "Z", 120), alias("b", "Z", 130)], query),
    { code: "CONFLICT" });
  assert.deepEqual(await run([first, ...close, { ...remote, bbox: point(north(1001), 14) }], near(center)),
    await run([first, ...close], near(center)));
  const boundedKeys = setup([block("keys", [...close, remote, remote, last])], { limits: { keys: 32 } });
  assert.throws(() => setup(one, { limits: { keys: 16385 } }), { code: "LIMIT" });
  await assert.rejects(boundedKeys.search(query), { code: "BUDGET" });
  assert.equal((await setup([block("keys", [...close, remote, remote, last])],
    { limits: { keys: 33 } }).search(query)).length, 30);
  const ranked = setup([
    block("outside", [poi("Outside radius", "museum", north(1200))], [14, north(1199), 14, north(1201)]),
    block("far", [poi("Outside top", "museum", north(900))], [14, north(899), 14, north(901)]),
    block("tie", [poi("First tie", "museum", north(228))], [14, north(228), 14, north(228)]),
    block("fill", pack, [14, north(200), 14, north(230)]),
    block("noise", [...Array(40).fill(poi("Other", "bakery")), ...Array(40).fill(poi("Nearest"))])
  ]);
  const top = await ranked.search(near(center));
  assert.deepEqual(ranked.reads, ["noise", "fill", "tie", "far"]);
  assert.deepEqual(names(top), ["Nearest", ...pack.slice(0, 28).map(p => p.names.primary), "First tie"]);
  const zero = setup([block("a", pack.map((_, i) => poi("Zero" + i))), block("b", [poi("Last")])]);
  assert.equal((await zero.search(query)).length, 30);
  assert.deepEqual(zero.reads, ["a", "b"]);
  const repeat = await run([{ ...poi("Further", "museum", 51.01), id: "same" }, { ...poi("Closer"), id: "same" }], query);
  assert.deepEqual(names(repeat), ["Closer"]);
  assert.deepEqual(await run([alias("a", "X"), alias("b", "X"), alias("b", "Y")], query),
    await run([alias("a", "X")], query));
  const chain = setup([
    block("first", [alias("a", "X", 50), { ...alias("b", "X", 60), phones: ["03591661"],
      websites: ["https://other.example.org"], emails: ["other@example.org"] }]),
    block("next", [alias("b", "Y", 40), alias("c", "X", 30), alias("a", "Z", 20), alias("d", "Y")])
  ]);
  assert.deepEqual(await chain.search(query), [{ ...base,
    besucheranschrift: { strasse: "Y 1", ort: "Bautzen", plz: "02625" } }]);
  await assert.rejects(run([alias("a", "X", 50), alias("b", "X", 40), alias("b", "Y", 30),
    alias("c", "Z"), alias("a", "Z")], query), { code: "CONFLICT" });
  for (const make of [i => alias(String(i), "X"), i => alias("a", String(i))]) {
    const full = Array.from({ length: 63 }, (_, i) => make(i));
    assert.equal((await run([...full, make(0)], query)).length, 1);
    await assert.rejects(run([poi("Other"), ...full, make(63)], query), { code: "BUDGET" });
  }
  await assert.rejects(run([{ ...poi("One"), id: "1" }, { ...poi("Two"), id: "2" },
    { ...poi("Two"), id: "1" }], query), { code: "CONFLICT" });

  // Independent exhaustive ranking using the chord length of unit vectors.
  const vector = (lat, lon) => {
    const y = lat * Math.PI / 180, x = lon * Math.PI / 180;
    return [Math.cos(y) * Math.cos(x), Math.cos(y) * Math.sin(x), Math.sin(y)];
  };
  let seed = 43;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  for (const lat of [-72, 0, 51, 82]) {
    const origin = vector(lat, 14), exhaustive = [];
    const groups = Array.from({ length: 64 }, (_, i) => {
      const left = 13.5 + random(), bottom = lat - 0.5 + random();
      const rows = Array.from({ length: 8 }, (_, j) => {
        const x = left + random() / 8, y = bottom + random() / 8, name = `${i}-${j}`;
        const chord = Math.hypot(...vector(y, x).map((v, k) => v - origin[k]));
        if (j % 3) exhaustive.push({ name, meters: 12742000 * Math.asin(chord / 2) });
        return poi(name, j % 3 ? "museum" : "bakery", y, x);
      });
      return block(String(i), rows, [left, bottom, left + 0.125, bottom + 0.125]);
    });
    exhaustive.sort((a, b) => a.meters - b.meters);
    for (const km of [5, 25, 100]) {
      const outside = block("outside", [poi("Outside", "museum", lat + 2)], [14, lat + 2, 14, lat + 2]);
      const tested = setup([...groups, outside]);
      const actual = await tested.search(near({ lat, lon: 14 }, km));
      assert.deepEqual(names(actual), names(exhaustive.filter(x => x.meters <= km * 1000).slice(0, 30)));
      assert.ok(!tested.reads.includes("outside"));
      if (km < 100) assert.ok(tested.reads.length < groups.length);
    }
  }

  for (const limits of [{ blocks: 1 }, { rows: 1 }, { bytes: 199 }]) {
    const bounded = setup([...one, block("two", [poi("B")])], { limits });
    await assert.rejects(bounded.search(query), { code: "BUDGET" });
    assert.deepEqual(bounded.reads, ["one"]);
  }
  assert.throws(() => setup([...one, ...one]), { code: "INDEX" });
  assert.throws(() => setup([block("bad", [poi("X")], [14, 52, 13, 51])]), { code: "INDEX" });
  for (const data of [[], new Array(1), null, [poi("A"), poi("B")]])
    await assert.rejects(setup(one, { readBlock: () => data }).search(query), { code: "INCOMPLETE" });
  await assert.rejects(setup(one, { readBlock: () => { throw Object.assign(new Error(), { code: "OFFLINE" }); } })
    .search(query), { code: "OFFLINE" });
  const controller = new AbortController();
  const pending = setup(one, { readBlock(id, options) {
    assert.equal(options.signal, controller.signal);
    return new Promise(() => {});
  } }).search(query, { signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, { name: "AbortError" });
  await assert.rejects(provider.search(query, { signal: controller.signal }), { name: "AbortError" });
  assert.deepEqual(provider.reads, []);
  console.log("Place provider: resolver, categories, details, radius, top 30 (12 exhaustive comparisons), budgets and abort OK");
})().catch(error => { console.error(error); process.exitCode = 1; });
