"use strict";

// Refs #792. Real Chromium layout of the generated tablet projection, with a
// synthetic, in-memory native bridge. This is not Android/TalkBack/IME proof.
// First run tools/project-web.cjs. Requires Playwright and Chromium, as does the
// shared time-edit-browser test. Optional MAGNOLIE_PLAYWRIGHT/MAGNOLIE_CHROMIUM.
// Optional MAGNOLIE_TABLET_LAYOUT_OUTPUT saves measurements and screenshots.
// MAGNOLIE_TABLET_LAYOUT_CSS can supply the pre-fix stylesheet for regression
// reproduction without modifying the generated projection or canonical source.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require(process.env.MAGNOLIE_PLAYWRIGHT || "playwright");
const web = path.resolve(__dirname, "../app/build/generated/projection/assets/web");
const output = process.env.MAGNOLIE_TABLET_LAYOUT_OUTPUT;
const overrideCss = process.env.MAGNOLIE_TABLET_LAYOUT_CSS;
const cases = [
  { name: "landscape", width: 1280, height: 800, columns: true },
  { name: "large-portrait", width: 1200, height: 1600, columns: true },
  { name: "medium-landscape", width: 962, height: 600, columns: true, ribbon: true },
  { name: "portrait", width: 800, height: 1280 },
  { name: "compact-landscape", width: 800, height: 480 },
  { name: "split-screen", width: 600, height: 960 },
  { name: "narrow-split", width: 360, height: 740 },
  { name: "resized-keyboard-window", width: 1280, height: 360, columns: true },
  { name: "compact-keyboard-window", width: 640, height: 360 },
  { name: "rtl-split", width: 600, height: 960, rtl: true },
  { name: "enlarged-text", width: 600, height: 960, enlarged: true },
];
const failures = [];
const results = [];
let checks = 0;
function check(value, message) {
  checks++;
  if (!value) failures.push(message);
}

async function checkNoteTouch(page, context, prefix, viewport, keyboardLayout) {
  // Start a normal note with the title focused, then shrink the available
  // window as for an IME. This models layout only, not Android input dispatch.
  await page.setViewportSize({ width: viewport.width, height: Math.max(viewport.height, 800) });
  await page.locator('[data-fokus="register:notizen"]').tap();
  await page.getByRole("button", { name: /^(New page|Neue Seite)$/ }).tap();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox").pressSequentially("LayoutProbe");
  await dialog.getByRole("button", { name: /^(Create|Anlegen)$/ }).tap();
  await page.waitForFunction(() => document.activeElement.id === "notiz-titel");
  if (keyboardLayout) await page.evaluate(() => {
    window.layoutNoteEditor = document.getElementById("notiz-text");
    Tablet.setKeyboardVisible(true);
  });
  await page.setViewportSize(viewport);
  async function settle() {
    // A tap delivered while a fling is still moving the sheet only stops
    // scrolling. Wait for the actual editor rectangle to settle before tapping.
    await page.evaluate(() => new Promise((resolve, reject) => {
      const field = document.getElementById("notiz-text");
      let position = "", since = performance.now(), start = since;
      function frame(time) {
        const rect = field.getBoundingClientRect();
        const next = [innerHeight, rect.top, rect.bottom].join(",");
        if (position !== next) { position = next; since = time; }
        if (time - since > 250) resolve();
        else if (time - start > 4000) reject(new Error("Note sheet did not settle"));
        else requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    }));
  }
  await settle();
  if (keyboardLayout) check(await page.evaluate(() => {
    const frame = window.layoutNoteEditor.parentElement.getBoundingClientRect();
    return frame.width >= innerWidth * .85 && frame.height >= 64 && frame.bottom <= innerHeight + 1;
  }), prefix + "keyboard brings the writing sheet above the available viewport edge");
  const cdp = await context.newCDPSession(page);
  async function geometry() {
    return page.evaluate(() => {
      const field = document.getElementById("notiz-text");
      function visibleBox(node) {
        const rect = node.getBoundingClientRect();
        let top = Math.max(rect.top, 0), bottom = Math.min(rect.bottom, innerHeight);
        for (let p = node.parentElement; p; p = p.parentElement) {
          if (getComputedStyle(p).overflowY === "visible") continue;
          const box = p.getBoundingClientRect();
          top = Math.max(top, box.top);
          bottom = Math.min(bottom, box.bottom);
        }
        return { x: (rect.left + rect.right) / 2, top, bottom };
      }
      const box = visibleBox(field), y = (box.top + box.bottom) / 2;
      return { box, editor: visibleBox(field.closest(".notiz-editor")),
        hit: box.bottom - box.top >= 28 && field.contains(document.elementFromPoint(box.x, y)),
        frameHeight: field.parentElement.clientHeight };
    });
  }
  let state = await geometry();
  const initialFrameHeight = state.frameHeight;
  let swipes = 0;
  for (; !state.hit && swipes < 5; swipes++) {
    // Deliver an upward finger gesture over the editor, including any scroll
    // hand-off to the containing page. Never force focus or activate the body.
    const x = Math.round(state.editor.x);
    const from = Math.min(viewport.height - 12, state.editor.bottom - 4);
    const to = Math.max(80, from - 130);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y: from }] });
    for (let part = 1; part <= 6; part++) {
      await cdp.send("Input.dispatchTouchEvent", { type: "touchMove",
        touchPoints: [{ x, y: from + (to - from) * part / 6 }] });
      await page.waitForTimeout(24);
    }
    await page.waitForTimeout(120);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await settle();
    state = await geometry();
  }
  await cdp.detach();
  check(state.hit, prefix + "reachable note text after touch scrolling");
  if (!state.hit) return { ...state, initialFrameHeight, swipes };
  await page.touchscreen.tap(state.box.x, (state.box.top + state.box.bottom) / 2);
  const focused = await page.waitForFunction(() => document.activeElement.id === "notiz-text",
    null, { timeout: 1500 }).then(() => true, () => false);
  check(focused, prefix + "touch transfers input focus from note title to body");
  if (focused) {
    await page.keyboard.type("BodyProbe");
    await page.waitForFunction(() => window.readLayoutBook()?.notizen.some(note =>
      note.titel === "LayoutProbe" && note.text === "BodyProbe"));
    check(await page.locator("#notiz-titel").inputValue() === "LayoutProbe",
      prefix + "received body typing with unchanged title");
  }
  if (keyboardLayout) {
    await page.evaluate(() => Tablet.setKeyboardVisible(false));
    await page.waitForFunction(() => !document.body.classList.contains("tablet-keyboard-writing"));
    check(await page.evaluate(() => document.activeElement === window.layoutNoteEditor &&
      document.getElementById("seite-links").offsetWidth > 0),
    prefix + "keyboard dismissal restores the book and keeps the writing field focused");
  }
  return { ...state, focused, initialFrameHeight, swipes };
}

