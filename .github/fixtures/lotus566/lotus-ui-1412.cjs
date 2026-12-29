"use strict";

// #566: run from the repository root, with jsdom on NODE_PATH and the
// generated normative-timezones.js in each desktop web directory.
const assert = require("node:assert/strict");
const { createHash, webcrypto } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { isDeepStrictEqual } = require("node:util");
const { JSDOM, VirtualConsole } = require("jsdom");

const modes = ["first", "individual", "bulk-before", "bulk-after", "cancel", "repeat-preview", "reopen"];
const sha256 = text => createHash("sha256").update(text, "utf8").digest("hex");
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const [platform, mode] = process.argv.slice(2);

async function run() {
  assert.ok(process.argv.length === 4 && ["windows", "linux"].includes(platform) && modes.includes(mode),
    `node lotus-ui-1412.cjs windows|linux ${modes.join("|")}`);
  const { book, contacts } = JSON.parse(fs.readFileSync(0, "utf8").replace(/^\uFEFF/, ""));
  assert.ok(book === null ? mode === "first" : Array.isArray(book?.kontakte), "Expected a book with kontakte");
  assert.ok(Array.isArray(contacts), "Expected contacts array");
  const conflicts = ["individual", "bulk-before", "bulk-after", "cancel"].includes(mode);
  if (mode !== "reopen") {
    assert.equal(contacts.length, conflicts ? 3 : 2, "Unexpected number of reader cards");
    assert.ok(contacts.every(c => c && typeof c === "object" && !Array.isArray(c)));
    assert.ok(!isDeepStrictEqual(contacts[0], contacts[1]), "Expected two distinct reader cards");
    if (conflicts) assert.ok(contacts.slice(0, 2).some(c => isDeepStrictEqual(c, contacts[2])),
      "The third reader card must duplicate one of the first two");
    assert.equal(book?.kontakte.length ?? 0, mode === "first" ? 0 : 2, "Wrong starting book");
  }

  const web = path.resolve(process.env.MAGNOLIE_REPO_ROOT || process.cwd(),
    platform === "windows" ? "magnolie-organizer-windows/app/web" : "magnolie-organizer/web");
  const read = file => fs.readFileSync(path.join(web, file), "utf8");
  const virtualConsole = new VirtualConsole();
  let failure;
  const fail = error => { failure ??= error || new Error("Unspecified UI failure"); };
  virtualConsole.on("jsdomError", fail);
  const dom = new JSDOM(read("index.html"), {
    runScripts: "outside-only", pretendToBeVisual: true, url: "https://app.magnolie.invalid/", virtualConsole
  });
  const w = dom.window;
  const query = selector => w.document.querySelector(selector);
  const messages = [];
  const saves = [], snapshots = [], requests = [];
  const review = ".kontakt-datei-pruefung";
  const check = () => { if (failure) throw failure; };
  function control(selector) {
    check();
    const node = query(selector);
    assert.ok(node && !node.matches(":disabled") && !node.closest("[inert], [hidden], .verborgen"),
      `Missing or unavailable UI control: ${selector}`);
    return node;
  }
  async function until(label, condition) {
    const deadline = Date.now() + 10000;
    for (;;) {
      check();
      if (condition()) return;
      if (Date.now() >= deadline) {
        const status = query(`${review} .einst-warnung`)?.textContent || "";
        throw new Error(`Timeout: ${label}; ${messages.join(" -> ")}; ${status}`);
      }
      await delay(10);
    }
  }
  try {
    Object.defineProperty(w, "crypto", { value: webcrypto });
    w.TextEncoder = TextEncoder;
    w.TextDecoder = TextDecoder;
    w.__MAGNOLIE_BRUECKE__ = "lotus";
    w.webkit = { messageHandlers: { lotus: { postMessage(text) {
      // The application catches transport exceptions. Surface them to the driver.
      try {
        const m = JSON.parse(text);
        switch (m.cmd) {
          case "bereit": break;
          case "import": requests.push(m); break;
          case "speichern": saves.push(m); break;
          case "mutations_snapshot": snapshots.push(m); break;
          case "import_lokal": throw new Error("Unexpected local-provider import");
          default: return; // unrelated desktop services
        }
        messages.push(m.cmd);
      } catch (error) { fail(error); }
    } } } };
    w.eval(read("i18n.js"));
    w.MagnolieI18n.setLocale("en");
    for (const file of ["zeichenblatt.js", "contact-group-aliases.js", "appearance.js",
      "normative-timezones.js", "anwendung.js"]) w.eval(read(file));
    // Let jsdom deliver its own DOMContentLoaded exactly once.
    await until("desktop ready", () => messages.length > 0);
    assert.deepEqual(messages, ["bereit"]);
    w.App.init({ neu: false, daten: book });
    check();
    const live = () => JSON.stringify(w.OrganizerTest.daten());
    const baseline = live();
    const original = JSON.parse(baseline);
    const before = original.kontakte.length;
    assert.equal(before, book?.kontakte.length ?? 0, "App.init changed the number of contacts");
    let initial = [], choices = [], manualNew = 0, rest = false, saveAcks = 0;
    const result = (data, hash = null) => ({
      book: data, initial, choices, manualNew, rest, before, after: data.kontakte.length,
      added: data.kontakte.length - before, imports: requests.length, snapshots: snapshots.length,
      saves: saves.length, saveAcks, saveSha256: hash
    });
    const unchanged = label => {
      check();
      assert.ok(live() === baseline, `Book mutated during ${label}`);
    };
    const preview = label => {
      unchanged(label);
      assert.deepEqual(messages, ["bereit", "import"], `Unexpected bridge activity during ${label}`);
    };
    if (mode === "reopen") {
      assert.deepEqual(messages, ["bereit"]);
      return result(original);
    }

    control("#knopf-einstellungen").click();
    control("#einst-tab-import").click();
    const buttons = control("#einst-seite-import").querySelectorAll("button");
    const lotus = Array.from(buttons).filter(b => b.textContent.includes("Lotus Organizer (.or6 / .csv)"));
    assert.equal(lotus.length, 1, "Lotus file import button");
    assert.ok(!lotus[0].disabled);
    lotus[0].click();
    preview("Lotus request");
    assert.equal(requests[0].art, "lotus");

    // One synthetic file identity for the combined native-reader input.
    const importing = w.App.importErgebnis({
      art: requests[0].art, kontaktQuelle: "datei:" + sha256("lotus-ui-1412.or6"), kontakte: contacts
    });
    let finished = false;
    importing.then(() => { finished = true; }, fail);
    await until("contact preview", () => {
      preview("preview preparation");
      assert.ok(!finished, "Import ended before review");
      return query(`${review} [aria-busy="false"] [data-import-rest]:not(:disabled)`);
    });
    const checkbox = () => control(`${review} [data-import-rest]`);
    const row = i => control(`${review} [data-import-entscheidung="${i}"]`);
    const values = () => contacts.map((_, i) => row(i).value);
    assert.equal(w.document.querySelectorAll(`${review} [data-import-entscheidung]`).length, contacts.length);
    initial = values();
    assert.equal(checkbox().checked, false);
    if (conflicts) assert.deepEqual(initial, ["", "", ""],
      `Expected three unresolved conflicts, got ${JSON.stringify(initial)}`);

    function chooseNew(i) {
      const field = row(i);
      const details = field.closest("details");
      if (!details.open) details.querySelector("summary").click();
      assert.ok(details.open && field.querySelector('option[value="new"]:not(:disabled)'));
      field.value = "new";
      field.dispatchEvent(new w.Event("change", { bubbles: true }));
      manualNew++;
      preview(`choice ${i}`);
      assert.equal(row(i).value, "new");
    }
    function checkRest() {
      checkbox().click();
      preview("bulk checkbox");
      assert.equal(checkbox().checked, true);
    }
    if (mode === "first") {
      for (let i = 0; i < contacts.length; i++) if (row(i).value !== "new") chooseNew(i);
    } else if (mode === "individual") {
      for (let i = 0; i < contacts.length; i++) {
        assert.equal(row(i).value, "", "Unchosen row changed without bulk selection");
        chooseNew(i);
      }
    } else if (mode === "bulk-before" || mode === "cancel") {
      checkRest();
      assert.deepEqual(values(), initial);
      chooseNew(0);
    } else if (mode === "bulk-after") {
      chooseNew(0);
      assert.deepEqual(values(), ["new", "", ""]);
      checkRest();
    }
    rest = checkbox().checked;
    choices = values();
    assert.equal(rest, ["bulk-before", "bulk-after", "cancel"].includes(mode));
    assert.deepEqual(choices, mode === "repeat-preview" ? initial : contacts.map(() => "new"),
      `Unexpected review choices: ${JSON.stringify(choices)}`);
    preview("completed review");
    assert.ok(!finished);
    if (mode === "cancel" || mode === "repeat-preview") {
      control(`${review} .dialog-knoepfe button:last-child`).click();
      await until("cancel", () => finished);
      assert.equal(query(review), null);
      await delay(550); // also catch a delayed save (400 ms for these small books)
      preview("cancel");
      return result(JSON.parse(live()));
    }

    function acknowledge(save) {
      assert.ok(Number.isSafeInteger(save.id) && save.id > 0);
      assert.equal(typeof save.text, "string");
      const standSha256 = sha256(save.text);
      w.App.gespeichert({ id: save.id, ok: true, committed: true, repairPending: false, standSha256 });
      check();
      saveAcks++;
      return standSha256;
    }
    control(`${review} [data-import-anwenden]`).click();
    // nachDauerhaftemSpeichern must first flush the *unchanged* book.
    await until("pre-snapshot save", () => {
      unchanged("draft");
      assert.ok(!finished && snapshots.length === 0, "Premature completion or snapshot");
      return saves.length > 0;
    });
    assert.equal(query(review), null);
    assert.deepEqual(messages, ["bereit", "import", "speichern"]);
    assert.ok(saves[0].text === baseline, "Pre-snapshot save differs from the original book");
    acknowledge(saves[0]);
    await until("pre-contact-import snapshot", () => {
      unchanged("snapshot request");
      assert.ok(!finished && saves.length === 1);
      return snapshots.length > 0;
    });
    assert.deepEqual(messages, ["bereit", "import", "speichern", "mutations_snapshot"]);
    const { reason, token } = snapshots[0];
    assert.equal(reason, "pre-contact-import");
    assert.ok(typeof token === "string" && token.length > 0);
    await delay(10);
    unchanged("pending snapshot");
    assert.ok(!finished && saves.length === 1 && snapshots.length === 1);
    w.App.mutationsSnapshot({ token, ok: true });
    await until("import save", () => finished && saves.length >= 2);
    const sequence = ["bereit", "import", "speichern", "mutations_snapshot", "speichern"];
    assert.deepEqual(messages, sequence);
    const save = saves[1];
    assert.notEqual(save.id, saves[0].id);
    assert.ok(save.text === live(), "Sent import book differs from UI state");
    const saved = JSON.parse(save.text);
    assert.equal(saved.kontakte.length, before + contacts.length);
    assert.deepEqual(saved.kontakte.slice(0, before), original.kontakte, "Existing contact changed");
    const ids = saved.kontakte.map(c => c.id);
    assert.ok(ids.every(id => typeof id === "string" && id.length > 0));
    assert.equal(new Set(ids).size, ids.length, "Duplicate local contact ID");
    contacts.forEach((card, i) => {
      if (card.uid) assert.equal(saved.kontakte[before + i].uid, card.uid, `Reader UID at row ${i}`);
    });
    assert.ok(!query("#status-speicher").classList.contains("ok"), "Save reported before ACK");
    const hash = acknowledge(save);
    await delay(10);
    check();
    assert.ok(query("#status-speicher.ok"), "Import SaveACK not accepted");
    assert.deepEqual(messages, sequence);
    assert.ok(save.text === live(), "Book changed after SaveACK");
    return result(saved, hash);
  } finally {
    w.close();
  }
}

run().then(result => process.stdout.write(JSON.stringify(result) + "\n")).catch(error => {
  console.error(`${platform}/${mode}: ${error.stack || error}`);
  process.exitCode = 1;
});
