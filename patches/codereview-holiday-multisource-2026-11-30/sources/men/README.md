# Poland: independent MEN school-holiday source for #860

Reviewed on **30 November 2026**. This directory records source research and a bounded, reviewable data profile; product integration and its separate runtime tests are documented in the parent review package.

## Deliverable and limits

`source-profile.json` is the requested `official-catalog` routing profile. It contains **15 positive school-break intervals**, all **16 existing Polish province selections**, Polish source names and English/German display translations. Its explicit scope is `general-public-school`. The data describe the standard MEN public-school calendar, not every individual school calendar.

| Calendar year | What is evidenced | What is not claimed |
| --- | --- | --- |
| 2025 | Christmas break, 22–31 December | Earlier 2025 school breaks |
| 2026 | Winter groups, spring and summer from 2025/26; Christmas from 2026/27 | Individual-school, local extra days and exceptional school calendars |
| 2027 | Winter groups, spring and summer from 2026/27, ending 31 August | A complete calendar for the later part of 2027 |
| 2028 | Three separately published winter groups | Spring, summer, Christmas or complete-year coverage |

Both `publicCoverage` and `schoolCoverage` are **empty maps**. `schoolYears` and routing `years` list years containing positive facts, and must not grant full-year replacement or deletion authority. There are no public-holiday facts. In particular, school Christmas/spring breaks must not become public holidays or cultural-watermark applicability rules.

The MEN index currently lists full school-year calendars for **2025/26 and 2026/27**, and a separate winter announcement for **2027/28**. This shard does not infer the unpublished remainder of that school year. [MEN calendar index](https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego)

## Primary evidence

The source URLs, retrieval time, exact byte count and SHA-256 are in `source-manifest.json` and `source-facts.json`. The routing profile includes publication/revision metadata and explicitly marks original captures as not redistributed.

