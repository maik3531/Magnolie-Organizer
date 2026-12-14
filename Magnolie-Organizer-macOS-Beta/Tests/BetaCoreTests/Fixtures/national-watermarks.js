/* Test-only acceptance vectors from contracts/appearance-v1.md (Refs #853).
 * The same probe runs in the host DOM and in real WKWebView. It is never
 * included in the application projection. Expected dates are fixed fixtures,
 * not values calculated by the appearance implementation under test. */
window.MacNationalWatermarkProbe = async function (inspectGeometry = false) {
  const nationalDays = [
    ["DE", "2027-10-03", "unity-gate"], ["AT", "2027-10-26", "neutrality-parliament"],
    ["CH", "2027-08-01", "swiss-lantern"], ["FR", "2027-07-14", "french-rosette"],
    ["NL", "2025-04-26", "kings-crown"], ["BE", "2027-07-21", "belgian-banner"],
    ["LU", "2027-06-23", "luxembourg-concert"], ["IT", "2027-06-02", "italian-ballot"],
    ["PL", "2027-11-11", "polish-banner"], ["LI", "2027-08-15", "liechtenstein-lights"],
    ["CZ", "2027-10-28", "czech-proclamation"], ["ES", "2027-10-12", "spanish-ribbon"]
  ];
  const nationalBoundaries = [
    ["DE", "1989-10-03", null], ["DE", "1990-10-03", "unity-gate"],
    ["AT", "1964-10-26", null], ["AT", "1965-10-26", "neutrality-parliament"],
    ["CH", "1993-08-01", null], ["CH", "1994-08-01", "swiss-lantern"],
    ["FR", "1879-07-14", null], ["FR", "1880-07-14", "french-rosette"],
    ["BE", "1889-07-21", null], ["BE", "1890-07-21", "belgian-banner"],
    ["LU", "1963-06-23", null], ["LU", "1964-06-23", "luxembourg-concert"],
    ["LI", "1939-08-15", null], ["LI", "1940-08-15", "liechtenstein-lights"],
    ["CZ", "1992-10-28", null], ["CZ", "1993-10-28", "czech-proclamation"],
    ["ES", "1981-10-12", null], ["ES", "1982-10-12", "spanish-ribbon"],
    ["NL", "2013-04-27", null], ["NL", "2014-04-26", "kings-crown"],
    ["NL", "2014-04-27", null], ["NL", "2026-04-26", null], ["NL", "2026-04-27", "kings-crown"],
    ["IT", "1946-06-02", null], ["IT", "1947-06-02", "italian-ballot"], ["IT", "1948-06-02", "italian-ballot"],
    ["IT", "1976-06-02", "italian-ballot"], ["IT", "1977-06-02", null], ["IT", "1977-06-05", "italian-ballot"],
    ["IT", "1986-06-01", null], ["IT", "1986-06-02", "italian-ballot"], ["IT", "1987-06-07", "italian-ballot"],
    ["IT", "2000-06-02", null], ["IT", "2000-06-04", "italian-ballot"],
    ["IT", "2001-06-02", "italian-ballot"], ["IT", "2001-06-03", null],
    ["PL", "1936-11-11", null], ["PL", "1937-11-11", "polish-banner"], ["PL", "1938-11-11", "polish-banner"],
    ["PL", "1939-11-11", null], ["PL", "1988-11-11", null], ["PL", "1989-11-11", "polish-banner"]
  ];
  const festiveDays = [
    ["DE", "2026-12-24", "santa"], ["DE", "2026-12-25", "christmas-tree"],
    ["DE", "2026-12-26", "christmas-tree"], ["FR", "2026-12-26", null],
    ["", "2026-12-25", null], ["RU", "2026-12-24", null],
    ["RU", "2026-01-06", "santa"], ["RU", "2026-01-07", "christmas-tree"],
    ["DE", "2028-02-28", "carnival-streamers"], ["DE", "2028-02-29", "carnival-mask"],
    ["DE", "2028-03-01", "carnival-streamers"], ["FR", "2028-02-29", null],
    ["DE", "2040-02-14", "valentine-carnival"], ["DE", "2024-02-14", "valentine-carnival-streamers"],
    ["DE", "2026-11-22", "memorial-gravestone"], ["AT", "2026-11-22", null],
    ["DE", "2026-11-29", "advent"], ["", "2026-11-29", null],
    ["DE", "2026-04-30", "walpurgis-broom", "DE-SN"], ["DE", "2026-04-30", null, "DE-BE"]
  ];
  let assertions = 0, cases = 0, measuredCases = 0;
  const require = (condition, message) => {
    assertions++;
    if (!condition) throw new Error("National watermark: " + message);
  };
  const t = window.OrganizerTest;
  window.MacBeta.receive("init", {
    daten: { notizen: [{ id: "national-watermark-note", titel: "Synthetic unchanged note" }],
      termine: [{ id: "watermark-appointment", datum: "2026-12-25", zeit: "13:00",
        titel: "Synthetic unchanged appointment" }],
      feiertage: [{ id: "national-watermark-holiday", von: "2027-10-03", bis: "2027-10-03",
        country: "DE", art: "public-holiday", name: "Synthetic saved holiday",
        region: "", regions: [], nationwide: true }],
      einstellungen: { allgemein: { handbuchHinweisGezeigt: true },
        ort: { land: "", feiertage: false, ferien: false } } },
    neu: false, regional: { language: "de", timeZone: "UTC" }
  });
  window.MagnolieI18n.setLocale("de");
  require(document.documentElement.lang === "de", "all countries must use the same actual German UI");
  t.oeffneBuch();
  if (inspectGeometry) {
    // An SVG can have a bounding box underneath the closed book cover. Use
    // the actual opening action and wait for its normal transition/fallback.
    await new Promise((resolve, reject) => {
      const deadline = Date.now() + 2500;
      const opened = () => {
        if (document.getElementById("deckel").classList.contains("weg")) return resolve();
        if (Date.now() >= deadline) return reject(new Error("National watermark: book cover did not finish opening"));
        setTimeout(opened, 25);
      };
      opened();
    });
    require(document.getElementById("buch").classList.contains("offen"), "book is open for the rendering check");
  }
  t.baueEinstellungen();
  document.getElementById("einst-tab-ort").click();
  const savedHolidays = JSON.stringify(t.daten().feiertage);
  const savedNotes = JSON.stringify(t.daten().notizen);
  const savedAppointments = JSON.stringify(t.daten().termine);
  function choose(id, value) {
    const input = document.getElementById(id);
    require(!!input, id + " selector exists");
    input.value = value;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }
  async function check(country, date, expected, region = "") {
    choose("ort-land", country);
    if (region) choose("ort-region", region);
    t.zustand().kalender.tag = date;
    await t.wechsel("aufgaben");
    await t.wechsel("kalender");
    const cell = document.querySelector(`.wo-tag[data-appearance-date="${date}"]`);
    const label = `${country || "unselected"} ${date}`;
    require(!!cell, label + ": projected Week cell exists");
    const motifs = [...cell.querySelectorAll("[data-appearance-watermark]")];
    require(motifs.length === (expected ? 1 : 0), label + ": exact motif count");
    if (expected) {
      const svg = motifs[0], paths = [...svg.querySelectorAll("path")];
      require(svg.dataset.appearanceWatermark === expected, label + ": expected " + expected);
      require(svg.getAttribute("aria-hidden") === "true", label + ": decoration hidden from accessibility tree");
      require(svg.getAttribute("focusable") === "false", label + ": decoration cannot receive focus");
      require(paths.length > 0 && paths.every(part => part.getAttribute("d")?.trim()), label + ": nonempty SVG paths");
      if (inspectGeometry) {
        const box = svg.getBBox(), rect = svg.getBoundingClientRect(), cellRect = cell.getBoundingClientRect();
        const style = getComputedStyle(svg);
        require(box.width > 0 && box.height > 0 && rect.width > 0 && rect.height > 0,
          label + ": visible rendered geometry");
        require(style.display !== "none" && style.visibility === "visible" && Number(style.opacity) > 0,
          label + ": visible screen style");
        require(style.pointerEvents === "none", label + ": motif does not intercept input");
        require(rect.left >= cellRect.left - 1 && rect.right <= cellRect.right + 1 &&
          rect.top >= cellRect.top - 1 && rect.bottom <= cellRect.bottom + 1,
          label + ": watermark fits inside calendar cell");
        measuredCases++;
      }
    }
    require(document.documentElement.lang === "de", label + ": country selection does not change the UI language");
    cases++;
  }
  require(new Set(nationalDays.map(([country]) => country)).size === 12, "twelve countries covered");
  for (const [country, date, motif] of nationalDays) {
    await check(country, date, motif);
    for (const offset of [-1, 1]) {
      const neighbor = new Date(Date.parse(date + "T12:00:00Z") + offset * 86400000).toISOString().slice(0, 10);
      await check(country, neighbor, null);
    }
    await check(country === "FR" ? "DE" : "FR", date, null);
    await check("", date, null);
  }
  for (const vector of nationalBoundaries) await check(...vector);
  require(cases === 102, "complete 102-case acceptance matrix");
  const nationalCases = cases;
  for (const vector of festiveDays) await check(...vector);
  require(JSON.stringify(t.daten().feiertage) === savedHolidays, "saved holiday data unchanged");
  require(JSON.stringify(t.daten().notizen) === savedNotes, "saved note unchanged");
  require(JSON.stringify(t.daten().termine) === savedAppointments, "saved appointment unchanged");
  return { countries: nationalDays.length, cases: nationalCases, festiveCases: cases - nationalCases,
    assertions, measuredCases, geometry: inspectGeometry };
};
