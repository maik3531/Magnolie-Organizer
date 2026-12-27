"use strict";

const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const sha256 = (value) => crypto.createHash("sha256").update(value).digest("hex");
const values = (source, expression) => [...new Set(Array.from(source.matchAll(expression), match => match[1]))].sort();
const commands = source => [...new Set([
  ...values(source, /cmd:\s*"([a-z0-9_]+)"/g),
  ...values(source, /\b(?:mcpNativeAufruf|kdeMedienAnfordern)\(\s*"([a-z0-9_]+)"/g)
])].sort();
const PLATFORM_ONLY_COMMANDS = new Set([
  "background_settings_get", "background_settings_set", "baum_paarungsqr_erzeugen",
  "debug_startphase", "kde_empfangsordner_waehlen", "kde_receive_decide",
  "kde_receive_settings", "kde_receive_ziel_waehlen", "telefon_anruf_bluetooth"
]);
const PLATFORM_ONLY_CALLBACKS = new Set([
  "baumGefunden", "baumPaarung", "baumPartnerEinstellungen", "baumStand",
  "kdeEmpfangFehler", "kdeEmpfangFertig", "kdeEmpfangsordnerGewaehlt",
  "personalSyncAttachmentIndex", "personalSyncDecisionAccepted", "personalSyncFortschritt",
  // GTK/WebKit chunks large saves; WebView2 sends the save envelope directly.
  "speicherTextTeil",
  "telefonAntwort", "telefonEingehenderAnruf", "telefonMeldung",
  // Linux reports journal readback explicitly; Windows reports commit errors through syncFehler.
  "syncBestaetigt"
]);

function scanJavaScript(source, start, stopAtClosingBrace) {
  const parts = [];
  let partStart = start;
  let braces = 0, brackets = 0, parentheses = 0;
  let quote = "", escaped = false, lineComment = false, blockComment = false;
  for (let index = start; index < source.length; index += 1) {
    const character = source[index], next = source[index + 1];
    if (lineComment) { if (character === "\n") lineComment = false; continue; }
    if (blockComment) { if (character === "*" && next === "/") { blockComment = false; index += 1; } continue; }
    if (quote) {
      if (escaped) escaped = false;
      else if (character === "\\") escaped = true;
      else if (character === quote) quote = "";
      continue;
    }
    if (character === "/" && next === "/") { lineComment = true; index += 1; continue; }
    if (character === "/" && next === "*") { blockComment = true; index += 1; continue; }
    if (character === "\"" || character === "'" || character === "`") { quote = character; continue; }
    if (character === "{") braces += 1;
    else if (character === "}") {
      if (stopAtClosingBrace && braces === 0 && brackets === 0 && parentheses === 0) {
        parts.push(source.slice(partStart, index));
        return parts;
      }
      braces -= 1;
    } else if (character === "[") brackets += 1;
    else if (character === "]") brackets -= 1;
    else if (character === "(") parentheses += 1;
    else if (character === ")") parentheses -= 1;
    else if (character === "," && braces === 0 && brackets === 0 && parentheses === 0) {
      parts.push(source.slice(partStart, index));
      partStart = index + 1;
    }
  }
  throw new Error("Unvollstaendiges Bruecke.sende-Objekt");
}

const literal = value => {
  const match = /^(?:"([^"]*)"|'([^']*)')$/.exec(value || "");
  return match && (match[1] ?? match[2]);
};

function objectMembersMatch(source, opening, expected) {
  if (!opening) return false;
  const members = scanJavaScript(source, opening.index + opening[0].length, true);
  return members.length === expected.length &&
    members.every((member, index) => expected[index].test(member.trim()));
}

const dismissalGuard = "autoAusblenden === false ? { autoAusblenden: false } : {}";
const dismissalKey = "...(autoAusblenden)";

