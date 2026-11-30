# CZ: direct MŠMT school-calendar source for #860

Review date: **30 November 2026**. This folder prepares a source profile and evidence. It does not modify the application, merge a branch or publish to GitHub.

## Result and precise scope

`source-profile.json` is the complete profile object for the routing key **`cz-msmt-general`**. `routing-fragment.json` contains that object under `sources` and its `CZ` / `school-holiday` policy. The profile contains **78 exact selections and 23 source intervals**: 76 previously existing provider district identities and two application-owned Prague school-calendar groups. Its scope identifier is **`general-school-calendar`**.

Dates come exclusively from the two MŠMT school calendars for **2026/2027 and 2027/2028**, as currently linked from the ministry's [school-year index](https://msmt.gov.cz/vzdelavani/organizace-roku). Both calendars explicitly concern základní školy (ZŠ), střední školy (SŠ), základní umělecké školy (ZUŠ) and conservatories. The school location determines the spring-holiday group.

The profile makes no claim that it covers every school, course, date or calendar year. `publicCoverage` and `schoolCoverage` remain **empty**. A represented year is not a completeness or deletion authorization.

## Published intervals

The following are factual dates, not transcriptions of the ministry's prose.

| School break | School year 2026/2027 | School year 2027/2028 |
|---|---|---|
| Autumn | 29–30 October 2026 | **27 October and 29 October 2027, two separate one-day intervals** |
| Christmas | 23 December 2026–3 January 2027 | 23 December 2027–2 January 2028 |
| Half-term | 29 January 2027 | 4 February 2028 |
| Easter school break | 25 March 2027 | 13 April 2028 |
| Summer | 1 July–31 August 2027 | **1 July–3 September 2028** |

The six spring groups form a disjoint partition of the 78 selectable scopes. Full district membership is in `source-facts.json` and is checked against an independently transcribed expectation in `verify.py`.

| Group identifier | Example and Prague relevance | 2027 | 2028 |
|---|---|---|---|
| `group-a` | Česká Lípa group | 1–7 February | 14–20 February |
| `group-b` | Mladá Boleslav group | 8–14 February | 21–27 February |
| `group-c` | Benešov (`CZ-ST-BN`) group | 15–21 February | 28 February–5 March |
| `group-d` | Includes Praha 1 až 5 | 22–28 February | 6–12 March |
| `group-e` | Includes Praha 6 až 10 | 1–7 March | 13–19 March |
| `group-f` | Kroměříž group | 8–14 March | 7–13 February |

Do not extend Easter school breaks to adjacent public holidays or convert 27–29 October 2027 into one continuous school interval. Public holidays and cultural motifs use their own independently reviewed sources.

## Prague is an explicitly defined school group

The two ministry footnotes enumerate **20 and 37 boroughs**. The group names do not define a numerical filter. For example, Praha 11, 12, 13 and 16 belong to the first group; Praha 14, 15 and 17–22 belong to the second. Each footnote also contains specifically named boroughs.

| Application school selector | Official ministry group | Public-holiday subdivision required by the integration |
|---|---|---|
| `CZ-PR-1-5` | Praha 1 až 5 | `CZ-PR` |
| `CZ-PR-6-10` | Praha 6 až 10 | `CZ-PR` |

These two new selectors are **Magnolie school-calendar identities**, not OpenHolidays subdivision codes and not ISO codes. `region-identity-evidence.json` marks both properties as false and preserves the exact footnote membership. The routing-root `publicRegionAliases` implementation is owned by the integration work, outside this research folder.

There is no generic `CZ-PR` school source authorization and no broad kraj school selection. All 78 `regionParents` values are empty because the UI presents a flat list of exact school-location scopes. Administrative parents for the 76 existing districts remain documented separately in the identity evidence.

`scopeNoticeMaps` provides a complete `cs`, `en` and `de` membership explanation for both Prague groups. It states that the school location governs the choice. `sourceNoticeMaps` describes school types, publication limits and school-local exceptions. Region labels remain compact.

## Identity evidence and provider independence

All holiday values, including the autumn split, come from MŠMT. No OpenHolidays calendar values are read by the builder.

