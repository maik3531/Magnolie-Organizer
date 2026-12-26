// Shared contact policy. Source parity is checked by tests/place-contact.cjs.
function ortsKontaktziel(wert, art) {
  if (typeof wert !== "string" || !wert || wert.length > 500 || /[^\x21-\x7e]/.test(wert)) return "";
  const mail = art === "email";
  const teile = mail ? /^([a-z0-9_+-]+(?:\.[a-z0-9_+-]+)*)@([a-z0-9.-]+)$/i.exec(wert)
    : /^https:\/\/([a-z0-9.-]+)((?:\/[a-z0-9_~.-]+)*\/?)$/i.exec(wert);
  if (!teile) return "";
  const host = teile[mail ? 2 : 1].toLowerCase();
  const labels = host.split(".");
  if (host.length > 253 || labels.length < 2 || !/^[a-z]{2,63}$/.test(labels.at(-1)) ||
      labels.some(s => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s) || s.startsWith("xn--")) ||
      /(?:^|\.)(?:localhost|localdomain|local|lan|home|internal|intranet|corp|private|test|invalid|example|onion|arpa|alt|fritz\.box|localtest\.me|lvh\.me|nip\.io|sslip\.io|xip\.io)$/.test(host) ||
      /(?:^|[.-])\d{1,3}(?:[.-]\d{1,3}){3}(?:[.-]|$)/.test(host)) return "";
  if (mail) return wert.length <= 254 && teile[1].length <= 64 && /^[a-z0-9]/i.test(wert) ? teile[1] + "@" + host : "";
  if (teile[2].split("/").some(s => s === "." || s === "..")) return "";
  return "https://" + host + teile[2];
}

function ortsAmtsziel(name, kategorie) {
  if (["arbeitsagentur", "jobcenter", "arbeit_soziales", "einwohnermeldeamt", "sozialamt",
    "buergerbuero", "rathaus"].includes(kategorie)) return true;
  const text = (name || "").normalize("NFKC").toLowerCase().replace(/ü/g, "ue").replace(/ö/g, "oe").replace(/ä/g, "ae")
    .replace(/[^\p{L}\d]+/gu, " ");
  return /(?:^| )(?:\p{L}*(?:amt|aemter|behoerden?|ministerium|verwaltung|gericht)|(?:bundes)?agentur fuer arbeit|arbeitsagentur|job ?center|buerger ?(?:buero|service)|rathaus|landkreis|stadt|gemeinde|polizei|city hall|town hall|government)(?: |$)/u.test(text);
}