| Evidence | Publication or revision evidence |
| --- | --- |
| [2025/26 landing page](https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego-20252026) and [actual linked PDF](https://www.gov.pl/attachment/7112b88a-0237-4f83-b133-0d72c4ac83dc) | Page published 29 April 2025; linked filename carries revision token `20250708`. This is a file-revision marker, not a second publication claim. |
| [2026/27 landing page](https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego-20262027) and [actual linked PDF](https://www.gov.pl/attachment/07b00367-6dbc-48bf-a69e-eaf1da41e3b2) | 15 May 2026 |
| [Winter 2026 announcement](https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20252026) | 25 June 2024 |
| [Winter 2027 announcement](https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20262027) | 16 May 2025 |
| [Winter 2028 announcement](https://www.gov.pl/web/edukacja/terminy-ferii-zimowych-w-roku-szkolnym-20272028) | 2 April 2026 |
| [Separate MEN 2026/27 news announcement](https://www.gov.pl/web/edukacja/ministerstwo-edukacji-narodowej-oglosilo-kalendarz-roku-szkolnego-20262027) | 15 May 2026 |
| [School-year regulation, official consolidated text](https://eli.gov.pl/api/acts/DU/2023/1211/text.pdf) | Published 27 June 2023; this is the regulation cited by both MEN calendars. |

The **actual linked national 2025/26 PDF ends the Christmas break on 31 December 2025**, not 1 January 2026. A search result under `gov.pl` can be a different school's calendar. Government hosting alone does not make a school-specific attachment the MEN national calendar. The importer follows the named MEN landing-page attachment and records its hash.

The general summer break starts **27 June 2026** and **26 June 2027**. Earlier end-of-lessons dates for final classes, adult education or other special groups are not general summer-break dates.

## School scope

The cited regulation's §1 covers public primary and secondary schools and named public institutions, with exclusions for public art schools and schools in correctional/juvenile institutions. Its §3(2) permits certain special boarding schools to combine winter and Christmas breaks; §5 permits additional locally selected school-free days. This shard therefore excludes those special calendars, local additions, school-specific examination-free dates, unverified independent-school calendars, preschools/universities and final-class/adult-school end-of-lessons schedules. It does not assert that every school in a province is fully represented. [Official regulation](https://eli.gov.pl/eli/DU/2023/1211/ogl)

## Existing selection identities

Dates are wholly independent of OpenHolidays. The existing province selection identifiers are retained solely for compatibility, verified against the frozen regional-review input at commit `853c6f61d6d39b321ebf061f4d9df6b358556d52`. Their names and ISO codes avoid misleading abbreviation guesses. The input's provenance/ODbL notice is retained in `source-facts.json`.

| Province | Existing selection code | ISO code |
| --- | --- | --- |
| Dolnośląskie | PL-DS | PL-02 |
| Kujawsko-Pomorskie | PL-KP | PL-04 |
| Lubelskie | **PL-LB** | PL-06 |
| Lubuskie | **PL-LU** | PL-08 |
| Łódzkie | PL-LD | PL-10 |
| Małopolskie | PL-MA | PL-12 |
| Mazowieckie | PL-MZ | PL-14 |
| Opolskie | PL-OP | PL-16 |
| Podkarpackie | **PL-PD** | PL-18 |
| Podlaskie | **PL-PK** | PL-20 |
| Pomorskie | PL-PM | PL-22 |
| Śląskie | **PL-SK** | PL-24 |
| Świętokrzyskie | **PL-SL** | PL-26 |
| Warmińsko-Mazurskie | PL-WN | PL-28 |
| Wielkopolskie | PL-WP | PL-30 |
| Zachodniopomorskie | PL-ZP | PL-32 |

## Verification and reproduction

Run `python3 build_facts.py` and then `python3 build_profile.py` in this directory with the captured sources available. Dependencies: Python, `pypdf`, `lxml`, and Poppler's `pdftotext` executable. `fetch_sources.py` captures the explicitly named originals; refreshing them changes the evidence snapshot and requires a new review, rather than silently replacing these hashes.

`verification.json` records **119 passed fact checks and five rejected mutations**. It checks all 11 source hashes and lengths, exact region identities, each province's exclusive winter group in all three winters, explicit abbreviation traps and the true December/summer boundaries. The five negative cases reject a foreign country, foreign region, public-holiday classification, unpublished year and invented summer 2028.

Both calendar PDFs are independently extracted with **pypdf and Poppler**. Their winter groups are compared with the separate MEN winter announcements; 2026/27 is additionally checked against the MEN news publication. These are independent extraction paths and distinct publications from the same authority, **not multiple independent authorities**. Winter 2028 is based solely on the separate official MEN announcement; no full calendar is implied.

`profile-verification.json` records **69 passed conversion checks**: exact dates/regions, School-only types, three display languages, explicit scope, empty coverage maps, no late-2027 or non-winter-2028 extrapolation, and stable source record identities after changed date bounds/display names. Native/platform code execution is outside this evidence task and is not claimed.

Stable logical IDs have forms such as `winter-2026-group-1` and `christmas-2025-2026`. They do not embed returned date bounds, translated display labels, OpenHolidays record IDs or an extraction revision. An importer must preserve this identity separately from its source revision.

The profile's `revision` is the SHA-256 of `calendar` encoded as UTF-8 JSON with `ensure_ascii=False`, `sort_keys=True`, `separators=(',', ':')`, and no trailing newline. `build_profile.py` can reproduce those exact bytes as the local output `canonical-calendar.json`; that derived file is not included in this package.

## Publication boundary and attribution

Use the normalized facts, source metadata, validation scripts/results and this report for the reviewable publication. **Do not copy `raw/` or the PDF extraction text files into the product/review publication by default.** Those files are local verification evidence. The fact/profile outputs contain no photographs, logos, audio or video and do not reproduce original page layouts.

Gov.pl states that official materials can be used without permission of the Minister of Digital Affairs, separately warns about third-party works, and identifies its ordinary textual content as CC BY-SA 4.0. That is not a blanket licence for every asset hosted there. Attribution for the selected facts is retained as: **Ministerstwo Edukacji Narodowej / Gov.pl; selected and normalized for Magnolie Organizer, retrieved 30 November 2026.** The English/German labels are display translations of short category names. [Gov.pl copyright notice](https://www.gov.pl/web/gov/prawa-autorskie)

## Files

- `source-profile.json`: routing profile for parent integration.
- `canonical-calendar.json`: reproducible local output, omitted from the package; its hash is the routing revision.
- `source-facts.json`: full positive facts, region mapping, scope and provenance.
- `source-manifest.json`: original-source capture metadata and hashes.
- `verification.json`, `profile-verification.json`: check results.
- `build_facts.py`, `build_profile.py`, `fetch_sources.py`: reproducible scripts.
- `raw/`, `men-calendar-2025-2026-pdf.txt`, `men-calendar-2026-2027-pdf.txt`: local-only original/extraction evidence.

No claim of universal error-free data or complete worldwide holiday support follows from this bounded review.
