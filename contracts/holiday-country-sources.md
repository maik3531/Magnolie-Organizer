# Calendar countries and official finite-year sources

Refs #860. Reviewed 2026-11-30. Interface language, calendar country,
administrative region, school authority and employment schedule are different
choices. Translating the interface does not certify a calendar for every country
where that language is used.

## Selectable calendars

The shared desktop calendar and native first-run country lists contain 71 codes:

`AD AE AL AT AU BE BG BH BY CA CH CN CZ DE DJ DK DZ EE EG ES FR GB HR HU IE IN IQ IT JO JP KM KW LB LI LT LU LV LY MA MC MD MR MT MX NL NO NZ OM PL PS PT QA RO RS RU SA SD SE SI SK SM SO SY TD TN TR UA US VA YE ZA`

The original twelve countries remain. The additional OpenHolidays countries are
`AD AL BG BY EE HR HU IE LT LV MC MD MT MX PT RO RS SE SI SK SM VA ZA`.
Both 2026 and 2027 contained positive public-holiday records in their captured
country queries. This is evidence of data availability, not proof that every
municipal calendar or every school period is complete. Regional rows without a
matching selectable area remain qualified information under the existing
geographical rules. An empty answer never authorizes deleting cached entries.

Brazil is listed by OpenHolidays but has no public or school records in the
captured 2026/2027 responses, so this change does not advertise it as usable.
The follow-up adds 32 individually reviewed country profiles. Their available
dates, selected employment or regional scope and certified coverage are separate.
A selectable country does not claim complete public or school calendars for all
of its regions. The table below and the visible source/scope notices state the
actual boundaries. Arabic-speaking countries have separate profiles.

### Desktop selection inventory, 29 December 2026

Both desktop calendar settings lists contain 1,203 distinct area or calendar
codes across the 71 countries. The November supplement below is a historical
snapshot. The current lists contain 794 codes from `holiday-provider-regions.json`,
243 choices from the 36 official profiles, 78 Czech and 16 Polish codes, and
72 choices for Austria, Belgium, France, Germany, the Netherlands and Switzerland.
These counts describe the settings lists, not certified years or a list of
school holidays. The official catalog now has 3,143 dated entries; transferred
working days remain separate.