(async () => {
  assert.ok(fs.existsSync(path.join(web, "index.html")), "Generate the tablet projection first");
  if (output) fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ headless: true,
    executablePath: process.env.MAGNOLIE_CHROMIUM || undefined });
  try {
    for (const spec of cases) {
      const errors = [];
      const context = await browser.newContext({ viewport: { width: spec.width, height: spec.height },
        hasTouch: true, locale: "de-DE", reducedMotion: "reduce" });
      const page = await context.newPage();
      page.on("pageerror", error => errors.push(error.message));
      await page.route("**/*", route => {
        const url = new URL(route.request().url());
        if (url.origin !== "https://tablet-layout.test") return route.abort();
        const relative = decodeURIComponent(url.pathname).replace(/^\/+/, "");
        const file = path.resolve(web, relative || "index.html");
        if (!file.startsWith(web + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile())
          return route.fulfill({ status: 404, body: "Missing test asset" });
        const types = { ".html": "text/html", ".css": "text/css", ".js": "application/javascript",
          ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png",
          ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf" };
        return route.fulfill({ contentType: types[path.extname(file)] || "application/octet-stream",
          body: fs.readFileSync(relative === "tablet.css" && overrideCss ? overrideCss : file) });
      });
      await page.addInitScript(() => {
        const session = crypto.randomUUID();
        let revision = crypto.randomUUID();
        let disk = null;
        window.readLayoutBook = () => disk;
        window.TabletNative = { postMessage(text) {
          const request = JSON.parse(text);
          setTimeout(() => {
            const reply = (callback, payload) => window.Tablet.receive({ callback, payload });
            if (request.cmd === "bereit") reply("init", { daten: disk, session, revision });
            if (request.cmd === "tablet_loaded") reply("ready", { session, revision });
            if (request.cmd === "speichern") {
              disk = JSON.parse(request.text);
              const expectedRevision = revision;
              revision = crypto.randomUUID();
              reply("gespeichert", { id: request.id, ok: true, session, expectedRevision, revision });
            }
            if (request.cmd === "eds_status") reply("edsStatus", {
              requestId: request.requestId, verfuegbar: true, buchOk: true,
              permissions: { contacts: "not_granted", events: "not_granted" }, kalender: [], adressbuecher: [] });
            if (request.cmd === "baum_briefkasten_status") reply("baumBriefkastenStatus", {
              kontoArt: "nextcloud", davAktiv: false, briefkastenAktiv: false, url: "", benutzer: "",
              kennwortVorhanden: false, revision: "a".repeat(64), zustand: "disabled", fehler: "" });
          }, 0);
        } };
      });
      await page.goto("https://tablet-layout.test/index.html");
      await page.waitForFunction(() => !!window.OrganizerTest && document.querySelector("#buch.offen") &&
        document.querySelectorAll(".registerknopf").length > 0);
      await page.evaluate(async () => {
        await document.fonts.ready;
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      });
      if (spec.rtl) await page.evaluate(() => { document.documentElement.dir = "rtl"; });
      if (spec.enlarged) await page.evaluate(() => {
        // Synthetic font enlargement; do not claim this emulates Android's textZoom.
        for (const el of document.querySelectorAll("button,summary,input,select,label,h2,.registertext"))
          el.style.fontSize = (parseFloat(getComputedStyle(el).fontSize) * 2) + "px";
      });
      const layout = await page.evaluate(() => {
        const rect = element => {
          const r = element.getBoundingClientRect();
          return { x: r.x, y: r.y, width: r.width, height: r.height, right: r.right, bottom: r.bottom };
        };
        const visible = element => {
          const s = getComputedStyle(element), r = element.getBoundingClientRect();
          return s.display !== "none" && s.visibility !== "hidden" && r.width > 0 && r.height > 0;
        };
        return {
          left: rect(document.getElementById("seite-links")),
          right: rect(document.getElementById("seite-rechts")),
          ribbon: rect(document.getElementById("tablet-register-strip")),
          tabs: [...document.querySelectorAll(".registerknopf")].filter(visible).map(el => ({ ...rect(el),
            label: el.textContent.trim(), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth })),
          toolbar: [...document.querySelectorAll("#statusleiste button")]
            .filter(visible).map(el => ({ ...rect(el), id: el.id, label: el.textContent.trim() })),
          calendar: [...document.querySelectorAll("#ansicht-umschalter .u-knopf, .seiten-kopf .pfeil")]
            .filter(visible).map(rect),
          documentWidth: document.documentElement.scrollWidth,
        };
      });
      const prefix = spec.name + ": ";
      check(layout.documentWidth <= spec.width + 1, prefix + "no document horizontal overflow");
      check(layout.left.x >= 0 && layout.left.right <= spec.width + 1 && layout.right.x >= 0 &&
        layout.right.right <= spec.width + 1, prefix + "both pages fit the available width");
      if (spec.columns) {
        check(Math.abs(layout.left.y - layout.right.y) <= 1 && layout.right.x > layout.left.x,
          prefix + "wide window keeps two pages, regardless of orientation");
        check(layout.left.width >= 400 && layout.right.width >= 400, prefix + "usable two-page width");
      } else {
        check(layout.right.y >= layout.left.bottom, prefix + "compact window stacks both pages");
        check(layout.left.width >= spec.width - 64, prefix + "compact page uses available width");
      }
      if (spec.columns && !spec.ribbon) {
        check(layout.tabs.every(tab => tab.x >= -1 && tab.right <= spec.width + 1), prefix + "all side tabs stay inside window");
      } else {
        check(layout.ribbon.x >= -1 && layout.ribbon.right <= spec.width + 1 &&
          layout.tabs.every(tab => Math.abs(tab.y - layout.tabs[0].y) <= 1),
          prefix + "compact navigation fits in a single scrollable row");
        const allReachable = await page.evaluate(() => {
          const ribbon = document.getElementById("tablet-register-strip");
          const prv = ribbon.scrollLeft;
          const result = [...ribbon.querySelectorAll(".registerknopf")].every(tab => {
            tab.scrollIntoView({block:"nearest",inline:"nearest"});
            const box = ribbon.getBoundingClientRect(), r = tab.getBoundingClientRect();
            return r.left >= box.left - 1 && r.right <= box.right + 1;
          });
          ribbon.scrollLeft = prv;
          return result;
        });
        check(allReachable, prefix + "horizontal navigation can reveal each target");
      }
      if (spec.columns && !spec.ribbon) {
        check(layout.tabs.every(tab => tab.width >= 44 && tab.height >= 32), prefix + "side tabs stay readable and compact");
      } else {
        check(layout.tabs.every(tab => tab.width >= 48 && tab.height >= 48), prefix + "horizontal tabs stay touch-sized");
      }
      check(layout.toolbar.every(control => control.width >= 48 && control.height >= 48), prefix + "toolbar targets are at least 48 CSS pixels");
      if (!spec.enlarged) check(layout.calendar.length >= 5 &&
        layout.calendar.every(control => control.height < 48), prefix + "calendar navigation stays compact");

      // Exercise actual generated navigation and preserve a local note across
      // each reflow. No real Android storage or provider is involved.
      await page.evaluate(() => {
        const data = OrganizerTest.daten();
        data.notizen.push({ id: "layout-note", titel: "Layout integrity", text: "Unchanged local text",
          notizbuchId: data.notizbuecher[0].id, anhaenge: [] });
      });
      let tapped = true;
      try { await page.locator('[data-fokus="register:adressen"]').tap({ timeout: 2000 }); }
      catch (_) { tapped = false; }
      check(tapped && await page.locator('[data-fokus="register:adressen"]').getAttribute("aria-current") === "page",
        prefix + "real touch tap activates the contacts register");
      // Continue collecting independent measurements after a baseline failure.
      if (!tapped) await page.evaluate(() => OrganizerTest.wechsel("adressen"));
      await page.locator("#knopf-einstellungen").click();
      await page.waitForFunction(() => !document.getElementById("einstellungen-schleier").classList.contains("verborgen"));
      const settings = await page.evaluate(() => {
        const box = selector => {
          const r = document.querySelector(selector).getBoundingClientRect();
          return { x: r.x, y: r.y, width: r.width, height: r.height, right: r.right, bottom: r.bottom };
        };
        return { dialog: box("#einstellungen-blatt"), close: box("#einstellungen-zu"), content: box(".einst-seite"),
          tab: box(".einst-reiter .einst-reiter-knopf") };
      });
      check(settings.dialog.x >= 0 && settings.dialog.right <= spec.width + 1 && settings.dialog.y >= 0 &&
        settings.dialog.bottom <= spec.height + 1, prefix + "settings dialog fits resized window");
      check(settings.close.width >= 48 && settings.close.height >= 48 && settings.close.y >= 0 &&
        settings.close.bottom <= spec.height + 1, prefix + "settings close control remains reachable");
      check(settings.tab.width >= 48 && settings.tab.height >= 48, prefix + "settings tab stays touch-sized");
      check(settings.content.height >= 72, prefix + "settings content retains a usable scroll area");
      if (output) await page.screenshot({ path: path.join(output, spec.name + "-settings.png") });
      await page.locator("#einstellungen-zu").click();
      const integrity = await page.evaluate(() => OrganizerTest.daten().notizen.find(note => note.id === "layout-note")?.text);
      check(integrity === "Unchanged local text", prefix + "navigation/settings retain local content");
      check(errors.length === 0, prefix + "no JavaScript page errors: " + errors.join("; "));
      if (output) {
        await page.evaluate(() => { document.getElementById("schreibtisch").scrollTop = 0; });
        await page.screenshot({ path: path.join(output, spec.name + ".png") });
      }
      await page.setViewportSize({ width: spec.columns ? 600 : 1280, height: 800 });
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const resized = await page.evaluate(() => {
        const left = document.getElementById("seite-links").getBoundingClientRect();
        const right = document.getElementById("seite-rechts").getBoundingClientRect();
        return { stacked: right.y >= left.bottom, width: document.documentElement.scrollWidth,
          note: OrganizerTest.daten().notizen.find(note => note.id === "layout-note")?.text };
      });
      check(resized.stacked === !!spec.columns && resized.width <= (spec.columns ? 600 : 1280) + 1,
        prefix + "live resize changes page arrangement without horizontal document overflow");
      check(resized.note === "Unchanged local text", prefix + "live resize retains local content");
      const noteViewports = {
        landscape: 800, "compact-landscape": 390, portrait: 900,
        "resized-keyboard-window": 360, "compact-keyboard-window": 360, "narrow-split": 480,
      };
      const height = noteViewports[spec.name];
      const keyboardLayout = ["resized-keyboard-window", "compact-keyboard-window"].includes(spec.name);
      const note = height ? await checkNoteTouch(page, context, prefix, { width: spec.width, height }, keyboardLayout) : null;
      results.push({ ...spec, layout, settings, errors, note });
      await context.close();
    }
    const result = { browser: browser.version(), scope: "Chromium host layout with synthetic native bridge; no Android acceptance",
      checks, passed: checks - failures.length, failures, cases: results };
    if (output) fs.writeFileSync(path.join(output, "layout-results.json"), JSON.stringify(result, null, 2) + "\n");
    console.log(JSON.stringify({ browser: result.browser, cases: cases.length, checks, passed: result.passed, failures }, null, 2));
    assert.equal(failures.length, 0, failures.join("\n"));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
