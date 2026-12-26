"use strict";
// Refs #1214. Extract the actual product functions; no UI, storage or provider.
// The only environment substitution is a fixed DE phone home region.
function testEmergencyKeys(source) {
  const extract = name => {
    const start = source.indexOf("  function " + name + "(");
    const end = source.indexOf("\n  function ", start + 1);
    if (start < 0 || end < 0) throw Error("missing function: " + name);
    return source.slice(start, end);
  };
  const regions = source.match(/  const TELEFON_REGIONEN = \{[\s\S]*?\n  \};/);
  if (!regions) throw Error("missing telephone region table");
  const names = ["kontaktpersonenListe", "setzeKontaktpersonen", "kanonischerText", "telefonSchluessel", "kanonischerEntwurf", "sauberesFoto"];
  const setter = new Function("const telefonHeimatland = () => 'DE';\n" + regions[0] + "\n" +
    names.map(extract).join("\n") + "\nreturn setzeKontaktpersonen;")();
  const a = {name:"Anna|+49123456789",telefon:"+49987654321",status:"friend"};
  const b = {name:"Anna",telefon:"+49123456789",status:"+49987654321|friend"};
  const link = (kontaktId,status, name="Anna") => ({kontaktId,status,name});
  const m = (name, telefon="", status="", extra={}) => ({name,telefon,status,...extra});
  // Synthetic phone strings/IDs, not real contacts. Fallback and linked-ID
  // boundaries are accepted by this normalizer; no claim about UI entry of IDs.
  const cases = [
    ["valid-phone-boundary", [a,b], [0,1]],
    ["valid-phone-boundary-reverse", [b,a], [0,1]],
    ["fallback-boundary", [m("Anna|","","friend"),m("Anna","|","friend")], [0,1]],
    ["linked-boundary", [link("a|b","c"),link("a","b|c")], [0,1]],
    ["linked-boundary-reverse", [link("a","b|c"),link("a|b","c")], [0,1]],
    ["manual-link-namespace", [link("x","foo|bar|{}"),m("link:x","foo","bar")], [0,1]],
    ["manual-link-namespace-reverse", [m("link:x","foo","bar"),link("x","foo|bar|{}")], [0,1]],
    ["exact-duplicate", [a,{...a}], [0]],
    ["canonical-name-status-phone", [m("Änna","+49 123456789","FRIEND"),m("anna","+49123456789","friend")], [0]],
    ["linked-same-id-role", [link("a","FRIEND","Anna"),link("a","friend","updated snapshot")], [0]],
    ["linked-distinct-roles", [link("a","friend"),link("a","family")], [0,1]],
    ["linked-distinct-ids", [link("a","friend"),link("b","friend")], [0,1]],
    ["distinct-extra-fields", [m("Anna","+49123456789","friend",{notiz:"A"}),m("Anna","+49123456789","friend",{notiz:"B"})], [0,1]],
    ["distinct-phone", [m("Anna","+49123456789","friend"),m("Anna","+49987654321","friend")], [0,1]],
    ["empty-list", [], []],
    ["legacy-first-mirror", [m("First","+49123456789","friend"),m("Second","+49987654321","family")], [0,1]],
    ["quotes-and-escaped-values", [m("A\"|B","","C"),m("A\"","","B|C")], [0,1]],
  ];
  return cases.map(([name, persons, indices]) => {
    const before = JSON.stringify(persons);
    const target = setter({}, persons);
    const expected = indices.map(i => setter({}, [persons[i]]).kontaktpersonen[0]);
    const first = expected[0] || {};
    const reopened = setter({}, target.kontaktpersonen);
    const ok = JSON.stringify(target.kontaktpersonen) === JSON.stringify(expected) &&
      target.kontaktpersonName === (first.name || "") &&
      target.kontaktpersonTelefon === (first.telefon || "") &&
      target.kontaktpersonStatus === (first.status || "") &&
      JSON.stringify(reopened) === JSON.stringify(target) &&
      JSON.stringify(persons) === before;
    return {name,ok,expected:expected.length,actual:target.kontaktpersonen.length};
  });
}
if (typeof module !== "undefined" && require.main === module) {
  const fs = require("node:fs"), path = require("node:path");
  const roots = process.argv.slice(2);
  if (!roots.length) {
    if (process.env.MAGNOLIE_WEB) {
      roots.push(process.env.MAGNOLIE_WEB);
    } else {
      const primary = path.resolve(__dirname, "../app/web");
      const checkout = path.resolve(__dirname, "../../magnolie-organizer/web");
      const archive = path.resolve(__dirname, "../shared/magnolie-organizer/web");
      const secondary = fs.existsSync(path.join(checkout, "anwendung.js")) ? checkout : archive;
      roots.push(primary, secondary);
    }
  }
  let fail = false;
  for (const root of roots) {
    const result = testEmergencyKeys(fs.readFileSync(path.join(root,"anwendung.js"),"utf8"));
    console.log(JSON.stringify({root,result}));
    fail ||= result.some(r => !r.ok);
  }
  if (fail) process.exitCode = 1;
}
