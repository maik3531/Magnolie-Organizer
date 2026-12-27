"use strict";
// Exercise the real settings buttons, App.init, snapshot and save callbacks.
// The native reader and the file writer are replaced by synthetic bridge replies.
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {boot, roots} = require("./desktop-state-regressions.js");
const tick = () => new Promise(resolve => setImmediate(resolve));
const copy = value => JSON.parse(JSON.stringify(value));
const first = "24000000-0000-4000-8000-000000000001";
const second = "24000000-0000-4000-8000-000000000002";
const fresh = () => ({syncEpoch:first, einstellungen:{allgemein:{handbuchHinweisGezeigt:true}}});
const cases = ["same", "copy", "replace", "back", "lock", "epoch", "rebuild", "restore",
  "snapshot-copy", "snapshot-epoch", "snapshot-failed", "snapshot-rebuild",
  "duplicate", "foreign", "missing", "rpc", "aborted", "error", "replaced-request",
  "source", "scope", "wrong-type", "holiday", "mixed-rpc", "after-reopen"];

async function exercise(web, name) {
  const b = await boot(web, fresh());
  try {
    const {App,document} = b.w;
    const state = () => b.t.daten();
    const packets = cmd => b.messages.filter(m => m.cmd === cmd);
    const imports = () => packets("import_lokal");
    const open = daten => App.init({daten,neu:false,regional:{language:"en",timeZone:"UTC"}});
    let cursor = 0;
    async function settle() {
      await tick();
      while (cursor < b.saves().length) {
        assert.ok(cursor < 24);
        const m = b.saves()[cursor++];
        App.gespeichert({id:m.id,ok:true,committed:true,repairPending:false,
          standSha256:createHash("sha256").update(m.text).digest("hex")});
        await tick();
      }
    }
    async function choose() {
      const count = packets("mutations_snapshot").length;
      document.querySelector("#knopf-einstellungen").click();
      document.querySelector("#einst-tab-import").click();
      const row = document.querySelector("#gesamtarchiv-import").parentElement;
      const button = [...row.querySelectorAll("button")].find(x => x.textContent === "Thunderbird");
      assert.ok(button);
      button.click();
      document.querySelector("#einstellungen-zu").click();
      await settle();
      const requests = packets("mutations_snapshot");
      assert.equal(requests.length, count + 1);
      const m = requests.at(-1);
      assert.equal(m.reason, "pre-contact-import");
      assert.ok(m.token);
      return m.token;
    }
    function rebuild() {
      const owner = state();
      App.syncFertig({ok:true,termine:[],aufgaben:[],kontakte:[],jahrestage:[]});
      assert.notEqual(state(), owner);
      assert.equal(state().syncEpoch, owner.syncEpoch);
    }
    await settle();
    const token = await choose();
    assert.equal(imports().length, 0);
    if (name === "snapshot-copy") open(copy(state()));
    if (name === "snapshot-epoch") state().syncEpoch = second;
    if (name === "snapshot-rebuild") rebuild();
    await settle();
    App.mutationsSnapshot({ok:name !== "snapshot-failed",token});
    await settle();
    if (["snapshot-copy","snapshot-epoch","snapshot-failed"].includes(name)) {
      assert.equal(imports().length, 0, "late dispatch");
      return;
    }
    assert.equal(imports().length, 1);
    const sent = imports()[0];
    assert.equal(sent.requestId, undefined);
    assert.equal(sent.quelle || sent.bereich, "thunderbird");
    const original = copy(state());
    if (name === "copy" || name === "replaced-request") open(copy(original));
    if (name === "replace" || name === "back") {
      open({...fresh(),notizen:[{id:"marker",titel:"Other book",text:"Synthetic marker"}]});
      if (name === "back") open(copy(original));
    }
    if (name === "lock") App.init({gesperrt:true});
    if (name === "epoch") state().syncEpoch = second;
    if (name === "rebuild") rebuild();
    if (name === "restore") {
      App.sicherungAusgewaehlt({ok:true,pfad:"synthetic.json",geprueft:true});
      document.querySelector("#sicherung-bestaetigen").click();
      await settle();
      assert.equal(packets("sicherung_wiederherstellen").length, 1);
    }
    if (name === "replaced-request") {
      App.mutationsSnapshot({ok:true,token:await choose()});
      await settle();
      assert.equal(imports().length, 2);
    }
    await settle();
    const reply = (job,uid,extra={}) => App.importErgebnis({art:"lokal",abgebrochen:false,
      quelle:"thunderbird",bereich:"alle",
      guiImportId:job.guiImportId,termine:[{uid,datum:"2027-01-03",titel:uid}],...extra});
    const timers = () => b.timers.filter(t => t.delay === 400 && !t.cancelled);
    const rows = book => Array.from(book.termine, e => e.uid).filter(s => s?.startsWith("local-"));
    const before = JSON.stringify(state()), count = b.saves().length, pending = timers().length;
    const extra = {
      foreign:{guiImportId:"b5000000-2000-4000-8000-000000000333"},
      missing:{guiImportId:undefined}, rpc:{requestId:"unrelated-mcp",guiImportId:undefined},
      source:{quelle:"evolution"}, scope:{bereich:"kontakte"}, "wrong-type":{art:"ics"},
      holiday:{schulferienToken:"not-a-holiday"}, "mixed-rpc":{requestId:"unrelated-mcp"},
      aborted:{abgebrochen:true}, error:{fehler:"Synthetic failure"}
    }[name];
    const accepted = ["same","rebuild","snapshot-rebuild","duplicate","after-reopen"].includes(name);
    await reply(sent,accepted ? "local-current" : "local-stale",extra);
    await tick();
    if (!accepted) {
      assert.equal(rows(state()).length, 0, "late insertion");
      assert.equal(JSON.stringify(state()), before);
      assert.equal(b.saves().length, count);
      assert.equal(timers().length, pending);
    }
    if (["missing","foreign","rpc","replaced-request","source","scope","wrong-type","holiday","mixed-rpc"].includes(name)) {
      await reply(imports().at(-1),"local-current");
    } else if (["duplicate","aborted","error"].includes(name)) {
      await reply(sent,"local-second");
      if (name !== "duplicate") {
        assert.equal(rows(state()).length, 0, "second completion");
        assert.equal(JSON.stringify(state()),before);
        return;
      }
    } else if (!accepted) return;
    assert.deepEqual(rows(state()), ["local-current"]);
    for (const timer of timers()) timer.fn();
    await settle();
    const writes = b.saves().slice(count);
    assert.ok(writes.length > 0, "missing save");
    for (const m of writes) assert.deepEqual(rows(JSON.parse(m.text)), ["local-current"]);
    const saved = JSON.parse(writes.at(-1).text);
    open(saved);
    assert.deepEqual(rows(state()), ["local-current"]);
    if (name === "after-reopen") {
      await settle();
      const current = JSON.stringify(state());
      await reply(sent,"local-second");
      assert.equal(rows(state()).length, 1, "late replay");
      assert.equal(JSON.stringify(state()),current);
    }
  } finally { b.close(); }
}
(async () => {
  assert.ok(roots.length);
  for (const web of roots) {
    for (const name of cases) await exercise(web,name);
    console.log("PASS local import",web,cases.length);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
