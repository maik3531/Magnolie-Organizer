"use strict";

const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

const ROOT = path.resolve(__dirname, "..");
const WEB = process.env.MAGNOLIE_HANDBUCH_WEB || path.join(ROOT, "web");
const html = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
const runtime = fs.readFileSync(path.join(WEB, "handbuch.js"), "utf8");
const css = fs.readFileSync(path.join(WEB, "stil.css"), "utf8");

let capacity = 100;
let imageHeight = 20;

function height(element) {
  if (element.matches(".inhalt-liste")) return element.children.length * 25;
  if (element.matches("ol, ul")) {
    return Array.from(element.children).reduce((sum, child) => sum + height(child), 0);
  }
  if (element.matches("figure") && element.querySelector("img")) return imageHeight;
  return Number(element.dataset.height || (element.matches("li") ? 30 : 0));
}

function createBook() {
  const dom = new JSDOM(html, {
    url: "https://handbook.test/", pretendToBeVisual: true, runScripts: "outside-only"
  });
  const w = dom.window;
  const pages = [
    { id: "intro", kapitel: "Test", titel: "Intro", inhalt:
      "<p data-height='40'>A</p><p data-height='40'>B</p><p data-height='40'>C</p>" },
    { id: "contents", kapitel: "Test", titel: "Contents", platzhalter: "inhalt", inhalt: "" },
    { id: "contents-continued", kapitel: "Test", titel: "Contents continued",
      platzhalter: "inhalt", inhalt: "" },
    { id: "ordered", kapitel: "Test", titel: "Ordered", imInhalt: "haupt", inhalt:
      "<ol start='3'><li data-height='30'>Three</li><li data-height='30'>Four</li>" +
      "<li data-height='30'>Five</li><li data-height='30'>Six</li></ol>" },
    { id: "margins", kapitel: "Test", titel: "Margins", imInhalt: true, inhalt:
      "<p data-height='40'>First</p><p data-height='45' style='margin-bottom:20px'>Second</p>" },
    { id: "picture", kapitel: "Test", titel: "Picture", imInhalt: true, inhalt:
      "<p data-height='60'>Text</p><figure><img src='probe.png' alt='Probe'></figure>" },
    { id: "language", kapitel: "Test", titel: "Language", imInhalt: true, inhalt:
      "<p data-height='40'>One</p><p data-height='40'>Two</p>" },
    { id: "target", kapitel: "Test", titel: "Target", imInhalt: true, inhalt:
      "<p data-height='20'>Target <b data-page='ordered'></b></p>" },
    { id: "extra-1", titel: "Extra 1", imInhalt: true, inhalt: "<p data-height='20'>1</p>" },
    { id: "extra-2", titel: "Extra 2", imInhalt: true, inhalt: "<p data-height='20'>2</p>" },
    { id: "extra-3", titel: "Extra 3", imInhalt: true, inhalt: "<p data-height='20'>3</p>" },
    { id: "extra-4", titel: "Extra 4", imInhalt: true, inhalt: "<p data-height='20'>4</p>" },
    { id: "extra-5", titel: "Extra 5", imInhalt: true, inhalt: "<p data-height='20'>5</p>" },
    { id: "support-with-a-coffee", titel: "Coffee", inhalt:
      "<p data-height='80'>Protected A</p><p data-height='80'>Protected B</p>" }
  ];
  const sourceMarkup = pages.map((page) => page.inhalt);
  const imageLoaders = [];
  const Image = w.Image;
  w.Image = function () {
    const image = new Image();
    imageLoaders.push(image);
    return image;
  };
  let measurements = 0;
  w.HANDBUCH_SEITEN = pages;
  w.MagnolieI18n = {
    gettext: (text) => text,
    setLocale(locale) {
      const page = pages.find((item) => item.id === "language");
      page.inhalt = locale === "de"
        ? "<p data-height='40'>Eins</p><p data-height='40'>Zwei</p><p data-height='40'>Drei</p>"
        : "<p data-height='40'>One</p><p data-height='40'>Two</p>";
      w.document.dispatchEvent(new w.CustomEvent("magnolie-locale-changed"));
    }
  };

  Object.defineProperty(w.HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get() {
      if (!this.classList.contains("seiten-inhalt")) return 0;
      measurements += 1;
      return capacity;
    }
  });
  Object.defineProperty(w.HTMLElement.prototype, "scrollHeight", {
    configurable: true,
    get() {
      if (!this.classList.contains("seiten-inhalt")) return 0;
      return Array.from(this.children).reduce((sum, child) => sum + height(child), 0);
    }
  });
  w.HTMLElement.prototype.getBoundingClientRect = function () {
    if (this.classList.contains("seiten-inhalt")) {
      return { top: 0, bottom: capacity, height: capacity, left: 0, right: 500, width: 500 };
    }
    const parent = this.parentElement;
    const siblings = parent ? Array.from(parent.children) : [];
    const bottom = siblings.slice(0, siblings.indexOf(this) + 1)
      .reduce((sum, child) => sum + height(child), 0);
    return { top: bottom - height(this), bottom, height: height(this), left: 0, right: 500, width: 500 };
  };

  w.eval(runtime);
  if (!w.Handbuch) w.document.dispatchEvent(new w.Event("DOMContentLoaded"));
  return { dom, w, H: w.Handbuch, pages, sourceMarkup, imageLoaders,
    measurements: () => measurements };
}

