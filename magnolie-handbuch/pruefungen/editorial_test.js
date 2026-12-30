"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { JSDOM } = require("jsdom");
const root = path.resolve(__dirname, "..");
const web = path.join(root, "web");
const languages = ["en", ...fs.readFileSync(path.join(root, "po/LINGUAS"), "utf8").trim().split(/\s+/)];
const dom = new JSDOM("<!doctype html><html><body></body></html>", { runScripts: "outside-only" });
const win = dom.window;
win.eval(fs.readFileSync(path.join(web, "i18n.js"), "utf8"));
let english;
for (const language of languages) {
  const source = fs.readFileSync(path.join(web, "i18n", language + ".js"), "utf8");
  win.eval(source);
  if (language === "en") english = JSON.parse(source.split(/, (.*)/s)[1].slice(0, -3)).messages;
}
for (const file of ["mobile-downloads.js", "inhalt.js", "platform.js"])
  win.eval(fs.readFileSync(path.join(web, file), "utf8"));
const page = id => win.HANDBUCH_SEITEN.find(item => item.id === id);
const protectedSource = ["support-with-a-coffee", "about-maik-walter"].map(id => ({
  id, title: page(id)._source.titel, body: page(id)._source.inhalt
}));
assert.equal(Object.keys(english).length, 5, "English override must remain limited to the two German pages");
for (const item of protectedSource) {
  assert.ok(english[item.title] && english[item.body]);
  const original = win.document.createElement("div"), translated = win.document.createElement("div");
  original.innerHTML = item.body; translated.innerHTML = english[item.body];
  const attributes = element => Array.from(element.querySelectorAll("img,a"), node =>
    [node.tagName, node.getAttribute("src"), node.getAttribute("href"), node.className]);
  assert.deepEqual(attributes(translated), attributes(original));
  for (const image of translated.querySelectorAll("img")) assert.ok(image.alt);
}
const pin = value => crypto.createHash("sha256").update(JSON.stringify(Object.entries(value))).digest("hex");
// Exact approved English wording; existing German and Ukrainian pins stay independent.
const englishPin = "66e5db776bd4ae0ae9c1340fc089957f44bcb951352adcfa4c57d0f66cb08ae4";
assert.equal(pin(english), englishPin);
const changed = { ...english, [protectedSource[0].body]: english[protectedSource[0].body] + " changed" };
assert.throws(() => assert.equal(pin(changed), englishPin));
for (const platform of ["linux", "windows", "macos", "tablet"]) {
  win.__MAGNOLIE_PLATFORM__ = platform;
  const pageIds = new Set(win.HANDBUCH_SEITEN.map(item => item.id));
  const englishLinks = new Map();
  const linkTemplate = win.document.createElement("template");
  const englishBoxRoles = new Map();
  for (const language of languages) {
    win.MagnolieI18n.setLocale(language);
    for (const { id, inhalt } of win.HANDBUCH_SEITEN) {
      const links = [];
      if (/<a(?=[\s/>])|data-page|\bhref\b/i.test(inhalt)) {
        linkTemplate.innerHTML = inhalt;
        for (const node of linkTemplate.content.querySelectorAll("a, [href], [data-page], [data-page-title]")) {
          const where = `${id}/${platform}/${language}: link ${links.length}`;
          const target = node.getAttribute("data-page");
          const title = node.getAttribute("data-page-title");
          const href = node.getAttribute("href");
          if (target !== null || title !== null)
            assert.ok(target?.trim() && pageIds.has(target), `${where}: invalid chapter`);
          if (title !== null) assert.ok(title === "true", `${where}: invalid title flag`);
          if (href !== null || node.localName === "a") {
            assert.ok(node.localName === "a" && /^https:\/\/[^\s/?#]\S*$/i.test(href), `${where}: invalid href`);
            try { new URL(href); } catch { assert.fail(`${where}: invalid URL`); }
          }
          links.push({ target, title, href });
        }
      }
      if (language === "en") englishLinks.set(id, links);
      else {
        const expected = englishLinks.get(id);
        for (let i = 0; i < Math.max(expected.length, links.length); i++) {
          const a = links[i], b = expected[i];
          assert.ok(a && b && a.target === b.target && a.title === b.title && a.href === b.href,
            `${id}/${platform}/${language}: link ${i} differs from English`);
        }
      }
    }
    assert.equal(win.document.documentElement.dir, language === "ar" ? "rtl" : "ltr");
    {
      // The A–Z strip sits beside the card, not beside the list of names.
      const byCard = {
        en: "Beside the contact card", de: "Neben der Karteikarte",
        ar: "بجوار بطاقة جهة الاتصال", be: "Побач з карткай кантакту",
        cs: "Vedle kontaktní karty", da: "Ved siden af kontaktkortet",
        es: "Junto a la ficha del contacto", fr: "À côté de la fiche du contact",
        hi: "संपर्क कार्ड के बगल में", hsb: "Pódla kontaktoweje karty",
        it: "Accanto alla scheda del contatto", ja: "連絡先カードの横には",
        nb: "Ved siden av kontaktkortet", nl: "Naast de contactkaart",
        pl: "Obok karty kontaktu", pt: "Ao lado do cartão do contacto",
        ru: "Рядом с карточкой контакта", tr: "Kişi kartının yanında",
        uk: "Поруч із карткою контакту", zh_CN: "联系人卡片旁"
      };
      const where = `${language}/${platform}: alphabetical index beside contact card`;
      const fragment = win.document.createElement("template");
      fragment.innerHTML = page("searching-and-using-the-alphabetical-index").inhalt;
      const first = fragment.content.querySelector("h3 + p");
      assert.ok(byCard[language] && first?.textContent.trim().startsWith(byCard[language]), where);
      assert.deepEqual(Array.from(first.querySelectorAll("b"), node => node.textContent), ["A", "Z", "#"], where);
      if (language === "ar") {
        fragment.innerHTML = page("creating-a-contact").inhalt;
        assert.ok(fragment.content.querySelector("p").textContent.includes("بطاقة جهة الاتصال وبجوارها الفهرس الأبجدي"), where);
        assert.ok(fragment.content.querySelector("figcaption").textContent.includes("اختر جهة اتصال من القائمة"), where);
        fragment.innerHTML = page("printing-and-duplicate-contacts").inhalt;
        assert.ok(fragment.content.querySelector("h3 + p").textContent.includes("بجوار كل اسم مربع اختيار"), where);
      }
    }
    if (language === "ar") {
      const week = win.document.createElement("template");
      week.innerHTML = page("the-week-view").inhalt;
      const image = week.content.querySelector('img[src$="02-woche.png"], img[src$="daily-ar-week.png"]');
      assert.equal(image?.closest("figure")?.querySelector("figcaption")?.textContent.trim(),
        "تعرض إحدى صفحتي الأسبوع الأيام من الاثنين إلى الأربعاء، وتعرض الأخرى الأيام من الخميس إلى الأحد.",
        `${language}/${platform}: week view caption groups Monday–Wednesday and Thursday–Sunday without naming sides`);
      const anniversaries = win.document.createElement("template");
      anniversaries.innerHTML = page("birthdays-and-special-occasions").inhalt;
      const explanation = anniversaries.content.querySelector("ol.schritte + p");
      const where = `${language}/${platform}: anniversary sorting explanation after the steps`;
      assert.ok(explanation?.textContent.trim().startsWith("تُرتب قائمة المناسبات السنوية بحسب"), `${where}: opening words`);
      assert.ok([...explanation.querySelectorAll("b, strong")].some(node => node.textContent.trim() === "التكرار التالي"),
        `${where}: next occurrence must be in bold`);
    }
    const notes = page("searching-organizing-and-adding-attachments");
    const dayView = notes.inhaltAnhang[win.MagnolieI18n.locale()];
    const paragraphs = win.document.createElement("template");
    paragraphs.innerHTML = dayView;
    const previewText = paragraphs.content.lastElementChild;
    const label = `${language}/${platform}: untitled note preview`;
    assert.ok(previewText?.matches("p") && /(?:^|\D)80(?:\D|$)/.test(previewText.textContent), label);
    assert.equal(paragraphs.content.querySelectorAll("p").length, 3, label);
    const previewParagraph = previewText.textContent;
    paragraphs.innerHTML = notes.inhalt;
    assert.equal([...paragraphs.content.querySelectorAll("p")]
      .filter(p => p.textContent === previewParagraph).length, 1, label);
    paragraphs.innerHTML = win.MagnolieI18n.gettext(notes.inhaltAnhang.en);
    assert.ok(paragraphs.content.lastElementChild?.textContent === previewParagraph, `${label} (catalog)`);
    if (language !== "en") assert.ok(!notes.inhaltAnhang.en.includes(previewParagraph), label);
    if (platform === "linux") {
      const online = win.document.createElement("template");
      online.innerHTML = page("synchronizing-with-online-accounts").inhalt;
      const headings = [...online.content.querySelectorAll("h3")]
        .filter(node => node.textContent.trim() === "TUXEDO/KDE");
      assert.equal(headings.length, 1, `${language}: KDE setup heading`);
      const steps = headings[0].nextElementSibling;
      assert.ok(steps?.matches("ol.schritte"), `${language}: KDE setup needs a numbered list`);
      assert.equal(steps.children.length, 3, `${language}: KDE setup needs three steps`);
      const catalog = win.document.createElement("template");
      catalog.innerHTML = win.MagnolieI18n.gettext(page("synchronizing-with-online-accounts").inhaltAnhang.en);
      const translated = [...catalog.content.querySelectorAll("h3")]
        .find(node => node.textContent.trim() === "TUXEDO/KDE")?.nextElementSibling;
      assert.equal(translated?.outerHTML, steps.outerHTML, `${language}: KDE catalog differs from displayed steps`);
      const terms = [["Google"], ["akonadi-server", "kdepim-runtime", "KOrganizer"],
        ["KAddressBook", "Google Groupware"]];
      for (const [i, step] of [...steps.children].entries()) {
        assert.ok(step.matches("li") && terms[i].every(term => step.textContent.includes(term)),
          `${language}: incomplete KDE setup step ${i + 1}`);
      }
    }
    {
      const card = page("creating-a-contact");
      const local = card.inhaltAnhang[win.MagnolieI18n.locale()];
      const section = win.document.createElement("template");
      section.innerHTML = local;
      const context = `${language}/${platform}: own profile on the contact card`;
      const heading = section.content.querySelectorAll("h3")[3];
      assert.ok(heading?.textContent.trim(), context);
      let item = heading;
      for (const labels of [["WhatsApp"], ["LibreOffice"], ["WhatsApp", "Threema"], [], ["MY CONTACTS", "COWORKERS"]]) {
        item = item.nextElementSibling;
        assert.ok(item?.matches("p") && item.textContent.trim(), context);
        for (const label of labels) assert.ok(item.textContent.includes(label), `${context}: missing ${label}`);
      }
      if (language !== "en") assert.notEqual(heading.textContent, "Own profile and phone metadata", context);
      assert.ok(card.inhalt.includes(local), `${context}: not displayed`);
      assert.ok(win.MagnolieI18n.gettext(card.inhaltAnhang.en) === local, `${context}: catalog`);
    }
    const sheets = page("the-tabs-along-the-edge");
    const tools = sheets.inhaltAnhang[win.MagnolieI18n.locale()];
    const drawing = win.document.createElement("template");
    drawing.innerHTML = tools;
    const blocks = [...drawing.content.children];
    const context = `${language}/${platform}: drawing tools`;
    assert.deepEqual(blocks.map(node => node.localName),
      ["h3", "p", "p", "p", "h3", "p", "p", "p", "p", "p", "p"], context);
    assert.ok(blocks.every(node => node.textContent.trim()), context);
    for (const format of ["PNG", "SVG", "JSON"]) assert.ok(blocks[9].textContent.includes(format), context);
    for (const format of ["JPG", "PDF"]) assert.ok(blocks[10].textContent.includes(format), context);
    assert.ok(sheets.inhalt.includes(tools), `${context} not displayed`);
    assert.ok(win.MagnolieI18n.gettext(sheets.inhaltAnhang.en) === tools, `${context} differs from catalog`);
    if (language !== "en") {
      const originalTools = win.document.createElement("template");
      originalTools.innerHTML = sheets.inhaltAnhang.en;
      assert.notEqual(blocks[4].textContent, originalTools.content.children[4].textContent, context);
    }
    // Compare the ordered warning/note boxes on these four translated pages.
    const boxRoles = html => {
      const body = win.document.createElement("div");
      body.innerHTML = html;
      return [...body.querySelectorAll("div.merke, div.achtung")].map(box => {
        assert.ok(box.textContent.trim(), `${language}/${platform}: empty handbook box`);
        assert.ok(!box.matches(".merke.achtung"), `${language}/${platform}: ambiguous handbook box`);
        return box.classList.contains("achtung") ? "achtung" : "merke";
      });
    };
    for (const [id, url] of [
      ["the-appimage", "https://appimage.github.io/Magnolie-Organizer"],
      ["first-run-assistant", "https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes"]
    ]) {
      const appendix = page(id).inhaltAnhang;
      const local = appendix[win.MagnolieI18n.locale()];
      const section = win.document.createElement("template");
      section.innerHTML = local;
      const anchors = section.content.querySelectorAll("a[href]");
      const context = `${language}/${platform}/${id}: put the link in the explanation`;
      assert.equal(anchors.length, 1, context);
      const anchor = anchors[0], paragraph = anchor.closest("p");
      assert.ok(anchor.getAttribute("href") === url && anchor.textContent.trim(), context);
      assert.ok(paragraph && anchor.textContent.trim() !== paragraph.textContent.trim(), context);
      assert.ok(page(id).inhalt.includes(local), context);
      assert.ok(win.MagnolieI18n.gettext(appendix.en) === local, `${context} (catalog)`);
    }
    for (const id of ["personal-conflicts-attachments", "android-share-into-notes",
      "android-personal-sync-controls", "android-tree-sharing-inbox"]) {
      const item = page(id), original = item._source.inhalt;
      const translated = win.MagnolieI18n.gettext(original);
      const expected = boxRoles(original);
      assert.ok(expected.length, `${id}: missing English handbook boxes`);
      if (language !== "en") assert.notEqual(translated, original, `${language}/${id}`);
      assert.deepEqual(boxRoles(translated), expected, `${language}/${platform}/${id}: handbook box roles`);
      // The visible page may also include localized appendices.
      if (language === "en") englishBoxRoles.set(id, boxRoles(item.inhalt));
      else assert.deepEqual(boxRoles(item.inhalt), englishBoxRoles.get(id),
        `${language}/${platform}/${id}: visible handbook box roles`);
    }
    const pairingGuide = win.document.createElement("template");
    const phonePairing = page("phone-pairing");
    pairingGuide.innerHTML = phonePairing.inhalt;
    const scope = [...pairingGuide.content.querySelectorAll("p")]
      .find(paragraph => paragraph.querySelector("b")?.textContent === "magnolie-phone/1");
    assert.equal(scope?.previousElementSibling?.tagName, "H3", `${language}/${platform}: phone permissions heading missing`);
    assert.equal(scope?.nextElementSibling?.tagName, "P", `${language}/${platform}: separate permissions paragraph missing`);
    assert.deepEqual([...scope.querySelectorAll("b")].map(label => label.textContent),
      ["magnolie-phone/1", "permission_missing", "no_hardware", "disabled", "os_restricted"]);
    assert.match(scope.textContent, /Magnolienbaum/);
    assert.match(scope.textContent, /KDE Connect/);
    if (language === "en") assert.match(scope.textContent, /a separate verified key for each Notes phone/);
    if (language === "de") assert.match(scope.textContent, /jedes .*gekoppelte Notes-Telefon einen eigenen geprüften Schlüssel/);
    if (language !== "en") assert.notEqual(scope.previousElementSibling.textContent, "Scope and permissions");
    pairingGuide.innerHTML = win.MagnolieI18n.gettext(phonePairing._source.inhalt);
    const pairingIntro = pairingGuide.content.firstElementChild;
    assert.equal(pairingIntro?.tagName, "P");
    assert.ok([...pairingIntro.querySelectorAll("b")].some(label => label.textContent === "magnolie-phone/1"));
    if (language === "en") assert.doesNotMatch(pairingIntro.textContent, /exactly one|remove the old one first/);
    if (language === "de") assert.doesNotMatch(pairingIntro.textContent, /genau ein(?:em)? .*Telefon/);
    const holidays = page("country-region-holiday-display");
    const watermarkSource = holidays.inhaltAnhang.en;
    const watermarkText = win.MagnolieI18n.gettext(watermarkSource);
    assert.ok(holidays.inhalt.endsWith(watermarkText), `${language}/${platform}: missing watermark section`);
    if (language !== "en") assert.notEqual(watermarkText, watermarkSource, `${language}: untranslated watermark section`);
    const motifs = win.document.createElement("div");
    motifs.innerHTML = watermarkText;
    const [watermarkRule, preview, examples] = motifs.querySelectorAll("p");
    assert.ok(watermarkRule?.textContent.includes("PDF") && preview && examples?.querySelector("strong")?.textContent.trim(),
      `${language}/${platform}: missing general watermark explanation or examples label`);
    assert.match(examples.nextElementSibling?.textContent ?? "", /Día de Reyes/,
      `${language}/${platform}: examples must follow their label`);
    if (language === "en") {
      assert.equal(examples.textContent, "Examples");
      assert.match(watermarkRule.textContent, /certain holidays and cultural occasions/);
      assert.match(watermarkRule.textContent, /explicitly selected calendar country, and where applicable the region/);
      assert.match(watermarkRule.textContent, /address, display language and downloaded holidays do not select a motif/);
    }
    const january = [...motifs.querySelectorAll("p")].find(paragraph => paragraph.textContent.includes("Día de Reyes"));
    assert.ok(january?.textContent.includes("Befana") && january.textContent.includes("6"),
      `${language}/${platform}: missing January 6 motifs`);
    const germanMotifs = [...motifs.querySelectorAll("p")].find(paragraph => paragraph.textContent.includes("Rosenmontag"));
    assert.ok(germanMotifs?.textContent.includes("Halloween") && germanMotifs.textContent.includes("Hexenbrennen") &&
      germanMotifs.textContent.includes("31") && germanMotifs.textContent.includes("30"),
      `${language}/${platform}: missing German cultural motifs`);
    const familyMotifs = [...motifs.querySelectorAll("p")].find(paragraph =>
      /(?:^|[^\d])14(?:[^\d]|$)/.test(paragraph.textContent) &&
      /(?:^|[^\d])20(?:[^\d]|$)/.test(paragraph.textContent));
    assert.ok(familyMotifs && /(?:^|[^\d])1(?:[^\d]|$)/.test(familyMotifs.textContent),
      `${language}/${platform}: missing family-day dates`);
    const pakjesavond = [...motifs.querySelectorAll("p")].find(paragraph => paragraph.textContent.includes("Pakjesavond"));
    assert.ok(pakjesavond?.textContent.includes("2000") &&
      /(?:^|\D)5(?:\D|$)/.test(pakjesavond.textContent) && /(?:^|\D)6(?:\D|$)/.test(pakjesavond.textContent),
      `${language}/${platform}: missing Pakjesavond boundary or unchanged December 6 guidance`);
    const allSaints = [...motifs.querySelectorAll("p")].find(paragraph => paragraph.textContent.includes("Wszystkich Świętych"));
    assert.ok(allSaints?.textContent.includes("1951") &&
      /(?:^|\D)1(?:\D|$)/.test(allSaints.textContent) && /(?:^|\D)2(?:\D|$)/.test(allSaints.textContent),
      `${language}/${platform}: missing Polish All Saints date boundary or unchanged November 2 guidance`);
    const muguet = [...motifs.querySelectorAll("p")].find(paragraph => paragraph.textContent.includes("muguet"));
    assert.ok(muguet?.textContent.includes("2002") && /(?:^|\D)1(?:\D|$)/.test(muguet.textContent),
      `${language}/${platform}: missing French lily-of-the-valley date or display boundary`);
    if (language === "en") {
      assert.match(muguet.textContent, /explicitly select France as the calendar country/);
      assert.match(muguet.textContent, /does not change public holidays/);
    }
    for (const [id, files] of [
      ["linux-diagnostic-reminder-logs", ["debug.log", "wecker.log"]],
      ["windows-diagnostic-logs", ["webview.log", "bridge.log", "telefon.log", "kde-connect-debug.log"]]
    ]) {
      const item = page(id), contents = win.document.createElement("div"), original = win.document.createElement("div");
      contents.innerHTML = item.inhalt; original.innerHTML = win.MagnolieI18n.gettext(item._source.inhalt);
      for (const name of files) assert.ok(contents.textContent.includes(name), `${language}/${id}: lost native log reference ${name}`);
      const route = element => [...element.querySelectorAll("span.knopfwort,b")].find(node => /[▸→]/.test(node.textContent));
      assert.ok(route(contents), `${language}/${id}: developer settings route missing`);
      assert.notEqual(route(contents).textContent, route(original)?.textContent, `${language}/${id}: retired notification log path retained`);
      assert.ok(item.inhaltAnhang && item.inhalt.includes("128"), `${language}/${id}: bounded Notes diagnostic guidance missing`);
    }
    for (const id of ["appointment-reminders", "settings-pages-overview", "troubleshooting"]) {
      assert.ok(page(id).inhaltAnhang && page(id).inhalt.includes("128"), `${language}/${id}: current developer guidance missing`);
    }
    const retired = win.document.createElement("div");
    retired.innerHTML = win.MagnolieI18n.gettext(page("troubleshooting")._source.inhalt);
    const current = win.document.createElement("div");
    current.innerHTML = page("troubleshooting").inhalt;
    assert.ok(!current.textContent.includes(retired.querySelectorAll("p")[3].textContent),
      `${language}: retired notification-page troubleshooting instructions retained`);
    const overview = win.document.createElement("div");
    overview.innerHTML = page("settings-pages-overview").inhalt;
    const description = page("settings-pages-overview").notificationDescription;
    assert.ok(overview.querySelectorAll("ul > li")[5].textContent.endsWith(description[win.MagnolieI18n.locale()]),
      `${language}: notification overview still attributes developer logging to reminders`);
    for (const key of ["Page {first} of {total}", "Pages {first} and {last} of {total}"]) {
      const value = win.MagnolieI18n.gettext(key);
      if (language !== "en") assert.notEqual(value, key, language);
      assert.deepEqual((value.match(/\{\w+\}/g) || []).sort(), key.match(/\{\w+\}/g).sort());
    }
    for (const id of ["first-run-assistant", "first-run-saved-intentions", "wiederherstellungspunkte-was",
      "android-notes-navigation", "android-notes-edit-save-delete", "android-tasks-reminders"]) {
      const item = page(id);
      assert.ok(item.inhalt);
      if (language !== "en") assert.notEqual(item.inhalt, item._source.inhalt, `${language}/${id}`);
    }
    const recoveryWarning = page("wiederherstellungspunkte-was").inhaltAnhang.en;
    const localizedRecoveryWarning = win.MagnolieI18n.gettext(recoveryWarning);
    assert.ok(page("wiederherstellungspunkte-was").inhalt.includes(localizedRecoveryWarning),
      `${language}/${platform}: complete restore warning missing from the actual chapter`);
    if (language !== "en") assert.notEqual(localizedRecoveryWarning, recoveryWarning,
      `${language}: complete restore warning is untranslated`);
    const recoveryNote = win.document.createElement("div");
    recoveryNote.innerHTML = localizedRecoveryWarning;
    assert.equal(recoveryNote.querySelectorAll("p.achtung > b").length, 1,
      `${language}: complete restore warning must remain visibly marked`);
    assert.ok(page("android-notes-navigation").inhaltAnhangErsetzt,
      "Current navigation must replace the historical five-tab instructions.");
    for (const id of ["android-notes-edit-save-delete", "android-tasks-reminders"]) {
      assert.ok(page(id).inhalt.includes("1.0.14") && page(id).inhalt.includes("1.0.13"));
    }
    for (const id of ["android-apk-transfer", "android-apk-install-update"]) {
      const item = page(id);
      assert.ok(item.inhalt.includes("Magnolie-Notes.apk"), `${language}/${platform}/${id}`);
      assert.ok(!/Magnolie-Notes-\d+\.\d+\.\d+\.apk|Magnolie-Notes-PRUEFSUMMEN/.test(item.inhalt),
        `${language}/${platform}/${id}: historical filename in current installation guidance`);
      if (language !== "en") assert.notEqual(item.inhalt, item._source.inhalt);
    }
    const transfer = page("android-apk-transfer").inhalt;
    {
      const appendix = page("android-apk-transfer").inhaltAnhang;
      const local = appendix[win.MagnolieI18n.locale()];
      const context = `${language}/${platform}: update channel explanation`;
      const rendered = win.document.createElement("template");
      rendered.innerHTML = transfer;
      const listings = rendered.content.querySelectorAll('a[href="https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes"]');
      assert.equal(listings.length, 1, context);
      const client = listings[0].closest("p")?.nextElementSibling;
      const channel = client?.nextElementSibling;
      assert.ok(client?.matches("p") && channel?.matches("p"), context);
      for (const token of ["F-Droid", "APK", "Android", "GitHub"])
        assert.ok(channel.textContent.includes(token), `${context}: missing ${token}`);
      if (language !== "en") assert.ok(!appendix.en.includes(channel.textContent), context);
      assert.ok(transfer.includes(local) && win.MagnolieI18n.gettext(appendix.en) === local, `${context}: catalog`);
    }
    assert.ok(transfer.includes("Magnolie-Notes-latest-PRUEFSUMMEN.sha256"), language);
    assert.ok(transfer.includes("sha256sum Magnolie-Notes.apk"), language);
    assert.ok(transfer.includes("Get-FileHash .\\Magnolie-Notes.apk -Algorithm SHA256"), language);
    assert.ok(!/\b1\.0\.13\b/.test(transfer), language);
    if (language === "en") {
      assert.equal(page("support-with-a-coffee").titel, "Support Magnolie with a coffee");
      assert.ok(page("support-with-a-coffee").inhalt.includes("No valid coffee allowance"));
      assert.ok(!page("support-with-a-coffee").inhalt.includes("Eine E-Mail-Adresse bleibt freiwillig"));
      assert.ok(!page("android-notes-edit-save-delete").inhalt.includes("system Back action does not save"));
      assert.ok(!page("wiederherstellungspunkte-was").inhalt.includes("Create snapshot now"));
    }
  }
}
const mobile = JSON.parse(fs.readFileSync(path.join(web, "mobile-downloads.json"), "utf8"));
assert.equal(mobile.notes.filename, "Magnolie-Notes.apk");
assert.ok(!("version" in mobile.notes));
assert.ok(mobile.notes.url.endsWith("/Magnolie-Notes.apk"));
for (const [language, id, forbidden] of [
  ["hi", "settings-tray-autostart", ["tray enabled", "Local desktop state", "visible window fallback"]],
  ["zh_CN", "android-import-results-limits", ["5,000 entries", "No readable notes were found in this file.", "The import failed."]],
  ["ja", "sms-adjusted-send", ["SMS text was adjusted:", "1 SMS parts"]],
  ["ja", "personal-deletions-trash", ["助成金", "プロポーザル"]]
]) {
  win.MagnolieI18n.setLocale(language);
  for (const text of forbidden) assert.ok(!page(id).inhalt.includes(text), `${language}/${id}: ${text}`);
}
dom.window.close();
console.log("EDITORIAL RUNTIME CHECKS PASSED (20 languages, four editions, exact English pin and negative probe)");
