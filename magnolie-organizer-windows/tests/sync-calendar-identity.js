"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const { webcrypto } = require("node:crypto"), { JSDOM } = require("jsdom");
const root = path.resolve(__dirname, ".."), clone = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setTimeout(resolve, 10));
const ports = [path.join(root, "app/web")];
const linux = path.resolve(root, "../magnolie-organizer/web");
if (fs.existsSync(path.join(linux, "index.html"))) ports.unshift(linux);
const item = (id, source) => ({ id, uid: "shared@example.test", syncKalenderUid: source,
  titel: id, notiz: id + " original", datum: "2026-11-27", zeit: id === "a" ? "09:00" : "10:00",
  faellig: "2026-11-27", sync: true, syncQuellen: { [source]: { id: "/" + id, etag: '"observed"' } } });
const entries = () => [item("a", "calendar-a"), item("b", "calendar-b")];
const both = (data, field, edited = false) => {
  assert.deepEqual(Array.from(data[field], value => value.id), ["a", "b"]);
  assert.equal(data[field][0].notiz, "a original");
  assert.equal(data[field][1].notiz, edited ? "b edited during sync" : "b original");
};
const unchanged = (data, before, messages, conflict) => {
  for (const field of ["termine", "aufgaben", "kontakte", "geloescht"])
    assert.deepEqual(clone(data[field]), before[field], field + " changed after a rejected response");
  assert.ok(data.syncAbgleichBasis, "rejected response discarded its recovery baseline");
  assert.equal(messages.filter(message => ["sync_commit", "sync_bestaetigen"].includes(message.cmd)).length, 0);
  if (conflict) assert.match(data.syncStatus.letzterFehler, /Conflict/);
};
const addressbookOnly = { kalenderUid: "", kalenderUids: [], adressbuchUid: "synthetic-addressbook",
  automatisch: false, erfolgsmeldungen: false };
const unrelatedCalendars = () => ({
  termine: [...entries().map(value => ({ ...value, sync: false, syncKalenderUid: "",
    icsQuelleId: "offline-calendar", syncQuellen: {} })),
    { ...item("c", "unselected-calendar"), uid: "third@example.test" }],
  aufgaben: [{ ...item("task", "unselected-calendar"), uid: "task@example.test" }],
  syncMetadaten: { nextcloud: { kalender: { "offline-calendar": { etag: "keep-calendar-metadata" } } } }
});
const updateContact = (data, payload) => {
  payload.kontakte[0].notiz = "provider contact update";
  payload.syncMetadaten.nextcloud.adressbuecher["synthetic-addressbook"] = { etag: "new-contact-metadata" };
};
const verifyContactOnly = (data, before, messages) => {
  for (const field of ["termine", "aufgaben", "geloescht"])
    assert.deepEqual(clone(data[field]), before[field], "unselected " + field + " changed");
  assert.equal(data.kontakte[0].notiz, "provider contact update");
  assert.equal(data.syncMetadaten.nextcloud.adressbuecher["synthetic-addressbook"].etag, "new-contact-metadata");
  assert.deepEqual(clone(data.syncMetadaten.nextcloud.kalender), before.syncMetadaten.nextcloud.kalender);
  assert.equal(data.syncStatus.letzterFehler, "");
  assert.ok(!data.syncAbgleichBasis, "contact-only result was rejected");
  assert.ok(messages.some(message => ["sync_commit", "sync_bestaetigen"].includes(message.cmd)), "accepted contact result was not acknowledged");
};
const contactOnly = { field: "kontakte", settings: addressbookOnly, extra: unrelatedCalendars,
  initial: () => [{ id: "contact", uid: "contact@example.test", vorname: "Synthetic", notiz: "before", sync: true }] };