function checkTranslatedFooter() {
  const dom = new JSDOM(html, { url: "https://handbook.test/", runScripts: "outside-only" });
  const w = dom.window;
  const id = "searching-and-using-the-alphabetical-index";
  const paragraphs = '<p data-height="100">Arbeitsamt（職業安定所）</p><p data-height="160">新しい連絡先</p>';
  w.HANDBUCH_SEITEN = [
    { id: "contents", titel: "Contents", platzhalter: "inhalt", inhalt: "" },
    ...Array.from({ length: 8 }, (_, i) => ({ id: `page-${i}`, titel: "A", inhalt: "<p>A</p>" })),
    { id, titel: "検索", imInhalt: true, inhalt: paragraphs }
  ];
  let locale = "hi";
  const labels = { hi: "Magnolie Organizer · हैंडबुक", ja: "Magnolie Organizer · ハンドブック" };
  w.MagnolieI18n = {
    gettext: key => key === "Magnolie Organizer · Handbook" ? labels[locale] : key,
    setLocale(value) {
      locale = value;
      w.document.dispatchEvent(new w.CustomEvent("magnolie-locale-changed"));
    }
  };
  // Model a narrow spread where the Japanese footer wraps with a two-digit page number.
  Object.defineProperties(w.HTMLElement.prototype, {
    clientHeight: { get() {
      if (!this.classList.contains("seiten-inhalt")) return 0;
      const footer = this.parentElement.querySelector(".seiten-fuss");
      return footer.textContent === labels.ja + "10" ? 295 : 310;
    } },
    // At 760 × 880 the two paragraphs need 9 + 100 + 11 + 160 + 11 + 8 = 299 px.
    scrollHeight: { get() {
      return 9 + Array.from(this.children).reduce((n, node) =>
        n + height(node) + (node.matches("p") ? 11 : 0), 0) + 8;
    } }
  });
  try {
    w.eval(runtime);
    if (!w.Handbuch) w.document.dispatchEvent(new w.Event("DOMContentLoaded"));
    const H = w.Handbuch;
    const parts = () => H.anzeige().filter(page => page.quellId === id);
    assert.strictEqual(parts().length, 1);
    H.blaettereZu(0);
    w.MagnolieI18n.setLocale("ja");
    assert.strictEqual(parts().length, 2, "measure with the translated footer and actual source number");
    assert.strictEqual(parts().map(page => page.inhalt).join(""), paragraphs);
    H.blaettereZuId(id);
    for (const body of w.document.querySelectorAll(".seiten-inhalt")) {
      assert.ok(body.scrollHeight <= body.clientHeight);
    }
    w.MagnolieI18n.setLocale("hi");
    assert.strictEqual(parts().length, 1, "the previous language must not reserve extra space");
  } finally { w.close(); }
}

