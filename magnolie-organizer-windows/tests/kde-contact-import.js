"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
const source = fs.readFileSync(file, "utf8").split("async function run(web)")[0].replace(
  'w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8"));',
  'w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8").replace("speichereJetzt: speichereJetzt,", "kdeZustand: () => ({ editor: !!aktiverEditor, syncLaeuft, kontaktImportDialogOffen, gesperrt, foto: !!kontaktFotoLauf, quelle: telefonStand?.kdeconnect }), kdePlan: kdeKontaktPlan, kdeEntwurf: kdeKontaktEntwurf, kdeStart: starteKdeKontaktImport, speichereJetzt: speichereJetzt,"));');
harness._compile(source + "\nmodule.exports={boot,roots};", file);
const plain = value => JSON.parse(JSON.stringify(value));
const binding = "urn:magnolie:import:kde:" + "a".repeat(64);
const card = values => ({ bindung: binding, hash: "b".repeat(64), kontakt: values });

async function preview(web, data, mode = "apply", provider = "kde") {
  const groupMode = mode.startsWith("groups-");
  const b = await harness.exports.boot(web, { ...data, einstellungen: { adressen: { foto: false } } });
  const device = provider === "notes" ? "notes:11111111-1111-4111-8111-111111111111" : "paired", fingerprint = "a".repeat(64), uid = "remote-one";
  const remote = { uid, bindung: "urn:magnolie:import:" + provider + ":" + createHash("sha256").update(
    provider + "-contact-v1\0" + device + "\0" + fingerprint + "\0" + uid).digest("hex"),
    kontakt: { vorname: "Remote", email: "one@example.org", firma: "Company",
      ...(groupMode ? { vcardRoundtrip: mode === "groups-clear" ? [] : ["CATEGORIES:Arbeit"] } : {}),
      ...(provider === "notes" ? { sozialeMedien: [{ dienst: "whatsapp", wert: "+49123456789" }] } : {}) } };
  try {
    b.t.daten().einstellungen.adressen.foto = false;
    b.w.App.telefonStand(provider === "notes" ? { peers: [{ device_id: device.slice(6), state: "online_wifi", own_device: true,
      remote_own_device: true, contacts_read_available: true, contacts_fingerprint: fingerprint }], kdeconnect: { contacts_available: false } } :
      { peers: [], kdeconnect: { contacts_available: true, contacts_device_id: device } });
    const before = plain(b.t.daten().kontakte), done = new Set();
    let clicked = false, completed = false, indexRequests = 0;
    b.t.kdeStart().then(() => { completed = true; });
    const deadline = Date.now() + 6000;
    while (Date.now() < deadline) {
      await new Promise(resolve => setImmediate(resolve));
      for (const message of b.messages) {
        if (done.has(message)) continue;
        done.add(message);
        if (message.cmd === "speichern") b.w.App.gespeichert({ id: message.id, ok: true });
        if (message.cmd === "mutations_snapshot") b.w.App.mutationsSnapshot({ token: message.token, ok: mode !== "snapshot-error" });
        if (message.cmd !== "telefon_kontakte") continue;
        if (!message.uids) indexRequests++;
        if (message.uids && mode === "locked") {
          b.w.App.init({ gesperrt: true });
          assert.equal(b.w.document.querySelector(".kontakt-import-dialog"), null, "locking removes the sensitive preview");
          b.w.App.telefonKontakte({ ok: true, requestId: message.requestId, device_id: device, fingerprint, contacts: [remote] });
          assert.equal(b.t.daten().kontakte.length, 0, "late reply cannot cross the lock boundary");
          return plain(b.t.daten());
        }
        if (message.uids && mode === "timeout") {
          const timer = b.timers.find(timer => timer.delay === 12000 && !timer.cancelled);
          assert.ok(timer); timer.fn(); timer.cancelled = true;
        }
        b.w.App.telefonKontakte({ ok: true, requestId: message.requestId, device_id: device,
          native_cache: mode === "native-cache-refresh",
          fingerprint: message.uids && mode === "source-changed" || !message.uids && indexRequests > 1 && mode === "repaired" ? "b".repeat(64) : fingerprint,
          contacts: message.uids ? mode === "incomplete" ? [] : [remote] :
            [{ uid, modified_ms: indexRequests > 1 && ["index-changed", "native-cache-refresh"].includes(mode) ? 2 : 1 }] });
      }
      const dialog = b.w.document.querySelector(".kontakt-import-dialog");
      if (completed && !clicked) {
        assert.ok(dialog, JSON.stringify(b.t.kdeZustand()));
        assert.deepEqual(plain(b.t.daten().kontakte), before, "retrieval and preview never mutate contacts");
        if (["incomplete", "source-changed", "timeout"].includes(mode)) {
          assert.equal(dialog.querySelector(".hauptknopf").disabled, true); return before;
        }
        assert.ok(dialog.querySelector("details"), dialog.textContent);
        if (groupMode) {
          const row = [...dialog.querySelectorAll(".formzeile")].find(row => row.textContent.startsWith("Contact groups"));
          assert.ok(row, "Current and explicitly empty groups need a dedicated preview decision: " + dialog.textContent);
          const select = row.querySelector("select");
          assert.ok(select);
          select.value = mode === "groups-keep" ? "keep" : "incoming";
          select.dispatchEvent(new b.w.Event("change"));
        }
        if (provider === "notes") {
          assert(dialog.textContent.includes("Magnolie Notes"), "the preview must identify its Notes source");
          if (!before.length) assert(dialog.textContent.includes("WhatsApp"),
            "Actual messenger assignment must be visible before first import: " + dialog.textContent);
        }
        clicked = true;
        if (mode === "device-changed") {
          b.w.App.telefonStand({ peers: [], kdeconnect: { contacts_available: true, contacts_device_id: "other-phone" } });
          assert.equal(b.w.document.querySelector(".kontakt-import-dialog"), null);
          assert.deepEqual(plain(b.t.daten().kontakte), before);
          return plain(b.t.daten());
        }
        if (mode === "local-edit") b.t.daten().kontakte.push({ id: "local-edit", vorname: "Local edit" });
        if (mode === "cancel") {
          [...dialog.querySelectorAll("button")].find(button => button.textContent === "Cancel").click();
        } else dialog.querySelector(".hauptknopf").click();
      }
      if (clicked && ["repaired", "index-changed", "local-edit"].includes(mode) && dialog?.querySelector(".einst-hinweis").textContent === "Conflict") {
        assert.equal(b.messages.some(m => m.cmd === "mutations_snapshot"), false, "changed source/local data prevents import before snapshot");
        if (mode === "local-edit") assert.equal(b.t.daten().kontakte[0].id, "local-edit");
        else assert.deepEqual(plain(b.t.daten().kontakte), before);
        return plain(b.t.daten());
      }
      if (clicked && mode === "snapshot-error" && b.messages.some(m => m.cmd === "mutations_snapshot" && done.has(m))) {
        assert.deepEqual(plain(b.t.daten().kontakte), before, "failed snapshot prevents mutation");
        assert.equal([...dialog.querySelectorAll("button")].find(button => button.textContent === "Cancel").disabled, false);
        return before;
      }
      if (clicked && !b.w.document.querySelector(".kontakt-import-dialog")) {
        const result = plain(b.t.daten());
        if (mode === "cancel") assert.deepEqual(result.kontakte, before);
        else {
          assert.equal(result.kontakte.length, 1);
          assert.equal(b.messages.some(m => m.cmd === "mutations_snapshot"), groupMode || before.length === 0,
            "unchanged replay must not create another recovery snapshot");
          assert.equal(result.kontakte[0].firma, "Company");
          assert.ok(b.saves().some(m => JSON.parse(m.text).kontakte[0]?.firma === "Company"));
          if (groupMode) assert.deepEqual(Array.from(b.t.kontaktGruppen(b.t.daten().kontakte[0])),
            mode === "groups-keep" ? ["Colleagues"] : mode === "groups-clear" ? [] : ["Work"]);
        }
        assert.deepEqual(result.einstellungen.sync.telefonKontaktAutomatik, {},
          "The one-time import changed the automatic contact choice");
        assert.ok(!b.messages.some(m => /^telefon_kontakt(fotos|werte|gruppen|gruppentitel)$/.test(m.cmd)),
          "The one-time import triggered continuous read or write with automation disabled");
        return result;
      }
    }
    throw new Error("Kontaktvorschau nicht abgeschlossen: " + b.w.document.querySelector(".kontakt-import-dialog")?.textContent);
  } finally { b.close(); }
}

