"use strict";
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const { JSDOM } = require("jsdom");
const dom = new JSDOM("<!doctype html><body></body>", { runScripts: "outside-only" });
try {
  assert.equal(fs.readFileSync(path.join(__dirname, "../web/appearance.js"), "utf8"),
    fs.readFileSync(path.join(__dirname, "../../magnolie-organizer-windows/app/web/appearance.js"), "utf8"), "Both desktop platforms must use the same appearance model");
  dom.window.eval(fs.readFileSync(path.join(__dirname, "../web/appearance.js"), "utf8"));
  const appearance = dom.window.MagnolieAppearance;
  assert.deepEqual([appearance.connection(false, false), appearance.connection(true, false), appearance.connection(false, true), appearance.connection(true, true)], ["none", "notes", "kde", "both"]);
  assert.equal(appearance.connection("paired", 1), "none", "Pairing/truthy values must never count as a native connection");
  for (const [date, expected] of [["2026-12-05", "none"], ["2026-12-06", "crystals"], ["2026-12-29", "crystals"], ["2026-12-30", "stars"], ["2026-12-31", "stars"], ["2027-01-01", "stars"], ["2027-01-02", "none"], ["2026-02-30", "none"]]) assert.equal(appearance.season(date, "DE"), expected, date);
  for (const country of ["", "ES", "FR", "IT", "AU", "CN", "ZZ"]) assert.equal(appearance.season("2026-12-10", country), "none", country);
  for (const [date, expected] of [["2026-12-06", "boots"], ["2026-12-24", "santa"], ["2026-12-25", "christmas-tree"], ["2026-12-26", "christmas-tree"], ["2026-12-31", "rocket"], ["2027-01-01", "glass"], ["2026-04-05", "eggs"], ["2026-04-06", "eggs"], ["2027-03-28", "eggs"], ["2027-03-29", "eggs"], ["2026-04-07", "none"]]) assert.equal(appearance.holiday(date, "DE"), expected, date);
  for (const [date, country, expected] of [
    ["2026-01-06", "RU", "santa"], ["2026-01-07", "RU", "christmas-tree"],
    ["2026-01-07", "EG", "christmas-tree"], ["2026-01-06", "LB", "christmas-tree"],
    ["2026-12-24", "RU", "none"], ["2026-12-24", "CN", "none"],
    ["2026-12-26", "FR", "none"], ["2026-12-26", "GB", "none"],
    ["2025-12-24", "DE", "none"], ["2029-12-24", "FR", "none"],
    ["2026-12-24", "", "santa"], ["2026-12-25", "", "none"],
    ["2026-08-01", "CH", "swiss-lantern"], ["2026-08-01", "DE", "none"],
    ["2026-07-14", "FR", "french-rosette"], ["2026-07-14", "BE", "none"],
    ["2001-05-01", "FR", "none"], ["2002-05-01", "FR", "may-lily-of-the-valley"],
    ["2027-04-30", "FR", "none"], ["2027-05-01", "FR", "may-lily-of-the-valley"],
    ["2027-05-02", "FR", "none"], ["2027-05-01", "BE", "none"], ["2027-05-01", "", "none"],
    ["2025-04-26", "NL", "kings-crown"], ["2025-04-27", "NL", "none"],
    ["2026-04-27", "NL", "kings-crown"], ["2026-04-26", "NL", "none"],
    ["2013-04-27", "NL", "none"], ["2026-12-06", "", "boots"],
    ["2026-04-05", "CN", "none"], ["2026-01-01", "ZZ", "none"],
    ["1983-01-06", "ES", "none"], ["1984-01-06", "ES", "three-kings"],
    ["1985-01-06", "IT", "none"], ["1986-01-06", "IT", "befana-stocking"],
    ["2026-01-05", "ES", "none"], ["2026-01-07", "IT", "none"],
    ["2026-01-06", "DE", "none"], ["2026-01-06", "", "none"],
    ["1999-10-31", "DE", "none"], ["2000-10-31", "DE", "halloween-pumpkin"],
    ["2026-10-31", "DE", "halloween-pumpkin"], ["2027-10-31", "DE", "halloween-pumpkin"],
    ["2026-10-30", "DE", "none"], ["2026-11-01", "DE", "none"],
    ["2026-10-31", "AT", "none"], ["2026-10-31", "ES", "none"], ["2026-10-31", "", "none"],
    ["1990-11-25", "DE", "none"], ["1991-11-24", "DE", "memorial-gravestone"],
    ["2022-11-20", "DE", "memorial-gravestone"], ["2025-11-23", "DE", "memorial-gravestone"],
    ["2026-11-22", "DE", "memorial-gravestone"], ["2027-11-21", "DE", "memorial-gravestone"],
    ["2028-11-26", "DE", "memorial-gravestone"], ["2029-11-25", "DE", "memorial-gravestone"],
    ["2030-11-24", "DE", "memorial-gravestone"],
    ["2026-11-21", "DE", "none"], ["2026-11-23", "DE", "none"],
    ["2026-11-15", "DE", "none"], ["2026-11-29", "DE", "none"],
    ["2026-11-01", "DE", "none"], ["2026-11-02", "DE", "none"],
    ["2028-11-25", "DE", "none"], ["2028-11-27", "DE", "none"],
    ["2026-11-22", "FR", "none"], ["2026-11-22", "AT", "none"],
    ["2026-11-22", "CH", "none"], ["2026-11-22", "", "none"],
    ["1990-02-26", "DE", "none"], ["1990-02-27", "DE", "none"], ["1990-02-28", "DE", "none"],
    ["1991-02-11", "DE", "carnival-streamers"], ["1991-02-12", "DE", "carnival-mask"], ["1991-02-13", "DE", "carnival-streamers"],
    ["2025-03-03", "DE", "carnival-streamers"], ["2025-03-04", "DE", "carnival-mask"], ["2025-03-05", "DE", "carnival-streamers"],
    ["2026-02-16", "DE", "carnival-streamers"], ["2026-02-17", "DE", "carnival-mask"], ["2026-02-18", "DE", "carnival-streamers"],
    ["2027-02-08", "DE", "carnival-streamers"], ["2027-02-09", "DE", "carnival-mask"], ["2027-02-10", "DE", "carnival-streamers"],
    ["2028-02-28", "DE", "carnival-streamers"], ["2028-02-29", "DE", "carnival-mask"], ["2028-03-01", "DE", "carnival-streamers"],
    ["2026-02-15", "DE", "none"], ["2026-02-19", "DE", "none"], ["2027-02-29", "DE", "none"],
    ["2026-02-16", "AT", "none"], ["2026-02-16", "FR", "none"], ["2026-02-16", "", "none"],
    ["1990-05-13", "DE", "none"], ["1991-05-12", "DE", "mother-rose"],
    ["2008-05-04", "DE", "none"], ["2008-05-11", "DE", "mother-rose"],
    ["2026-05-10", "DE", "mother-rose"], ["2027-05-09", "DE", "mother-rose"],
    ["2028-05-14", "DE", "mother-rose"], ["2028-05-07", "DE", "none"], ["2026-05-10", "FR", "none"],
    ["1990-05-24", "DE", "none"], ["1991-05-09", "DE", "father-handcart"],
    ["2008-05-01", "DE", "father-handcart"], ["2026-05-14", "DE", "father-handcart"],
    ["2027-05-06", "DE", "father-handcart"], ["2028-05-25", "DE", "father-handcart"],
    ["2027-05-05", "DE", "none"], ["2027-05-07", "DE", "none"], ["2027-05-06", "AT", "none"],
    ["2027-05-06", "", "none"],
    ["1990-06-01", "DE", "none"], ["1990-09-20", "DE", "none"],
    ["1991-06-01", "DE", "childrens-candies"], ["1991-09-20", "DE", "childrens-candies"],
    ["2026-06-01", "DE", "childrens-candies"], ["2026-09-20", "DE", "childrens-candies"],
    ["2027-06-01", "DE", "childrens-candies"], ["2027-09-20", "DE", "childrens-candies"],
    ["2027-05-31", "DE", "none"], ["2027-06-02", "DE", "none"],
    ["2027-09-19", "DE", "none"], ["2027-09-21", "DE", "none"], ["2027-11-20", "DE", "none"],
    ["2027-06-01", "AT", "none"], ["2027-09-20", "ES", "none"], ["2027-06-01", "", "none"],
    ["1990-02-14", "DE", "none"], ["1991-02-14", "DE", "valentine-hearts"],
    ["2027-02-14", "DE", "valentine-hearts"], ["2028-02-14", "DE", "valentine-hearts"],
    ["1994-02-14", "DE", "valentine-carnival-streamers"], ["2056-02-14", "DE", "valentine-carnival-streamers"],
    ["2024-02-14", "DE", "valentine-carnival-streamers"], ["2029-02-14", "DE", "valentine-carnival-streamers"],
    ["2040-02-14", "DE", "valentine-carnival"],
    ["2027-02-13", "DE", "none"], ["2027-02-15", "DE", "none"],
    ["2027-02-14", "AT", "none"], ["2027-02-14", "ES", "none"], ["2027-02-14", "", "none"]
  ]) assert.equal(appearance.holiday(date, country), expected, date + " " + country);
  for (const [date, expected] of [["2027-02-08", "carnival-streamers"], ["2027-02-09", "carnival-mask"], ["2027-02-10", "carnival-streamers"]]) {
    for (const country of ["", "AT", "CH", "FR", "ZZ"])
      assert.equal(appearance.holiday(date, country, "DE-SN"), "none", "No German carnival fallback for " + country);
    for (const region of ["", "DE-SN", "DE-BE"])
      assert.equal(appearance.holiday(date, "DE", region), expected, `${date} DE ${region}`);
  }
  for (const [date, country, region, expected] of [
    ["2026-11-22", "DE", "DE-SN", "memorial-gravestone"],
    ["2026-11-22", "DE", "DE-BE", "memorial-gravestone"],
    ["2026-11-22", "FR", "DE-SN", "none"], ["2026-11-22", "", "DE-SN", "none"],
    ["1990-04-30", "DE", "DE-SN", "none"], ["1991-04-30", "DE", "DE-SN", "walpurgis-broom"],
    ["2026-04-30", "DE", "DE-SN", "walpurgis-broom"], ["2027-04-30", "DE", "DE-SN", "walpurgis-broom"],
    ["2026-04-29", "DE", "DE-SN", "none"], ["2026-05-01", "DE", "DE-SN", "none"],
    ["2026-04-30", "DE", "", "none"], ["2026-04-30", "DE", "DE-BE", "none"],
    ["2026-04-30", "AT", "DE-SN", "none"], ["2026-04-30", "DE", "Sachsen", "none"]
  ]) assert.equal(appearance.holiday(date, country, region), expected, `${date} ${country} ${region}`);
  for (const kind of ["swiss-lantern", "french-rosette", "kings-crown"]) {
    const svg = appearance.stamp(kind);
    assert.equal(svg.dataset.appearanceWatermark, kind);
    assert.equal(svg.getAttribute("aria-hidden"), "true");
    assert.equal(svg.getAttribute("focusable"), "false");
    assert(svg.querySelectorAll("path").length >= 5);
    assert.equal(svg.querySelectorAll("image,script,foreignObject,a,animate,animateTransform").length, 0);
  }
  for (const connected of ["none", "notes", "kde", "both"]) for (const mode of ["flower", "camera", "phone"]) for (const sync of [false, true]) {
    const svg = appearance.tray({ connected, mode, sync });
    assert.equal(!!svg.querySelector('[data-appearance-shape="sync"]'), sync);
    assert.equal(!!svg.querySelector('[data-appearance-shape="camera"]'), mode === "camera");
    assert.equal(!!svg.querySelector('[data-appearance-shape="flower"]'), mode !== "camera", "A camera replaces, not overlaps, the flower");
    assert.equal(svg.querySelectorAll("image,script,foreignObject,a").length, 0);
    assert.equal(svg.getAttribute("aria-hidden"), "true");
  }
  for (const kind of ["boots", "santa", "christmas-tree", "rocket", "glass", "eggs"]) assert.equal(appearance.stamp(kind).dataset.appearanceWatermark, kind);
  const boots = appearance.stamp("boots"), santa = appearance.stamp("santa");
  assert.equal(boots.querySelectorAll('[data-motif-part="boot"]').length, 2);
  assert.equal(boots.querySelectorAll('[data-motif-part="fur-cuff"]').length, 2);
  for (const part of ["fir-sprig", "candy-cane"]) assert(boots.querySelector(`[data-motif-part="${part}"]`));
  for (const part of ["winter-hat", "pom-pom", "fur-brim", "beard", "smile", "moustache"]) assert(santa.querySelector(`[data-motif-part="${part}"]`));
  const adventDay = dom.window.document.createElement("div");
  const utcDate = date => date.toISOString().slice(0, 10);
  const candlesOn = iso => {
    appearance.day(adventDay, iso);
    return ["candle", "flame"].map(part =>
      adventDay.querySelectorAll(`[data-motif-part="advent-${part}"]`).length);
  };
  for (let year = 2000; year < 2400; year++) {
    appearance.update({ today: `${year}-12-01`, country: year % 2 ? "DE" : "AT", locked: false });
    const date = new Date(Date.UTC(year, 10, 27));
    while (date.getUTCDay() !== 0) date.setUTCDate(date.getUTCDate() + 1);
    for (let count = 1; count <= 4; count++) {
      assert.deepEqual(candlesOn(utcDate(date)), [count, count], utcDate(date));
      date.setUTCDate(date.getUTCDate() + 1);
      assert.deepEqual(candlesOn(utcDate(date)), [0, 0], utcDate(date));
      date.setUTCDate(date.getUTCDate() + 6);
    }
    assert.deepEqual(candlesOn(utcDate(date)), [0, 0], utcDate(date));
  }
  for (const [country, year, expected] of [["DE", 1949, 0], ["DE", 1950, 1], ["AT", 2026, 1], ["", 2026, 0], ["FR", 2026, 0]]) {
    appearance.update({ today: `${year}-12-01`, country, locked: false });
    const date = new Date(Date.UTC(year, 10, 27));
    while (date.getUTCDay() !== 0) date.setUTCDate(date.getUTCDate() + 1);
    assert.deepEqual(candlesOn(utcDate(date)), [expected, expected]);
  }
  appearance.update({ today: "2026-12-06", country: "DE", locked: false });
  assert.deepEqual(candlesOn("2026-12-06"), [2, 2]);
  const pair = adventDay.querySelector("svg[data-appearance-pair]");
  assert.deepEqual([...pair.children].map(motif => motif.dataset.appearanceWatermark), ["advent", "boots"]);
  assert.deepEqual([...pair.children].map(motif => motif.getAttribute("transform")), ["translate(0 0)", "translate(92 0)"]);
  assert.deepEqual([...pair.lastElementChild.querySelectorAll("path")].map(path => path.getAttribute("d")),
    [...boots.querySelectorAll("path")].map(path => path.getAttribute("d")));
  appearance.update({ today: "2026-12-06", country: "DE", locked: true });
  assert.deepEqual(candlesOn("2026-12-06"), [0, 0]);
  assert.equal(adventDay.children.length, 0);
  const rocket = appearance.stamp("rocket"), glasses = appearance.stamp("glass"), eggs = appearance.stamp("eggs");
  for (const part of ["paper-cap", "firework-body", "guide-stick", "fuse", "sparks"]) assert(rocket.querySelector(`[data-motif-part="${part}"]`), "A firework needs its paper body, stick and fuse, not spacecraft fins");
  const flutes = [...glasses.querySelectorAll('[data-motif-part="flute"]')];
  assert.equal(flutes.length, 2); assert.notEqual(flutes[0].getAttribute("transform"), flutes[1].getAttribute("transform"));
  assert(glasses.querySelector('[data-motif-part="clink"]')); assert(glasses.querySelectorAll('[data-motif-part="confetti"]').length >= 2);
  assert.equal(eggs.querySelectorAll('[data-motif-part="painted-egg"]').length, 2);
  assert.equal(eggs.querySelectorAll('[data-motif-part="egg-pattern"]').length, 2);
  assert(eggs.querySelector('[data-motif-part="spring-grass"]')); assert(eggs.querySelector('[data-motif-part="ribbon"]'));
  const threeKings = appearance.stamp("three-kings"), befana = appearance.stamp("befana-stocking");
  for (const part of ["first-crown", "middle-crown", "third-crown", "star", "gifts"])
    assert(threeKings.querySelector(`[data-motif-part="${part}"]`));
  for (const part of ["stocking", "broom-handle", "broom-bristles"])
    assert(befana.querySelector(`[data-motif-part="${part}"]`));
  const broom = appearance.stamp("walpurgis-broom");
  for (const part of ["broom-handle", "bound-twigs", "twigs", "sparks"])
    assert(broom.querySelector(`[data-motif-part="${part}"]`));
  const pumpkin = appearance.stamp("halloween-pumpkin");
  for (const part of ["pumpkin-outline", "stem", "carved-eyes", "carved-mouth"])
    assert(pumpkin.querySelector(`[data-motif-part="${part}"]`));
  const gravestone = appearance.stamp("memorial-gravestone");
  for (const part of ["headstone", "memorial-cross", "stone-base"])
    assert(gravestone.querySelector(`[data-motif-part="${part}"]`));
  const mask = appearance.stamp("carnival-mask");
  for (const part of ["mask-outline", "harlequin-cap", "eyeholes", "nose", "mouth"])
    assert(mask.querySelector(`[data-motif-part="${part}"]`));
  const streamers = appearance.stamp("carnival-streamers");
  for (const part of ["streamers", "confetti"]) assert(streamers.querySelector(`[data-motif-part="${part}"]`));
  assert.equal(streamers.querySelector('[data-motif-part="mask-outline"], [data-motif-part="eyeholes"], [data-motif-part="mouth"]'), null,
    "The neighboring days contain no face");
  const rose = appearance.stamp("mother-rose"), cart = appearance.stamp("father-handcart");
  for (const part of ["rose-bloom", "petals", "stem-and-leaves", "heart"])
    assert(rose.querySelector(`[data-motif-part="${part}"]`));
  for (const part of ["cart-body", "side-slats", "wheels", "drawbar"])
    assert(cart.querySelector(`[data-motif-part="${part}"]`));
  const candies = appearance.stamp("childrens-candies");
  for (const part of ["first-wrapped-candy", "second-wrapped-candy", "third-wrapped-candy"])
    assert(candies.querySelector(`[data-motif-part="${part}"]`));
  const hearts = appearance.stamp("valentine-hearts"), combined = appearance.stamp("valentine-carnival"),
    combinedStreamers = appearance.stamp("valentine-carnival-streamers");
  for (const svg of [hearts, combined, combinedStreamers]) {
    assert(svg.querySelector('[data-motif-part="first-heart"]'));
    assert(svg.querySelector('[data-motif-part="second-heart"]'));
  }
  assert(combined.querySelector('[data-motif-part="mask-outline"]'));
  assert.equal(combined.querySelectorAll("path").length, hearts.querySelectorAll("path").length + mask.querySelectorAll("path").length);
  assert(combined.querySelector('[data-motif-part="mouth"]'));
  assert(combinedStreamers.querySelector('[data-motif-part="streamers"]'));
  assert.equal(combinedStreamers.querySelector('[data-motif-part="mask-outline"]'), null);
  assert.equal(combinedStreamers.querySelectorAll("path").length, hearts.querySelectorAll("path").length + streamers.querySelectorAll("path").length);
  for (const svg of [boots, santa, rocket, glasses, eggs, threeKings, befana, broom, pumpkin, gravestone, mask, streamers, rose, cart, candies, hearts, combined, combinedStreamers]) {
    assert.equal(svg.getAttribute("aria-hidden"), "true"); assert.equal(svg.getAttribute("focusable"), "false");
    assert.equal(svg.querySelectorAll("image,script,foreignObject,a,animate,animateTransform").length, 0);
    assert(svg.querySelector('path[fill="none"]'), "Outlined detail must not be swallowed by a solid silhouette");
  }
  const seasonalRules = [];
  for (const file of ["../web/stil.css", "../../magnolie-organizer-windows/app/web/stil.css"]) {
    const css = fs.readFileSync(path.join(__dirname, file), "utf8"), rule = css.match(/#magnolie-saison \{([^}]+)\}/)[1];
    const opacity = selector => Number(css.match(selector)[1]);
    const base = opacity(/#magnolie-saison svg \{[^}]*opacity:\s*([\d.]+)/);
    const soft = opacity(/#magnolie-saison svg\[data-season-accent="soft"\] \{\s*opacity:\s*([\d.]+)/);
    const bright = opacity(/#magnolie-saison svg\[data-season-accent="bright"\] \{\s*opacity:\s*([\d.]+)/);
    assert.equal(base, .22); assert(soft > base && bright > soft && bright <= .28, "Only a modest increase for the new accents");
    assert(!rule.includes("opacity:"), "The parent must not flatten the three opacity levels");
    seasonalRules.push([base, soft, bright]);
    assert(rule.includes("pointer-events: none"));
    assert(css.includes("@media print { #magnolie-saison, .magnolie-feiertags-schatten, #magnolie-test-hinweis { display: none !important; } }"));
  }
  assert.deepEqual(...seasonalRules);
  assert.equal(appearance.stamp("<svg>"), null);
  assert.throws(() => appearance.tray({ connected: "paired" }));
  assert.throws(() => appearance.tray({ sync: "true" }));
  assert.equal(appearance.crystal().querySelectorAll("path").length, 6);
  assert(appearance.star().querySelector("path"));
  const desktop = dom.window.document.createElement("main"); desktop.id = "schreibtisch";
  const draft = dom.window.document.createElement("textarea"); draft.value = "Unsaved original"; desktop.append(draft); dom.window.document.body.append(desktop);
  for (const [today, expected] of [["2026-12-05", null], ["2026-12-06", "crystals"], ["2026-12-30", "stars"], ["2027-01-01", "stars"], ["2027-01-02", null]]) {
    appearance.update({ today, country: "DE", developer: false, locked: false });
    const layer = desktop.querySelector("#magnolie-saison");
    assert.equal(layer?.dataset.season || null, expected);
    if (layer) {
      const motifs = [...layer.children];
      assert.equal(motifs.length, 34);
      motifs.slice(0, 28).forEach((motif, index) => {
        assert.equal(motif.dataset.seasonAccent, undefined);
        assert.equal(motif.style.left, (index * 37 % 97) + "%");
        assert.equal(motif.style.top, (index * 53 % 95) + "%");
        assert.equal(motif.style.width, [12, 18, 23, 29, 35][index % 5] + "px");
        assert.equal(motif.style.transform, "rotate(" + (index * 29 % 60) + "deg)");
      });
      assert.equal(layer.querySelectorAll('[data-season-accent="soft"]').length, 4);
      assert.equal(layer.querySelectorAll('[data-season-accent="bright"]').length, 2);
      assert.equal(new Set(motifs.map(motif => motif.style.left + ":" + motif.style.top)).size, 34);
      appearance.update({ today, country: "DE", developer: false, locked: false });
      assert.equal(desktop.querySelector("#magnolie-saison"), layer, "Repeated status updates must not redraw motifs");
    }
    assert.equal(draft.value, "Unsaved original", "Date rollover may not replace an unsaved editor");
    assert.equal(dom.window.document.body.hasAttribute("data-appearance-test"), false);
  }
  appearance.update({ today: "2026-12-10", country: "DE", developer: false, locked: false });
  assert.equal(desktop.querySelector("#magnolie-saison")?.dataset.season, "crystals");
  appearance.update({ today: "2026-12-10", country: "ES", developer: false, locked: false });
  assert.equal(desktop.querySelector("#magnolie-saison"), null);
  appearance.update({ today: "2026-12-10", country: "DE", developer: false, locked: false });
  assert.equal(desktop.querySelector("#magnolie-saison")?.dataset.season, "crystals");
  appearance.update({ today: "2026-12-10", country: "DE", developer: false, locked: true });
  assert.equal(desktop.querySelector("#magnolie-saison"), null);
  appearance.update({ today: "2026-12-10", country: "DE", developer: false, locked: false });
  assert.equal(draft.value, "Unsaved original");
  const day = dom.window.document.createElement("div");
  appearance.day(day, "2026-12-06");
  assert(day.querySelector('.magnolie-feiertags-schatten[data-appearance-pair] [data-appearance-watermark="boots"] [data-motif-part="candy-cane"]'));
  appearance.day(day, "2026-12-24");
  assert(day.querySelector('.magnolie-feiertags-schatten[data-appearance-watermark="santa"] [data-motif-part="smile"]'));
  assert.equal(day.querySelectorAll("[data-appearance-watermark]").length, 1);
  day.className = "wo-tag"; desktop.append(day);
  appearance.update({ today: "2025-04-26", country: "NL", developer: false, locked: false });
  appearance.day(day, "2025-04-26");
  assert(day.querySelector('[data-appearance-watermark="kings-crown"]'));
  appearance.update({ today: "2025-04-26", country: "DE", developer: false, locked: false });
  assert.equal(day.querySelectorAll("[data-appearance-watermark]").length, 0);
  appearance.update({ today: "2025-04-26", country: "NL", developer: false, locked: false });
  assert.equal(day.querySelectorAll('[data-appearance-watermark="kings-crown"]').length, 1);
  appearance.update({ today: "2025-04-26", country: "NL", developer: false, locked: true });
  assert.equal(day.querySelectorAll("[data-appearance-watermark]").length, 0);
  console.log("Appearance model PASS: actual-boolean color matrix, seasonal boundaries, Gregorian Easter, 24 isolated icon variants and passive original vector shapes.");
} finally { dom.window.close(); }