function checkOversizedParagraph() {
  const dom = new JSDOM(html, { url: "https://handbook.test/", runScripts: "outside-only" });
  const w = dom.window, d = w.document;
  const id = "contact-details-and-anniversaries";
  const markup = '<p>В разделе <b>Дополнительные поля ▸ Экстренные контакты</b> ' +
    'добавьте имя человека. <a href="#target"><i>Связать существующий контакт</i></a> ' +
    'Сохранить A\u0301 и 👩‍💻. <b data-page="target"></b> Отмена не меняет контакты.</p>';
  const page = { id, titel: "Контактные данные", inhalt: markup };
  w.HANDBUCH_SEITEN = [
    { id: "contents", titel: "Contents", platzhalter: "inhalt", inhalt: "" },
    page, { id: "target", titel: "Target", inhalt: "<p>Target</p>" },
    { id: "in-closing", titel: "Protected", inhalt: markup }
  ];
  w.MagnolieI18n = { gettext: text => text };
  const original = d.createElement("div");
  original.innerHTML = markup;
  let capacity = 300, lines = 19;
  Object.defineProperties(w.HTMLElement.prototype, {
    clientHeight: { get() { return this.matches(".seiten-inhalt") ? capacity : 0; } },
    scrollHeight: { get() {
      if (!this.matches(".seiten-inhalt")) return 0;
      return 28 + 20 * Math.ceil(lines * this.textContent.length / (original.textContent.length + 1));
    } }
  });
  try {
    w.eval(runtime);
    if (!w.Handbuch) d.dispatchEvent(new w.Event("DOMContentLoaded"));
    const H = w.Handbuch, parts = () => H.anzeige().filter(p => p.quellId === id);
    const print = H.druckFassung();
    for (const [height, count] of [[300, 19], [324, 15], [300, 14], [180, 19]]) {
      capacity = height;
      lines = count;
      H.neuUmbrechen();
      assert.ok(parts().length > 1, `single paragraph: ${count * 20 + 28}/${height}`);
      const restored = parts().map(part => {
        const fragment = d.createElement("div");
        fragment.innerHTML = part.inhalt;
        assert.ok(fragment.textContent.trim());
        assert.ok(!/^\p{M}/u.test(fragment.textContent));
        H.blaettereZu(H.anzeige().indexOf(part));
        const body = d.querySelector(H.anzeige().indexOf(part) % 2 ? "#inhalt-links" : "#inhalt-rechts");
        assert.ok(body.scrollHeight <= body.clientHeight, part.inhalt);
        return fragment.firstElementChild.innerHTML;
      }).join("");
      assert.strictEqual(restored, original.firstElementChild.innerHTML);
      assert.strictEqual(page.inhalt, markup);
      assert.strictEqual(H.anzeige().find(p => p.quellId === "in-closing").inhalt, markup);
      assert.ok(H.suche("Связать").includes(id));
    }
    // Every fragment must survive a spread that combines parts or the whole paragraph.
    const rotate = (width, height) => {
      w.innerWidth = width;
      w.innerHeight = 800;
      capacity = height;
      H.neuUmbrechen();
    };
    rotate(500, 180);
    assert.ok(parts().length >= 3);
    for (const index of parts().keys()) {
      H.blaettereZu(H.anzeige().indexOf(parts()[index]));
      const expected = d.querySelector("#inhalt-rechts").cloneNode(true);
      for (const height of [300, 600, 300, 600]) {
        rotate(1000, height);
        assert.ok([...d.querySelectorAll(".seiten-inhalt")].some(body =>
          body.textContent.includes(expected.textContent.trim())),
          "the anchored passage must remain on the spread");
        rotate(500, 180);
        assert.strictEqual(d.querySelector("#inhalt-rechts").innerHTML, expected.innerHTML,
          "repeated rotation must not drift between fragments of the same paragraph");
      }
    }
    capacity = 600;
    H.neuUmbrechen();
    assert.strictEqual(parts().length, 1);
    assert.strictEqual(H.druckFassung(), print);
  } finally { w.close(); }
}

