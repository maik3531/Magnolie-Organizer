# US/GB holiday expansion — verified source handoff for #860

Audit date: 2026-11-29. The `canonical/` directory records the locally verified source-data handoff. Subsequent Python/C# adapter and packaging work is separately recorded in `adapter-handoff.json`; no external issue/branch write or package build was performed by this agent.

**Integration update:** the product contract now models the US federal employee calendar as the explicit selectable scope `US-FED`, with `nationwide: false` and `regions: ["US-FED"]`. The source-reference files below describe the OPM geographic federal scope before that product-specific refinement. Shipping data comes from `contracts/holiday-official-catalog.json` and its generated constants, not a blind import of these source-reference files. Country-only US and GB responses retain information without countrywide replacement authority. The complete Python adapter passed 22 new cases in the final targeted run, including one foreign-country mutation per US/GB/RU/TR and installed payload checks for Debian/RPM/Flatpak/AppImage. The 44 existing holiday cases passed in the preceding unchanged-online-path run. The 13 new C# catalog cases are prepared with current source hashes; their compiler run is pending CI.

## Deliverable and reproducibility

Run `python3 build_verified_manifests.py` in this directory. It uses only the saved raw source responses, verifies their SHA-256 values, recreates all six country/year JSON files, and writes `verification-results.json` and `comparison.json`. Result: **379 passed source-data checks, zero failures**. These are source shape, date, scope and boundary checks; they do not substitute for desktop/native adapter, cache, GUI, printing or time-projection regression tests.

`canonical/manifest.json` binds each generated file by SHA-256. Each dataset includes original source URL, response hash, UTC retrieval timestamp, verified scope and normalized entries. Required entry fields are `von`, `bis`, `name`, `art`, `providerType`, `temporalScope`, `comment`, `nationwide`, and `regions`. Additional provenance records the GOV.UK source division or OPM schedule year and original holiday date.

| Calendar year | England | Wales | Scotland | Northern Ireland | US federal observed dates |
|---|---:|---:|---:|---:|---:|
| 2026 | 8 | 8 | 10 | 10 | 11 |
| 2027 | 8 | 8 | 9 | 10 | 12 |
| 2028 | 8 | 8 | 9 | 10 | 10 |

England and Wales share eight source records each year. Thus the GB files have 28, 27 and 27 source entries, each explicitly assigned to its division; selecting England or Wales yields eight records, not sixteen. No unfiltered union of all British regional holidays may be represented as a nationwide calendar.

## Primary source strategy

### United Kingdom: GOV.UK first

