import assert from "node:assert/strict";
import { boot, tick } from "./ui_harness.mjs";

// Host regression for #258. The native integration test uses the same complete
// projection with WKWebView, Request and the actual AtomicStore transaction.
let checks = 0;
const equal = (actual, expected, label) => {
  assert.deepEqual(JSON.parse(JSON.stringify(actual)), JSON.parse(JSON.stringify(expected)), label);
  checks++;
};
const ok = (value, label) => { assert.ok(value, label); checks++; };
const b = await boot(process.argv[2], Date.parse("2026-07-01T10:00:00Z"));
const { w, t, messages } = b;
const element = id => { const value = w.document.getElementById(id); assert.ok(value, id); return value; };
const writes = () => messages.filter(message => message.cmd === "regional_einstellungen");
const lastSave = () => messages.filter(message => message.cmd === "speichern").at(-1);
const ackSave = async (save, success = true) => {
  assert.ok(save, "expected a durable-save request");
  w.MacBeta.receive("gespeichert", { id: save.id, ok: success, fehler: success ? "" : "Synthetic save failure" });
  await tick();
};
const openRegional = () => {
  if (element("einstellungen-schleier").classList.contains("verborgen")) element("knopf-einstellungen").click();
  element("einst-tab-regional").click();
};
const pending = (zone, count, label) => {
  openRegional();
  equal(element("regional-speichern").disabled, true, label + ": rebuilt form remains blocked");
  equal(t.daten().einstellungen.regional.timeZone, zone, label + ": displayed zone retained");
  equal(writes().length, count, label + ": no extra native request");
};
const dispatch = async (zone, count) => {
  openRegional();
  element("regional-zeitzone").value = zone;
  t.daten().notizen[0].text = "Unsaved change " + count;
  const previous = lastSave()?.id;
  element("regional-speichern").click();
  await tick();
  const save = lastSave();
  ok(save && save.id !== previous, "new ordinary save before regional request");
  equal(writes().length, count - 1, "regional request waits for SaveACK");
  await ackSave(save);
  equal(writes().length, count, "exactly one regional request after SaveACK");
  return { request: writes().at(-1), saved: JSON.parse(save.text) };
};

