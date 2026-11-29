# Canada, Australia and New Zealand: reviewed calendar shard

Review date: **29 November 2026**. Intended integration: the existing Magnolie Organizer **#860 follow-up patch**. No product files, main branch, releases or issue state were changed by this work.

## Deliverables and reproducibility

`holiday-official-catalog.canada-oceania.json` is the implementation-ready shard. It contains **657 entries**: Canada 261, Australia 321 and New Zealand 75. `build_catalog.py` deterministically generates it using the Python standard library. The calendar is a reviewed 2026–2027 snapshot, not an unlimited future-date algorithm. Published cross-year school intervals may finish in early 2028; no complete 2028 calendar is claimed.

`sources.json` records source URLs, resolved URLs, SHA-256, retrieval timestamps, response types and retrieval outcomes. `capture_sources.py` downloads the original sources for independent review. It detects HTTP 200 access/challenge pages and does not count them as calendar evidence. Ontario and New Brunswick evidence is explicitly marked as an indexed official-page response after direct HTTP 403 failures. Its timestamp is a retrieval timestamp, not a fabricated origin fetch date.

The local `raw/` archive and `review-text/` are excluded from public publication. `source_licenses.json` and `ATTRIBUTION.md` distinguish each publisher's licence notice, including different terms for business portals and education departments in the same state. Full-text capture does not grant redistribution rights.

Run the strict local review with the local archive present:

```sh
python3 build_catalog.py --check
python3 verify_catalog.py --report review-verification.full.json
```

The public package remains reproducible and structurally testable without captured source bodies:

```sh
python3 build_catalog.py --without-raw --check
python3 verify_catalog.py --without-raw --report review-verification.facts.json
```

The second mode prints **`source-byte verification not run (--without-raw)`** and skips the raw-text counterexample assertions. It must not be represented as a fresh source-byte audit. The saved full-review report identifies the catalogue, builder, verifier, source manifest and output hashes that were checked locally.

## Common integration rules

All rows have `nationwide:false` and an explicit `regions` selection. National NZ dates are still attached to explicit national calendar scopes because actual and observed calendars are alternatives. Every profile has `allowAllRegions:false`. A region's entries include the applicable common dates plus only its own local additions. A selected local AU scope already includes its parent state's common dates.

`publicYears` and `schoolYears` indicate positive date availability somewhere in the profile. They do **not** grant complete-year replacement authority. Only the selected region's `publicCoverage` or `schoolCoverage` has that meaning. Every school-coverage list is empty, so local school imports must be preserved. Region names and source/scope notices have English, French and German entries.

`PartDay` rows retain `startTime`, `endTime`, `timeZone` and a precise comment. Queensland Christmas Eve begins at **18:00**; Northern Territory and South Australian Christmas/New Year's Eve begin at **19:00**. All end at **24:00 local time**. These are not full days or arbitrary 13:00 half-days. If an adapter omits the extra clock fields, the comment still preserves them.

## Canada

The profile includes all **13 provinces and territories**, plus an explicit federally regulated employment scope and the two Québec Easter alternatives. The scope is the relevant employment-standards **statutory/paid-holiday date list**, not all employer closures, all retail-closing laws or the federal public service.

