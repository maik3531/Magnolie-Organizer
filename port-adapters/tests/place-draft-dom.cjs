"use strict";
const assert = require("node:assert/strict");
const probe = require("../../magnolie-organizer/pruefungen/orts-suche-dom.cjs");

function setup(w) {
  const sent = [];
  w.webkit.messageHandlers.probe.postMessage = raw => sent.push(JSON.parse(raw));
  return async ({ t, q, init, option, input, enter, list, globe, tick }) => {
    let rows;
    w.MagnoliePlaces = { hasDefaultPlace: true, search: async () => rows };
    await init();
    option().click();
    t.schliesseEinstellungen();
    const book = t.daten(), contacts = book.kontakte;
    // jsdom has no layout. Model wrapped lines only on the mounted note.
    let visibleLines = 3;
    Object.defineProperties(w.HTMLTextAreaElement.prototype, {
      clientHeight: { get() { return this.id === "kontakt-notiz" && this.isConnected ? this.rows * 22 : 0; } },
      scrollHeight: { get() { return this.id === "kontakt-notiz" ? visibleLines * 22 : 0; } }
    });
    const local = JSON.stringify(contacts[0]);
    const button = (parent, text) => {
      const b = [...q(parent).querySelectorAll("button")].find(b => b.textContent === text);
      assert.ok(b, parent + ": " + text);
      return b;
    };
    const take = () => q(".ort-details .ort-uebernahme button");
    const show = async (result, term = "Museum") => {
      rows = Array.isArray(result) ? result : [result];
      if (globe().getAttribute("aria-pressed") !== "true") globe().click();
      input(term); enter(); await tick();
      assert.ok(button("#kopf-links", "New").classList.contains("verborgen"));
      return take();
    };
    const form = () => q(".kontakt-formular.neu");
    const save = () => button(".kontakt-form-knoepfe", "Create contact");
    const guard = async label => {
      button("#aenderungen-schleier", label).click();
      await tick();
    };
    const discard = async () => {
      button(".kontakt-form-knoepfe", "Cancel").click();
      await guard("Discard");
      assert.equal(form(), null);
    };
    const address = { strasse: "Marktstraße 7", plz: "02625", ort: "Bautzen", land: "Deutschland" };
    const data = { ...address, name: "Testmuseum", telefon: "+49 30 12345678", email: "post@Museum.de",
      website: "https://museum.de/Kontakt", id: "foreign", uid: "foreign", sync: true,
      foto: "https://foreign.de/avatar", cmd: "brief", aktionZiel: "foreign", freigabeId: "foreign",
      vcardRoundtrip: ["URL:https://foreign.de"], notiz: "foreign", gruppen: ["foreign"],
      lat: 50, lon: 12, oeffnungszeiten: "foreign" };
    Object.assign(book.einstellungen.adressen, { brief: true, karte: true, route: false });
    const before = JSON.stringify(book);
    assert.equal(await show(["legacy", { lat: 50, lon: 10 }, data]), null);
    const select = i => list().querySelectorAll("button.zeilen-aktion")[i].click();
    select(0); assert.equal(take(), null);
    select(2);
    const stale = take();
    select(1); stale.click();
    assert.equal(form(), null);
    select(2);
    assert.equal(take().textContent, "New contact");
    take().focus();
    assert.equal(w.document.activeElement, take());
    take().click();
    assert.ok(form());
    assert.equal(w.document.activeElement, q("#kontakt-firma"));
    assert.equal(q("#kontakt-firma").value, data.name);
    assert.equal(q("#kontakt-nachname").value, "");
    assert.equal(q("#kontakt-vorname").value, "");
    assert.equal(q(".kontakt-telefon-nummer").value, "+493012345678");
    assert.equal(q(".kontakt-email-adresse").value, "post@museum.de");
    assert.equal(q(".kontakt-webseiten input").value, data.website);
    assert.equal(q("#kontakt-notiz").value, "");
    assert.equal(q("#kontakt-notiz").rows, 2);
    for (const [key, value] of Object.entries(address)) assert.equal(q(".kontakt-anschrift-" + key).value, value);
    assert.equal(JSON.stringify(book), before);
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    const old = save();
    await discard();
    old.click();
    assert.equal(JSON.stringify(book), before);
    button("#kopf-links", "New").click();
    assert.equal(q("#kontakt-notiz").rows, 2);
    assert.equal(q("#kontakt-firma").value, "");
    assert.equal(q("#kontakt-ort").value, "");
    assert.equal(q(".kontakt-webseiten input").value, "");
    button(".kontakt-form-knoepfe", "Cancel").click();

    // Keep an existing local edit through cancellation of the navigation guard.
    input("Museum Lokal");
    list().querySelector("li.zeile").click();
    button("#inhalt-rechts", "Edit").click();
    const editor = q("#kontakt-nachname");
    editor.value = "Unsaved";
    const search = w.MagnoliePlaces.search;
    w.MagnoliePlaces.search = async () => { throw Object.assign(new Error(), { code: "BUDGET" }); };
    globe().click();
    input("Museum"); enter(); await tick();
    assert.match(list().textContent, /specific search term.*radius/);
    assert.equal(q("#kontakt-nachname"), editor);
    assert.equal(editor.value, "Unsaved");
    assert.equal(JSON.stringify(book), before);
    w.MagnoliePlaces.search = search;
    (await show(data)).click();
    await guard("Cancel");
    assert.equal(q("#kontakt-nachname"), editor);
    assert.equal(editor.value, "Unsaved");
    take().click();
    await guard("Discard");
    assert.ok(form());
    assert.equal(JSON.stringify(contacts[0]), local);
    await discard();

    const office = { ...data, name: "Agentur für Arbeit", verified: true, official: true,
      besucheranschrift: { ...address, id: "foreign" },
      postanschrift: { name: "Agentur für Arbeit", plz: "02619", ort: "Bautzen", grossempfaenger: true } };
    (await show(office, "Bautzen")).click();
    assert.equal(q("#kontakt-ort").value, "");
    assert.match(q("#kontakt-notiz").value, /^Postal address: Agentur für Arbeit, 02619 Bautzen\nVisitor address: Marktstraße 7, 02625 Bautzen, Deutschland$/);
    for (const s of [".kontakt-telefon-nummer", ".kontakt-email-adresse", ".kontakt-webseiten input"])
      assert.equal(q(s).value, "");
    await discard();
    (await show({ name: "Praxis", website: "http://localhost", telefon: "++49", email: "Post@Praxis.de",
      besucheranschrift: { strasse: "https://foreign.de", ort: "Bautzen" } })).click();
    // Drop the URL independently of the valid city.
    assert.equal(q("#kontakt-notiz").value, "Visitor address: Bautzen\nEmail: Post@praxis.de");
    assert.equal(q(".kontakt-email-adresse").value, "");
    assert.equal(q(".kontakt-webseiten input").value, "");
    assert.equal(q(".kontakt-telefon-nummer").value, "");
    await discard();
    const station = { name: "Bahnhof Bautzen", besucheranschrift: { ort: "Bautzen", plz: "02625" },
      lat: 51.1825, lon: 14.4292, position: { lat: 52.52, lon: 13.405 }, notiz: "foreign" };
    const coords = "Location (WGS84): 51.1825, 14.4292";
    const stationNote = "Visitor address: 02625 Bautzen\n" + coords;
    const long = { name: "Bahnhof Großpostwitz", besucheranschrift: { ort: "Großpostwitz/O.L." },
      lat: 51.11860275268555, lon: 14.436500549316406 };
    for (const [lines, height] of [[2, 2], [3, 3], [8, 5]]) {
      visibleLines = lines;
      (await show(long)).click();
      const note = q("#kontakt-notiz");
      assert.equal(note.value, "Visitor address: Großpostwitz/O.L.\nLocation (WGS84): 51.11860275268555, 14.436500549316406");
      assert.equal(note.rows, height);
      assert.equal(w.document.activeElement, q("#kontakt-firma"));
      assert.equal(note.style.height, "");
      note.style.height = "145px";
      note.dispatchEvent(new w.Event("input", { bubbles: true }));
      await tick();
      assert.equal(note.style.height, "145px");
      assert.equal(note.rows, height);
      await discard();
    }
    contacts.push({ id: "legacy", firma: station.name });
    (await show(station)).click();
    assert.match(q(".ort-uebernahme [role=status]").textContent, /\(1\): Bahnhof Bautzen/);
    assert.equal(form(), null);
    assert.deepEqual(contacts.pop(), { id: "legacy", firma: station.name });
    (await show(station)).click();
    assert.equal(q("#kontakt-notiz").value, stationNote);
    assert.equal(q("#kontakt-ort").value, "");
    assert.equal(q(".kontakt-telefon-nummer").value, "");
    assert.equal(w.document.activeElement, q("#kontakt-firma"));
    q("#kontakt-notiz").value += "\nMeine Ergänzung";
    button(".kontakt-form-knoepfe", "Cancel").click();
    await guard("Cancel");
    assert.equal(q("#kontakt-notiz").value, stationNote + "\nMeine Ergänzung");
    await discard();
    (await show({ ...station, besucheranschrift: { ort: "Bautzen", strasse: "Bahnhofstraße" },
      oeffnungszeiten: "Mo–Fr 08:00–18:00\r\nSa 09:00–12:00" })).click();
    assert.equal(q("#kontakt-notiz").value, "Visitor address: Bahnhofstraße, Bautzen\n" + coords +
      "\nOpening hours: Mo–Fr 08:00–18:00\nSa 09:00–12:00");
    assert.equal(q(".kontakt-anschrift-strasse").value, "");
    await discard();
    // The only public address field in the station hit is its locality.
    for (const ort of ["Großpostwitz/O.L.", "Großpostwitz / O. L.", "Großpostwitz/OL",
      "Großpostwitz O.L.", "Königswartha/O.L.".normalize("NFC"), "Königswartha/O.L.".normalize("NFD"),
      "St. Egidien", "Frankfurt a. d. Oder"]) {
      (await show({ ...station, besucheranschrift: { ort } })).click();
      assert.equal(q("#kontakt-notiz").value, `Visitor address: ${ort}\n${coords}`);
      assert.equal(q("#kontakt-ort").value, "");
      assert.equal(q(".kontakt-telefon-nummer").value, "");
      await discard();
    }
    const halt = { name: "Haltepunkt", strasse: "Weg 1", plz: "02692" };
    await show({ ...halt, ort: "Großpostwitz" });
    assert.equal(q(".ort-details .ortstreffer").querySelectorAll("button").length, 2);
    for (const ort of ["Großpostwitz/O.L.", "Großpostwitz O.L."]) {
      const transfer = await show({ ...halt, ort });
      if (ort.includes("/")) assert.equal(q(".ort-details .ortstreffer button"), null);
      transfer.click();
      assert.equal(q("#kontakt-ort").value, "");
      assert.equal(q("#kontakt-notiz").value, `Address: Weg 1, 02692 ${ort}`);
      await discard();
    }
    for (const ort of ["evil.de/O.L.", "www.evil.de / O. L.", "https://evil.de/O.L.", "Ort/O.L.de",
      "Ort/O.L./x", "Ort//O.L.", "Ort/../O.L.", "Ort/DE", "Ort/Ort", "Ort/X.Y.", "/O.L.",
      "Ort.O.L.", "Ort/O.\u202eL.", "Ort/\nO.L.", "Ort/\tO.L.", "Ort/O.L.\u0000"]) {
      (await show({ ...station, besucheranschrift: { ort } })).click();
      assert.equal(q("#kontakt-notiz").value, coords, ort);
      await discard();
    }
    for (const bad of ["https://evil.de", "evil.de", "file:///tmp/x", "javascript:alert(1)", "a@b.de",
      "Bautzen\nURL:other", "Bautzen\u202e", "Weg\t7", "<b>Ort</b>", "x".repeat(161)]) {
      (await show({ ...station, besucheranschrift: { ort: bad, strasse: bad, plz: "00000", land: bad },
        oeffnungszeiten: "Mo 9–12\n" + bad, lat: "51", lon: true })).click();
      assert.equal(q("#kontakt-notiz").value, "", bad);
      await discard();
    }
    (await show({ ...station, besucheranschrift: { ort: "Bautzen", get strasse() { assert.fail(); } },
      lat: 91, oeffnungszeiten: "Mo 28:00-29:00" })).click();
    assert.equal(q("#kontakt-notiz").value, "Visitor address: Bautzen");
    await discard();
    (await show({ name: "Haltepunkt", besucheranschrift: { plz: "02625" },
      oeffnungszeiten: "Mo 9–12\n".repeat(15) })).click();
    assert.equal(q("#kontakt-notiz").value, "Visitor address: 02625");
    await discard();
    (await show({ ...station, besucheranschrift: address, oeffnungszeiten: "Mo 9–12" })).click();
    assert.equal(q("#kontakt-notiz").value, "Visitor address: Marktstraße 7, 02625 Bautzen, Deutschland\nOpening hours: Mo 9–12");
    await discard();
    assert.equal(JSON.stringify(book), before);
    assert.equal(await show({ name: "<img src=foreign>" }), null);
    const late = await show(data);
    input("Andere Suche"); late.click();
    assert.equal(form(), null);
    assert.equal(contacts.length, 1);
    (await show(data)).click();
    const commit = save();
    commit.click(); await tick();
    assert.equal(contacts.length, 2);
    assert.equal(JSON.stringify(contacts[0]), local);
    const created = contacts[1];
    assert.ok(created.id && created.id !== "local" && !created.sync);
    assert.equal(created.firma, data.name);
    assert.equal(created.email, "post@museum.de");
    assert.equal(created.strasse, address.strasse);
    assert.ok(created.vcardRoundtrip.includes("URL:" + data.website));
    assert.doesNotMatch(JSON.stringify(created), /foreign|freigabeId|aktionZiel|oeffnungszeiten/);
    commit.click();
    assert.equal(contacts.length, 2);
    const after = JSON.stringify(contacts);
    for (const duplicate of [{ ...address, strasse: "Marktstr. 7", name: data.name },
      { name: "Andere", email: data.email }, { name: "Andere", telefon: "030 12345678" }]) {
      (await show(duplicate)).click();
      assert.match(q(".ort-uebernahme [role=status]").textContent, /\(1\): Testmuseum/);
      assert.equal(form(), null);
    }
    contacts.push({ id: "shared", firma: "Zentrale", telefon: data.telefon });
    (await show(data)).click();
    assert.match(q(".ort-uebernahme [role=status]").textContent, /\(2\): Testmuseum, Zentrale/);
    contacts.pop();
    (await show({ ...address, name: data.name, strasse: "Weg 9" })).click();
    assert.ok(form());
    contacts.push({ id: "late", firma: data.name, ...address, strasse: "Weg 9" });
    save().click();
    assert.ok(form());
    assert.equal(contacts.length, 3);
    contacts.pop();
    await discard();
    assert.equal(JSON.stringify(contacts), after);
    button("#kopf-links", "New").click();
    q("#kontakt-firma").value = "Neues Haus";
    (await show({ name: "Neues Haus" })).click();
    await guard("Save");
    assert.equal(form(), null);
    assert.equal(contacts.length, 3);
    assert.equal(contacts[2].firma, "Neues Haus");
    (await show({ name: "Wechsel" })).click();
    const detached = save();
    const leave = t.wechsel("aufgaben");
    await guard("Discard");
    await leave;
    detached.click();
    assert.equal(contacts.length, 3);
    await t.wechsel("adressen");
    assert.ok(!q("#kontakt-firma")?.value);
    (await show(station)).click();
    save().click();
    assert.equal(contacts.length, 4);
    assert.equal(contacts[3].notiz, stationNote);
    assert.equal(contacts[3].ort, "");
    assert.doesNotMatch(JSON.stringify(contacts[3]), /52\.52|13\.405|foreign|GEO:/);
    (await show(station)).click();
    assert.match(q(".ort-uebernahme [role=status]").textContent, /\(1\): Bahnhof Bautzen/);
    assert.equal(form(), null);
    assert.ok(!sent.some(m => ["brief", "mail", "sozial", "karte", "telefon_waehlen"].includes(m.cmd)));

    // A mirrored phone must already have its normal type before the first reload.
    const change = (field, value) => {
      field.value = value;
      field.dispatchEvent(new w.Event("input", { bubbles: true }));
    };
    const create = async (name, telefon, edit) => {
      (await show({ name, telefon, mobil: "+491701111111", typen: ["FAX"], sync: true })).click();
      edit();
      const count = contacts.length;
      save().click(); await tick();
      assert.equal(contacts.length, count + 1);
      return contacts[count];
    };
    const work = await create("Station Work", "+493012345671", () => {
      change(q(".kontakt-telefon-art"), "Work");
      change(q(".kontakt-telefon-nummer"), "+493012345672");
      button(".kontakt-formular.neu", "+ Phone number").click();
      change(q(".kontakt-telefon-zeile:last-child .kontakt-telefon-art"), "Mobile");
      change(q(".kontakt-telefon-zeile:last-child .kontakt-telefon-nummer"), "+491701234567");
    });
    const label = await create("Station Label", "+493012345673", () =>
      change(q(".kontakt-telefon-art"), "Information"));
    const cleared = await create("Station Empty", "+493012345674", () =>
      change(q(".kontakt-telefon-nummer"), ""));
    const mobile = await create("Station Mobile", "+491701234568", () =>
      change(q(".kontakt-telefon-art"), "Mobile"));
    // With only one mobile number, both legacy fields mirror it. Compare
    // explicit typing to the ordinary editor, including its read semantics.
    button("#kopf-links", "New").click();
    change(q("#kontakt-firma"), "Local Mobile");
    change(q(".kontakt-telefon-nummer"), "+491701234569");
    change(q(".kontakt-telefon-art"), "Mobile");
    save().click(); await tick();
    const manual = contacts.at(-1);
    assert.equal(manual.firma, "Local Mobile");
    const copy = value => JSON.parse(JSON.stringify(value));
    const phones = k => copy([k.telefon, k.mobil, k.telefone, k.sync]);
    assert.deepEqual(phones(mobile), ["+491701234568", "+491701234568",
      [{ wert: "+491701234568", typen: ["CELL"] }], false]);
    const expected = new Map([
      [created.id, ["+493012345678", "", [{ wert: "+493012345678", typen: ["VOICE"] }], false]],
      [work.id, ["+493012345672", "+491701234567", [
        { wert: "+493012345672", typen: ["WORK", "VOICE"] }, { wert: "+491701234567", typen: ["CELL"] }], false]],
      [label.id, ["+493012345673", "", [{ wert: "+493012345673", typen: ["VOICE"], label: "Information" }], false]],
      [cleared.id, ["", "", [], false]],
      [contacts[3].id, ["", "", [], false]]
    ]);
    const check = () => {
      const current = id => t.daten().kontakte.find(k => k.id === id);
      for (const [id, values] of expected)
        assert.deepEqual(phones(current(id)), values);
      assert.deepEqual(phones(current(mobile.id))[2][0].typen, phones(current(manual.id))[2][0].typen);
    };
    check();
    const daten = copy(t.daten());
    w.App.init({ gesperrt: true });
    w.App.init({ neu: false, regional: { language: "en", timeZone: "UTC" }, daten });
    t.oeffneBuch();
    await t.wechsel("adressen");
    check();
    assert.ok(!sent.some(m => /sync/i.test(m.cmd)));
  };
}
(async () => {
  for (const root of ["../web", "../../magnolie-organizer-windows/app/web"]) {
    await probe(root, setup);
    console.log(root, "Places new draft, guard, save, stale actions, duplicates and address purposes OK");
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
