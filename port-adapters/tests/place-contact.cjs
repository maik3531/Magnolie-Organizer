"use strict";
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const factory = require("../place-provider.js");

const website = "https://museum.de/Kontakt/", email = "Info+Post@museum.de";
const badWeb = [
  "", null, {}, [website], "museum.de", "http://museum.de", "javascript:alert(1)", "data:text/html,x",
  "file:///test", "//museum.de", "https:////museum.de", "https://user@museum.de", "https://@museum.de",
  "https://a:b@museum.de", "https://museum.de:443", "https://museum.de\\@evil.de", "https://museum.de.",
  "https://localhost", "https://a.localhost", "https://printer.local", "https://a.home.arpa",
  "https://host.internal", "https://a.lan", "https://fritz.box", "https://a.onion", "https://intranet",
  "https://127.0.0.1", "https://[::1]", "https://127.1", "https://2130706433", "https://0x7f000001",
  "https://192.168.0.1.nip.io", "https://.museum.de", "https://museum..de", "https://-museum.de",
  "https://museum.de/../secret", "https://museum.de//evil.de", "https://museum.de/?next=https://evil.de",
  "https://museum.de/;https://evil.de", "https://museum.de/#@evil.de", "https://museum.de/%0D%0A",
  "https://museum.de/\u202e", "https://museüm.de", "https://xn--musem-ova.de", "https://museum.de/\n",
  "https://museum.de/\t", " https://museum.de", website + "a".repeat(500), "https://" + "a".repeat(64) + ".de"
];
const badMail = [
  "", null, {}, [email], "mailto:" + email, "Name <" + email + ">", "a@a.de,b@b.de", "a@a.de;b@b.de",
  "a@a.de?bcc=other@evil.de", "a?subject=x@museum.de", "a+b%0d%0abcc@museum.de", "a#x@museum.de",
  "a&bcc@museum.de", "a\r\nBcc: other@evil.de", "a@\u2066museum.de", "a@localhost", "a@b.local",
  "a@127.0.0.1", "a@[::1]", "a@a.invalid", "a@a..de", "a..b@museum.de", ".a@museum.de",
  "a.@museum.de", "a".repeat(65) + "@museum.de", email + "\n", email + " "
];
module.exports = { website, email, badWeb, badMail };

if (require.main === module) main().catch(error => { console.error(error); process.exitCode = 1; });
async function main() {
  // Both desktop apps and the provider must still work as standalone files.
  const policy = file => readFileSync(path.resolve(__dirname, file), "utf8")
    .match(/^ *function ortsKontaktziel\([\s\S]*?^ *function ortsAmtsziel\([\s\S]*?^ *}$/m)[0]
    .split("\n").map(line => line.trim()).join("\n");
  for (const file of ["../place-worker.mjs", "../../magnolie-organizer/web/anwendung.js",
    "../../magnolie-organizer-windows/app/web/anwendung.js"]) assert.equal(policy(file), policy("../place-provider.js"));
  const point = { xmin: 10, xmax: 10, ymin: 50, ymax: 50 };
  const run = async (...extras) => factory({ resolve: () => ({ status: "ok", lat: 50, lon: 10 }),
    standardOrt: "12345 Testort", blocks: [{ id: "1", rows: extras.length, bbox: [9, 49, 11, 51], bytes: 42 }],
    readBlock: () => extras.map(extra => ({ bbox: point, names: { primary: "Museum" },
      taxonomy: { primary: "museum" }, ...extra }))
  }).search({ kategorie: "freitext", suchbegriff: "Museum", ort: "", ortExplizit: false });
  const valid = { websites: ["HTTPS://Museum.DE/Kontakt/"], emails: ["Info+Post@Museum.de"] };
  const [hit] = await run(valid);
  assert.equal(hit.website, website);
  assert.equal(hit.email, email);
  for (const [source, field, invalid, other] of [["websites", "website", badWeb, "email"],
    ["emails", "email", badMail, "website"]]) {
    const one = valid[source][0];
    for (const value of [...invalid.map(v => [v]), one, [], [one, one], [one, ""], [one, "other"], new Array(1)]) {
      const [row] = await run({ ...valid, [source]: value });
      assert.equal(row.name, "Museum");
      assert.equal(row[field], undefined);
      assert.equal(row[other], hit[other]);
    }
  }
  for (const extra of [{ names: { primary: "Museum beim Job-Center" } }, { names: { primary: "Museum Stadtverwaltung" } },
    { names: { primary: "Museum Einwohnermeldeämter" } }, { names: { primary: "Museum Behörden" } },
    { taxonomy: { primary: "government_office" } }, { taxonomy: { primary: "public_services" } }]) {
    const [row] = await run({ ...valid, ...extra, verified: true, official: true });
    assert.ok(row.name && !row.website && !row.email);
  }
  const conflict = await run(valid, { ...valid, websites: ["https://other.de"] });
  assert.equal(conflict.length, 1);
  assert.equal(conflict[0].website, undefined);
  assert.equal(conflict[0].email, email);
  const [different] = await run(valid, { ...valid, emails: ["info+post@museum.de"] });
  assert.equal(different.email, undefined);
  assert.equal(different.website, website);
  assert.equal((await run(valid, { ...valid, emails: [email] }))[0].email, email);
  console.log("Places contact policy: four sources identical, single targets, partial hits, authorities and conflicts OK");
}