| Jurisdiction | General holiday dates per year | Specific distinction |
|---|---:|---|
| Alberta | 9 | Heritage Day, Truth and Reconciliation and Boxing Day are not silently promoted from optional holidays. |
| British Columbia | 11 | Includes B.C. Day and Truth and Reconciliation; no general Boxing Day. |
| Manitoba | 9 | Includes Louis Riel Day and Orange Shirt Day; no general Remembrance or Boxing Day entitlement is implied. |
| New Brunswick | 8 | Paid-holiday list is kept separate from the 11 prescribed business-rest days. |
| Newfoundland and Labrador | 6 | July 1 is labelled Memorial Day (Canada Day); government-only March/June/July holidays are excluded. |
| Nova Scotia | 6 | Heritage Day included. Remembrance Day has separate legislation and is not a general Labour Standards Code paid holiday. |
| Northwest Territories | 11 | June 21 included; Nunavut Day and Easter Monday are not imported. |
| Nunavut | 11 | July 9 included; NWT/Yukon June 21 and public-service Easter Monday are not imported. |
| Ontario | 9 | No Civic Holiday, Easter Monday or Remembrance Day added as a general ESA public holiday. |
| Prince Edward Island | 8 | Islander Day and Truth and Reconciliation included. Current guide and both sides of the June 2026 Act transition are documented. |
| Québec | 7 common, or 8 after one choice | Good Friday **or** Easter Monday, chosen by the employer. `CA-QC` alone is incomplete; use `CA-QC-GF` or `CA-QC-EM`. |
| Saskatchewan | 10 | Saskatchewan Day and Remembrance Day included; no general Truth and Reconciliation day. |
| Yukon | 11 | June 21, Discovery Day and Truth and Reconciliation included; Heritage Day and Boxing Day excluded. |
| Federally regulated employment | 10 | `CA-FED` follows Canada Labour Code general holidays, not a CRA or civil-service closure list. |

There is **no blanket Monday substitute**. Canadian rules can depend on the employee's next workday, the prior/following scheduled day, a written agreement or other arrangements. This shard publishes the statutory date and states that distinction. In particular, it does not invent December 28, 2026 or December 27–28, 2027 as universal leave days.

Direct source capture for Ontario and New Brunswick returned HTTP 403. Their indexed official evidence supports positive dates, but those scopes have **no publicCoverage certificate** in this snapshot. Prince Edward Island's paid-holiday HTML returned a Radware interstitial despite HTTP 200; it was rejected and replaced with the official PDF guide and legislative PDFs.

School data are a limited regional selection: Manitoba's statutory spring-vacation week and the published Ontario winter/Christmas intervals. Christmas and summer periods must not be invented for every province or school board. [Ontario ministry calendar](https://www.ontario.ca/page/school-year-calendars) and [Manitoba calendar/regulation](https://web2.gov.mb.ca/laws/regs/current/101-95.php?lang=en) are recorded separately from employment holidays.

## Australia

All **8 states/territories** have public-date and school-break data. Additional explicit scopes cover Brisbane's show holiday, all five NT show regions, a Melbourne Cup standard-date scope, WA standard/Karratha/Port Hedland alternatives, selected Tasmanian municipal/show areas and NSW's school divisions. These are deliberate calendar scopes, not a fabricated national list or a claim to enumerate every municipality.

The most important cross-region checks are:

- **ANZAC 2027:** QLD/NT publish Monday 26 April as the holiday; SA/VIC/TAS retain 25 April without an extra Monday; ACT/NSW/WA have their published additional/observed arrangement. NSW's extra 27 April 2026 is included.
- **Tasmania:** the current WorkSafe table includes Easter Sunday **from 2027**. It is absent in 2026. Boxing Day is the published observed weekday, while the Christmas rule retains the actual Saturday plus Monday in 2027. Easter Tuesday is confined to the explicit public-service scope.
- **Brisbane/NT shows:** a Brisbane Show entry is not copied to all QLD; Darwin Show is not copied to Alice Springs or all NT. The NT names refer to the official show-day map regions.
- **Tasmanian local days:** Hobart Regatta and Hobart Show belong only to the selected Hobart municipality in this shard. Launceston, Burnie, Devonport, Circular Head, King Island and Flinders scopes receive their own published local dates and Recreation Day where applicable; no Hobart date leaks into them. The broader southern exceptions are not claimed complete. Public-service-only Cup holidays are not assigned to ordinary workplaces.
- **Western Australia:** Karratha and Port Hedland use **3 August 2026 instead of 28 September**. Their rows do not also contain the standard September holiday. 2027 regional alternatives were unpublished, so those scopes have no 2027 completeness. The standard-date scope is an explicit user selection, not a blanket assertion for all WA.
- **Victoria:** the 2026 AFL Grand Final Friday is 25 September. The 2027 date remains unannounced; it is not guessed. Melbourne Cup is confined to the standard-date scope because non-metro councils may substitute a local holiday.
- NSW's bank-only August holiday is excluded from the general public calendar.