Existing saved user selections are preserved using the pinned [prior CZ subdivision snapshot](https://github.com/maik3531/Magnolie-Organizer/blob/853c6f61d6d39b321ebf061f4d9df6b358556d52/patches/codereview-holiday-regional-2026-11-30/sources/openholidays/raw/CZ-Subdivisions.json). Its SHA-256 is `3ec26904009b540386a2c7717c135804732813095d77ed6821b6de42f105c308` and its attribution remains OpenHolidays / ODbL-1.0.

Each existing provider district's `isoCode` is matched to the [EKI ISO subdivision-name directory](https://teatmik.eki.ee/teatmik/iso-3166-2-euroopa-4-s-v/); the resulting local name must exactly equal a district named by both ministry calendars. EKI is an identity corroboration source, not the date authority. This also resolves the two incorrect labels in the provider snapshot, `Znojmom` and `Hradec Králov`, through the explicit identities `CZ-647` / Znojmo and `CZ-521` / Hradec Králové. There is no guessed abbreviation or fuzzy-name repair.

## Authority, publication state and exceptions

- [MŠMT current 2026/2027 page](https://msmt.gov.cz/organizace-skolniho-roku) and its [actual PDF](https://msmt.gov.cz/media/wp-content/uploads/2025/08/Organizace_skolniho_roku_2026_2027.pdf): document date 15 June 2022, reference `MSMT-12071/2022-5`.
- [MŠMT 2027/2028 page](https://msmt.gov.cz/vzdelavani/organizace-roku/organizace-skolniho-roku-2027-2028-v-zs-ss-zus-a-konzervatorich) and its [actual PDF](https://msmt.gov.cz/media/wp-content/uploads/2025/08/Organizace_skolniho_roku_2027_2028lv.pdf): document date 15 June 2022, reference `MSMT-12071/2022-6`.
- [MŠMT explanation of school-year exceptions](https://msmt.gov.cz/vzdelavani/organizace-roku/zadost-o-org): school heads can declare local free days; the ministry can approve school-specific changes, including seasonal practical instruction. The page explicitly distinguishes kindergarten operation from the school-break calendar.
- [Ministry-hosted regulation text effective September 2022](https://msmt.gov.cz/media/wp-content/uploads/2025/08/V16_2005_ucinnost_od_1.9.2022.pdf): context and the published spring schedule. This dated text is not represented as a freshly consolidated legal opinion.

No newer correction was linked from the inspected ministry school-year index on the review date. This does not rule out future amendments. The calendar PDFs bear an old document date but remain the resources linked by the current ministry pages. Old `/uploads/O201/…` URLs returned HTML through the research retrieval; the captured files use the actual current PDF links and must begin with `%PDF-`.

The annual publication boundaries remain explicit:

- **2026:** only autumn and Christmas periods from school year 2026/2027; January–August 2026 is absent.
- **2027:** published intervals from the two reviewed school years; no school-specific completeness guarantee.
- **2028:** published periods through 3 September; later autumn and Christmas 2028 are not approved by this profile.

Kindergartens, universities, higher vocational institutions and language schools are outside this profile. Course-specific practical/artistic/sports training, examinations, graduation dates, school-head days and individual approved exceptions are not individually modeled.

## Checks and repeatability

`verify.py` uses separately transcribed date and membership expectations. It checks all 23 exact source records, both six-group partitions, all 78 selections in each represented year, source provenance, stable identities, explicit Prague membership, language help, publication limits and empty annual coverage. It rejects deliberately altered but plausible values, such as a shifted spring week, swapped Prague groups, a bridged public-holiday date, an omitted September summer tail and fake full-year coverage.

The base snapshot passes **404 positive semantic checks** and **24 mutation rejections**. `--originals` adds **88 checks** of eight saved source hashes, four HTML/PDF semantic extractions, and 76 original provider-to-ISO mappings. Each `--live` round refetches the four official calendar resources, compares semantic facts and records the fresh hashes. HTML and PDF are two publication formats of the **same ministry**, not independent issuing authorities.

```bash
python3 verify.py
python3 verify.py --originals --identities /path/to/CZ-Subdivisions.json
python3 verify.py --live --output verification-fresh.json
```

`fetch_sources.py` captures the selected public sources into a local `raw/` directory. `build_facts.py` rebuilds the normalized artifacts from those captured files and the pinned existing district snapshot. The builder verifies exact HTML/PDF agreement before emitting the profile. Rebuilding with new source captures is a new source-review candidate; it must not silently replace a previously reviewed manifest or profile revision.

The builder and `--originals` verifier locate the prior district snapshot by walking ancestor directories for `patches/codereview-holiday-regional-2026-11-30/sources/openholidays/raw/CZ-Subdivisions.json`. In an exported standalone folder, pass that file explicitly (`python3 build_facts.py /path/to/CZ-Subdivisions.json`, or the verifier's `--identities` option). The default offline verifier needs neither `raw/` nor the prior identity file. No fixed scratch-worktree name is required.

For one selected region, the source returns **2 intervals overlapping calendar year 2026, 8 overlapping 2027 and 5 overlapping 2028**. Counts include the Christmas intervals that cross a year boundary. Stable spring record examples are `spring-group-d-2026-2027`, `spring-group-e-2026-2027` and `spring-group-c-2026-2027`.

## Publication and attribution limits

The publication allowlist contains normalized factual dates, authority and district names, the application-owned group definitions, source URLs, hashes, verification code and reports. No blanket open license is claimed for the entire MŠMT website or its assets. Original HTML, PDF files, full extracted texts and screenshots stay in scratch and are excluded from the allowlist. The attempted copyright-act endpoint yielded an unreadable application shell; it is not used as licensing evidence.

Preserve the MŠMT date attribution and the separate OpenHolidays / ODbL-1.0 attribution for existing compatibility identities. The data supports a narrow, reviewable source replacement. It does not declare any provider universally error-free or close the broader monitoring scope of #860.