function boundDismissal(source, sender, call, members) {
  if (!sender) return false;
  const start = sender.index + sender[0].length;
  const body = scanJavaScript(source, start, true).join(",");
  const offset = call.index - start;
  const end = offset + call[0].length + members.join(",").length;
  // Only the final, direct call may consume the parameter. Check the entire
  // object, including members after the spread, before recording a marker.
  const prefix = body.slice(0, offset);
  if (offset < 0 || !/^\}\s*\);\s*$/.test(body.slice(end)) ||
      !/(?:^|\*\/|[;}])\s*$/.test(prefix) || /\b(?:autoAusblenden|function)\b|=>/.test(prefix)) return false;
  const expected = [
    'cmd: "erinnerung_zeigen"',
    'art: !unterWayland && e.stil === "magnolie" ? e.art : "both"',
    'stil: unterWayland ? "system" : e.stil', "kopf: kopf", "rumpf: rumpf",
    `...(${dismissalGuard})`
  ];
  return members.length === expected.length &&
    members.every((member, index) => member.trim() === expected[index]);
}

function sendObjects(source) {
  const objects = [];
  const dismissalSender = /^[ \t]*function meldeErinnerung\(kopf, rumpf, autoAusblenden\) \{/m.exec(source);
  const media = /function kdeMedienAnfordern\(cmd, args = \{\}\) \{/.exec(source);
  const mediaStart = media ? media.index + media[0].length : -1;
  const mediaEnd = media ? mediaStart + scanJavaScript(source, mediaStart, true).join(",").length : -1;
  const native = /function mcpNativeAufruf\(cmd, args, callback, signal, beimStart = null\) \{/.exec(source);
  const nativeStart = native ? native.index + native[0].length : -1;
  const nativeEnd = native ? nativeStart + scanJavaScript(source, nativeStart, true).join(",").length : -1;
  const personalSave = /function personalConnectionSpeichern\(live,\s*before,\s*candidate,\s*text,\s*lauf(?:,\s*expectedHash\s*=\s*null)?\)\s*\{/.exec(source);
  const saveStart = personalSave ? personalSave.index + personalSave[0].length : -1;
  const saveEnd = personalSave ? saveStart + scanJavaScript(source, saveStart, true).join(",").length : -1;
  const reminder = objectMembersMatch(source,
    /function erinnerungsdienstOptionen\(\{\s*an,\s*vorlauf,\s*wecken\s*\}\)\s*\{\s*const ausgeschlossen = schulferienQuellenPruefer\(\);\s*return\s*\{/.exec(source),
    [/^an$/, /^vorlauf$/, /^wecken$/, /^termine:\s*an && wecken \? DATEN\.termine\.filter\(t => !ausgeschlossen\(t\)\)\.concat\(customTermineFuerErinnerung\(\)\) : \[\]$/]);
  const holiday = objectMembersMatch(source,
    /function feiertagsAbrufDaten\(o,\s*land,\s*jahre\)\s*\{\s*return\s*\{/.exec(source),
    [/^land:\s*o\.land$/, /^region:\s*o\.alleRegionen \? "" : o\.region$/, /^regionen:\s*o\.alleRegionen \? land\.regionen : \[\]$/,
     /^regionErforderlich:\s*!schulferienOhneRegion\(land\.code\) && land\.regionen\.length > 0$/, /^jahre$/,
     /^ferien:\s*!!o\.ferien && land\.ferienArt !== "local"$/]);
  const replySender = /async function personalConnectionBatchSpeichern\(nutzlast,\s*peer\)\s*\{/.exec(source);
  const replyStart = replySender ? replySender.index + replySender[0].length : -1;
  const replyBody = replySender ? scanJavaScript(source, replyStart, true).join(",") : "";
  const replyOpening = /\bconst reply\s*=\s*\{/.exec(replyBody);
  const reply = objectMembersMatch(replyBody, replyOpening,
    [/^kennung:\s*peer\.device_id$/, /^messageId:\s*nutzlast\.pending_message_id$/, /^token:\s*nutzlast\.commit_token$/,
     /^batches$/, /^sources$/]);
  const chooser = /function clockensteinAuswahl\(wahl, status\)\s*\{/.exec(source);
  const chooserStart = chooser ? chooser.index + chooser[0].length : -1;
  const chooserBody = chooser ? scanJavaScript(source, chooserStart, true).join(",") : "";
  const choice = /if \(clockensteinWahlOffen \|\| gesperrt\) return;\s*hak\.disabled = true;\s*clockensteinWahlOffen = \{ token: crypto\.randomUUID\(\), enabled: hak\.checked \};\s*if \(!/.exec(chooserBody);
  for (const match of source.matchAll(/Bruecke\.sende\s*\(\s*\{/g)) {
    const properties = new Map();
    const members = scanJavaScript(source, match.index + match[0].length, true);
    for (const part of members) {
      const property = /^\s*(?:([A-Za-z_$][\w$]*)|"([^"]+)"|'([^']+)')\s*:\s*([\s\S]*)$/.exec(part);
      const shorthand = /^\s*([A-Za-z_$][\w$]*)\s*$/.exec(part);
      const spread = /^\s*\.\.\.([A-Za-z_$][\w$]*)\s*$/.exec(part);
      const command = literal(properties.get("cmd"));
      const builder = part.trim();
      if (builder === "...clockensteinWahlOffen" && command === "clockenstein_wahl" && properties.size === 1 &&
          choice && match.index === chooserStart + choice.index + choice[0].length &&
          source.startsWith('Bruecke.sende({ cmd: "clockenstein_wahl", ...clockensteinWahlOffen })', match.index)) {
        properties.set(builder, "clockensteinWahlOffen");
        continue;
      }
      if (properties.size === 1 &&
          (reminder && command === "erinnerung_einrichten" &&
            /^\.\.\.erinnerungsdienstOptionen\((?:e|DATEN\.einstellungen\.erinnerung)\)$/.test(builder) ||
           holiday && command === "feiertage" && /^\.\.\.feiertagsAbrufDaten\(o,\s*land,\s*jahre\)$/.test(builder))) {
        properties.set(builder, builder.slice(3));
        continue;
      }
      if (builder === `...(${dismissalGuard})`) {
        if (properties.has(dismissalKey)) throw new Error("Doppelte Bruecke.sende-Verteilung: Terminerinnerung");
        properties.set(dismissalKey, dismissalGuard);
        continue;
      }
      if (property && (property[2] === dismissalKey || property[3] === dismissalKey))
        throw new Error("Bruecke.sende-Eigenschaft: gefälschte Terminerinnerung");
      if (/^\s*\.\.\.\(originalKontaktSpeicher\?\.text === auftrag\.text \? \{ kontaktOriginalLauf: originalKontaktSpeicher\.token \} : \{\}\)\s*$/.test(part)) {
        const key = '...(originalKontaktSpeicher)';
        if (properties.has(key)) throw new Error('Doppelte Bruecke.sende-Eigenschaft: optionale Kontakt-Ursprungskennung');
        // An optional witness is not proof of a mandatory payload field. Keep
        // the complete guarded expression explicit, as with the MCP marker.
        properties.set(key, 'originalKontaktSpeicher?.text === auftrag.text ? { kontaktOriginalLauf: originalKontaktSpeicher.token } : {}');
        continue;
      }
      if (/^\s*\.\.\.\(mcp \? \{ mcp: true \} : \{\}\)\s*$/.test(part)) {
        const key = "...(mcp)";
        if (properties.has(key)) throw new Error("Doppelte Bruecke.sende-Eigenschaft: optionale MCP-Markierung");
        properties.set(key, "mcp ? { mcp: true } : {}");
        continue;
      }
      if (/^\s*\.\.\.\(\s*lauf\s*\?\s*\{\s*personalConnectionLauf\s*:\s*lauf\s*\}\s*:\s*\{\s*\}\s*\)\s*$/.test(part)) {
        const boundSave = match.index >= saveStart && match.index < saveEnd &&
          properties.size === 3 && command === "speichern" &&
          properties.get("id") === "auftrag.id" && properties.get("text") === "text";
        if (!boundSave) throw new Error("Bruecke.sende-Eigenschaft: ungebundener Personal-Connection-Speicherumschlag");
        properties.set("...(lauf)", "lauf ? { personalConnectionLauf: lauf } : {}");
        continue;
      }
      if (spread) {
        const boundMedia = match.index >= mediaStart && match.index < mediaEnd && properties.size === 2 &&
          properties.get("cmd") === "cmd" && properties.get("requestId") === "requestId";
        const boundNative = match.index >= nativeStart && match.index < nativeEnd && properties.size === 1 && properties.get("cmd") === "cmd";
        const boundReply = reply && properties.size === 1 &&
          match.index > replyStart + replyOpening.index && match.index < replyStart + replyBody.length &&
          ["telefon_personal_connection_reply", "telefon_personal_connection_content_reply"].includes(command);
        if (!(spread[1] === "args" && (boundMedia || boundNative) || spread[1] === "reply" && boundReply))
          throw new Error("Bruecke.sende-Eigenschaft: ungebundene Objektverteilung " + spread[1] +
            " bei Zeile " + (source.slice(0, match.index).split("\n").length));
        // Preserve an explicit spread node in source order. Do not invent its
        // fields or treat it as proof that any required property exists.
        const key = "..." + spread[1];
        if (properties.has(key)) throw new Error("Doppelte Bruecke.sende-Verteilung: " + spread[1]);
        properties.set(key, spread[1]);
        continue;
      }
      if (shorthand) {
        if (properties.has(shorthand[1])) throw new Error("Doppelte Bruecke.sende-Eigenschaft: " + shorthand[1]);
        properties.set(shorthand[1], shorthand[1]);
        continue;
      }
      if (!property) throw new Error(`Bruecke.sende-Eigenschaft kann nicht gelesen werden: ${part.trim().slice(0, 80)}`);
      if (properties.has(property[1] || property[2] || property[3])) throw new Error("Doppelte Bruecke.sende-Eigenschaft");
      properties.set(property[1] || property[2] || property[3], property[4].trim());
    }
    if (properties.has("...(lauf)") && properties.size !== 4)
      throw new Error("Bruecke.sende-Eigenschaft: unerwartete Felder im Personal-Connection-Speicherumschlag");
    if (properties.has("...reply")) {
      const content = literal(properties.get("cmd")) === "telefon_personal_connection_content_reply";
      if (properties.size !== (content ? 5 : 4) || properties.get("conflicts") !== "conflicts" ||
          properties.get("oversized") !== "oversized" || (content && properties.get("sha256") !== "expectedHash"))
        throw new Error("Bruecke.sende-Eigenschaft: unerwartete Felder im Personal-Connection-Antwortumschlag");
    }
    const preview = literal(properties.get("cmd")) === "erinnerung_zeigen";
    if ((properties.has(dismissalKey) || (preview && (dismissalSender || properties.has("autoAusblenden")))) &&
        !boundDismissal(source, dismissalSender, match, members))
      throw new Error("Bruecke.sende-Eigenschaft: ungebundene Terminerinnerung");
    objects.push(properties);
  }
  return objects;
}

const dismissalSpread = "...(autoAusblenden === false ? { autoAusblenden: false } : {})";
const dismissalSender = 'function meldeErinnerung(kopf, rumpf, autoAusblenden) { ' +
  'Bruecke.sende({ cmd: "erinnerung_zeigen", art: !unterWayland && e.stil === "magnolie" ? e.art : "both", ' +
  'stil: unterWayland ? "system" : e.stil, kopf: kopf, rumpf: rumpf, ' + dismissalSpread + ' }); }';
const dismissalProbe = sendObjects(dismissalSender)[0];
require("node:assert/strict").equal(dismissalProbe.has("autoAusblenden"), false);
require("node:assert/strict").equal(dismissalProbe.get("...(autoAusblenden)"), dismissalSpread.slice(4, -1));
for (const changed of [
  dismissalSender.replace("meldeErinnerung", "fake"),
  dismissalSender.replace("autoAusblenden) {", "other) {"),
  dismissalSender.replace("Bruecke", "} function fake() { Bruecke"),
  dismissalSender.replace("Bruecke", "other.Bruecke"),
  dismissalSender.replace("Bruecke", "autoAusblenden = false; Bruecke"),
  dismissalSender.replace("erinnerung_zeigen", "erinnerung_einrichten"),
  dismissalSender.replace("!unterWayland && ", ""), dismissalSender.replace('"system"', '"magnolie"'),
  dismissalSender.replace("kopf: kopf", "kopf: rumpf"), dismissalSender.replace("rumpf: rumpf", "text: rumpf"),
  dismissalSender.replace("=== false", "== false"), dismissalSender.replace("=== false", "=== true"),
  dismissalSender.replace("autoAusblenden: false", "autoAusblenden: true"),
  dismissalSender.replace("autoAusblenden: false", "cmd: false"),
  dismissalSender.replace(": {})", ": { autoAusblenden: true })"),
  dismissalSender.replace(dismissalSpread, "autoAusblenden: false"),
  dismissalSender.replace(dismissalSpread, "...(mcp ? { mcp: true } : {})"),
  dismissalSender.replace(dismissalSpread, '"...(autoAusblenden)": "fake"'),
  ...[dismissalSpread, "autoAusblenden", '"autoAusblenden": true', "extra: false",
      'cmd: "speichern"', '"...(autoAusblenden)": "fake"', "...(mcp ? { mcp: true } : {})"]
    .flatMap(field => [field + ", " + dismissalSpread, dismissalSpread + ", " + field])
    .map(fields => dismissalSender.replace(dismissalSpread, fields))
]) require("node:assert/strict").throws(() => sendObjects(changed), /Terminerinnerung|nicht gelesen|Doppelte/);

const spreadProbe = sendObjects('function kdeMedienAnfordern(cmd, args = {}) { Bruecke.sende({ cmd, requestId, ...args }); }')[0];
require("node:assert/strict").deepEqual([...spreadProbe], [["cmd", 'cmd'], ["requestId", "requestId"], ["...args", "args"]]);
require("node:assert/strict").equal(spreadProbe.has("unknown_property"), false);
require("node:assert/strict").equal(sendObjects('Bruecke.sende({ cmd: "example", ...(mcp ? { mcp: true } : {}) });')[0].has("mcp"), false);
require("node:assert/strict").throws(() => sendObjects('Bruecke.sende({ cmd: "example", cmd: "other" });'), /Doppelte/);
require("node:assert/strict").throws(() => sendObjects('Bruecke.sende({ ...makeArguments() });'), /nicht gelesen/);
// Refs #829: callers must spell out the actual consent fields. A new arbitrary
// spread must never be accepted just to refresh a stale contract fixture.
require("node:assert/strict").throws(() => sendObjects('function telefonSendeZustimmung() { Bruecke.sende({ cmd: "telefon_medien_senden", requestId, ...choices }); }'), /ungebundene Objektverteilung choices/);
const originalWitness = '...(originalKontaktSpeicher?.text === auftrag.text ? { kontaktOriginalLauf: originalKontaktSpeicher.token } : {})';
const witnessProbe = sendObjects('Bruecke.sende({ cmd: "speichern", ' + originalWitness + ' });')[0];
require('node:assert/strict').equal(witnessProbe.has('kontaktOriginalLauf'), false);
require('node:assert/strict').equal(witnessProbe.has('...(originalKontaktSpeicher)'), true);
require('node:assert/strict').throws(() => sendObjects('Bruecke.sende({ ' + originalWitness + ', ' + originalWitness + ' });'), /Doppelte/);
for (const altered of [originalWitness.replace('===', '!=='), originalWitness.replace('.token', '.other'), originalWitness.replace('kontaktOriginalLauf:', 'trigger:')]) {
  require('node:assert/strict').throws(() => sendObjects('Bruecke.sende({ ' + altered + ' });'), /nicht gelesen/);
}

const saveEnvelope = '...(lauf ? { personalConnectionLauf: lauf } : {})';
const saveSender = payload => 'function personalConnectionSpeichern(live, before, candidate, text, lauf, expectedHash = null) { ' +
  'Bruecke.sende({ cmd: "speichern", id: auftrag.id, text, ' + payload + ' }); }';
const saveProbe = sendObjects(saveSender(saveEnvelope))[0];
require("node:assert/strict").deepEqual([...saveProbe], [
  ["cmd", '"speichern"'], ["id", "auftrag.id"], ["text", "text"],
  ["...(lauf)", "lauf ? { personalConnectionLauf: lauf } : {}"]
]);
require("node:assert/strict").deepEqual(sendObjects(saveSender(saveEnvelope).replace(", expectedHash = null", ""))[0], saveProbe);
for (const unbound of [saveSender(saveEnvelope).replace("personalConnectionSpeichern", "otherSave"),
                       saveSender(saveEnvelope).replace("auftrag.id", "other.id"),
                       saveSender(saveEnvelope + ", " + saveEnvelope)]) {
  require("node:assert/strict").throws(() => sendObjects(unbound), /ungebundener/);
}
require("node:assert/strict").throws(() => sendObjects(saveSender(saveEnvelope + ", personalConnectionLauf: other")), /unerwartete Felder/);
require("node:assert/strict").throws(() => sendObjects(saveSender(saveEnvelope.replace("? {", "=== other ? {"))), /nicht gelesen/);

const reminderSender = 'function erinnerungsdienstOptionen({ an, vorlauf, wecken }) { ' +
  'const ausgeschlossen = schulferienQuellenPruefer(); ' +
  'return { an, vorlauf, wecken, termine: an && wecken ? DATEN.termine.filter(t => !ausgeschlossen(t)).concat(customTermineFuerErinnerung()) : [] }; } ' +
  'Bruecke.sende({ cmd: "erinnerung_einrichten", ...erinnerungsdienstOptionen(e) });';
require("node:assert/strict").equal(sendObjects(reminderSender)[0].get("...erinnerungsdienstOptionen(e)"), "erinnerungsdienstOptionen(e)");
for (const changed of [reminderSender.replace("termine:", "cmd:"), reminderSender.replace('"erinnerung_einrichten"', '"speichern"'),
                       reminderSender.replace("schulferienQuellenPruefer()", "other()"),
                       reminderSender.replace(".filter(t => !ausgeschlossen(t))", ""),
                       reminderSender.replace("!ausgeschlossen(t)", "ausgeschlossen(t)")])
  require("node:assert/strict").throws(() => sendObjects(changed), /nicht gelesen/);

const clockSender = 'function clockensteinAuswahl(wahl, status) {\n' +
  'if (clockensteinWahlOffen || gesperrt) return;\nhak.disabled = true;\n' +
  'clockensteinWahlOffen = { token: crypto.randomUUID(), enabled: hak.checked };\n' +
  'if (!Bruecke.sende({ cmd: "clockenstein_wahl", ...clockensteinWahlOffen })) return; }';
require("node:assert/strict").equal(sendObjects(clockSender)[0].get("...clockensteinWahlOffen"), "clockensteinWahlOffen");
for (const changed of [clockSender.replace("enabled:", "cmd:"), clockSender.replace("clockenstein_wahl", "speichern"),
                       clockSender.replace("Offen }", "Offen, token }"), clockSender.replace("if (!", "mutate(); if (!"),
                       clockSender.replace("hak.checked", "true"), clockSender.replace("hak.disabled = true;", ""),
                       clockSender.replace("gesperrt", "false"), clockSender.replace(" || gesperrt", ""),
                       clockSender.replace("if (clockensteinWahlOffen || gesperrt) return;", ""),
                       clockSender.replace("status) {", "status) {} function fake() {")])
  require("node:assert/strict").throws(() => sendObjects(changed), /ungebundene Objektverteilung/);

const replyShape = 'const reply = { kennung: peer.device_id, messageId: nutzlast.pending_message_id, ' +
  'token: nutzlast.commit_token, batches, sources };';
const replyCall = 'Bruecke.sende({ cmd: "telefon_personal_connection_content_reply", ...reply, sha256: expectedHash, conflicts, oversized });';
const replyProbe = 'async function personalConnectionBatchSpeichern(nutzlast, peer) { ' + replyShape + replyCall + ' }';
require("node:assert/strict").equal(sendObjects(replyProbe)[0].get("...reply"), "reply");
for (const changed of [replyShape + replyCall, replyProbe.replace("peer.device_id", "other.device_id")])
  require("node:assert/strict").throws(() => sendObjects(changed), /ungebundene Objektverteilung reply/);
require("node:assert/strict").throws(() => sendObjects(replyProbe.replace("expectedHash", "unguardedHash")), /unerwartete Felder/);

const payloadShape = object => [...object.entries()].map(([key, value]) => [key, value.replace(/\s+/g, " ")]);
const personalSyncPayloads = source => sendObjects(source)
  .filter(object => ["personal_sync_senden", "personal_sync_lauf_senden"].includes(literal(object.get("cmd"))))
  .map(payloadShape);

function canonicalContract(fixture) {
  return JSON.stringify({
    schema: fixture.schema,
    commands: fixture.commands,
    callbacks: fixture.callbacks,
    payloadSchemas: fixture.payloadSchemas,
    personalSyncPayloads: fixture.personalSyncPayloads
  });
}

function inactiveMediaCommands(ui) {
  // A definition-only view cannot send requests. Its sender must also have
  // no other caller/reference: mounting the view OR calling the sender
  // directly must make the old command visible to the live gate again.
  const view = /function baueTelefonBackupOrdner\(peer, stand\) \{/.exec(ui);
  const sender = /function telefonBackupAnfordern\(peer, action, mediaType\) \{/.exec(ui);
  if (!view || !sender || [...ui.matchAll(/\bbaueTelefonBackupOrdner\b/g)].length !== 1) return new Set();
  const start = view.index + view[0].length;
  const end = start + scanJavaScript(ui, start, true).join(",").length;
  const references = [...ui.matchAll(/\btelefonBackupAnfordern\b/g)];
  const senderName = sender.index + "function ".length;
  return references.length > 1 && references.every(match => match.index === senderName || match.index >= start && match.index < end)
    ? new Set(["telefon_backupziel"]) : new Set();
}
const inactiveBackupProbe = 'function telefonBackupAnfordern(peer, action, mediaType) { Bruecke.sende({cmd: "telefon_backupziel"}); }\n' +
  'function baueTelefonBackupOrdner(peer, stand) { button(() => telefonBackupAnfordern(peer, "read", "images")); }';
require("node:assert/strict").deepEqual([...inactiveMediaCommands(inactiveBackupProbe)], ["telefon_backupziel"]);
for (const activation of ['\nroot.append(baueTelefonBackupOrdner(peer, stand));', '\nbutton(() => telefonBackupAnfordern(peer, "choose", "images"));',
  '\nconst mountBackup = baueTelefonBackupOrdner;', '\nconst backupAction = telefonBackupAnfordern;']) {
  require("node:assert/strict").equal(inactiveMediaCommands(inactiveBackupProbe + activation).size, 0);
}

function selectLinuxSources(root) {
  const configured = process.env.MAGNOLIE_LINUX_SOURCE;
  const stat = file => fs.lstatSync(file, { throwIfNoEntry: false });
  function required(linuxRoot) {
    const sources = readLinuxSources(linuxRoot);
    if (!sources) throw new Error(`Linux-Quellbaum unvollständig oder verlinkt: ${linuxRoot}`);
    return { linuxRoot, sources };
  }
  if (configured !== undefined) {
    if (!configured.trim()) throw new Error("Konfigurierter Linux-Quellbaum ist leer");
    return required(path.resolve(configured));
  }

  const shared = path.join(root, "shared");
  const directory = stat(shared);
  if (directory && !directory.isDirectory()) throw new Error(`Ungültiges Quellverzeichnis: ${shared}`);
  const embedded = path.join(shared, "magnolie-organizer");
  // The checkout also bundles the handbook. Archive-only inputs still
  // identify an unpacked source ZIP if its entire Linux subtree is missing.
  if (stat(embedded) || stat(path.join(shared, "tools")) ||
      stat(path.join(root, "contracts", "kontakt-sync-contract.json")) ||
      /^Magnolie-Organizer-Windows-\d+\.\d+\.\d+$/i.test(path.basename(root))) {
    return required(embedded);
  }

  const parent = path.dirname(root);
  for (const entry of fs.readdirSync(parent, { withFileTypes: true })) {
    if (!entry.isDirectory() || entry.name === path.basename(root) ||
        !(entry.name === "magnolie-organizer" || /^magnolie-organizer-\d/.test(entry.name))) continue;
    const linuxRoot = path.join(parent, entry.name);
    const sources = readLinuxSources(linuxRoot);
    if (sources) return { linuxRoot, sources };
  }
  return null;
}

function readLinuxSources(linuxRoot) {
  const stat = file => fs.lstatSync(file, { throwIfNoEntry: false });
  if (!stat(linuxRoot)?.isDirectory()) return null;
  const parent = path.dirname(linuxRoot);
  if (path.basename(parent).toLowerCase() === "shared" && !stat(parent)?.isDirectory()) return null;
  // Even a dangling link or a non-directory named bin owns this layout.
  const bin = path.join(linuxRoot, "bin");
  const backend = stat(bin) ? ["bin"] : ["pruefungen", "holiday-backend"];
  function sourceFile(...parts) {
    let current = linuxRoot;
    for (const dir of parts.slice(0, -1)) {
      current = path.join(current, dir);
      if (!stat(current)?.isDirectory()) return null;
    }
    const file = path.join(current, parts.at(-1));
    const info = stat(file);
    return info?.isFile() && info.size > 0 ? file : null;
  }
  const ui = sourceFile("web", "anwendung.js");
  const dispatcher = sourceFile(...backend, "magnolie-organizer");
  if (!ui || !dispatcher) return null;
  return { ui: fs.readFileSync(ui, "utf8"), dispatcher: fs.readFileSync(dispatcher, "utf8") };
}

function generate(linuxRoot) {
  const sources = readLinuxSources(linuxRoot);
  if (!sources) throw new Error(`Linux-Quellbaum unvollständig: ${linuxRoot}`);
  return generateFromSources(sources);
}

function generateFromSources({ ui, dispatcher }) {
  const windowsRoot = path.resolve(__dirname, "..");
  const windowsUi = fs.readFileSync(path.join(windowsRoot, "app", "web", "anwendung.js"), "utf8");
  require("node:assert/strict").deepEqual(personalSyncPayloads(windowsUi), personalSyncPayloads(ui),
    "Verify actual Linux/Windows personal sync payload parity before generating the fixture");
  const dispatchedCommands = new Set(values(dispatcher, /befehl\s*==\s*"([a-z0-9_]+)"/g));
  for (const match of dispatcher.matchAll(/befehl\s+in\s+\(([^)]*)\)/g)) {
    for (const command of values(match[1], /"([a-z0-9_]+)"/g)) dispatchedCommands.add(command);
  }
  const callbackHandlers = new Set(values(ui, /\n\s+(?:async\s+)?([A-Za-z0-9_]+)\([^)]*\)\s*\{/g));
  // Refs #829, #429, #759: the old separate backup-location chooser is no
  // longer mounted. Count all references, not only calls: if it is reattached
  // or aliased, its command re-enters the contract and must be reviewed.
  const inactiveCommands = inactiveMediaCommands(ui);
  const fixture = {
    schema: "magnolie-linux-parity-v1",
    sources: {
      "web/anwendung.js": sha256(ui),
      "bin/magnolie-organizer": sha256(dispatcher)
    },
    commands: commands(ui).filter(command => dispatchedCommands.has(command) && !PLATFORM_ONLY_COMMANDS.has(command) && !inactiveCommands.has(command)),
    callbacks: values(dispatcher, /self\.antwort\("App\.([A-Za-z0-9_]+)"/g)
      .filter(callback => callbackHandlers.has(callback) && !PLATFORM_ONLY_CALLBACKS.has(callback)),
    payloadSchemas: {
      personal_sync_senden: ["cmd", "kennung", "art", "inhalt"],
      personal_sync_lauf_senden: ["cmd", "kennung", "request", "batches", "sources", "report", "commit"]
    },
    personalSyncPayloads: personalSyncPayloads(ui)
  };
  fixture.contractSha256 = sha256(canonicalContract(fixture));
  return fixture;
}

module.exports = { canonicalContract, commands, generate, generateFromSources, personalSyncPayloads,
  selectLinuxSources, sendObjects, sha256 };