Complete public-year coverage is limited to the explicitly reviewed complete scope: ACT, SA, Brisbane, the five NT show regions for 2026/2027; Melbourne's standard Cup scope and WA Karratha/Port Hedland for **2026 only**. Other areas keep positive data without a false local-completeness guarantee. No independent local exception was inferred away to obtain coverage.

The school records use ministry-published intervals. For ACT, NT and Victoria, real between-term student breaks are derived from **both** published term boundaries, with an explicit `derivation` record. The last lesson day itself is never recast as a holiday. These intervals can include staff-only days and are named accordingly. NT Gunbalanya, private schools, NSW border schools, early QLD summer departures, local development days and varying summer boundaries remain outside completeness claims.

South Australia's official 2026 summer end date conflicts with the published next-term start. The ambiguous summer interval is omitted; the verified autumn, winter and spring ranges remain available.

Principal dated state sources: [ACT](https://www.act.gov.au/living-in-the-act/public-holidays-school-terms-and-daylight-saving), [NSW](https://www.nsw.gov.au/about-nsw/public-holidays), [NT](https://nt.gov.au/nt-public-holidays), [QLD](https://www.qld.gov.au/recreation/travel/holidays/public), [SA](https://safework.sa.gov.au/resources/public-holidays), [TAS](https://worksafe.tas.gov.au/topics/laws-and-compliance/public-holidays), [VIC 2027](https://business.vic.gov.au/business-information/public-holidays/victorian-public-holidays-2027), [WA](https://www.wa.gov.au/service/employment/workplace-arrangements/public-holidays-western-australia).

## New Zealand

`NZ-ACTUAL` contains the 11 national actual-date holidays. `NZ-MF` contains the 11 published national observances for the usual Monday–Friday case. Each of the 12 anniversary-area scopes combines national Monday–Friday dates with its own published anniversary date; it does not also add the alternative actual-date national calendar.

Matariki is taken directly from the official publication: **10 July 2026** and **25 June 2027**. Waitangi and Anzac weekend observations, January 2 and the Christmas/Boxing Day pair use the published 2026/2027 dates. New Year's Eve is not promoted to a public holiday.

The 12 anniversary areas are historical/local observance areas. Auckland includes areas outside the modern Auckland administrative region; Nelson includes Tasman/Buller; Wellington includes Manawatū/Whanganui. Westland and Otago are especially subject to local custom or agreement. No modern ISO-region mapping or complete regional-year certificate is invented. Only the two explicitly **national** scopes receive publicCoverage.

School data contain the three fixed national state/state-integrated-school between-term vacations for each year, plus Easter Tuesday on **30 March 2027** as school-only. In 2026 Easter Tuesday is already within the April holiday interval. Summer closing and reopening dates vary by school, so no exact universal summer holiday or schoolCoverage is produced.

The Employment NZ table has a weekday typo for actual 25 April 2027; the date is Sunday. [Govt.nz](https://www.govt.nz/browse/work-and-tax/public-holidays-and-work/dates-for-public-holidays-and-anniversary-days/) independently confirms the dates, and the builder uses calendar dates rather than copying the erroneous weekday label. [Ministry school periods](https://www.education.govt.nz/school-terms-and-holidays-dates) remain a separate source.

## Remaining explicit boundaries

This shard does not certify all municipal holidays, all workplace agreements, all religious/independent schools or all future years. An empty coverage list is intentional, not missing metadata. It keeps a verified positive date visible without authorizing replacement of an incomplete local calendar. `facts-manifest.json` lists the exact available entries and coverage for every selectable scope.
