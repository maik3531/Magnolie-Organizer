def validated_routing(catalog, provider, source=None):
    """Validate separately reviewed sources without expanding legacy coverage.

    Policies retain blocked, unverified and retired sources so a quarantine
    cannot silently restore the old provider. Runtime selection alone admits
    verified sources. Positive years and rows are not completeness grants,
    and routed school profiles cannot grant whole-year deletion authority.
    """
    if source is None:
        source = json.loads(ROUTING_SOURCE.read_text(encoding="utf-8"))
    identifier = lambda value: isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", value) is not None
    digest = lambda value: isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    known_regions = {code: item["regions"] for code, item in catalog["countries"].items()}
    known_regions.update({code: item["regions"] for code, item in provider["countries"].items()})
    known_countries = set(known_regions) | set(re.findall(r'code: "([A-Z]{2})", name: msgid',
        (ROOT / "magnolie-organizer/web/anwendung.js").read_text(encoding="utf-8")))
    assert type(source.get("schemaVersion")) is int and source["schemaVersion"] == 1
    assert isinstance(source.get("sources"), dict) and source["sources"]
    assert isinstance(source.get("policies"), list) and source["policies"]
    for source_id, profile in source["sources"].items():
        assert identifier(source_id), ("source identifier", source_id)
        assert isinstance(profile, dict) and profile["provider"] == "official-catalog", source_id
        country, art = profile["country"], profile["art"]
        assert country in known_countries and re.fullmatch(r"[A-Z]{2}", country), source_id
        assert art in ("public-holiday", "school-holiday"), source_id
        assert profile["status"] in ("verified", "unverified", "blocked", "retired"), source_id
        assert identifier(profile["scope"]), source_id
        assert type(profile["requiresRegion"]) is bool, source_id
        assert isinstance(profile["name"], str) and 0 < len(profile["name"].strip()) <= 256, source_id
        assert isinstance(profile["url"], str) and profile["url"].startswith("https://"), source_id
        assert dt.date.fromisoformat(profile["reviewedOn"]).isoformat() == profile["reviewedOn"], source_id
        scopes, years, calendar = profile["regions"], profile["years"], profile["calendar"]
        assert isinstance(scopes, list) and len(scopes) == len(set(scopes)), source_id
        assert all(isinstance(scope, str) and re.fullmatch(re.escape(country) + r"-[A-Z0-9-]{1,60}", scope) for scope in scopes), source_id
        if country in known_regions:
            assert set(scopes) <= set(known_regions[country]), source_id
        assert not profile["requiresRegion"] or scopes, source_id
        assert isinstance(profile["regionNames"], dict) and set(profile["regionNames"]) == set(scopes), source_id
        assert isinstance(profile["regionParents"], dict) and set(profile["regionParents"]) == set(scopes), source_id
        for scope in scopes:
            names, parents = profile["regionNames"][scope], profile["regionParents"][scope]
            assert isinstance(names, dict) and names.get("en") and all(isinstance(name, str) and 0 < len(name.strip()) <= 256 for name in names.values()), (source_id, scope)
            assert isinstance(parents, list) and len(parents) == len(set(parents)) and scope not in parents and set(parents) <= set(scopes), (source_id, scope)
        assert isinstance(years, list) and years and years == sorted(set(years)), source_id
        assert all(type(year) is int and 1900 <= year <= 2200 for year in years), source_id
        assert isinstance(calendar, dict) and calendar["regions"] == scopes, source_id
        canonical = json.dumps(calendar, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        assert digest(profile["revision"]) and hashlib.sha256(canonical.encode("utf-8")).hexdigest() == profile["revision"], source_id
        kind, opposite = ("school", "public") if art == "school-holiday" else ("public", "school")
        assert calendar[kind + "Years"] == years and calendar[opposite + "Years"] == [], source_id
        assert calendar["schoolCoverage"] == {}, (source_id, "No routed school deletion authority")
        assert calendar[opposite + "Coverage"] == {}, source_id
        assert isinstance(calendar["publicCoverage"], dict), source_id
        for scope, certified in calendar["publicCoverage"].items():
            assert scope in scopes or (scope == "" and not profile["requiresRegion"]), source_id
            assert isinstance(certified, list) and certified == sorted(set(certified)), source_id
            assert all(type(year) is int for year in certified) and set(certified) <= set(years), source_id
        assert isinstance(calendar["sources"], list) and calendar["sources"], source_id
        evidence_ids = set()
        for item in calendar["sources"]:
            assert identifier(item["id"]) and item["id"] not in evidence_ids, source_id
            assert item["url"].startswith("https://") and digest(item["sha256"]), source_id
            evidence_ids.add(item["id"])
        assert isinstance(calendar["entries"], list) and calendar["entries"], source_id
        records, represented_years = set(), set()
        for row in calendar["entries"]:
            record_id = row["sourceRecordId"]
            assert identifier(record_id) and record_id not in records, (source_id, record_id)
            records.add(record_id)
            assert row["country"] == country and row["art"] == art, (source_id, record_id)
            assert row["providerType"] in (("School",) if kind == "school" else ("Public", "Bank", "Optional", "Observance")), (source_id, record_id)
            assert row["temporalScope"] == "FullDay", (source_id, record_id)
            start, end = dt.date.fromisoformat(row["von"]), dt.date.fromisoformat(row["bis"])
            assert (start.isoformat(), end.isoformat()) == (row["von"], row["bis"]) and start <= end, (source_id, record_id)
            row_years = set(range(start.year, end.year + 1))
            assert row_years <= set(years), (source_id, record_id)
            represented_years.update(row_years)
            assert isinstance(row["name"], str) and 0 < len(row["name"].strip()) <= 256, (source_id, record_id)
            assert isinstance(row["comment"], str) and len(row["comment"]) <= 4096, (source_id, record_id)
            assert isinstance(row["names"], dict) and row["names"], (source_id, record_id)
            assert all(re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", language) and isinstance(name, str) and 0 < len(name.strip()) <= 256
                       for language, name in row["names"].items()), (source_id, record_id)
            row_scopes = row["regions"]
            assert isinstance(row_scopes, list) and len(row_scopes) == len(set(row_scopes)), (source_id, record_id)
            assert set(row_scopes) <= set(scopes) and type(row["nationwide"]) is bool, (source_id, record_id)
            if profile["requiresRegion"]:
                assert row_scopes and (not row["nationwide"] or set(row_scopes) == set(scopes)), (source_id, record_id)
            else:
                assert row["nationwide"] == (not row_scopes), (source_id, record_id)
            assert isinstance(row["sourceIds"], list) and row["sourceIds"] and len(row["sourceIds"]) == len(set(row["sourceIds"])), (source_id, record_id)
            assert set(row["sourceIds"]) <= evidence_ids, (source_id, record_id)
        assert represented_years == set(years), (source_id, "Each advertised year needs dated facts")
        for scope, certified in calendar["publicCoverage"].items():
            for year in certified:
                assert any(row["providerType"] == "Public" and (row["nationwide"] or scope in row["regions"])
                           and row["von"] <= f"{year}-12-31" and row["bis"] >= f"{year}-01-01"
                           for row in calendar["entries"]), (source_id, scope, year)
    policy_keys = set()
    for policy in source["policies"]:
        country, art, source_ids = policy["country"], policy["art"], policy["sources"]
        assert (country, art) not in policy_keys, (country, art)
        policy_keys.add((country, art))
        assert isinstance(source_ids, list) and source_ids and len(source_ids) == len(set(source_ids)), (country, art)
        for source_id in source_ids:
            assert identifier(source_id) and source_id in source["sources"], (country, art, source_id)
            profile = source["sources"][source_id]
            assert (profile["country"], profile["art"]) == (country, art), source_id
    return source
