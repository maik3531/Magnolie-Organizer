// Standalone provider helper. Input: decoded GeoNames DE.txt, never a sender address.
// GeoNames (CC BY 4.0), format and attribution: docs/GERMAN-LOCALITY.md.
function portGermanLocalityResolver(tsv) {
  if (typeof tsv !== "string") throw new TypeError("Expected GeoNames TSV");
  if (tsv.length > 8 * 1024 * 1024) throw new RangeError("GeoNames TSV too large");
  const lines = tsv.replace(/^\uFEFF/, "").split("\n", 50002);
  if (lines.at(-1) === "") lines.pop();
  if (lines.length > 50000) throw new RangeError("Too many GeoNames rows");

  const byCode = new Map(), byName = new Map();
  const controls = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\uFFFD]/u;
  const placeName = /^\p{L}[\p{L}\p{M} .’'()/-]*$/u;
  const clean = s => s.normalize("NFC").trim().replace(/\p{Zs}+/gu, " ");
  const key = s => s.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe")
    .replace(/ü/g, "ue").replace(/ß/g, "ss");
  function add(index, value, row) {
    if (!index.has(value)) index.set(value, []);
    index.get(value).push(row);
  }

  for (const line of lines) {
    if (line.length > 1024) continue;
    const fields = line.replace(/\r$/, "").split("\t");
    if (fields.length !== 12 || fields.some(s => controls.test(s))) continue;
    const [country, code, raw, , state, , district, , area, north, east, accuracy] = fields;
    if (country !== "DE" || !/^(?!00000)\d{5}$/.test(code) || raw.length > 180 ||
        !/^[A-Z]{2}$/.test(state) || !/^\d{2,3}$/.test(district) || !/^\d{5}$/.test(area) ||
        !/^[146]$/.test(accuracy) || !/^\d{2}(?:\.\d{1,8})?$/.test(north) ||
        !/^\d{1,2}(?:\.\d{1,8})?$/.test(east)) continue;
    const name = clean(raw), lat = Number(north), lon = Number(east);
    if (!placeName.test(name) || lat < 47.2 || lat > 55.1 || lon < 5.8 || lon > 15.1) continue;
    const row = { code, name, admin: `${state}/${district}/${area}`, lat, lon };
    add(byCode, code, row);
    add(byName, key(name), row);
  }

  return function resolve(place, fallback = "") {
    const source = place === "" ? "fallback" : "input";
    const value = source === "fallback" ? fallback : place;
    if (value === "") return { status: "missing" };
    if (typeof value !== "string" || value.length > 200 || controls.test(value))
      return { status: "invalid" };
    const query = clean(value);
    const match = /^(\d{5})(?: (.+))?$/.exec(query);
    const code = match?.[1], name = match ? match[2] : query;
    if (code === "00000" || (name !== undefined && !placeName.test(name)))
      return { status: "invalid" };
    const wanted = name && key(name);
    let rows = code ? byCode.get(code) : byName.get(wanted);
    if (code && wanted) rows = rows?.filter(row => key(row.name) === wanted);
    if (!rows?.length) {
      // A shared short form may explain ambiguity, but never selects a longer name.
      if (!code && wanted) {
        let found = false;
        for (const full of byName.keys()) {
          if (!full.startsWith(wanted + " ")) continue;
          if (found) return { status: "ambiguous" };
          found = true;
        }
      }
      return { status: "not_found" };
    }

    // Both name and administrative area must agree. Each PLZ contributes once.
    const points = new Map();
    for (const row of rows) {
      const previous = points.get(row.code);
      if (row.admin !== rows[0].admin || row.name !== rows[0].name ||
          (previous && (previous.lat !== row.lat || previous.lon !== row.lon)))
        return { status: "ambiguous" };
      points.set(row.code, row);
    }
    let lat = 0, lon = 0;
    for (const point of points.values()) {
      lat += point.lat;
      lon += point.lon;
    }
    return {
      status: "ok", source, name: rows[0].name, postalCode: points.size === 1 ? rows[0].code : null,
      lat: lat / points.size, lon: lon / points.size, approximate: true,
      basis: points.size === 1 ? "postal_code" : "postal_mean", postalCodeCount: points.size
    };
  };
}
if (typeof module !== "undefined" && module.exports) module.exports = portGermanLocalityResolver;
