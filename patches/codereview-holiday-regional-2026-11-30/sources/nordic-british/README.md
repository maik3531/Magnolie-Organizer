# Regional school-calendar supplement: Denmark, Norway, United Kingdom

Issue #860; reviewed **30 November 2026**. This package adds real, dated school
facts to the reviewed 71-country product baseline. It adds **33 selectable school
scopes and 446 facts**, including school-start/end markers. It does not claim
complete regional or annual school coverage in any of the three countries.

## Deliverable and integration

`catalog-shard.json` is a schema-2 catalog with complete DK, NO and GB profiles.
`baseline-countries.json` freezes those three profiles from the 71-country product
patch handed over in review commit `4c011edcf74c1d8fcb3631e85ce01ca9f087d0ce`.
`school-facts.json` contains only the new, normalized facts and scope definitions.
`build.py` deterministically combines these two inputs.

| Country | New selectable school scopes | Added facts | Resulting profile scopes | Resulting profile rows |
| --- | ---: | ---: | ---: | ---: |
| Denmark | 5 | 89 | 6 | 131 |
| Norway | 3 | 59 | 5 | 107 |
| United Kingdom | 25 | 298 | 29 | 380 |
| Total | 33 | 446 | 40 | 618 |

The complete profile includes existing public holidays and existing Vejle/Oslo
school facts. These earlier facts must not be counted as new regional coverage.
No shared product file or generator is edited by this package.

Merge the three generated country profiles into the parent catalog after checking
that its baseline DK/NO/GB profiles have not acquired independent changes. Preserve
the other countries. Do not append this complete shard's old rows a second time.
The root integration owns all generated native/UI files and application tests.

Each new scope has `publicParentRegions`, EN/DE/original-language names and scope
notices. DK/NO use the already nationwide public rows, represented by parent `""`.
Every Welsh school scope maps to `GB-WLS`, the Northern Ireland common calendar to
`GB-NIR`, the English councils to `GB-ENG`, and Edinburgh to `GB-SCT`. Existing GB
public rows include exactly their matching new child codes. Neither a school
scope nor an employer/school alternative is a new general public holiday.

`publicCoverage`, `publicYears` and `schoolCoverage` remain byte-for-byte equivalent
as data to the baseline. In particular **all three `schoolCoverage` maps remain
empty**. Published school-year dates do not authorize replacement of a whole
calendar year. `allowAllRegions` is false because distinct school authorities and
school levels are alternatives. Existing region rows and public divisions remain
selectable; selecting a public division alone does not union its school children.

## Exactly what is covered

### Denmark

Five additional municipal Folkeskole calendars: **Aarhus, Aalborg, Odense,
Roskilde and Kalundborg**, principally 2026/27 and 2027/28. Published summer 2026
and summer 2028 endpoints are included where available. Municipal primary/lower
secondary lessons are the scope; private/independent schools, upper-secondary
schools and SFO/childcare calendars are excluded. Vejle remains present from the
baseline.

Roskilde and Kalundborg publish different ends for summer 2028 (8 and 14 August).
These are separate choices. Aarhus's summer 2028 ending is not yet fixed, and
Odense gives only its beginning; no complete summer interval is invented. Aalborg
explicitly labels 25 June 2027 and 23 June 2028 as **last school days**. Those dates
are `EndOfLessons` markers, not vacation days; its summer 2027 interval starts the
following day and excludes the published 11 August return.

### Norway

**Trondheim municipal primary/lower-secondary schools**, **Rogaland county
upper-secondary schools**, and **Akershus public upper-secondary schools**.
All three provide 2026/27 and 2027/28 facts. The published Akershus 2028/29 start
also fixes the end of summer 2028; no other 2028/29 school year is imported.
Oslo's two school-level choices and their existing election-day distinction stay
unchanged.

Rogaland deliberately lacks Christmas and summer intervals: individual schools
choose those boundaries. Its common planning dates are explicitly pupil-free.
Akershus's 11 November 2026 teacher network day depends on the individual school;
10 November 2027 is expressly a pupil school day. Neither becomes a closure.
Municipal primary/lower-secondary schools never inherit a county upper-secondary
calendar. Kindergarten, SFO and adult education are excluded.

### United Kingdom

* **All 22 Welsh local authorities**, individually selectable, for maintained-school
  dates 2026/27 and 2027/28. Powys's 2026 Christmas/summer boundaries, differing
  2027 Christmas periods, and differing autumn starts remain distinct. Local INSET
  dates are not certified. The explicit Anglesey pupil closure on 1 September 2027
  is limited to Anglesey. Independent schools are excluded.
* **Northern Ireland's published common school dates**, including the 2026/27
  list and available 2026 periods. The scope label says school exceptions apply:
  the department permits individual schools to operate on those dates. The three
  optional TransformED closures are not imported without the school's decision.
  The start of summer 2027 alone does not establish its end. No unpublished
  2027/28 calendar is extrapolated.