const cases = [
  { ...contactOnly, name: "contact-only sync retains unchanged unrelated ambiguous calendar entries",
    change: updateContact, verify: verifyContactOnly },
  { ...contactOnly, name: "contact-only sync retains late calendar edits, additions and deletion metadata",
    change: (data, payload, T) => {
      updateContact(data, payload); data.termine[1].notiz = "late unrelated edit";
      const deleted = data.termine.find(value => value.id === "c");
      T.merkeGeloescht("termine", deleted); data.termine = data.termine.filter(value => value !== deleted);
      const task = data.aufgaben[0]; T.merkeGeloescht("aufgaben", task); T.entferneAufgabe(task);
      data.termine.push(T.normalisiere({ termine: [{ ...item("new", ""), uid: "new@example.test", sync: false }] }).termine[0]);
    }, verify: verifyContactOnly },
  { ...contactOnly, name: "contact-only request selection is frozen before its save acknowledgement",
    beforeDispatch: data => { data.einstellungen.sync.kalenderUid = "late-calendar";
      data.einstellungen.sync.kalenderUids = ["late-calendar"]; },
    inspectRequest: request => { assert.equal(request.wahl.kalenderUid, ""); assert.deepEqual(request.wahl.kalenderUids, []); },
    change: updateContact, verify: verifyContactOnly },
  { ...contactOnly, name: "contact-only response may omit unrelated calendar collections",
    change: (data, payload) => {
      updateContact(data, payload); delete payload.termine; delete payload.aufgaben;
      delete payload.geloescht.termine; delete payload.geloescht.aufgaben;
    }, verify: verifyContactOnly },
  { ...contactOnly, name: "pending Windows transaction keeps its original source selection on retry",
    afterDispatch: async (T, w, messages, original) => {
      if (!original.transactionId) return original; // Linux uses fresh request IDs, not this journal path.
      const unexpected = { ...clone(original.daten), transactionId: original.transactionId, ok: true };
      unexpected.termine[0].notiz = "unrequested calendar change";
      w.App.syncFertig(unexpected); await tick();
      assert.match(T.daten().syncStatus.letzterFehler, /Conflict/);
      assert.equal(messages.filter(message => ["sync_commit", "sync_bestaetigen"].includes(message.cmd)).length, 0);
      T.daten().einstellungen.sync.kalenderUid = "retry-calendar";
      T.daten().einstellungen.sync.kalenderUids = ["retry-calendar"];
      T.starteSync(true);
      for (let i = 0; i < 100 && messages.filter(message => message.cmd === "sync").length < 2; i++) await tick();
      const attempts = messages.filter(message => message.cmd === "sync"), retry = attempts[1];
      assert.ok(retry, "pending transaction did not retry");
      assert.equal(retry.transactionId, original.transactionId);
      assert.deepEqual(retry.wahl, original.wahl, "retry changed the selection of a pending transaction");
      return retry;
    }, change: updateContact, verify: verifyContactOnly },
  ...["termine", "aufgaben", "deleted-termine", "deleted-aufgaben"].map(field => ({
    ...contactOnly, name: "contact-only response cannot modify unselected " + field,
    change: (data, payload) => {
      updateContact(data, payload);
      if (field.startsWith("deleted-")) payload.geloescht[field.slice(8)].push({ uid: "injected", zeit: 1, syncKalenderUid: "unselected-calendar" });
      else payload[field][0].notiz = "unexpected provider edit";
    }, verify: (data, before, messages) => unchanged(data, before, messages, true)
  })),
  { ...contactOnly, name: "a legacy baseline without a bound selection cannot bypass ambiguity checks",
    change: (data, payload) => { updateContact(data, payload); delete data.syncAbgleichBasis.wahl; },
    verify: (data, before, messages) => unchanged(data, before, messages, true) },
  { name: "unchanged events in different calendars", field: "termine", verify: data => both(data, "termine") },
  ...["termine", "aufgaben"].map(field => ({ name: field + " late edit stays in its calendar", field,
    change: data => { data[field][1].notiz = "b edited during sync"; }, verify: data => both(data, field, true) })),
  ...["termine", "aufgaben"].map(field => ({ name: field + " late deletion preserves the other calendar", field,
    change: (data, payload) => {
      const deleted = data[field].find(value => value.id === "b");
      data[field] = data[field].filter(value => value.id !== "b");
      data.geloescht[field].push({ uid: deleted.uid, zeit: 10, syncKalenderUid: "calendar-b",
        syncQuellen: { "calendar-b": { id: "/b", etag: '"observed"' } } });
      payload[field][1].syncQuellen["calendar-b"].etag = '"new-server-revision"';
    }, verify: data => {
      assert.deepEqual(Array.from(data[field], value => value.id), ["a"]);
      assert.equal(data[field][0].notiz, "a original");
      assert.equal(data.geloescht[field].length, 1);
      assert.equal(data.geloescht[field][0].syncKalenderUid, "calendar-b");
      assert.equal(data.geloescht[field][0].syncQuellen["calendar-b"].etag, '"observed"');
    } })),
  ...["icsQuelleId", "kalenderQuelle"].map(source => ({ name: source + " fallback keeps imported calendars", field: "termine",
    initial: () => entries().map((value, index) => ({ ...value, syncKalenderUid: "", syncQuellen: {},
      [source]: source === "kalenderQuelle" ? { id: "import-" + index } : "import-" + index })),
    verify: data => both(data, "termine") })),
  { name: "unqualified legacy UID is separate from another local record", field: "termine",
    initial: () => [ { ...item("a", ""), syncQuellen: {} }, item("b", "calendar-b") ],
    verify: data => both(data, "termine") },
  { name: "UID and local ID are separate namespaces", field: "termine",
    initial: () => [ { ...item("a", ""), uid: "b", syncQuellen: {} }, { ...item("b", ""), uid: "", syncQuellen: {} } ],
    verify: data => both(data, "termine") },
  { name: "same qualified UID still merges a changed remote local ID", field: "termine", initial: () => [item("a", "calendar-a")],
    change: (data, payload) => { data.termine[0].notiz = "local edit"; payload.termine[0].id = "remote-id"; },
    verify: data => { assert.equal(data.termine.length, 1); assert.equal(data.termine[0].notiz, "local edit"); } },
  ...[false, true].flatMap(imported => [false, true].map(deleted => ({
    name: (imported ? "imported" : "new") + " entry binds to its first provider after a late " + (deleted ? "deletion" : "edit"), field: "termine",
    initial: () => [{ ...item("a", ""), sync: false, syncQuellen: {}, ...(imported ? { icsQuelleId: "original-import" } : {}) }],
    change: (data, payload) => {
      payload.termine[0].sync = true; payload.termine[0].syncKalenderUid = "calendar-a";
      payload.termine[0].syncQuellen = { "calendar-a": { id: "/created", etag: '"created"' } };
      if (deleted) { data.termine = []; data.geloescht.termine.push({ uid: "shared@example.test", zeit: 10, syncKalenderUid: "", syncQuellen: {} }); }
      else data.termine[0].notiz = "local edit";
    }, verify: data => {
      if (deleted) {
        assert.equal(data.termine.length, 0, "late provider create resurrected a deleted entry");
        assert.equal(data.geloescht.termine.length, 1);
        assert.equal(data.geloescht.termine[0].syncKalenderUid, "calendar-a");
        assert.equal(data.geloescht.termine[0].syncQuellen["calendar-a"].etag, '"created"');
      } else {
        assert.equal(data.termine.length, 1); assert.equal(data.termine[0].notiz, "local edit");
        assert.equal(data.termine[0].syncKalenderUid, "calendar-a");
      }
    }
  }))),
  { name: "ambiguous provider identity holds before modifying data", field: "termine",
    initial: () => [item("a", "calendar-a"), item("b", "calendar-a")],
    change: data => { data.termine[1].notiz = "local edit"; },
    verify: (data, before, messages) => unchanged(data, before, messages, true) },
  { name: "contact UID merge retains its existing semantics", field: "kontakte",
    initial: () => [{ id: "contact", uid: "shared@example.test", vorname: "Synthetic", notiz: "original", sync: true }],
    change: (data, payload) => { data.kontakte[0].notiz = "local contact edit"; payload.kontakte[0].id = "remote-contact"; },
    verify: data => { assert.equal(data.kontakte.length, 1); assert.equal(data.kontakte[0].notiz, "local contact edit"); } },
  { name: "shared contact UID keeps independent edits on the right cards", field: "kontakte",
    initial: () => [
      { id: "card-a", uid: "shared-contact", vorname: "Synthetic A", sync: true,
        syncQuellen: { "book-a": { id: "provider-a", etag: '"a1"' } } },
      { id: "card-b", uid: "shared-contact", vorname: "Synthetic B", sync: true,
        syncQuellen: { "book-b": { id: "provider-b", etag: '"b1"' } } }
    ],
    change: (data, payload) => {
      data.kontakte[1].notiz = "Concurrent B";
      payload.kontakte[0].notiz = "Provider A";
      payload.kontakte[0].syncQuellen["book-a"].etag = '"a2"';
    },
    verify(data) {
      assert.deepEqual(clone(data.kontakte.map(card => [card.id, card.notiz])),
        [["card-a", "Provider A"], ["card-b", "Concurrent B"]]);
      assert.equal(data.kontakte[0].syncQuellen["book-a"].etag, '"a2"');
      assert.equal(data.kontakte[1].syncQuellen["book-b"].etag, '"b1"');
    }
  },
  { name: "shared contact UID without distinct local IDs holds a late response", field: "kontakte",
    initial: () => [
      { id: "card-a", uid: "collision", vorname: "Synthetic A", sync: true },
      { id: "card-b", uid: "collision", vorname: "Synthetic B", sync: true }
    ],
    change: (data, payload) => { payload.kontakte[1].id = payload.kontakte[0].id; },
    verify: (data, before, messages) => unchanged(data, before, messages, true)
  },
  { name: "shared contact UID binds a late provider create to the card actually deleted", field: "kontakte",
    initial: () => [
      { id: "card-a", uid: "shared-contact", vorname: "Synthetic A", sync: true,
        syncQuellen: { "book-a": { id: "existing-a", etag: '"a1"' } } },
      { id: "card-b", uid: "shared-contact", vorname: "Synthetic B", sync: true,
        syncQuellen: { "book-b": { id: "existing-b", etag: '"b1"' } } }
    ],
    change(data, payload) {
      const [removed] = data.kontakte.splice(1, 1);
      data.geloescht.kontakte.push({ uid: removed.uid, zeit: Date.now(), syncQuellen: clone(removed.syncQuellen) });
      payload.kontakte[1].syncQuellen["book-a"] = { id: "created-b", etag: '"created"' };
      payload.kontakte[1].syncQuellen["book-b"].etag = '"late"';
    },
    verify(data) {
      assert.deepEqual(clone(data.kontakte.map(card => card.id)), ["card-a"]);
      assert.equal(data.geloescht.kontakte.length, 1);
      assert.deepEqual(clone(data.geloescht.kontakte[0].syncQuellen), {
        "book-a": { id: "created-b", etag: '"created"' },
        "book-b": { id: "existing-b", etag: '"b1"' }
      });
    }
  },
  ...["request", "epoch"].map(kind => ({ name: "stale " + kind + " remains rejected", field: "termine",
    change: (data, payload) => {
      if (kind === "epoch") data.syncEpoch = "new-epoch";
      else if (payload.requestId) payload.requestId = "stale";
      else payload.transactionId = "stale";
    },
    verify: (data, before, messages) => unchanged(data, before, messages, false) }))
];

