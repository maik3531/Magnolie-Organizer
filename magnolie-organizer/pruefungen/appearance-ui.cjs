"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const harnessPath = path.resolve(__dirname, "../../magnolie-organizer-windows/tests/desktop-state-regressions.js");
const harness = new Module(harnessPath, module); harness.filename = harnessPath; harness.paths = Module._nodeModulePaths(path.dirname(harnessPath));
harness._compile(fs.readFileSync(harnessPath, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", harnessPath);
(async () => {
  const locales = ["en", ...fs.readdirSync(path.resolve(__dirname, "../web/i18n")).filter(name => name.endsWith(".js")).map(name => name.slice(0, -3))];
  for (const web of harness.exports.roots) for (const locale of locales) {
      const data = { notizen: [{ id: "keep", titel: "Unchanged", text: "Original" }],
      einstellungen: { allgemein: { entwicklermodus: true }, ort: { land: "DE", motivLand: "DE" } } };
    const b = await harness.exports.boot(web, data);
    try {
      const d = b.w.document;
      if (locale !== "en") { b.w.eval(fs.readFileSync(path.join(web, "i18n", locale + ".js"), "utf8")); b.w.MagnolieI18n.setLocale(locale); }
      if (locale === "en") {
        let now = Date.parse("2026-12-10T12:00:00Z");
        b.w.Date = class extends Date {
          constructor(...args) { super(...(args.length ? args : [now])); }
          static now() { return now; }
        };
        b.t.oeffneEinstellungen(); d.querySelector("#einst-tab-ort").click();
        const country = d.querySelector("#ort-land");
        const selectCountry = value => {
          country.value = value;
          country.dispatchEvent(new b.w.Event("change", { bubbles: true }));
        };
        for (const [value, season] of [["ES", null], ["DE", "crystals"], ["ES", null], ["DE", "crystals"]]) {
          selectCountry(value);
          assert.equal(d.querySelector("#magnolie-saison")?.dataset.season || null, season,
            "Changing the saved country updates the actual background immediately");
        }
        const motifs = d.querySelector("#ort-festtagsmotive");
        const holidays = d.querySelector("#ort-feiertage");
        assert.equal(holidays.closest("label").nextElementSibling, motifs.closest("label"));
        assert.equal(motifs.checked, true, "Existing books keep the previous appearance");
        b.t.zustand().kalender.tag = "2026-12-13";
        await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
        const advent = '.wo-tag[data-appearance-date="2026-12-13"] .magnolie-feiertags-schatten';
        assert.ok(d.querySelector(advent));
        const modelBefore = JSON.parse(JSON.stringify(b.t.daten()));
        motifs.click();
        assert.equal(d.querySelector("#magnolie-saison"), null, "Switching off removes existing snowflakes immediately");
        assert.equal(d.querySelector(advent), null, "Switching off also removes calendar watermarks");
        assert.equal(holidays.checked, true);
        const modelAfter = JSON.parse(JSON.stringify(b.t.daten()));
        modelBefore.einstellungen.ort.festtagsmotive = false;
        assert.deepEqual(modelAfter, modelBefore, "The decoration choice does not modify any other book data");
        b.t.speichereJetzt();
        const saved = b.ack();
        const reopened = await harness.exports.boot(web, JSON.parse(saved.text));
        try {
          reopened.t.oeffneEinstellungen();
          reopened.w.document.querySelector("#einst-tab-ort").click();
          assert.equal(reopened.w.document.querySelector("#ort-festtagsmotive").checked, false);
        } finally { reopened.close(); }
        now = Date.parse("2026-12-31T12:00:00Z");
        await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
        assert.equal(d.querySelector("#magnolie-saison"), null, "New Year's stars stay off after a redraw");
        motifs.click();
        assert.equal(d.querySelector("#magnolie-saison")?.dataset.season, "stars");
        motifs.click();
        assert.equal(d.querySelector("#magnolie-saison"), null, "The same switch removes existing stars");
        now = Date.parse("2026-12-10T12:00:00Z");
        motifs.click();
        assert.equal(d.querySelector("#magnolie-saison")?.dataset.season, "crystals");
        assert.ok(d.querySelector(advent), "Re-enabling also restores the watermark");
        console.log("Seasonal effects choice PASS: placement, default, saved false, immediate motifs, snowflakes and stars " + web);
        for (const [date, land, motif] of [
          ["1946-06-02", "IT", "none"],
          ["1947-06-02", "IT", "italian-ballot"],
          ["1948-06-02", "IT", "italian-ballot"],
          ["1949-06-02", "IT", "italian-ballot"],
          ["1976-06-02", "IT", "italian-ballot"],
          ["1977-06-02", "IT", "none"],
          ["1977-06-05", "IT", "italian-ballot"],
          ["1986-06-01", "IT", "none"],
          ["1986-06-02", "IT", "italian-ballot"],
          ["1987-06-07", "IT", "italian-ballot"],
          ["2000-06-04", "IT", "italian-ballot"],
          ["2001-06-02", "IT", "italian-ballot"],
          ["2001-06-03", "IT", "none"],
          ["1936-11-11", "PL", "none"],
          ["1937-11-11", "PL", "polish-banner"],
          ["1938-11-11", "PL", "polish-banner"],
          ["1939-11-11", "PL", "none"],
          ["1988-11-11", "PL", "none"],
          ["1989-11-11", "PL", "polish-banner"],
          ["1950-11-01", "PL", "none"],
          ["1951-11-01", "PL", "polish-memorial-lights"],
          ["2026-11-02", "PL", "none"],
          ["2026-11-01", "DE", "none"],
          ["2026-06-02", "PL", "none"],
          ["2026-11-11", "IT", "none"],
          ["1939-08-15", "LI", "none"],
          ["1940-08-15", "LI", "liechtenstein-lights"],
          ["1989-08-15", "LI", "liechtenstein-lights"],
          ["1990-08-15", "LI", "liechtenstein-lights"],
          ["2026-08-14", "LI", "none"],
          ["2026-08-16", "LI", "none"],
          ["2026-08-15", "CH", "none"],
          ["2026-08-15", "", "none"],
          ["1992-10-28", "CZ", "none"],
          ["1993-10-28", "CZ", "czech-proclamation"],
          ["2026-10-27", "CZ", "none"],
          ["2026-10-29", "CZ", "none"],
          ["1981-10-12", "ES", "none"],
          ["1982-10-12", "ES", "spanish-ribbon"],
          ["1987-10-12", "ES", "spanish-ribbon"],
          ["2025-10-13", "ES", "none"],
          ["2026-10-28", "ES", "none"],
          ["2026-10-12", "CZ", "none"]
        ]) {
          assert.equal(b.w.MagnolieAppearance.holiday(date, land), motif, `${land} ${date}`);
        }
        for (const [date, land, motif] of [
          ["2026-10-03", "DE", "unity-gate"], ["2026-10-26", "AT", "neutrality-parliament"],
          ["2026-08-01", "CH", "swiss-lantern"], ["2026-07-14", "FR", "french-rosette"],
          ["2027-05-01", "FR", "may-lily-of-the-valley"],
          ["2025-04-26", "NL", "kings-crown"], ["2026-07-21", "BE", "belgian-banner"],
          ["2026-06-23", "LU", "luxembourg-concert"], ["2026-06-02", "IT", "italian-ballot"],
          ["2026-11-11", "PL", "polish-banner"], ["2026-08-15", "LI", "liechtenstein-lights"],
          ["2026-10-28", "CZ", "czech-proclamation"], ["2026-10-12", "ES", "spanish-ribbon"],
          ["2026-01-06", "ES", "three-kings"], ["2026-01-06", "IT", "befana-stocking"],
          ["2026-12-05", "NL", "pakjesavond-shoe"],
          ["2026-11-01", "PL", "polish-memorial-lights"],
          ["2026-10-31", "DE", "halloween-pumpkin"],
          ["2026-11-22", "DE", "memorial-gravestone"], ["2028-11-26", "DE", "memorial-gravestone"],
          ["2026-02-16", "DE", "carnival-streamers"], ["2026-02-17", "DE", "carnival-mask"], ["2026-02-18", "DE", "carnival-streamers"],
          ["2027-02-08", "DE", "carnival-streamers"], ["2027-02-09", "DE", "carnival-mask"], ["2027-02-10", "DE", "carnival-streamers"],
          ["2028-02-28", "DE", "carnival-streamers"], ["2028-02-29", "DE", "carnival-mask"], ["2028-03-01", "DE", "carnival-streamers"],
          ["2027-05-09", "DE", "mother-rose"], ["2027-05-06", "DE", "father-handcart"],
          ["2027-06-01", "DE", "childrens-candies"], ["2027-09-20", "DE", "childrens-candies"],
          ["2027-02-14", "DE", "valentine-hearts"], ["1994-02-14", "DE", "valentine-carnival-streamers"],
          ["2024-02-14", "DE", "valentine-carnival-streamers"], ["2040-02-14", "DE", "valentine-carnival"]
        ]) {
          b.t.zustand().kalender.tag = date;
          await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
          selectCountry(land);
          const watermarks = () => d.querySelectorAll(`.wo-tag[data-appearance-date="${date}"] [data-appearance-watermark]`);
          assert.equal(watermarks().length, 1);
          assert.equal(watermarks()[0].dataset.appearanceWatermark, motif);
          assert.equal(watermarks()[0].getAttribute("aria-hidden"), "true");
          const parts = {
            "liechtenstein-lights": ["mountain-ridge", "illuminated-crown", "mountain-fires", "festive-rays"],
            "czech-proclamation": ["proclamation", "document-lines", "flag", "flag-wedge", "festive-rays"],
            "spanish-ribbon": ["banner", "horizontal-bands", "ribbon", "festive-rays"],
            "three-kings": ["first-crown", "middle-crown", "third-crown", "star", "gifts"],
            "befana-stocking": ["stocking", "broom-handle", "broom-bristles", "sweets-and-star"],
            "pakjesavond-shoe": ["shoe", "shoe-detail", "gift", "poem"],
            "may-lily-of-the-valley": ["flower-stem", "bell-flowers", "leaves", "ribbon"],
            "halloween-pumpkin": ["pumpkin-outline", "stem", "carved-eyes", "carved-mouth"],
            "memorial-gravestone": ["headstone", "memorial-cross", "stone-base"],
            "carnival-mask": ["mask-outline", "harlequin-cap", "bells", "eyeholes", "nose", "mouth"],
            "carnival-streamers": ["streamers", "confetti"],
            "mother-rose": ["rose-bloom", "petals", "stem-and-leaves", "heart"],
            "father-handcart": ["cart-body", "side-slats", "wheels", "drawbar"],
            "childrens-candies": ["first-wrapped-candy", "second-wrapped-candy", "third-wrapped-candy"],
            "valentine-hearts": ["first-heart", "second-heart"],
            "valentine-carnival": ["first-heart", "second-heart", "mask-outline", "harlequin-cap", "bells", "eyeholes", "nose", "mouth"],
            "valentine-carnival-streamers": ["first-heart", "second-heart", "streamers", "confetti"]
          }[motif];
          if (parts) {
            assert.equal(watermarks()[0].getAttribute("focusable"), "false");
            assert.deepEqual([...watermarks()[0].querySelectorAll("[data-motif-part]")].map(node => node.dataset.motifPart), parts);
          }
          selectCountry(land === "ES" || motif === "befana-stocking" ? "CZ" : "ES");
          assert.equal(watermarks().length, 0);
        }
        for (const [date, land, motif] of [
          ["2026-12-24", "DE", "santa"], ["2026-12-25", "DE", "christmas-tree"],
          ["2026-12-26", "DE", "christmas-tree"], ["2026-01-06", "RU", "santa"],
          ["2026-01-07", "RU", "christmas-tree"], ["2026-01-07", "EG", "christmas-tree"],
          ["2026-12-26", "FR", "none"], ["2026-12-24", "RU", "none"],
          ["2026-12-24", "", "santa"], ["2026-12-25", "", "none"],
          ["2026-11-21", "DE", "none"], ["2026-11-23", "DE", "none"],
          ["2026-11-22", "FR", "none"], ["2026-11-22", "AT", "none"],
          ["2026-11-22", "CH", "none"], ["2026-11-22", "", "none"]
        ]) {
          b.t.zustand().kalender.tag = date;
          await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
          selectCountry(land);
          const motifs = [...d.querySelectorAll(`.wo-tag[data-appearance-date="${date}"] [data-appearance-watermark]`)];
          assert.deepEqual(motifs.map(svg => svg.dataset.appearanceWatermark), motif === "none" ? [] : [motif]);
        }
        selectCountry("DE");
        b.t.zustand().kalender.tag = "2026-04-30";
        await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
        const broom = () => d.querySelector('.wo-tag[data-appearance-date="2026-04-30"] [data-appearance-watermark="walpurgis-broom"]');
        const change = (selector, field, value) => {
          const input = d.querySelector(selector); input[field] = value;
          input.dispatchEvent(new b.w.Event("change", { bubbles: true }));
        };
        assert.equal(broom(), null);
        change("#ort-region", "value", "DE-SN");
        assert.ok(broom());
        change("#ort-alle-regionen", "checked", true);
        assert.equal(broom(), null);
        change("#ort-alle-regionen", "checked", false);
        assert.equal(broom(), null);
        change("#ort-region", "value", "DE-BE");
        assert.equal(broom(), null);
        change("#ort-region", "value", "DE-SN");
        assert.ok(broom());
        const holidayData = JSON.stringify(b.t.daten().feiertage);
        for (const [land, date, count, companion] of [
          ["DE", "2026-11-29", 1], ["DE", "2026-12-06", 2, "boots"],
          ["DE", "2026-12-13", 3], ["DE", "2026-12-20", 4],
          ["DE", "2028-12-24", 4, "santa"], ["AT", "2026-12-06", 2, "boots"],
          ["FR", "2026-12-06", 0, "boots"], ["", "2026-12-06", 0, "boots"]
        ]) {
          selectCountry(land);
          b.t.zustand().kalender.tag = date;
          await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
          const cell = d.querySelector(`.wo-tag[data-appearance-date="${date}"]`);
          assert.ok(cell, date);
          assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length, count);
          assert.deepEqual([...cell.querySelectorAll("[data-appearance-watermark]")].map(motif => motif.dataset.appearanceWatermark),
            [...(count ? ["advent"] : []), ...(companion ? [companion] : [])]);
          assert.equal(cell.querySelectorAll(".magnolie-feiertags-schatten").length, count || companion ? 1 : 0);
          assert.equal(!!cell.querySelector("[data-appearance-pair]"), !!(count && companion));
        }
        assert.equal(JSON.stringify(b.t.daten().feiertage), holidayData);
        selectCountry("DE");
      }
      b.t.zustand().kalender.tag = "2026-12-06";
      await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
      assert(d.querySelector('.wo-tag[data-appearance-date="2026-12-06"] [data-appearance-watermark="boots"]'));
      b.t.oeffneEinstellungen(); d.querySelector("#einst-tab-entwickler").click();
      assert(d.querySelector("#einst-seite-entwickler"));
      assert.equal(d.querySelector("#entwickler-darstellung"), null);
      assert.equal(d.querySelector("[data-appearance-native]"), null);
      assert(!b.messages.some(message => message.cmd.startsWith("tray_darstellung_test")));

      // Exercise the retained implementation in this disposable DOM only.
      const source = fs.readFileSync(path.join(web, "appearance.js"), "utf8");
      const enabledSource = source.replace("const SHOW_DEVELOPER_PREVIEW = false;", "const SHOW_DEVELOPER_PREVIEW = true;");
      assert.notEqual(enabledSource, source);
      b.w.eval(enabledSource);
      b.w.MagnolieAppearance.update({ today: "2026-12-06", country: "DE", developer: true, locked: false });
      b.t.oeffneEinstellungen(); d.querySelector("#einst-tab-entwickler").click();
      const panel = d.querySelector("#entwickler-darstellung"); assert(panel && panel.textContent.includes("TEST"));
      const t = text => b.w.MagnolieI18n.gettext(text);
      assert(panel.textContent.includes(t("Visual test only; no connections or permissions are changed.")));
      assert.equal(panel.querySelector('[data-appearance-test="season"]').closest("label").firstChild.textContent, t("Seasonal background"));
      assert.equal(panel.querySelector('[data-appearance-test="holiday"] option[value="eggs"]').textContent, t("Easter eggs"));
      const before = JSON.stringify(b.t.daten()), saves = b.saves().length, messages = b.messages.length;
      function choose(key, value) {
        const input = panel.querySelector(`[data-appearance-test="${key}"]`); input.value = value; input.dispatchEvent(new b.w.Event("change", { bubbles: true }));
      }
      for (const value of ["none", "notes", "kde", "both"]) {
        choose("connected", value); assert.equal(panel.querySelector('[data-appearance-sample="tray"] svg').dataset.connection, value);
      }
      choose("mode", "camera"); assert(panel.querySelector('[data-appearance-shape="camera"]')); assert(!panel.querySelector('[data-appearance-shape="flower"]'));
      panel.querySelector('[data-appearance-test="sync"]').click(); assert(panel.querySelector('[data-appearance-shape="sync"]'));
      choose("mode", "phone"); assert.equal(panel.querySelector('[data-appearance-sample="tray"] svg').dataset.mode, "phone");
      choose("season", "crystals"); assert.equal(d.querySelector("#magnolie-saison").dataset.season, "crystals");
      assert.equal(d.querySelectorAll("#magnolie-saison > svg").length, 34);
      assert.equal(d.querySelectorAll("#magnolie-saison > svg[data-season-accent]").length, 6);
      for (const image of d.querySelectorAll("#magnolie-saison > svg")) assert(parseInt(image.style.width, 10) <= 37);
      choose("season", "stars"); assert.equal(d.querySelector("#magnolie-saison").dataset.season, "stars");
      assert.equal(d.querySelectorAll("#magnolie-saison > svg[data-season-accent]").length, 6);
      choose("holiday", "santa"); assert(d.querySelector('.wo-tag [data-appearance-watermark="santa"]'));
      const holiday = panel.querySelector('[data-appearance-test="holiday"]');
      const sample = panel.querySelector('[data-appearance-sample="watermark"]');
       for (const [motif, country, dateLabel = ""] of [
        ["unity-gate", "Germany"], ["neutrality-parliament", "Austria"], ["swiss-lantern", "Switzerland"],
        ["french-rosette", "France"], ["kings-crown", "Netherlands"],
        ["belgian-banner", "Belgium"], ["luxembourg-concert", "Luxembourg"],
        ["italian-ballot", "Italy"], ["polish-banner", "Poland"], ["liechtenstein-lights", "Liechtenstein"],
         ["czech-proclamation", "Czech Republic"], ["three-kings", "Spain", " · 01-06"],
         ["befana-stocking", "Italy", " · 01-06"], ["walpurgis-broom", "Saxony", " · 04-30"],
         ["halloween-pumpkin", "Germany", " · 10-31"], ["carnival-mask", "Germany", " · Faschingsdienstag"],
         ["carnival-streamers", "Germany", " · Rosenmontag / Aschermittwoch"],
         ["mother-rose", "Germany", " · Muttertag"], ["father-handcart", "Germany", " · Vatertag"],
         ["childrens-candies", "Germany", " · 06-01 / 09-20"], ["valentine-hearts", "Germany", " · 02-14"],
          ["pakjesavond-shoe", "Netherlands", " · 12-05"],
          ["may-lily-of-the-valley", "France", " · 05-01"],
         ["spanish-ribbon", "Spain"]
      ]) {
         assert.equal(holiday.querySelector(`option[value="${motif}"]`)?.textContent, t(country) + dateLabel);
        choose("holiday", motif);
        assert.equal(sample.querySelector("svg")?.dataset.appearanceWatermark, motif);
        assert(d.querySelector(`.wo-tag [data-appearance-watermark="${motif}"]`));
      }
      choose("holiday", "unknown");
      assert.equal(sample.querySelector("svg")?.dataset.appearanceWatermark, "spanish-ribbon");
      choose("date", "2026-12-06");
      choose("holiday", "auto");
      assert.deepEqual([...sample.querySelectorAll("[data-appearance-watermark]")].map(motif => motif.dataset.appearanceWatermark),
        ["advent", "boots"]);
      assert(d.querySelector("#magnolie-test-hinweis"));
      assert.equal(JSON.stringify(b.t.daten()), before); assert.equal(b.saves().length, saves); assert.equal(b.messages.length, messages,
        "Visual developer controls must never send native connection, sync, camera or permission commands");
      panel.querySelector("button").click(); assert.equal(d.querySelector("#magnolie-test-hinweis"), null);
      const nativeButton = panel.querySelector('[data-appearance-native="true"]'); assert(nativeButton);
      assert.equal(nativeButton.textContent, "TEST · " + t("OS tray icon (60 s)"));
      const nativeBefore = b.messages.length; nativeButton.click();
      assert.equal(b.messages.length, nativeBefore + 1);
      assert.equal(b.messages.at(-1).cmd, "tray_darstellung_test");
      assert.deepEqual(Object.keys(b.messages.at(-1)).sort(), ["cmd", "connection", "mode", "sync"]);
      assert.equal(JSON.stringify(b.t.daten()), before);
      b.w.App.trayDarstellungTestStand({ ok: false, active: false });
      assert.equal(panel.querySelector('[data-appearance-native-status]').textContent, "TEST · " + t("Saved developer mode is required."));
      nativeButton.click(); b.w.App.trayDarstellungTestStand({ ok: true, active: true });
      assert(d.body.hasAttribute("data-appearance-test"));
      b.w.App.trayDarstellungTestStand({ ok: true, active: false });
      assert.equal(d.body.hasAttribute("data-appearance-test"), false, "Native expiry must remove the TEST marker without changing real state");
      nativeButton.click(); b.w.App.trayDarstellungTestStand({ ok: true, active: true });
      panel.querySelector("button").click(); assert.equal(b.messages.at(-1).cmd, "tray_darstellung_test_ende");
      assert(d.querySelector('.wo-tag[data-appearance-date="2026-12-06"] [data-appearance-watermark="boots"]'));
      choose("season", "stars");
      nativeButton.click(); b.w.App.trayDarstellungTestStand({ ok: true, active: true });
      b.w.App.init({ gesperrt: true });
      assert.equal(b.messages.at(-1).cmd, "tray_darstellung_test_ende");
      b.w.App.trayDarstellungTestStand({ ok: true, active: true });
      assert.equal(d.querySelector("#magnolie-test-hinweis"), null); assert.equal(d.querySelector("#magnolie-saison"), null);
      choose("season", "crystals"); assert.equal(d.querySelector("#magnolie-saison"), null, "Detached developer controls cannot revive a locked preview");
      b.w.App.init({ daten: JSON.parse(before), neu: false });
      b.t.oeffneEinstellungen(); d.querySelector("#einst-tab-entwickler").click();
      const nextPanel = d.querySelector("#entwickler-darstellung");
      const seasonInput = nextPanel.querySelector('[data-appearance-test="season"]'); seasonInput.value = "stars"; seasonInput.dispatchEvent(new b.w.Event("change"));
      assert(d.body.hasAttribute("data-appearance-test"));
      const disable = [...d.querySelectorAll("#einst-seite-entwickler button")].find(button => button.textContent === b.w.MagnolieI18n.gettext("Disable developer mode"));
      assert(disable); disable.click();
      assert.equal(b.t.daten().einstellungen.allgemein.entwicklermodus, false);
      assert.equal(d.querySelector("#magnolie-test-hinweis"), null); assert.equal(d.body.hasAttribute("data-appearance-test"), false);
      console.log("Appearance UI PASS " + locale + " " + web + ": week watermark, developer icon/season selectors, size bound, no data/native effects, lock/disable reset.");
    } finally { b.close(); }
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