* **Leeds council school calendar**, 2026/27 and 2027/28. Academies, free,
  foundation and voluntary-aided schools may choose different dates. School INSET
  dates are additional. Leeds's April spring break is kept separate from the 2027
  Easter bank-holiday interval.
* **Edinburgh council schools**, 2026/27 and 2027/28. Its April spring holidays,
  staff-only days and Victoria Day pupil closures are not Scotland-wide public
  holidays. Other Scottish councils and independent schools are excluded.

## Evidence and boundary decisions

`source-manifest.json` records **18 downloaded and SHA-256 checked primary-source
resources**, including two officially linked ICS calendars. Every active new
source has its actual original-byte checksum. Raw HTML/PDF/ICS and entire
third-party pages are not distributed. The shipped JSON is our own factual
normalization, not a reproduction of those pages. Source links and retrieval
metadata remain attached.

**Birmingham remains inactive:** both the council page and its official linked
admissions PDF could not be captured directly (HTTP 403). The page's date table was
available through primary web-search extraction. Its 15 provisional facts and
source links are preserved in `inactive-research.json`, explicitly excluded from
`school-facts.json` and the active shard. The source has no claimed raw-file hash;
our own factual normalization is never substituted for an original checksum.
These provisional facts do not count toward the 33 active new scopes or 446 facts.

Three concrete source differences required judgment:

1. GOV.WALES's Wrexham 2027/28 paragraph starts Christmas holidays on 20 December
   while ending term on 22 December. The linked **Wrexham council PDF** confirms
   the last term day as 22 December and next start as 6 January. The emitted
   interval is therefore **23 December 2027–5 January 2028**, explicitly derived
   between those teaching boundaries. The contradictory 20 December is rejected.
2. Trondheim's HTML lists winter 2028 as **21–27 February**. Its ICS expresses
   weekdays only, ending exclusively on 26 February, hence inclusive 25 February.
   The explicit inclusive HTML interval is retained. The difference concerns the
   trailing weekend and is recorded; the feed is not silently substituted.
3. Aarhus's HTML includes **1 May 2028** but the ICS omits it. The HTML fact is
   retained. The ICS's one-day summer-start marker on 24 June 2028 is not a claim
   of a one-day summer vacation. Its Ascension 2028 interval combines two HTML
   entries, which are compared as date coverage.

For explicit holiday intervals, published inclusive dates are preserved, including
whether the source includes adjacent weekends. For gaps between published term or
school boundaries, only the dates strictly after the last teaching day and before
the next first day are emitted; `publishedBoundaries` preserves the arithmetic.
This is date normalization, not prediction. Start/end markers retain their marker
types and do not become full-day absence events. Edinburgh's final-day dismissal
time is not inferred.

The two machine-readable sources are promising inputs for future refreshes, not
blind imports: Trondheim's feed mixes school, kindergarten/SFO and discretionary
leave, and both feeds contain markers or differences from their HTML pages. The
Sami-day permission entry in Trondheim is not a generic pupil closure.

## Reproduction and verification

From this directory, using Python's standard library:

```sh
python3 build.py --check
python3 verify.py
python3 build.py --check --capture-dir /absolute/private/capture-directory
python3 verify.py --capture-dir /absolute/private/capture-directory --report verification-results.json
```

The first two commands are explicitly facts-only. With the original private
captures, hashes must match; a missing/mismatched captured resource fails. The inactive Birmingham research is not checked as an available capture.
For a new live fetch, use `fetch_sources.py --capture-dir /outside/this/package
--report /new/fetch-report.json`. Changed live pages need renewed review; this
command cannot overwrite the reviewed manifest. No new fetch is needed to run
the deterministic facts checks.

The recorded run passed **3,944 structural/scope/boundary assertions**, including
preservation of all previous rows, exact child-public inheritance and unchanged
replacement certificates. It also compared **241 Welsh intervals directly with
the captured official HTML**, corroborated **16 Aarhus intervals against ICS
exclusive endpoints**, and checked all 18 available raw hashes. These counts
describe this data review, not native UI or online-provider application tests.
All **13 deliberate bad mutations** were rejected (nationalization, scope union,
wrong public parent, old-row loss, excessive replacement coverage, wrong Powys/
Wrexham dates, optional closure promotion and inclusive/exclusive boundary errors).

## Remaining limits

This is a finite extension, not all DK/NO/GB municipalities, school types or
future school years. Copenhagen/Bergen/Vestland guidance has local school-choice
caveats and is not promoted to binding national or municipal-wide coverage here.
Unresolved or unpublished endpoints are left open. School vacations and festival
identity are separate concerns; no cultural watermark rule, general work-free
entitlement, half-day public rule or substitute-holiday identity is changed.
