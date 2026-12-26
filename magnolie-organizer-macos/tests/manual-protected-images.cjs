"use strict";
// Exercise the WKUserScript with synthetic strings only. Never read a container.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");
const source = name => fs.readFileSync(path.join(__dirname, "../Sources", name + ".swift"), "utf8");
const swift = source("BetaCore/ProtectedCoffeeQR");
const manual = source("BetaCore/ManualContent");
assert.match(manual, /ProtectedCoffeeQR\.installPortrait\(in: configuration\.userContentController, manual: content\)/);
assert.doesNotMatch(source("MacBeta/main"), /installPortrait/);
assert.match(swift, /case coffee = 1, portrait = 2/);
assert.ok(swift.includes("0x31, 1, asset.rawValue, asset.rawValue, 0"));
assert.ok(swift.includes('self == .coffee ? "kaffee-qr.mga" : "maik-walter.mga"'));
assert.ok(swift.includes('self == .coffee ? "image/png" : "image/jpeg"'));
assert.match(swift, /try install\(\.portrait, in: controller, entry: manual\.entry\(\)\)/);
assert.match(swift, /try install\(\.coffee, in: controller, entry: entry\)/);
assert.ok(swift.includes("0x1a, 0x0a] : [0xff, 0xd8, 0xff]"));
assert.match(swift, /authenticating: data\.prefix\(24\)\)[\s\S]*guard imageData\.starts\(with: asset\.signature\)/);
assert.ok(swift.includes("forMainFrameOnly: true, in: .defaultClient"));

const entry = "file:///synthetic/manual/index.html";
const script = swift.match(/let source = """([\s\S]*?)"""/)[1];
const photo = '<figure class="autorenbild"><img class="autorenfoto" src="maik-walter.jpg"></figure>';
const qr = '<img class="kaffee-qr" src="kaffee-qr.png">';
const markup = `<div id="seiten">${photo}${qr}
  <img class="autorenfoto" src="maik-walter.jpg">
  ${photo.replace("maik-walter.jpg", "maik-walter.jpg?other")}
  ${photo.replace("autorenfoto", "other")}</div>${photo}`;

async function check(url, asset, expected) {
  const { window: w } = new JSDOM(markup, { url, runScripts: "outside-only" });
  const observers = [], errors = [];
  w.addEventListener("error", event => errors.push(event.error));
  w.MutationObserver = class extends w.MutationObserver {
    constructor(callback) { super(callback); observers.push(this); }
  };
  try {
    const selector = swift.match(new RegExp(`case \\.${asset}: return #"(.*?)"#`))[1];
    w.eval(script.replace("\\(expected)", JSON.stringify(entry))
      .replace("\\(asset.selector)", selector)
      .replace("\\(asset.mime)", asset === "portrait" ? "image/jpeg" : "image/png")
      .replace("\\(imageData.base64EncodedString())", "VEVTVA=="));
    const changed = () => [...w.document.images].filter(img => img.src.startsWith("data:"))
      .map(img => [img.className, img.src]);
    assert.deepEqual(changed(), expected);
    w.document.body.innerHTML = markup;
    await Promise.resolve();
    assert.deepEqual(changed(), expected);
    assert.equal(w.webkit, undefined);
    assert.deepEqual(errors, []);
  } finally {
    for (const observer of observers) observer.disconnect();
    w.close();
  }
}
(async () => {
  await check(entry + "#about-maik-walter", "portrait", [["autorenfoto", "data:image/jpeg;base64,VEVTVA=="]]);
  await check(entry, "coffee", [["kaffee-qr", "data:image/png;base64,VEVTVA=="]]);
  for (const url of [entry + "?other", "file:///synthetic/index.html", "https://example.invalid/"])
    await check(url, "portrait", []);
  console.log("Manual image slots: source guards, synthetic DOM replacement and origin checks passed");
})().catch(error => { console.error(error); process.exitCode = 1; });
