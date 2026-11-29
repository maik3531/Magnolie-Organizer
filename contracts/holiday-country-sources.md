# Calendar countries and official finite-year sources

Refs #860. Reviewed 2026-11-29. Interface language, calendar country,
administrative region, school authority and employment schedule are different
choices. Translating the interface does not certify a calendar for every country
where that language is used.

## Selectable calendars

The shared desktop calendar and native first-run country lists contain 39 codes:

`AD AL AT BE BG BY CH CZ DE EE ES FR GB HR HU IE IT LI LT LU LV MC MD MT MX NL PL PT RO RS RU SE SI SK SM TR US VA ZA`

The original twelve countries remain. The additional OpenHolidays countries are
`AD AL BG BY EE HR HU IE LT LV MC MD MT MX PT RO RS SE SI SK SM VA ZA`.
Both 2026 and 2027 contained positive public-holiday records in their captured
country queries. This is evidence of data availability, not proof that every
municipal calendar or every school period is complete. Regional rows without a
matching selectable area remain qualified information under the existing
geographical rules. An empty answer never authorizes deleting cached entries.

Brazil is listed by OpenHolidays but has no public or school records in the
captured 2026/2027 responses, so this change does not advertise it as usable.
Other languages and territories, including Danish/Norwegian, Hindi, Chinese,
Japanese, Arabic and Ukrainian populations, are covered in the accompanying
country/source audit. That inventory does not silently turn an unverified
calendar into a selectable supported service.

## Official sources for US, GB, RU and TR

`holiday-official-catalog.json` is the single reviewed source of truth. It
contains issuing-authority URLs, captured-source hashes, the original reviewed
year-manifest hashes and exact dated rows. `tools/generate_holiday_catalog.py`
projects it into four native constants. `--check` detects any divergence.
There is no new runtime package or paid API requirement.

| Country | Published years in this snapshot | Selection and meaning |
|---|---|---|
| US | 2026–2028 | OPM federal employees with a Monday–Friday schedule. `US-FED` is an explicit employment-calendar scope, not an ISO state code. |
| GB | 2026–2028 | GOV.UK bank holidays, selected independently for England (`GB-ENG`), Wales (`GB-WLS`), Scotland (`GB-SCT`) and Northern Ireland (`GB-NIR`). |
| RU | 2026–2027 | Federal statutory holidays plus official substitute/transferred rest days for the standard five-day working week. Regional and employer additions are outside this calendar. |
| TR | 2026–2027 | Diyanet's published annual public holidays under Law 2429, including three half-day starts at 13:00 per year. Selected published MEB school periods are additional positive data. |

Primary authorities:

- US: <https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/>
  and its linked `holidays.ics`.
- GB: <https://www.gov.uk/bank-holidays> and
  <https://www.gov.uk/bank-holidays.json>.
- RU: Labour Code Article 112 as published by the labour ministry; official
  transfer decrees published under document identifiers `0001202509240023`
  and `0001202609180037`; corroborating 2027 notice at
  <https://www.meteorf.gov.ru/press/newsactual/45104/>.
- TR: <https://vakithesaplama.diyanet.gov.tr/icerik.php?icerik=158>,
  <https://vakithesaplama.diyanet.gov.tr/icerik.php?icerik=159>,
  <https://vakithesaplama.diyanet.gov.tr/2429_kanun.php> and the MEB school-year
  announcements linked in the catalog.

The services dispatch these four country codes before OpenHolidays. An absent
year is unavailable; it is never extrapolated or fetched from a different
provider. Responses retain all requested years, while emitting replacement
scopes only for published years and actual selected areas. The UI persists and
displays missing-year evidence, preserving older records.

US and GB country-only queries retain regional information, but confer neither
whole-country cache replacement nor full-day work-calendar applicability.
Selecting US-FED is a deliberate calendar choice. An address, an imported
`all_regions` flag or a UI-language change cannot grant it. The GB aggregate
view identifies the constituent countries of regional holidays.

## Data attribution

The UK calendar is derived from [GOV.UK Bank holidays](https://www.gov.uk/bank-holidays).
Contains public sector information licensed under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
Distributions containing the UK catalog must carry this attribution or link to it.

Data retrieved from [OpenHolidays API](https://www.openholidaysapi.org/en/) is
licensed under the [Open Database Licence (ODbL)](https://www.openholidaysapi.org/en/faq/).
The 23 additional OpenHolidays countries use that runtime provider. The bundled
official catalog contains only the four calendars described above.

## School calendars, half days and working-day exceptions

US, GB and RU have no universally applicable national school calendar in this
source. The ordinary school visibility setting remains usable for personally
imported local calendars, with the label “Show imported school holidays”.
Automatic retrieval of nonexistent national school periods stays disabled at
the request boundary. Those are separate concerns: a provider limitation must
not hide an existing local school calendar.

TR contains four published school intervals in 2026 and two in 2027. The
2027-06-25 end of lessons remains a marker, not a vacation. The 2026 summer
interval conservatively ends on September 6 before the known September 7–11
orientation period for preschool/first-grade pupils; the differing September
7–13 interval is not imported as a universal break. No summer end or autumn
2027 period is guessed. `schoolYears` is empty for all four official calendars,
so positive periods never certify complete-year school replacement.

The six TR half days retain `HalfDay` and their 13:00 comment through cache,
display, print, ODS and reopening. They do not become full-day public holidays
in work-time projections. Coincident named public holidays are both retained.
A genuine school period can overlap a genuine public holiday.

RU's February 20, 2027 working Saturday is retained as source evidence in
`workingDayOverrides`, not as a holiday. The existing work-time model does not
apply this exception automatically. The country settings explicitly identify
the date and tell the user to adjust working time separately. This source does
not claim a complete employment scheduling engine.

## Language, updates and validation

Country names follow the actual interface language using Intl/CLDR with gettext
fallback. Native setup names and all new explanatory strings are translated in
the 19 non-English catalogs. Official names use a provided language map,
otherwise English/canonical source text. RU/TR names have native-language maps;
US/GB names preserve their official English spelling. A translated interface
does not invent translated source records.

Updating a year requires new captured official evidence, comparison against the
issued dates/scopes, rebuilding the canonical JSON and regenerating all native
constants. New years are not enabled merely because a generic API returns 200.

The source audit found concrete reasons not to substitute Nager Community v4
here: its captured US/GB dates omitted observed substitutes, RU omitted January
8 and official transfers, and TR 2027 had differing tentative religious dates
and no half days. Its country inventory also cannot establish school-period or
working-day coverage.

Verification exercises the actual Python/C#/Swift/Kotlin service entry points,
official source manifests, invalid-country/region rejection, absent years,
native packaging inclusion, both full desktop scripts, real Python adapter
replies, source hints, region selection, local school visibility, normal save
acknowledgement/reopen, print, ODS and work-time holiday projections. Compiler
and host proofs remain distinct from installed application/device acceptance.