try {
  w.MacBeta.receive("init", { neu: false, regional: { language: "en", timeZone: "Europe/Berlin" }, daten: {
    termine: [
      { id: "local", titel: "Local", datum: "2026-07-01", zeit: "09:00", endDatum: "2026-07-01", endZeit: "10:00", icsRoundtrip: [] },
      { id: "utc", titel: "UTC", datum: "2026-07-01", zeit: "07:00", endDatum: "2026-07-01", endZeit: "08:00",
        icsRoundtrip: ["DTSTART:20260701T070000Z", "DTEND:20260701T080000Z"] }
    ],
    aufgaben: [{ id: "due", titel: "Due", faellig: "2026-07-01", faelligZeit: "12:00", icsRoundtrip: [] }],
    kontakte: [], notizen: [{ id: "note", titel: "Note", text: "Before" }],
    einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, regional: { language: "en", timeZone: "Europe/Berlin" } }
  } });
  await tick();
  const utc = JSON.parse(JSON.stringify(t.daten().termine.find(record => record.id === "utc")));
  const first = await dispatch("Asia/Tokyo", 1);
  const local = first.saved.termine.find(record => record.id === "local");
  ok(local.icsRoundtrip.includes("DTSTART;TZID=Europe/Berlin:20260701T090000"), "old local start anchored before native change");
  ok(local.icsRoundtrip.includes("DTEND;TZID=Europe/Berlin:20260701T100000"), "old local end anchored before native change");
  ok(first.saved.aufgaben[0].icsRoundtrip.includes("DUE;TZID=Europe/Berlin:20260701T120000"), "old task due anchored before native change");
  equal(first.saved.termine.find(record => record.id === "utc"), utc, "explicit UTC record unchanged");
  equal(first.saved.einstellungen.regional.timeZone, "Europe/Berlin", "durable snapshot still has the old zone");

  // The preceding cumulative patch accepted this uncorrelated answer and
  // unlocked the current operation. Keep this as the first reply regression.
  w.MacBeta.receive("regionalErgebnis", { ok: true, regional: { ...first.request.regional, timeZone: "UTC" } });
  pending("Europe/Berlin", 1, "answer without an identifier");
  ok(typeof first.request.requestId === "string" && first.request.requestId.length > 0, "native request has its own identifier");
  const currentID = first.request.requestId;
  const valid = { requestId: currentID, ok: true, regional: first.request.regional };
  const invalid = [
    { ...valid, requestId: "foreign-258" },
    { ...valid, requestId: 7 },
    { ...valid, ok: "true" },
    { requestId: currentID, ok: true },
    { ...valid, regional: null },
    { ...valid, regional: [] },
    { ...valid, regional: { ...first.request.regional, timeZone: "UTC" } },
    { ...valid, regional: { ...first.request.regional, unexpected: "not requested" } },
    { requestId: currentID },
    { requestId: currentID, ok: false, cmd: "foreign-command" }
  ];
  for (const [index, response] of invalid.entries()) {
    w.MacBeta.receive("regionalErgebnis", response);
    pending("Europe/Berlin", 1, "invalid reply " + index);
  }
  const statusBefore = element("macos-beta-status").textContent;
  for (const response of [
    { cmd: "regional_einstellungen", ok: false, fehler: "Missing identifier" },
    { cmd: "regional_einstellungen", requestId: "foreign-258", ok: false, fehler: "Foreign failure" }
  ]) {
    w.MacBeta.receive("failure", response);
    pending("Europe/Berlin", 1, "unrelated native failure");
    equal(element("macos-beta-status").textContent, statusBefore, "unrelated failure is not displayed as current");
  }
  // Wall-clock movement and repeated forms grant no missing native ACK.
  b.at("2027-07-01T10:00:00Z");
  pending("Europe/Berlin", 1, "no answer after wall-clock movement");
  element("regional-zeitzone").value = "UTC";
  element("regional-speichern").click();
  await tick();
  equal(writes().length, 1, "second click before answer remains blocked");
  const savesBeforeReply = messages.filter(message => message.cmd === "speichern").length;
  t.daten().notizen[0].text = "Edited while native reply is missing";
  t.speichereJetzt();
  equal(messages.filter(message => message.cmd === "speichern").length, savesBeforeReply,
    "ordinary save cannot overwrite a native regional commit with the old UI zone");
  w.MacBeta.receive("regionalErgebnis", valid);
  await tick();
  equal(t.daten().einstellungen.regional.timeZone, "Asia/Tokyo", "matching successful reply applies requested zone");
  equal(messages.filter(message => message.cmd === "speichern").length, savesBeforeReply + 1,
    "matching reply resumes exactly one deferred ordinary save");
  const resumed = JSON.parse(lastSave().text);
  equal(resumed.einstellungen.regional.timeZone, "Asia/Tokyo", "deferred save uses the confirmed native zone");
  equal(resumed.notizen[0].text, "Edited while native reply is missing", "deferred edit is retained");
  await ackSave(lastSave());
  openRegional();
  equal(element("regional-speichern").disabled, false, "matching success releases rebuilt form");

  const second = await dispatch("UTC", 2);
  ok(second.request.requestId !== currentID, "each operation has a distinct identifier");
  w.MacBeta.receive("regionalErgebnis", valid);
  pending("Asia/Tokyo", 2, "late duplicate from the previous operation");
  w.MacBeta.receive("failure", { cmd: "regional_einstellungen", requestId: currentID, ok: false, fehler: "Old failure" });
  pending("Asia/Tokyo", 2, "late failure from the previous operation");
  const savesBeforeFailure = messages.filter(message => message.cmd === "speichern").length;
  t.daten().notizen[0].text = "Deferred before native failure";
  t.speichereJetzt();
  equal(messages.filter(message => message.cmd === "speichern").length, savesBeforeFailure,
    "ordinary save also waits for a pending negative outcome");
  w.MacBeta.receive("failure", { cmd: "regional_einstellungen", requestId: second.request.requestId, ok: false, fehler: "Native save rejected" });
  await tick();
  openRegional();
  equal(t.daten().einstellungen.regional.timeZone, "Asia/Tokyo", "matching failure retains prior regional settings");
  equal(element("regional-speichern").disabled, false, "matching failure releases rebuilt form");
  ok(element("macos-beta-status").textContent.includes("Native save rejected"), "matching failure is displayed");
  equal(messages.filter(message => message.cmd === "speichern").length, savesBeforeFailure + 1,
    "confirmed native failure resumes the deferred ordinary save");
  const afterFailure = JSON.parse(lastSave().text);
  equal(afterFailure.einstellungen.regional.timeZone, "Asia/Tokyo", "failed regional change retains prior zone in deferred save");
  equal(afterFailure.notizen[0].text, "Deferred before native failure", "confirmed failure retains deferred edit");
  await ackSave(lastSave());

  // A local save failure never dispatches the native mutation.
  element("regional-zeitzone").value = "UTC";
  t.daten().notizen[0].text = "Failed durable save";
  element("regional-speichern").click();
  await tick();
  await ackSave(lastSave(), false);
  equal(writes().length, 2, "failed durable save sends no regional request");
  openRegional();
  equal(element("regional-speichern").disabled, false, "failed durable save permits retry");

  // Successful send followed by an init for another book must never apply the
  // first book's result to the second book, even with its correct identifier.
  const third = await dispatch("UTC", 3);
  w.MacBeta.receive("init", { neu: false, regional: { language: "en", timeZone: "America/New_York" }, daten: {
    termine: [], aufgaben: [], kontakte: [], notizen: [{ id: "other-note", titel: "Other book", text: "Other" }],
    einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, regional: { language: "en", timeZone: "America/New_York" } }
  } });
  await tick();
  w.MacBeta.receive("regionalErgebnis", { requestId: third.request.requestId, ok: true, regional: third.request.regional });
  equal(t.daten().einstellungen.regional.timeZone, "America/New_York", "matching old-book reply cannot overwrite current book");
  equal(t.daten().notizen[0].id, "other-note", "current book identity preserved");
} catch (error) {
  console.error("Regional response host failed after " + checks + " checks", error);
  throw error;
} finally { b.close(); }
console.log(`macOS regional response: ${checks} host checks passed. Synthetic delivery; native WKWebView tested separately.`);