const scoped = (data, payload) => {
  updateContact(data, payload);
  payload.syncScope = clone(data.syncAbgleichBasis.wahl);
};
const birthday = "2000-01-02";
const boundBirthday = {
  ...contactOnly,
  change(data, payload) {
    scoped(data, payload);
    payload.syncMetadaten.nextcloud.pendingCommitId = payload.transactionId;
    payload.kontakte[0].geburtstag = birthday;
  },
  verify: verifyContactOnly
};
const writtenBook = (messages, tx) => {
  const save = messages.find(m => m.cmd === "speichern" && JSON.parse(m.text).syncAbgleichNachweis?.transactionId === tx);
  assert.ok(save, "no durable handoff was requested");
  const book = JSON.parse(save.text);
  assert.equal(book.syncMetadaten.nextcloud.pendingCommitId, tx);
  assert.ok(!book.syncAbgleichBasis && !book.syncMetadaten.nextcloud.ausstehendeTransaktion);
  return save;
};
const reopen = (text, inspect) => check(ports.at(-1), { text, inspect });
const scopedCases = [
  { ...boundBirthday, name: "duplicate complete before save ACK is inert", holdAck: true,
    async afterResult(w, messages, payload) {
      const save = writtenBook(messages, payload.transactionId);
      const before = clone(w.OrganizerTest.daten()), count = messages.length;
      assert.equal(messages.filter(m => m.cmd === "sync_commit").length, 0);
      assert.equal(before.syncStatus.letzterFehler, "");
      w.App.syncFertig(clone(payload));
      await tick();
      assert.deepEqual(clone(w.OrganizerTest.daten()), before);
      assert.ok(!messages.slice(count).some(m => ["speichern", "sync", "sync_commit"].includes(m.cmd)));
      w.App.gespeichert({ id: save.id, ok: true });
      await tick();
      assert.deepEqual(messages.filter(m => m.cmd === "sync_commit").map(m => m.transactionId), [payload.transactionId]);
    } },
  { ...boundBirthday, name: "contact birthday survives two saved book reloads without creating an anniversary",
    async afterResult(w, messages, payload) {
      const { text } = writtenBook(messages, payload.transactionId), saved = JSON.parse(text);
      assert.equal(saved.jahrestage.length, 0);
      const verify = T => {
        const data = T.daten();
        assert.equal(data.kontakte[0].geburtstag, birthday);
        assert.equal(data.kontakte[0].nativeContactImport, undefined);
        for (const field of ["jahrestage", "termine", "aufgaben", "geloescht"])
          assert.deepEqual(clone(data[field]), saved[field], field);
      };
      await reopen(text, async (T, writes) => {
        verify(T);
        T.speichereJetzt();
        await tick();
        await reopen(writtenBook(writes, payload.transactionId).text, verify);
      });
    } },
  { ...boundBirthday, name: "new contact remains contact-only across a second unchanged address book sync",
    change(data, payload) {
      scoped(data, payload);
      payload.syncMetadaten.nextcloud.pendingCommitId = payload.transactionId;
      payload.kontakte.push({ id: "added", uid: "added@example.test", vorname: "Added", geburtstag: birthday });
    },
    async afterResult(w, messages, payload) {
      const first = writtenBook(messages, payload.transactionId);
      await reopen(first.text, async (T, writes, win) => {
        assert.equal(T.daten().jahrestage.length, 0);
        T.starteSync(true);
        for (let i = 0; i < 100 && !writes.some(m => m.cmd === "sync"); i++) await tick();
        const request = writes.find(m => m.cmd === "sync");
        assert.ok(request && request.transactionId !== payload.transactionId);
        const next = clone(request.daten);
        next.syncMetadaten.nextcloud.pendingCommitId = request.transactionId;
        win.App.syncFertig({ ...next, ok: true, transactionId: request.transactionId, syncScope: request.wahl });
        await tick();
        await reopen(writtenBook(writes, request.transactionId).text, again => {
          assert.equal(again.daten().kontakte.find(k => k.id === "added").geburtstag, birthday);
          assert.equal(again.daten().jahrestage.length, 0);
        });
      });
    } },
  { ...boundBirthday, name: "reopen preserves later linked and unlinked calendar entries",
    async afterResult(w, messages, payload) {
      const book = JSON.parse(writtenBook(messages, payload.transactionId).text);
      for (const kontaktId of ["contact", ""]) {
        book.jahrestage = [{ id: "manual", name: "Synthetic", typ: "birthday", datum: "1990-04-05", kontaktId }];
        await reopen(JSON.stringify(book), T => {
          const data = T.daten();
          assert.equal(data.kontakte[0].geburtstag, birthday);
          assert.deepEqual(Array.from(data.jahrestage, j => [j.id, j.kontaktId, j.datum]), [["manual", kontaktId, "1990-04-05"]]);
        });
      }
    } },
  ...["foreign-proof", "different-date", "different-uid", "other-contact"].map(kind => ({ ...boundBirthday,
    name: "contact birthday exemption does not cover " + kind,
    async afterResult(w, messages, payload) {
      const book = JSON.parse(writtenBook(messages, payload.transactionId).text);
      if (kind === "foreign-proof") book.syncAbgleichNachweis.transactionId = "x";
      if (kind === "different-date") book.kontakte[0].geburtstag = "2001-02-03";
      if (kind === "different-uid") book.kontakte[0].uid = "replacement@example.test";
      if (kind === "other-contact") book.kontakte.push({ id: "other", vorname: "Other", geburtstag: birthday });
      await reopen(JSON.stringify(book), T => {
        const target = book.kontakte.at(-1);
        assert.deepEqual(Array.from(T.daten().jahrestage, j => [j.kontaktId, j.datum]), [[target.id, target.geburtstag]]);
      });
    } })),
  ...["birthday", "missing", "selection", "tombstone"].map(kind => ({
    ...contactOnly, name: "bound contact-only rejects " + kind,
    change(data, payload) {
      scoped(data, payload);
      if (kind === "birthday") payload.jahrestage.push({ id: "extra", typ: "birthday", datum: "2000-01-02" });
      if (kind === "missing") delete payload.jahrestage;
      if (kind === "selection") delete payload.syncScope.kalenderUids;
      if (kind === "tombstone") payload.geloescht.aufgaben.push({ uid: "extra" });
    },
    verify(data, before, messages) {
      unchanged(data, before, messages, true);
      assert.deepEqual(clone(data.jahrestage), before.jahrestage);
    }
  })),
  { ...contactOnly, name: "bound contact birthday keeps local calendar intact",
    change(data, payload) { scoped(data, payload); payload.kontakte[0].geburtstag = "2000-01-02"; },
    verify(data, before, messages) {
      verifyContactOnly(data, before, messages);
      assert.deepEqual(clone(data.jahrestage), before.jahrestage);
    } }
];