`holiday-source-routing.json` handles Polish and Czech school breaks separately.
Select the province for the [Polish MEN calendar](https://www.gov.pl/web/edukacja/kalendarz-roku-szkolnego)
or the school location for the [Czech MŠMT calendar](https://msmt.gov.cz/vzdelavani/organizace-roku).
Both supply published periods only, not annual replacement authority. The
hold on OpenHolidays school data for Poland does not suppress verified MEN
periods. Public holidays still use OpenHolidays in both countries.

## France: school-calendar cross-check (2026-12-29)

Source: DNE, Ministère de l’Éducation nationale, [Le calendrier scolaire](https://data.education.gouv.fr/explore/dataset/fr-en-calendrier-scolaire/),
updated 2026-10-01, [Licence Ouverte 2.0 (Etalab)](https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf).
The [ministry export](https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/exports/json?timezone=Europe%2FParis)
contains 2,587 rows. These are school-calendar dates in the publisher's
calendar, not instants to display in the user's time zone. The UTC export
agrees after conversion to Europe/Paris, including daylight-saving changes.
Ordinary breaks start **after** classes and classes resume **on** the stated
return date. Neither boundary alone proves a full day off. Teacher dates,
pupil dates, single-day closures and announcements are distinct.

* **Guyane (`FR-GY`):** The [2025 regional response](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&subdivisionCode=FR-GY&validFrom=2025-01-01&validTo=2025-12-31&languageIsoCode=FR)
  contains a 402-day `School`/`FullDay` row, 2024-03-29 through 2025-05-04
  (`833e17c3-66f2-4033-add3-c9a2b6952c4b`). The ministry lists separate
  boundaries for the 2024 Easter bridge (March 28/April 3), 2024 Easter
  break (April 20/May 2) and 2025 Easter break (April 17/May 5). The
  provider also returns the separate 2025 full days, April 18–May 4.
  Do not infer a corrected range, delete cached records or treat the
  contradictory response as evidence of full-year coverage.
* **Guadeloupe, Saint-Barthélemy and Saint-Martin (`FR-GP`, `FR-BL`, `FR-MF`):**
  The DNE entry for Easter 2026 has no population restriction. The
  [Académie de Guadeloupe](https://www.ac-guadeloupe.fr/media/18783/download)
  confirms that classes end on April 2 and resume on April 20. The
  [Guadeloupe](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&subdivisionCode=FR-GP&validFrom=2026-01-01&validTo=2026-12-31&languageIsoCode=FR),
  [Saint-Barthélemy](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&subdivisionCode=FR-BL&validFrom=2026-01-01&validTo=2026-12-31&languageIsoCode=FR)
  and [Saint-Martin](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&subdivisionCode=FR-MF&validFrom=2026-01-01&validTo=2026-12-31&languageIsoCode=FR)
  responses each list April 3–19 and an extra April 18–May 4 period
  (`e0c1d64e-3010-4a5d-a489-1eb4cc8eea3d`). Exclude only the latter
  full-day school period for those three subdivisions on retrieval.
  Do not merge the ranges or remove existing records.
* **Martinique (`FR-MQ`):** The [amended academic order](https://www.ac-martinique.fr/media/23142/download)
  of November 18, 2024, articles 1–3, supersedes the earlier calendar.
  Classes end on April 2 and resume on April 20, 2026, as in the DNE
  export. The [regional response](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2026-01-01&validTo=2026-12-31&subdivisionCode=FR-MQ)
  instead lists March 28–April 12 as full school holidays.
* **Mayotte (`FR-YT`):** DNE gives April 30 / May 18, 2026. The
  [local school calendar](https://lpo-chirongui.ac-mayotte.fr/Calendrier-officiel-Annee-scolaire-2025-2026-a-Mayotte.html)
  also shows the break in May, not from April 26 as in the
  [regional response](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2026-01-01&validTo=2026-12-31&subdivisionCode=FR-YT)
  (April 26–May 11). Do not extrapolate to the previous school year.
* **Saint-Pierre-et-Miquelon (`FR-SP`):** The [education service](https://www.ac-spm.fr/spip.php?article67)
  and DNE agree: classes end on the evening of October 21 and resume
  on November 3, 2025, and summer begins after class on July 2, 2026.
  The [2025 response](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2025-01-01&validTo=2025-12-31&subdivisionCode=FR-SP)
  starts the October 19–November 2 holiday before classes end. The
  [2026 response](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2026-01-01&validTo=2026-12-31&subdivisionCode=FR-SP)
  has a July 4 `EndOfLessons` marker. This finding does not apply to
  a `School` row on that day or to other islands' end-of-class dates.
  For these three territories exclude only the listed conflicting
  full-day rows on retrieval, without manufacturing replacements or
  changing older entries. Each 2027 regional query returned an empty
  array despite the ministry listing school breaks.
* **Corse (`FR-CO`):** The [2027 regional response](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&subdivisionCode=FR-CO&validFrom=2027-01-01&validTo=2027-12-31&languageIsoCode=FR)
  is empty. The ministry and the [Académie de Corse](https://www.ac-corse.fr/calendrier-scolaire-122048)
  distinguish the 2026 return of teachers (September 1) and pupils
  (September 3). The 2026/27 ordinary break boundaries are October 17 /
  November 2, December 19 / January 4, February 13 / March 1 and April 10 /
  April 26. The July 4, 2026 `EndOfLessons` marker is not a summer period.
* The [national provider query](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&validFrom=2025-01-01&validTo=2027-12-31&languageIsoCode=FR)
  contains no periods starting from September 2026 for `FR-CO`, `FR-GY`,
  `FR-GP`, `FR-MQ`, `FR-SP`, `FR-YT`, `FR-BL` or `FR-MF`. For Saint-Martin
  and Saint-Barthélemy some ministry rows specify a pupil population under
  Guadeloupe; do not copy all Guadeloupe dates to either island. Réunion
  (`FR-RU`) has later rows, but a start marker for the 2027 austral winter
  break does not establish the end date.

This comparison does not switch France to a national replacement calendar,
change public holidays or confer cache deletion authority.

### Metropolitan school zones A, B and C (2026-12-29)

For each zone we compared the three individual calendar-year responses
(2025–27) with the DNE export above. Examples for 2026:
[A](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2026-01-01&validTo=2026-12-31&subdivisionCode=FR-ZA),
[B](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2026-01-01&validTo=2026-12-31&subdivisionCode=FR-ZB),
[C](https://openholidaysapi.org/SchoolHolidays?countryIsoCode=FR&languageIsoCode=FR&validFrom=2026-01-01&validTo=2026-12-31&subdivisionCode=FR-ZC)
(OpenHolidays, ODbL). All 8, 11 and 5 academies respectively agree within
each zone. Use pupil dates (`Élèves`) rather than the earlier summer return
for teachers. Compare whole days between the end of classes and their
resumption, including the portions of both Christmas breaks in the year.

In 2025 and 2026 the service covers both ends of each year but returns six
of the seven expected periods. The Ascension break is missing: May 30 to
June 1, 2025 and May 15–17, 2026, following the Thursday public holiday.
A public holiday is not proof of the remaining days off school. Do not
replace the cached school year without both Christmas portions, winter,
spring, the Ascension break, pupil summer and autumn for that zone.

In 2027 the ministry lists a single May 7 bridge day; the service reports
May 6–9. Its July 3 end-of-classes marker does not give a summer interval.
Autumn and Christmas starting in 2027 are also absent. Merge positive
entries only. These checks do not generate dates or change public holidays.

### Alsace and Moselle (2026-12-29)

Select **Bas-Rhin (67)** `FR-GE-BR`, **Haut-Rhin (68)** `FR-GE-HR` or
**Moselle (57)** `FR-GE-MO` explicitly. These are [OpenHolidays subdivisions](https://openholidaysapi.org/Subdivisions?countryIsoCode=FR&languageIsoCode=FR)
(OpenHolidays, [ODbL](https://www.openholidaysapi.org/en/faq/)), not the
ISO codes `FR-67`, `FR-68`, `FR-57`. Neither a French address nor Zone B
alone establishes local public holidays.

The [education directory](https://data.education.gouv.fr/explore/dataset/fr-en-annuaire-education/)
(DNE, 2026-12-29, Licence Ouverte 2.0) assigns 67 and 68 to Strasbourg and
57 to Nancy-Metz. Both are in [Zone B](https://www.education.gouv.fr/calendrier-scolaire-toutes-les-dates-des-cours-et-des-vacances-100148).
Only school dates inherit `FR-ZB`. Each département's 2025–27 responses
match the Zone B school response, including the winter breaks across years.
This does not prove complete coverage: the ministry lists Ascension breaks
in 2025 and 2026 and a pupil summer break in 2027, whereas the provider
only marks the end of classes for that summer. Keep cached school periods.

The [government public holiday data](https://www.data.gouv.fr/datasets/jours-feries-en-france)
(data.gouv.fr, Licence Ouverte 2.0, retrieved 2026-12-29) and OpenHolidays
agree on 11 national dates and two local dates in each of 2025, 2026 and
2027. See [2026, Alsace-Moselle](https://calendrier.api.gouv.fr/jours-feries/alsace-moselle/2026.json).
Under [Code du travail L3134-13](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000006902635/)
26 December applies, but Good Friday depends on the municipality having
a Protestant church or a mixed church. The provider does not establish
this condition. Show information, not an unconditional day off.
[L3134-14](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000006902636/)
concerns shop opening in Moselle, not a blanket extension of the holiday.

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

The services dispatch the 36 generated official country codes before OpenHolidays. An absent
year is unavailable; it is never extrapolated or fetched from a different
provider. Responses retain all requested years, while emitting replacement
scopes only for published years and actual selected areas. The UI persists and
displays missing-year evidence, preserving older records.

US and GB country-only queries retain regional information, but confer neither
whole-country cache replacement nor full-day work-calendar applicability.
Selecting US-FED is a deliberate calendar choice. An address, an imported
`all_regions` flag or a UI-language change cannot grant it. GB public divisions and concrete school areas are separate selections. Combining
alternative GB areas is rejected; a regional parent does not union its school children.

## Data attribution

The UK calendar is derived from [GOV.UK Bank holidays](https://www.gov.uk/bank-holidays).
Contains public sector information licensed under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
Distributions containing the UK catalog must carry this attribution or link to it.

Data retrieved from [OpenHolidays API](https://www.openholidaysapi.org/en/) is
licensed under the [Open Database Licence (ODbL)](https://www.openholidaysapi.org/en/faq/).
The 23 additional OpenHolidays countries use that runtime provider. The bundled
official catalog now includes the additional finite profiles described below.
Their factual dates and original scope annotations retain individual source
URLs, hashes and attribution; full third-party source documents are not bundled.

## School calendars, half days and working-day exceptions

US, GB and RU have no universally applicable national school calendar in this
source. US and GB now have named, separately selectable school calendars;
selecting US-FED or a GB public division does not select those schools. RU still
uses local imports. The ordinary school visibility setting remains usable for
personally imported calendars. Missing provider data must not hide an existing
local school calendar or be described as proof that no school holidays exist.

TR contains four published school intervals in 2026 and two in 2027. The
2027-06-25 end of lessons remains a marker, not a vacation. The 2026 summer
interval conservatively ends on September 6 before the known September 7–11
orientation period for preschool/first-grade pupils; the differing September
7–13 interval is not imported as a universal break. No summer end or autumn
2027 period is guessed. `schoolYears` lists positive available years. In schema version 2, only the
separate `schoolCoverage` map can certify complete-year school replacement;
no scope certifies a complete school year in any of the 36 profiles in this snapshot.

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


## Further country and regional profiles (schema version 2)

The 32 added countries are CA, AU, NZ, DK, NO, IN, CN, JP, UA and the 23
separately listed Arabic-speaking profiles AE, BH, DJ, DZ, EG, IQ, JO, KM, KW,
LB, LY, MA, MR, OM, PS, QA, SA, SD, SO, SY, TD, TN, YE. Chad is included
separately from the 22 Arab League members; no assertion is made about a common
Arabic holiday calendar.

| Profile | Actual scope of this snapshot | School dates |
|---|---|---|
| Canada | Thirteen province/territory statutory calendars, an explicit federal labour-law scope and separate Québec Good Friday/Easter Monday choices. No invented uniform Monday substitution. Ontario, New Brunswick and the unresolved Québec choice have no annual coverage. | Named authorities, individual schools and school levels in all thirteen provinces/territories; 89 additional choices, never complete provincial or Canada-wide school coverage. |
| Australia | Eight states/territories with 33 explicit state, local show/Cup, regional and school scopes. Local substitutions do not leak to neighbouring areas. Unannounced 2027 AFL and local substitute dates remain absent. | Published state-school periods through 2028 where available (Tasmania through 2027), NSW east/west, ACT entering/continuing students, Gunbalanya and Tasmania north/south K–10; individual school exceptions remain local. |
| New Zealand | Actual national dates, Monday–Friday observed dates and twelve historical anniversary areas are alternative choices. Anniversary areas are not current ISO administrative regions. | Published fixed inter-term breaks through 2028; variable summer endpoints are not guessed. |
| Denmark | Ten named statutory holidays for each of 2026/2027. Constitution Day and other central-bank closing days remain `Bank`. Great Prayer Day is absent. Greenland/Faroe calendars are outside this profile. | Municipal school calendars for Vejle, Aarhus, Aalborg, Odense, Roskilde, Kalundborg, Hjørring, Svendborg, Kolding, Varde, Holstebro and Sønderborg. Only published intervals; no complete school year is certified. |
| Norway | National statutory dates 2026/2027; Constitution Day and Whit Monday coincide on 17 May 2027. Names remain distinct; work-time dates must not be double-counted. | Oslo primary/lower-secondary and upper-secondary calendars, Trondheim primary/lower-secondary, and Rogaland/Akershus upper-secondary are separate; local exceptions and after-school care remain outside their scopes. |
| India | Central Government administrative offices in Delhi/New Delhi only. The 2026 amendments are included; four moon-dependent 2027 dates remain `Observance`, and 2027 has no certified full-year coverage. No claim about Indian state or private-sector calendars. | KVS Chennai/Ernakulam breaks in separately selected school regions; no Delhi office-calendar inheritance. |
| China | Mainland State Council schedules 2026/2027; eleven explicitly transferred working days are separate from the fourteen holiday periods. Ethnic, local and employer additions are outside this national list. | Beijing compulsory/upper-level and Shanghai school calendars, principally 2026/27; no other municipality inferred. |
| Japan | Cabinet Office national dates 2026/2027, including substitute and citizens' holidays. 2028 public dates are unpublished in the reviewed snapshot. | Yokohama municipal compulsory-school breaks; the source-specific attached junior-high exception is retained. |
| Ukraine | Article 73 dates are informational. The reviewed martial-law extension runs to 29 January 2027 at 05:30 Kyiv time; later legal status must be rechecked. No guaranteed non-working days or annual deletion authority. | Local import required. |
| Arabic-speaking profiles | Individually sourced positive dates; public/private/administrative and community scopes stay distinct. This includes UAE federal/private calendars, Iraqi federal/Kurdistan/community selections and confirmed 2026 Eid periods. No profile certifies a complete annual public calendar. Chad is informational only. | Published UAE and Tunisian periods plus expressly scoped Egypt/Jordan/Kuwait/Syria ministry breaks and Sudan Gezira breaks; other schools and curricula remain separately open. |

`publicYears` and `schoolYears` indicate availability, not completeness.
`publicCoverage` and `schoolCoverage` map an exact scope code to certified years.
An empty map grants no deletion authority. A national map key is the empty
string, and does not automatically inherit into regional or school-area keys.
Danish/Norwegian national public coverage is deliberately not repeated under
school-area codes. Selecting a school area still imports the positive national
dates but cannot erase regional additions.

The two web consumers independently check native replacement scopes against the
generated maps. National official coverage may replace only national cached
rows; regional records require their own matching certified scope. This prevents
a national China refresh from deleting a local Xinjiang public holiday and
prevents a local school-area choice from making national public data complete
for that area's local holidays.

`allowAllRegions: false` excludes unions of alternative employment, observed-date,
community and local calendars, including imported settings and MCP calls. An
address subdivision cannot choose an official employment/school calendar. A
language change changes labels only. The common generated registry supplies all
four native country/region lookups, both web lists and both native setup lists.

`Observance` is informational and cannot cause an automatic public-holiday
work-time deduction. `PartDay` is distinct from a half day: Queensland Christmas
Eve starts at 18:00; Northern Territory/South Australia evening holidays start at
19:00. The exact hours and local scope stay in comments through cache, display,
HTML/ODS export and reopening. School start/end markers remain informational.

These additions do not claim complete municipal or school coverage. In
particular, US-FED remains a federal employee scope; it does not silently become
fifty US state calendars. Existing online-provider corrections and holds,
including the Polish school-year hold, remain in effect.


## Shared cultural festival identities

`contracts/holiday-festival-identities.json` is a separate decorative registry.
Its 98 explicit rules cover 52 selected country calendars in the reviewed
2026–2028 window (the bounded IQ/PS source-specific rules currently cover 2026).
`christmas` and `christmas-eve` are distinct identities in the same motif family
and reuse the existing `santa` vector. The shared generator embeds the same
registry in both `appearance.js` files; the normal Mac/Tablet projections inherit
it. The runtime matches an explicit country, optional scope, date and valid year.
It never classifies translated calendar names or provider types to choose a motif.

For example, Russian Christmas on January 7, Armenian Christmas in Lebanon on
January 6, Christmas in Japan/India on December 25 and the explicitly documented
Nordic `jul` dates reuse the same artwork. Japanese Christmas adds decoration
without creating a national public holiday. Current Ukrainian December practice
is not silently replaced by every old-calendar community's January date.

An observed day off is not a shifted festival: the US federal Christmas leave
date December 24, 2027 remains culturally Christmas Eve; UK/New Zealand/Australia
replacement holidays on December 27 do not acquire a second Christmas motif.
Boxing Day, Nativity of Mary, school Christmas breaks, status notices and a generic
`Observance` record are not shared Christmas identities. A separate reviewed
festival rule can still coincide with such a record; the record itself grants
no motif authority. All four Advent Sundays remain on their own existing
country/date rules and do not follow from merely enabling Christmas.

The source-backed country assignments and intentionally absent community
defaults are documented in the review package's `sources/cultural-festivals`.
The 35 included OpenHolidays JSON captures are expressly attributed under ODbL;
other cultural source pages remain outside the public package. The registry has
no public/school replacement authority and never changes work-time projections.


## Regional supplement, 30 November 2026

The selectable total remains 71 countries, with 1,100 explicit region/calendar
choices. These are not 1,100 fully certified administrative jurisdictions: they
include school authorities, individual schools, pupil cohorts, historical areas
and employment alternatives. The official catalog contains 36 profiles, 237
choices and 3,028 dated rows. The supplement adds 1,721 rows, including twelve
compatible copies of existing ACT/Tasmania school facts.

`holiday-provider-regions.json` separately binds 794 actual OpenHolidays codes:
Italy 126, Spain 76, Portugal 328, Romania 42, Slovenia 214 and Slovakia 8.
The provider's real parent relationships are explicit; a matching string prefix
is not a relationship. Country changes clear a previous country's region.
A parent Public/School row can apply to an explicitly selected descendant; a
municipal feast never becomes a province-wide feast, and sibling areas remain
separate. The export/sync projection includes the selected applicable child code
so exact-scope native consumers preserve the same holiday. Stored source rows
are unchanged. An empty region is not permission for a regional work-time claim.

Original provider labels and local-language fallbacks remain visible. Five
reviewed Spanish label corrections use other unambiguous language labels in the
same original response identity (Fuerteventura, Ávila, Girona and Soria); raw
responses remain unchanged. Source provenance and the correction list are in the
regional review package. Names are not claimed to have 20 human-reviewed translations.

Official `publicParentRegions` is a declaration for the integration step, not a
runtime wildcard. Only existing, non-national Public rows with an explicit
matching parent acquire the new child code. No school dates or coverage years
are inherited. Ontario school choices receive the relevant Ontario Public rows;
Québec schools do not union the alternative Good-Friday/Easter-Monday employee
calendars; US schools do not inherit US-FED. The integrated catalog is independently
reconstructed from the unchanged baseline and three disjoint source shards.

Thirty-one school `PartDay` records retain source comments such as “three hours
early”. If the authority gives no absolute clock time, none is invented. These
one-date records remain informative, cannot become a full/half-day absence and
cannot deduct working time. Absolute public `PartDay` times retain their strict
validation. `BackToSchool`/`EndOfLessons` remain markers.

The 142-response online inventory is a dated availability audit, not proof of
complete years. All new official annual-coverage keys are empty. In particular,
Portugal still requires exclusive pupil-cohort choices: the provider returns
three different summer intervals for different grades, distinguished only by
comments. Selecting a municipality does not resolve that open limitation.
The Polish school-year hold for 2026/2027 and separate CZ/PL provider work remain
in force. Missing, inaccessible and unreviewed sources are different states;
none means “there are no holidays”.

## Regional Easter and independent Advent rules

`holiday-cultural-calendar.json` adds 18 explicit Easter rules across 17 selected
countries for 2026–2028, using the same `easter` identity and `eggs` vector for
western/orthodox dates. Spanish Monday rules apply only to the documented
Catalonia, Valencia, Balearic and Murcia scopes and their actual descendants;
Murcia has an additional Sunday rule. Switzerland, Liechtenstein and Luxembourg
do not receive an automatic Monday motif from the Sunday rule. Romania/Ukraine
use the reviewed orthodox dates, without asserting that every resident observes
the same tradition.

Four separate Advent rules cover Denmark, Norway, Sweden and Luxembourg in the
reviewed 2026–2028 window; the existing DE/AT history is preserved. No public
holiday record is required. Empty/offline provider responses cannot suppress
these documented motifs, and Public/Bank/School rows cannot create one. On
24 December 2028, independently valid Christmas-Eve and fourth-Advent motifs
remain combined. The 98-rule Christmas registry is byte-for-byte unchanged.

The accompanying 71-country coverage ledger stays open. Unenabled customs are
unreviewed or out of scope, not disproved. Complete source coverage, installed
GUI/device acceptance and product takeover remain separate monitoring items;
a successful finite test suite cannot close those outstanding items.
