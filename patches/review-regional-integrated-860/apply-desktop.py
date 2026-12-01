"""Refs #860: exact-anchor desktop regional ownership follow-up, review only."""
from pathlib import Path
root = Path(__file__).resolve().parents[2]
helper = r'''  function kalenderRegionaleQuellenGebiete(rule) {
    if (!rule || !Object.prototype.hasOwnProperty.call(rule, "managedRegions")) return null;
    const owned = rule.managedRegions;
    const code = value => typeof value === "string" && value.startsWith(rule.country + "-") &&
      /^[A-Z]{2}-[A-Z0-9-]{1,60}$/.test(value);
    if (rule.art !== "school-holiday" || !Array.isArray(owned) || !owned.length ||
      !owned.every(code) || new Set(owned).size !== owned.length ||
      !Array.isArray(rule.sources) || !rule.sources.length) return [];
    for (const id of rule.sources) {
      const profile = kalenderQuelle(id);
      if (!profile || profile.country !== rule.country || profile.art !== rule.art ||
        profile.requiresRegion !== true || !Array.isArray(profile.regions) || !profile.regions.length ||
        !profile.regions.every(value => owned.includes(value))) return [];
    }
    return owned;
  }

  function kalenderQuellenZustaendig(rule, region) {
    const owned = kalenderRegionaleQuellenGebiete(rule);
    // Invalid policies and ambiguous country-only requests fail closed.
    return !!rule && (!owned || !owned.length || !region || owned.includes(region));
  }

  function kalenderRegionaleLegacyZeile(rule, item, targets) {
    const owned = kalenderRegionaleQuellenGebiete(rule);
    if (!owned?.length || item?.nationwide !== false || !Array.isArray(item.regions) ||
      !item.regions.length || typeof item.region !== "string") return false;
    const codes = item.regions, declared = item.region.split(",");
    return new Set(codes).size === codes.length && new Set(declared).size === declared.length &&
      declared.length === codes.length && codes.every(code => typeof code === "string" &&
        code.startsWith(rule.country + "-") && declared.includes(code) && targets.has(code) &&
        !owned.includes(code));
  }

'''
changes = [
    ('  function kalenderQuelle(sourceId) {', helper + '  function kalenderQuelle(sourceId) {'),
    ('if (aktuell && (noSource ? !rule : !!rule)) continue;',
     'if (aktuell && (noSource ? !kalenderQuellenZustaendig(rule, item.region) : kalenderQuellenZustaendig(rule, item.region))) continue;'),
    ('        if (aktuell) {\n          if (!source || !rule?.sources?.includes(item.sourceId)',
     '        if (aktuell) {\n          const owned = kalenderRegionaleQuellenGebiete(rule);\n          if (owned && (!owned.length || !item.region || !owned.includes(item.region))) continue;\n          if (!source || !rule?.sources?.includes(item.sourceId)'),
    ('          (kalenderQuellenRegel(country, art) || hatHerkunft) && !quelle ||',
     '          (hatHerkunft || kalenderQuellenRegel(country, art) &&\n            !kalenderRegionaleLegacyZeile(kalenderQuellenRegel(country, art), item, targets)) && !quelle ||'),
    ('const mergeable = item => { const geo = geography(item); return !feiertagHerkunft(item).sourceId && geo.known &&',
     'const mergeable = item => { const geo = geography(item); return !feiertagHerkunft(item).sourceId && geo.known &&\n      !kalenderRegionaleQuellenGebiete(kalenderQuellenRegel(feiertagLand(item), zeilenArt(item))) &&')
]
for relative in ("magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js"):
    path = root / relative
    original = path.read_bytes()
    text = original.decode("utf-8")
    for before, after in changes:
        if text.count(before) != 1:
            raise RuntimeError(f"{relative}: anchor count {text.count(before)}: {before!r}")
        text = text.replace(before, after, 1)
    path.write_bytes(text.encode("utf-8"))
    print(relative, "all five exact anchors applied")