async function check(web, test) {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), {
    runScripts: "outside-only", url: "https://app.magnolie.invalid/", pretendToBeVisual: true });
  const w = dom.window, messages = [];
  Object.defineProperty(w, "crypto", { value: webcrypto }); w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "test";
  w.webkit = { messageHandlers: { test: { postMessage(text) {
    const message = JSON.parse(text); messages.push(message);
    if (test.holdAck && message.cmd === "speichern" && JSON.parse(message.text).syncAbgleichNachweis) return;
    if (message.cmd === "speichern") queueMicrotask(() => w.App.gespeichert({ id: message.id, ok: true }));
  } } } };
  try {
    for (const script of ["i18n.js", "normative-timezones.js", "anwendung.js"])
      w.eval(fs.readFileSync(path.join(web, script), "utf8"));
    w.MagnolieI18n.setLocale("en"); w.document.dispatchEvent(new w.Event("DOMContentLoaded"));
    if (test.text) {
      w.App.init({ neu: false, daten: JSON.parse(test.text) });
      await tick();
      await test.inspect(w.OrganizerTest, messages, w);
      return;
    }
    const initial = (test.initial || entries)();
    w.App.init({ neu: false, daten: { [test.field]: initial, ...(test.extra?.() || {}),
      einstellungen: { sync: test.settings || { kalenderUid: "calendar-a", kalenderUids: ["calendar-a", "calendar-b"],
        adressbuchUid: "synthetic-addressbook", automatisch: false, erfolgsmeldungen: false } } } });
    await tick();
    const T = w.OrganizerTest;
    assert.equal(T.daten()[test.field].length, initial.length, "fixture changed during initialization");
    T.starteSync(true);
    test.beforeDispatch?.(T.daten());
    for (let i = 0; i < 100 && !messages.some(message => message.cmd === "sync"); i++) await tick();
    let request = messages.find(message => message.cmd === "sync");
    assert.ok(request, "actual native synchronization request was not dispatched");
    if (test.afterDispatch) request = await test.afterDispatch(T, w, messages, request);
    test.inspectRequest?.(request);
    const payload = { ...clone(request.daten), requestId: request.requestId,
      transactionId: request.transactionId || "f".repeat(64), ok: true };
    test.change?.(T.daten(), payload, T);
    const before = clone(T.daten());
    const reply = test.afterResult && clone(payload);
    w.App.syncFertig(payload);
    await tick();
    if (test.afterResult) await test.afterResult(w, messages, reply);
    test.verify(T.daten(), before, messages);
  } finally { w.close(); }
}

(async () => {
  let failed = 0;
  for (const web of ports) for (const test of web === ports.at(-1) ? cases.concat(scopedCases) : cases) {
    const name = path.relative(path.dirname(root), web) + ": " + test.name;
    try { await check(web, test); console.log("PASS " + name); }
    catch (error) { failed++; console.error("FAIL " + name + "\n" + error.stack); }
  }
  const total = ports.length * cases.length + scopedCases.length;
  console.log(`Calendar synchronization identity: ${total - failed}/${total} cases passed`);
  if (failed) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