(async () => {
  for (const web of harness.exports.roots.filter(root => !process.argv.includes("--linux-only") || !root.includes("windows"))) {
    const b = await harness.exports.boot(web, { kontakte: [
      { id: "one", uid: "local-identity", vorname: "Local", email: "one@example.org", fotoManuell: true, foto: "" },
      { id: "two", vorname: "Other", email: "shared@example.org" },
      { id: "three", vorname: "Third", email: "shared@example.org" }
    ] });
    try {
      b.t.baueEinstellungen(); b.w.document.querySelector("#einst-tab-sync").click();
      const section = b.w.document.querySelector("#telefon-kontakt-import");
      const importButton = section.querySelector("#kde-kontakte-abrufen");
      assert(section.hidden && importButton.disabled, "No phone source must not expose contact import");
      b.w.App.telefonStand({ peers: [], kdeconnect: { paired: true,
        contacts_available: true, contacts_device_id: "missing-live-status" } });
      assert(section.hidden && importButton.disabled, "A missing live KDE status must not enable contact import");
      b.w.App.telefonStand({ peers: [], kdeconnect: { paired: true, available: false,
        contacts_available: true, contacts_device_id: "stale-cache" } });
      assert(section.hidden, "Cached KDE contact metadata made an offline import visible");
      b.w.App.telefonStand({ peers: [], kdeconnect: { paired: true, available: true,
        contacts_available: true, contacts_device_id: "live-kde" } });
      assert(!section.hidden && !importButton.disabled);
      const notePeer = { device_id: "11111111-1111-4111-8111-111111111111", state: "online_wifi",
        own_device: true, remote_own_device: true, contacts_read_available: true };
      b.w.App.telefonStand({ peers: [notePeer], kdeconnect: { available: false } });
      assert(!section.hidden && !importButton.disabled, "A readable online Notes source did not expose import");
      b.w.App.telefonStand({ peers: [{ ...notePeer, contacts_read_available: false }] });
      assert(section.hidden && importButton.disabled, "Connection without contact capability exposed import");
      b.w.App.telefonStand({ peers: [{ ...notePeer, state: "offline" }] }); assert(section.hidden);
      b.w.App.telefonStand(null); assert(section.hidden);
      b.w.App.telefonStand({ peers: [notePeer], kdeconnect: { available: false } });
      b.w.document.querySelector("#einst-tab-baum").click();
      const contactLink = b.w.document.querySelector("#kde-telefonkontakte-verweis");
      assert(contactLink && !contactLink.hidden);
      b.w.App.telefonStand({ peers: [], kdeconnect: { available: false } });
      assert(contactLink.hidden, "Lost contact source left a dead navigation link visible");
      assert(!b.messages.some(message => message.cmd === "telefon_kontakte"), "Visibility updates started an import");
      const original = plain(b.t.daten().kontakte);
      const first = card({ vorname: "Remote", anzeigename: "Remote", email: "one@example.org", firma: "Company", notiz: "New note" });
      const plan = b.t.kdePlan(first, b.t.daten().kontakte);
      assert.equal(plan.modus, "merge"); assert.equal(plan.zielId, "one");
      const merged = b.t.kdeEntwurf(plan, b.t.daten().kontakte[0]);
      assert.equal(merged.vorname, "Local", "conflicting local scalar stays until explicitly chosen");
      assert.notEqual(merged.anzeigename, "Remote", "incoming FN may not override the retained derived local name");
      assert.equal(merged.firma, "Company"); assert.equal(merged.notiz, "New note");
      assert.equal(merged.uid, "local-identity"); assert.equal(merged.foto, ""); assert.equal(merged.fotoManuell, true);
      assert.deepEqual(plain(b.t.daten().kontakte), original, "preview may not mutate contacts");
      plan.auswahl.vorname = "incoming";
      assert.equal(b.t.kdeEntwurf(plan, b.t.daten().kontakte[0]).vorname, "Remote");
      assert.equal(b.t.kdePlan(card({ email: "shared@example.org" }), b.t.daten().kontakte).modus, "skip",
        "ambiguous targets require a decision");
      const bound = b.t.kdePlan(card({ email: "changed@example.org" }), [merged]);
      assert.equal(bound.zielId, "one", "source binding survives changed phone fields");
      const differentSource = { ...first, bindung: "urn:magnolie:import:kde:" + "c".repeat(64), kontakt: { vorname: "Remote" } };
      assert.equal(b.t.kdePlan(differentSource, [merged]).modus, "new", "a name is not a source identity");
      b.w.App.init({ daten: { kontakte: [merged] }, neu: false });
      assert.deepEqual(plain(b.t.daten().kontakte[0].importBindungen), [binding], "binding survives reload");
      assert.equal(b.t.daten().kontakte[0].kdeImportStaende[binding], first.hash, "accepted source version survives reload");
      const again = b.t.kdePlan(first, b.t.daten().kontakte);
      assert.equal(again.modus, "merge"); assert.equal(again.zielId, "one");
      const newPlan = b.t.kdePlan(differentSource, []), created = b.t.kdeEntwurf(newPlan, null);
      assert.ok(created.id && created.uid); assert.deepEqual(plain(created.importBindungen), [differentSource.bindung]);
      for (const provider of ["kde", "notes"]) for (const groups of [["Arbeit"], []]) {
        const local = { id: "group-target", vcardRoundtrip: ["CATEGORIES:Kollegen", "X-LOCAL:preserve"] };
        const incoming = { bindung: "urn:magnolie:import:" + provider + ":" + "d".repeat(64), hash: "e".repeat(64),
          kontakt: { vcardRoundtrip: groups.length ? ["CATEGORIES:" + groups.join(",")] : [] } };
        const groupPlan = b.t.kdePlan(incoming, [local]);
        groupPlan.auswahl.gruppen = "incoming";
        const changed = b.t.kdeEntwurf(groupPlan, local);
        assert.deepEqual(Array.from(b.t.kontaktGruppen(changed)), groups.length ? ["Work"] : [],
          "Explicit incoming membership must support removal, including an empty group set");
        assert.ok(changed.vcardRoundtrip.includes("X-LOCAL:preserve"));
        groupPlan.auswahl.gruppen = "keep";
        assert.deepEqual(Array.from(b.t.kontaktGruppen(b.t.kdeEntwurf(groupPlan, local))), ["Colleagues"]);
        assert.deepEqual(local.vcardRoundtrip, ["CATEGORIES:Kollegen", "X-LOCAL:preserve"], "Group preview mutated its target");
      }
      console.log("OK KDE-Kontaktvorschau und Quellbindung:", web);
    } finally { b.close(); }
    const imported = await preview(web, {});
    const notesImported = await preview(web, {}, "apply", "notes");
    assert.equal(notesImported.kontakte[0].sozialeMedien[0].dienst, "whatsapp");
    assert(notesImported.kontakte[0].importBindungen[0].startsWith("urn:magnolie:import:notes:"));
    const notesRepeated = await preview(web, notesImported, "apply", "notes");
    assert.equal(notesRepeated.kontakte[0].id, notesImported.kontakte[0].id, "repeated Notes import must retain the same local card");
    for (const provider of ["kde", "notes"]) for (const mode of ["groups-incoming", "groups-clear", "groups-keep"]) {
      const grouped = plain(provider === "notes" ? notesImported : imported);
      grouped.kontakte[0].vcardRoundtrip = ["CATEGORIES:Kollegen", "X-LOCAL:preserve"];
      await preview(web, grouped, mode, provider);
    }
    for (const mode of ["cancel", "source-changed", "snapshot-error", "device-changed"])
      await preview(web, {}, mode, "notes");
    imported.kontakte[0].vorname = "Local edit";
    const repeated = await preview(web, imported);
    assert.equal(repeated.kontakte[0].id, imported.kontakte[0].id);
    assert.equal(repeated.kontakte[0].vorname, "Local edit", "unchanged phone version does not overwrite local edits");
    for (const mode of ["cancel", "incomplete", "source-changed", "snapshot-error", "timeout", "locked", "device-changed", "repaired", "index-changed", "local-edit", "native-cache-refresh"])
      await preview(web, {}, mode);
    console.log("OK KDE-Abruf, Vorschau, Snapshot, Speicherung, Wiederholung und Fehlerfälle:", web);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