function checkUnusableGeometry() {
  const { window: w } = new JSDOM(html, { url: "https://handbook.test/", runScripts: "outside-only" });
  const d = w.document, box = d.querySelector("#inhalt-rechts");
  const markup = "<p>" + Array.from({ length: 64 }, (_, i) => `Lesestelle${i}`).join(" ") + "</p>";
  w.innerWidth = 500;
  w.innerHeight = 800;
  w.HANDBUCH_SEITEN = [
    { id: "contents", titel: "Contents", platzhalter: "inhalt", inhalt: "" },
    { id: "text", titel: "Text", inhalt: markup }
  ];
  w.MagnolieI18n = { gettext: text => text };
  const frames = [];
  w.requestAnimationFrame = callback => frames.push(callback);
  box.style.cssText = "padding:9px 6px 8px 2px;line-height:20px";
  let width = 8, height = 17, reads = 0;
  const textHeight = () => 20 * Math.ceil(box.textContent.trim().split(/\s+/).length / 4);
  w.HTMLElement.prototype.getBoundingClientRect = function () {
    if (this === box) return { top: 0, bottom: height, height, width };
    return { top: 9, bottom: 9 + textHeight(), height: textHeight(), width: width - 8 };
  };
  Object.defineProperties(box, {
    clientWidth: { get: () => width },
    clientHeight: { get: () => height },
    scrollHeight: { get() {
      reads++;
      return 28 + textHeight();
    } }
  });
  try {
    w.eval(runtime);
    if (!w.Handbuch) d.dispatchEvent(new w.Event("DOMContentLoaded"));
    const H = w.Handbuch, parts = () => H.anzeige().filter(p => p.quellId === "text");
    const resize = (x, y) => {
      width = x;
      height = y;
      w.dispatchEvent(new w.Event("resize"));
      frames.shift()();
      frames.shift()();
    };
    assert.strictEqual(parts().length, 1, "padding alone must not trigger recursive splitting");
    const print = H.druckFassung();
    for (const [x, y] of [[273, 17], [8, 300], [273, 25]]) {
      resize(x, y);
      assert.deepStrictEqual(Array.from(parts(), p => p.inhalt), [markup]);
    }
    assert.strictEqual(reads, 0, "skip overflow probes until a line of text can be measured");
    resize(273, 300);
    assert.ok(reads > 0);
    assert.strictEqual(parts().length, 2, "a real narrow viewport must still split overflowing text");
    assert.strictEqual(parts().map(p => p.inhalt).join("").replace("</p><p>", ""), markup);
    H.blaettereZu(H.anzeige().indexOf(parts()[1]));
    const anchor = parts()[1].inhalt;
    resize(8, 17);
    resize(273, 300);
    assert.strictEqual(box.innerHTML, anchor, "a hidden interval must preserve the reading anchor");
    assert.strictEqual(H.druckFassung(), print);
  } finally { w.close(); }
}