// Bundle with the local resolver and a trusted, bounded reader. No ambient I/O.
function portPlaceProvider({ resolve, standardOrt = "", blocks, readBlock, openRegion, limits = {} }) {
  function fail(code) {
    throw Object.assign(new Error(code), { code });
  }
  const record = v => v !== null && typeof v === "object" && !Array.isArray(v);
  const text = (v, max) => typeof v === "string" && v.length <= max &&
    !/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\uFFFD]/u.test(v) ? v.normalize("NFC").trim().replace(/\s+/gu, " ") : "";
  const key = s => s.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe")
    .replace(/ü/g, "ue").replace(/ß/g, "ss").replace(/[^\p{L}\p{M}\d]+/gu, " ").trim();
  const valid = (lat, lon) => Number.isFinite(lat) && Number.isFinite(lon) &&
    Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
  const positive = n => Number.isSafeInteger(n) && n > 0;
  if (typeof resolve !== "function" || !record(limits) || (openRegion !== undefined &&
      (typeof openRegion !== "function" || blocks !== undefined || readBlock !== undefined))) fail("INDEX");
  const budget = { blocks: 160, rows: 4000000, bytes: 192 * 1024 * 1024, keys: 16384 };
  for (const [k, v] of Object.entries(limits)) {
    if (!Object.hasOwn(budget, k) || !positive(v) || v > budget[k]) fail("LIMIT");
    budget[k] = v;
  }
  function region({ blocks, readBlock }) {
    if (typeof readBlock !== "function" || !Array.isArray(blocks) || !blocks.length || blocks.length > 50000) fail("INDEX");
    const ids = new Set(), index = [];
    for (const block of blocks) {
      if (!record(block) || !Array.isArray(block.bbox) || block.bbox.length !== 4) fail("INDEX");
      const { id, rows, bytes, bbox: [w, s, e, n] } = block;
      if (!id || text(id, 160) !== id || ids.has(id) || !positive(rows) || !positive(bytes) ||
          !valid(s, w) || !valid(n, e) || w > e || s > n) fail("INDEX");
      ids.add(id);
      index.push({ id, rows, bytes, w, s, e, n, order: index.length });
    }
    return { index, readBlock };
  }
  const fixed = openRegion ? null : region({ blocks, readBlock });
  function locality(place) {
    const result = resolve(place, "");
    if (result?.status === "ok" && valid(result.lat, result.lon))
      return { lat: result.lat, lon: result.lon };
    if (result?.status === "ambiguous") fail("AMBIGUOUS_PLACE");
    fail("INVALID_PLACE");
  }
  let home = null;
  if (text(standardOrt, 200)) {
    try { home = locality(standardOrt); }
    catch (error) {
      if (!["AMBIGUOUS_PLACE", "INVALID_PLACE"].includes(error.code)) throw error;
    }
  }

  const rad = Math.PI / 180, earth = 6371000;
  function distance(a, lat, lon) {
    const h = Math.sin((lat - a.lat) * rad / 2) ** 2 + Math.cos(a.lat * rad) *
      Math.cos(lat * rad) * Math.sin((lon - a.lon) * rad / 2) ** 2;
    return 2 * earth * Math.asin(Math.sqrt(Math.min(1, h)));
  }
  // Maximise the spherical dot product at the closest longitude. Latitude
  // can have an interior optimum; the four corners alone are not a bound.
  function minimum({ w, s, e, n }, { lat, lon }) {
    const gap = Math.min(...[lon, lon - 360, lon + 360].map(x => Math.max(w - x, 0, x - e)));
    const a = Math.sin(lat * rad), b = Math.cos(lat * rad) * Math.cos(gap * rad);
    const dot = t => a * Math.sin(t) + b * Math.cos(t);
    const peak = Math.atan2(a, b);
    const best = Math.max(dot(s * rad), dot(n * rad), peak >= s * rad && peak <= n * rad ? dot(peak) : -1);
    return Math.max(0, earth * Math.acos(Math.max(-1, Math.min(1, best))) - 1);
  }

  // The head is a category alias only. Never reinterpret the remaining words as a place.
  const vet = /^(?:veterinarian|veterinary_care|animal_hospital)$/;
  const dental = /^(?:dental_clinic|general_dentistry|dentist)$/;
  const family = /^(?:family_practice|general_practitioner|family_medicine)$/;
  const rules = {
    tierarzt: [/^tier(?:arzt(?:praxis)?|aerzt(?:e|in|innen))/, k => vet.test(k)],
    zahnarzt: [/^(?:zahn(?:arzt(?:praxis)?|aerzt(?:e|in|innen))|dentist(?:in)?)/, k => dental.test(k)],
    augenarzt: [/^augen(?:arzt(?:praxis)?|aerzt(?:e|in|innen))/, k => k === "ophthalmology"],
    hautarzt: [/^(?:haut(?:arzt(?:praxis)?|aerzt(?:e|in|innen))|dermatolog(?:e|en|in|innen))/, k => k === "dermatology"],
    hausarzt: [/^(?:haus(?:arzt(?:praxis)?|aerzt(?:e|in|innen))|allgemeinmediziner(?:in)?)/, k => family.test(k)],
    arzt: [/^(?:arzt(?:praxis)?|aerzt(?:e|in|innen)|doktor|praxis)/, k => family.test(k) ||
      /^(?:doctors_office|ophthalmology|dermatology|pediatric_clinic|cardiology|neurology|gynecology|urology|orthopedics|internal_medicine)$/.test(k)],
    apotheke: [/^apotheken?/, k => k === "pharmacy"],
    baeckerei: [/^baecker(?:ei(?:en)?|in(?:nen)?)?/, k => k === "bakery"],
    museum: [/^muse(?:um|en)/, k => /(?:^|_)museum$/.test(k)],
    bahnhof: [/^bahnho(?:f|efe)/, k => /^(?:train_station|railway_station|railroad_station)$/.test(k)],
    freitext: [null, () => true]
  };
  const publicTaxonomy = /^(?:government_office|community_and_government|government_building|city_hall|town_hall|public_services)$/;
  const offices = {
    arbeitsagentur: /(?:arbeitsamt|arbeitsagentur|(?:bundes)?agentur fuer arbeit)/,
    jobcenter: /job ?center/, arbeit_soziales: /amt fuer arbeit und soziales/,
    einwohnermeldeamt: /einwohnermelde(?:amt|aemter)/, sozialamt: /sozialamt/,
    buergerbuero: /buerger(?:buero|amt|service)/, rathaus: /rathaus/
  };
  for (const [category, pattern] of Object.entries(offices)) {
    const head = new RegExp("^" + pattern.source);
    const official = new RegExp(head.source + "(?: |$)");
    rules[category] = [head, (k, name) => official.test(name) &&
      (!k || publicTaxonomy.test(k) ||
       (k === "employment_agency" && ["arbeitsagentur", "jobcenter"].includes(category)))];
  }
  function matcher(query) {
    const category = query.kategorie, phrase = key(text(query.suchbegriff, 300));
    if (!phrase || typeof category !== "string" || !Object.hasOwn(rules, category)) fail("QUERY");
    const [head, accepts] = rules[category];
    // Match the boundary inside the regex so shorter alternatives can backtrack.
    const rest = head ? phrase.replace(new RegExp(head.source + "(?: |$)"), "") : phrase;
    const words = rest ? rest.split(" ") : [];
    const human = ["arzt", "hausarzt", "augenarzt", "hautarzt", "zahnarzt"].includes(category);
    return (taxonomy, name) => {
      if (!accepts(taxonomy, name)) return false;
      if (human &&
          /(?:^| )(?:tierarzt|tieraerzt|tierklinik|veterinaer|kleintier|pferdeklinik)/.test(name)) return false;
      if ((category === "arzt" || category === "hausarzt") && /(?:^| )(?:zahnarzt|zahnaerzt)/.test(name)) return false;
      if (!words.length) return true;
      const tokens = name.split(" ");
      return words.every(word => tokens.includes(word));
    };
  }

  function details(row, result, publicOffice) {
    // Overture addresses describe the POI. Do not infer a delivery address.
    const addresses = new Map();
    if (Array.isArray(row.addresses) && row.addresses.length <= 16) {
      for (const item of row.addresses) {
        if (!record(item) || item.country !== "DE") continue;
        const address = {};
        const street = text(item.freeform, 160), city = text(item.locality, 100), code = text(item.postcode, 5);
        if (street) address.strasse = street;
        if (city) address.ort = city;
        if (/^(?!00000)\d{5}$/.test(code)) address.plz = code;
        if (Object.keys(address).length) addresses.set(JSON.stringify(address), address);
      }
    }
    if (addresses.size === 1) result.besucheranschrift = addresses.values().next().value;
    // Overture supplies no independent proof of an authority's contact targets.
    if (publicOffice) return;
    for (const [column, field] of [["websites", "website"], ["emails", "email"]]) {
      const list = Object.getOwnPropertyDescriptor(row, column)?.value;
      if (!Array.isArray(list) || list.length !== 1) continue;
      const target = ortsKontaktziel(Object.getOwnPropertyDescriptor(list, "0")?.value, field);
      if (target) result[field] = target;
    }
    const phones = new Set();
    if (Array.isArray(row.phones) && row.phones.length <= 16) {
      for (const raw of row.phones) {
        const phone = text(raw, 48);
        if (!/^(?:\+|0)[0-9 ()/-]+$/.test(phone)) continue;
        const number = phone.replace(/[ ()/-]/g, "").replace(/^0049/, "+49").replace(/^0/, "+49");
        if (/^\+49[1-9]\d{5,12}$/.test(number)) phones.add(number);
      }
    }
    if (phones.size === 1) result.telefon = phones.values().next().value;
  }

  const abortError = () => Object.assign(new Error("Aborted"), { name: "AbortError" });
  function check(signal) {
    if (signal?.aborted) throw abortError();
  }
  async function load(block, signal, readBlock) {
    const options = { signal, rows: block.rows, maxBytes: block.bytes };
    if (!signal) return readBlock(block.id, options);
    let cancel;
    const aborted = new Promise((_, reject) => {
      cancel = () => reject(abortError());
      signal.addEventListener("abort", cancel, { once: true });
    });
    try {
      return await Promise.race([aborted, readBlock(block.id, options)]);
    } finally {
      signal.removeEventListener("abort", cancel);
    }
  }
  async function search(query, { signal } = {}) {
    check(signal);
    if (!record(query) || typeof query.ort !== "string" || query.ort.length > 200 ||
        query.ortExplizit !== (query.ort !== "") || ![undefined, false, true].includes(query.erweitert)) fail("QUERY");
    const matches = matcher(query);
    const officeQuery = ortsAmtsziel(query.suchbegriff, query.kategorie);
    const radius = query.erweitert ? query.radiusKm : 10;
    if (![1, 5, 10, 25, 50, 100].includes(radius) || (!query.erweitert && query.radiusKm !== undefined)) fail("QUERY");
    let center = home;
    if (query.position !== undefined) {
      const p = query.position;
      if (!query.erweitert || query.ort || !record(p) || !valid(p.lat, p.lon)) fail("INVALID_POSITION");
      center = { lat: p.lat, lon: p.lon };
    } else if (query.ort) center = locality(query.ort);
    if (!center) fail("MISSING_PLACE");
    const selected = fixed || await openRegion({ ...center, radiusKm: radius, signal, maxBlockBytes: budget.bytes });
    check(signal);
    if (selected === null) return []; // Complete catalog, no intersecting file.
    const { index, readBlock } = fixed || region(selected);
    const range = radius * 1000;
    const plan = index.map(block => ({ block, min: minimum(block, center) }))
      .filter(x => x.min <= range).sort((a, b) => a.min - b.min || a.block.order - b.block.order);
    const left = { ...budget }, best = [];
    // Even unranked groups can acquire a nearer alias. Keep only bounded
    // keys and contact consensus for them, never the source rows.
    const ids = new Map(), identities = new Map();
    const contacts = ["telefon", "website", "email"];
    function register(index, value, group) {
      if (--left.keys < 0 || ++group.count > 64) fail("BUDGET");
      index.set(value, group);
    }
    const compare = (a, b) => a.result.entfernungMeter - b.result.entfernungMeter ||
      a.order - b.order || a.offset - b.offset;
    for (const { block } of plan) {
      check(signal);
      if (--left.blocks < 0 || (left.rows -= block.rows) < 0 || (left.bytes -= block.bytes) < 0 ||
          block.rows > 100000) fail("BUDGET");
      const rows = await load(block, signal, readBlock);
      check(signal);
      if (!Array.isArray(rows) || rows.length !== block.rows) fail("INCOMPLETE");
      for (let offset = 0; offset < rows.length; offset++) {
        if (offset % 256 === 0) check(signal);
        if (!Object.hasOwn(rows, offset)) fail("INCOMPLETE");
        const row = rows[offset];
        if (!record(row) || !record(row.bbox) ||
            ![undefined, null, "unknown", "open", "operating"].includes(row.operating_status)) continue;
        const { xmin, ymin, xmax, ymax } = row.bbox;
        if (!valid(ymin, xmin) || !valid(ymax, xmax) || xmin > xmax || ymin > ymax ||
            xmax - xmin > 0.0001 || ymax - ymin > 0.0001) continue;
        if (xmin < block.w || xmax > block.e || ymin < block.s || ymax > block.n) fail("INDEX");
        const lat = (ymin + ymax) / 2, lon = (xmin + xmax) / 2;
        const entfernungMeter = distance(center, lat, lon);
        if (entfernungMeter > range) continue;
        const name = text(row.names?.primary, 160), normalized = key(name);
        const taxonomy = text(row.taxonomy?.primary, 100);
        if (!matches(taxonomy, normalized)) continue;
        const result = { lat, lon, entfernungMeter };
        if (name) result.name = name;
        details(row, result, officeQuery || publicTaxonomy.test(taxonomy) ||
          /(?:^|_)(?:government|municipal|embassy|consulate|police|courthouse|public_administration|employment_agency)(?:_|$)/i.test(taxonomy) ||
          ortsAmtsziel(name));
        const address = result.besucheranschrift;
        const id = text(row.id, 160);
        const identity = normalized && address?.strasse && address.plz && /\d/.test(address.strasse)
          ? JSON.stringify([normalized, address.plz, key(address.strasse)])
          : JSON.stringify([normalized || id, lat, lon, result.telefon, address]);
        const byId = ids.get(id), byIdentity = identities.get(identity);
        if (byId && byIdentity && byId !== byIdentity) fail("CONFLICT");
        const group = byId || byIdentity || { count: 0, telefon: result.telefon,
          website: result.website, email: result.email };
        if (id && !byId) register(ids, id, group);
        if (!byIdentity) register(identities, identity, group);
        for (const field of contacts) {
          if (group[field] !== result[field]) group[field] = undefined;
        }

        // Only ranking can use the current cutoff, never reconciliation.
        const entry = { result, group, order: block.order, offset };
        if (best.length === 30 && compare(entry, best[29]) >= 0) continue;
        const duplicate = best.findIndex(x => x.group === group);
        if (duplicate >= 0) {
          if (compare(entry, best[duplicate]) >= 0) continue;
          best.splice(duplicate, 1);
        }
        best.push(entry);
        best.sort(compare);
        if (best.length > 30) best.pop();
      }
    }
    check(signal);
    return best.map(({ result, group }) => {
      for (const field of contacts) {
        if (group[field] === undefined) delete result[field];
      }
      return result;
    });
  }
  return { hasDefaultPlace: !!home, search };
}
if (typeof module !== "undefined" && module.exports) module.exports = portPlaceProvider;