The official machine-readable source is [GOV.UK bank-holidays.json](https://www.gov.uk/bank-holidays.json), with `england-and-wales`, `scotland` and `northern-ireland`. Map these exactly to `GB-ENG` + `GB-WLS`, `GB-SCT`, and `GB-NIR`. The application country code should be `GB`; “UK” and “England” may be search aliases, not substitute country or region identities.

The source `date` is already the actual bank-holiday date, including substitutes. Preserve `notes` in `comment`. The boolean `bunting` is not a holiday/nonholiday, working-time, completeness or confidence flag. Good Friday legitimately has `bunting: false`.

Critical verified dates include Scotland's extra **15 June 2026** World Cup holiday, Northern Ireland's **13 July 2026** Boyne substitute, Scotland's **4 January 2027** substitute for 2 January, and **27/28 December 2027** across all three source divisions. The exceptional Scottish holiday is independently confirmed by the [Scottish Government](https://www.gov.scot/publications/bank-holidays/) and its [5 February 2026 proclamation announcement](https://www.gov.scot/news/world-cup-bank-holiday-confirmed/).

The GB normalized entries use `providerType: Public`, `temporalScope: FullDay`, and their exact regions. “Bank holiday” is the British calendar category; mapping this phrase automatically to the bank-sector-only `Bank` type would lose ordinary British public holidays. The [Scottish Government](https://www.gov.scot/publications/bank-holidays/) also distinguishes local public holidays and says there is no general requirement for every business to close. The dataset promises the published bank-holiday list, not all local holidays or a universal paid-leave entitlement.

### United States: OPM federal calendar first

The authoritative machine-readable source is [OPM holidays.ics](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/holidays.ics), linked from [Federal Holidays](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/). Its `DTSTART;VALUE=DATE` already encodes the observed date for the stated federal employee work schedule. Parse it as a date without timezone conversion. Preserve the schedule year from the description, but select records by actual `DTSTART` calendar year.

This distinction is essential for **31 December 2027**, which is the substitute for **1 January 2028**. Therefore the 2027 calendar contains twelve observed federal holidays and the 2028 calendar ten. Other verified substitutes are **3 July 2026**, **18 June 2027**, **5 July 2027**, **24 December 2027**, and **10 November 2028**. The full raw ICS is saved, not merely copied dates from a search snippet.

The selected scope is **US federal holidays — OPM, federal employees with a Monday–Friday work schedule**. The normalized records use `providerType: Public`, because neither `Bank` nor `Optional` describes this statutory federal category accurately. `nationwide: true` describes the geographic federal scope; it does not broaden the affected employee population. All entries carry `calendarScope: US-FEDERAL-OPM` and a scope comment, and the dataset repeats that restriction in `verifiedScope`.

**Integration requirement:** retain and display this federal scope. Do not silently turn these records into a claim of statutory leave for every US employee or every state. Time projections must use the explicitly selected federal calendar. If the product cannot preserve that scope, introduce a genuine authority-only informational category or defer whole-day projection; do not mislabel the federal days `Bank` or `Optional` as a shortcut. No state-holiday completeness claim is made.

The source also contains geographically restricted Inauguration Day in other years. The delivered 2026–2028 datasets contain no such record; an adapter supporting arbitrary years must not promote this exception to a nationwide holiday.

## Nager.Date v4: useful supplement, insufficient observed-calendar replacement

All six US/GB API queries for 2026, 2027 and 2028 returned HTTP 200 and are saved as `nager-v4-COUNTRY-YEAR.json`. The source [README](https://github.com/nager/Nager.Date) and [v4 examples](https://github.com/nager/Nager.Date/blob/main/doc/examples/rest-api.md) identify the current endpoint as `/api/v4/Holidays/{countryCode}/{year}` on `nagerholidays.com`; v3 reaches EOL on 2027-01-31.

The fetched [Community v4 OpenAPI schema](https://nagerholidays.com/openapi/community-v4.json) and actual responses contain exactly `date`, `name`, `countryCode`, `nationalHoliday`, `subdivisionCodes`, and `holidayTypes`. `name` is English. There is no language parameter, `localName`, `observedDate`, date-confidence field or school-vacation endpoint. The README's wider library discussion of rough/tentative dates must not be mistaken for fields supplied by this response.

The maintainer explicitly confirms in [issue #1141](https://github.com/nager/Nager.Date/issues/1141#issuecomment-5702957516) that Community v4 returns the original date. `observedDate` is present in the [Pro schema](https://nagerholidays.com/openapi/pro-v1.json), which was also downloaded for schema inspection. No Pro holiday request or subscription was made.

Examples of why a direct v4 substitution fails:

| Case | Community v4 original date | Official observed calendar date |
|---|---|---|
| US Independence Day 2026 | 2026-07-04 | 2026-07-03 (OPM) |
| US Juneteenth 2027 | 2027-06-19 | 2027-06-18 (OPM) |
| US Christmas 2027 | 2027-12-25 | 2027-12-24 (OPM) |
| US New Year 2028 | 2028-01-01 | 2027-12-31 (OPM) |
| GB Christmas 2027 | 2027-12-25 | 2027-12-27 (GOV.UK) |
| GB Boxing Day 2027 | 2027-12-26 | 2027-12-28 (GOV.UK) |

Each Nager US response has 17 records. Only ten have both `nationalHoliday: true` and `Public`. Columbus Day is nationally marked `Bank` but regionally marked `Public`; OPM includes it as a federal holiday. A national/Public filter therefore cannot recreate the federal calendar. Good Friday has distinct regional `Public` and Texas `Optional` records, which must remain semantically separate. Truman Day's `School` + `Authorities` tags do not make this a complete school-vacation calendar.

First-level subdivision support also does not prove complete state calendars. **Massachusetts Patriots' Day, 20 April 2026 / 19 April 2027**, is absent from these Nager responses, while present in the [official Massachusetts list](https://www.sec.state.ma.us/divisions/cis/holiday-info.htm) and [Trial Court calendar](https://www.mass.gov/info-details/trial-court-legal-holidays). Massachusetts also keeps Saturday holidays on Saturday, unlike the federal Friday substitute. The court calendar specifically has no substitute closure for Juneteenth and Christmas in 2027. Never apply the OPM shift rule indiscriminately to state calendars.

Provider implementation files are pinned to upstream tree/commit `9869029a233452703abc56f27d937a2892d5b4b1`. This records inspected source provenance; it does not claim the hosted API runs that exact commit.

## School holidays: concrete source boundaries

| Area | Official source | Safe scope and remaining work |
|---|---|---|
| England/Wales | [GOV.UK school dates](https://www.gov.uk/school-term-holiday-dates) | Local-council lookup, not one national period list. [Academies](https://www.gov.uk/types-of-school/academies) may set their own term times. Require council/school selection before claiming coverage. |
| Scotland | [mygov.scot](https://www.mygov.scot/school-term-holiday-dates), [Education Scotland](https://education.gov.scot/parentzone/my-school/general-school-information/term-dates/) | Local authorities determine dates; independent schools have their own calendars. Do not project one council's periods across Scotland. |
| Northern Ireland | [Department of Education](https://www.education-ni.gov.uk/articles/school-holidays) | Published 2026/27 regional framework exists. School discretion and training/development days remain. The exceptional additional closure dates are 25 Sep 2026, 25 Jan 2027, 4 May 2027. A later dedicated adapter could import this framework with exact scope and comments. |
| United States | [US Department of Education](https://www.ed.gov/about/ed-overview/federal-role-in-education?lang=en) | Education is primarily state/local. No nationwide vacation calendar was identified. Require actual district/school source and selection. |
| NYC example | [NYCPS 2026–27 calendar](https://www.schools.nyc.gov/calendar/2026-2027-school-year-calendar) | Covers NYCPS 3-K–12 with listed exceptions, not New York State or all US schools. Remote instruction, grade-specific closures and partial days cannot all be imported as full school holidays. |

No school periods were inserted into the US/GB public-holiday manifests. Their `schoolHolidays: not-covered` state is explicit. This is a concrete source limitation, not evidence of no holidays. A successful public-holiday query must not establish school-year completeness or clear an existing school cache.

## Adapter regression cases required next

1. GB region selection returns exactly the division counts above; England and Wales map to the same eight source records, Scotland alone receives 15 June 2026, and Northern Ireland alone receives St Patrick/Boyne days.
2. Preserve `Substitute day`, federal scope and original/observed distinction through provider callback, cache save acknowledgment, reopen, UI, print and time projection.
3. US 2027 contains 31 December from source schedule 2028; US 2028 must not invent an additional observed 1 January.
4. Keep the US federal scope visible; do not imply verified US state calendars. Massachusetts' different substitute rule and missing Patriots' Day are explicit negative fixtures.
5. Public and school acquisition/coverage are independent. Missing source years or incomplete scopes produce a qualified absence/error, never a manufactured all-country holiday list or a claim that no holidays exist.
6. Decode official date-only data without timezones. Reject malformed explicit type/scope/region fields rather than coercing an unknown value to a statutory full-day holiday.

## Retrieval limits recorded honestly

`request-manifest.json`, `source-request-manifest.json`, `official-request-manifest.json`, `extra-request-manifest.json`, and `openapi-request-manifest.json` preserve HTTP results, timestamps and raw hashes. The first OpenAPI attempt resolved under `/scalar/openapi/` and returned 403; the documented root `/openapi/` URLs subsequently returned valid schemas. The direct US Department of Education page returned 403, while primary-source web retrieval succeeded. The direct Massachusetts Secretary page returned a 212-byte anti-bot HTML shell despite HTTP 200; it is **not** treated as a captured full document. Its independent Massachusetts court source was downloaded successfully and contains the tested dates. No authentication or access-control bypass was used.