async function run() {
  checkUnusableGeometry();
  checkTranslatedFooter();
  checkOversizedParagraph();
  assert.match(css, /\.seiten-inhalt\s*\{[^}]*overflow:\s*hidden/s);
  assert.ok(!css.includes("scroll-ausnahme"), "no handbook page may enable an inner scrollbar");
  assert.ok(!/\.seiten-inhalt\s*\{[^}]*overflow-y:\s*auto/s.test(css));

  const { dom, w, H, pages, sourceMarkup, imageLoaders, measurements } = createBook();
  const shown = () => H.anzeige();
  const parts = (id) => shown().filter((page) => page.quellId === id);

  const initialMeasurements = measurements();
  H.neuUmbrechen();
  assert.strictEqual(measurements() - initialMeasurements, initialMeasurements,
    "initial pagination must perform exactly one full display build");
  const beforeOpen = measurements();
  w.document.querySelector("#deckel").click();
  assert.strictEqual(measurements(), beforeOpen,
    "opening an already paginated handbook must not paginate again");
  assert.ok(w.document.querySelector("#buch").classList.contains("offen"),
    "the optimized handbook opening must still open the book");
  const arrow = (key, target = w.document.body) => {
    const event = new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const startSpread = H.bogen();
  assert.strictEqual(arrow("ArrowRight"), true);
  assert.strictEqual(H.bogen(), startSpread + 1);
  const search = w.document.querySelector("#handbuch-suchfeld");
  assert.strictEqual(arrow("ArrowLeft", search), false, "search retains its caret keys");
  assert.strictEqual(H.bogen(), startSpread + 1);
  assert.strictEqual(arrow("ArrowLeft"), true);
  assert.strictEqual(H.bogen(), startSpread);

  assert.strictEqual(parts("intro").length, 2, "blocks must break at measured height");
  assert.strictEqual(parts("ordered").length, 2, "lists must break between list items");
  assert.strictEqual(new JSDOM(parts("ordered")[1].inhalt).window.document.querySelector("ol").start, 6,
    "continued ordered lists need the correct start value");
  assert.strictEqual(parts("margins").length, 2, "the last block margin must count towards height");
  assert.ok(shown().filter((page) => page.istVerzeichnis).length >= 3,
    "the table of contents must grow beyond its two source placeholders");
  assert.deepStrictEqual(pages.map((page) => page.inhalt), sourceMarkup,
    "pagination must not mutate translated source pages");

  H.blaettereZuId("target");
  const targetPage = pages.findIndex((page) => page.id === "ordered") + 1;
  assert.strictEqual(w.document.querySelector("[data-page='ordered']").textContent, String(targetPage));

  const pictureDialog = w.document.querySelector("#handbuch-bild");
  pictureDialog.showModal = () => { pictureDialog.open = true; };
  H.blaettereZuId("picture");
  const picture = w.document.querySelector("#seiten img[src='probe.png']");
  const pictureSpread = H.bogen();
  assert.strictEqual(picture.getAttribute("aria-label"), "Probe");
  assert.strictEqual(arrow("Enter", picture), true);
  assert.ok(pictureDialog.open);
  assert.strictEqual(pictureDialog.querySelector("img").src, picture.src);
  assert.strictEqual(arrow("ArrowRight", pictureDialog), false);
  assert.strictEqual(H.bogen(), pictureSpread, "keys in the picture dialog must not turn pages");
  pictureDialog.open = false;
  imageHeight = 60;
  imageLoaders.find((image) => image.src.endsWith("/probe.png")).dispatchEvent(new w.Event("load"));
  await new Promise((resolve) => w.requestAnimationFrame(() => w.requestAnimationFrame(resolve)));
  assert.strictEqual(parts("picture").length, 2, "image dimensions loaded later must repaginate");

  w.MagnolieI18n.setLocale("de");
  assert.strictEqual(parts("language").length, 2, "a locale change must measure translated markup again");

  H.blaettereZuId("support-with-a-coffee");
  assert.strictEqual(parts("support-with-a-coffee").length, 2,
    "the protected coffee text must use two pages without changing its source");
  assert.ok(!w.document.querySelector(".seiten-inhalt.scroll-ausnahme"),
    "the coffee pages must not use an inner scrollbar");

  if (shown().length % 2) {
    pages.push({ id: "end-parity", titel: "End parity", inhalt: "<p data-height='20'>End</p>" });
    H.neuUmbrechen();
  }
  const finalSource = shown()[shown().length - 1].quellId;
  H.blaettereZu(shown().length - 1);
  H.neuUmbrechen();
  const visibleSources = () => [H.bogen() * 2 - 1, H.bogen() * 2]
    .map((index) => shown()[index] && shown()[index].quellId).filter(Boolean);
  assert.ok(visibleSources().includes(finalSource),
    "repagination on a final left page must not jump to the first page");
  w.document.body.dispatchEvent(new w.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
  assert.ok(visibleSources().includes(finalSource),
    "the right arrow at the end must keep the final page visible");

  const beforeResize = shown().length;
  capacity = 60;
  const rahmen = [];
  w.requestAnimationFrame = (funktion) => rahmen.push(funktion);
  w.dispatchEvent(new w.Event("resize"));
  assert.strictEqual(rahmen.length, 1, "resize must schedule the paint frame");
  assert.ok(w.document.querySelector("#buch").classList.contains("groessenwechsel"),
    "resize must hide the stale pagination");
  rahmen.shift()();
  assert.strictEqual(shown().length, beforeResize,
    "resize must let the scaled book paint before repagination");
  assert.strictEqual(rahmen.length, 1, "repagination must follow in a separate frame");
  rahmen.shift()();
  assert.ok(shown().length > beforeResize, "resize must schedule a fresh measurement");
  assert.ok(!w.document.querySelector("#buch").classList.contains("groessenwechsel"),
    "resize must reveal the repaginated handbook");

  const rightPage = () => w.document.querySelector("#inhalt-rechts").textContent;
  const previous = w.document.querySelector("#ecke-links");
  const next = w.document.querySelector("#ecke-rechts");
  capacity = 100;
  w.innerWidth = 500;
  w.innerHeight = 800;
  H.neuUmbrechen();
  H.blaettereZuId("intro");
  assert.ok(w.document.querySelector("#buch").classList.contains("einzelseite"));
  assert.strictEqual(rightPage(), "AB");
  assert.ok(previous.disabled && !next.disabled);
  assert.strictEqual(next.getAttribute("aria-label"), "Next page");
  next.click();
  assert.strictEqual(rightPage(), "C", "portrait must turn one display page at a time");
  previous.click();
  assert.strictEqual(rightPage(), "AB");
  assert.strictEqual(arrow("ArrowRight"), true);
  assert.strictEqual(rightPage(), "C");

  capacity = 130;
  w.innerWidth = 1000;
  H.neuUmbrechen();
  assert.ok(!w.document.querySelector("#buch").classList.contains("einzelseite"));
  assert.strictEqual(rightPage(), "ABC");
  assert.strictEqual(next.getAttribute("aria-label"), "Forward one spread");
  capacity = 100;
  w.innerWidth = 500;
  H.neuUmbrechen();
  assert.strictEqual(rightPage(), "C", "rotating twice must retain the reading passage");

  H.blaettereZuId("target");
  w.document.querySelector("#inhalt-rechts [data-page='ordered']").click();
  assert.match(rightPage(), /Three/);
  assert.ok(!rightPage().includes("Six"), "a reference opens the first display page of its source");
  arrow("End");
  assert.ok(rightPage() && next.disabled && !previous.disabled);
  assert.strictEqual(arrow("ArrowRight"), true);
  assert.ok(rightPage() && next.disabled, "the last portrait page must remain visible");

  const contents = shown().filter((page) => page.istVerzeichnis);
  assert.ok(contents.length > 2);
  H.blaettereZu(shown().indexOf(contents.at(-1)));
  const lastContents = rightPage();
  capacity = 140;
  w.innerWidth = 1000;
  H.neuUmbrechen();
  capacity = 100;
  w.innerWidth = 500;
  H.neuUmbrechen();
  assert.strictEqual(rightPage(), lastContents, "rotating twice must retain a continuation of the contents");

  dom.window.close();
  console.log("HANDBOOK DYNAMIC PAGINATION PASSED");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
