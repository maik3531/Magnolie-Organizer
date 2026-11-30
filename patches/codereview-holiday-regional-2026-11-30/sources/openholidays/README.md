# Captured OpenHolidays metadata and regional responses

Reviewed 30 November 2026 for #860. This package records 142 actual HTTP 200
responses: countries/languages and subdivisions, school groups, public dates
and school dates for the 35 online-provider countries already selected in the
product. The API inventory's extra Brazil entry does not silently add a product
country. Positive rows are availability evidence, never a complete-year promise.

`raw/` retains all 142 original responses as individual JSON files, with exact
bytes and hashes in the unchanged `source-manifest.json`. No archive or encoded
archive is needed to verify the public original bytes. The responses total
2,585,448 bytes; the largest individual response is 659,418 bytes.
Processed OpenHolidays data is used under
[ODbL 1.0](https://www.openholidaysapi.org/en/faq/); the included licence and source
URLs are the attribution. No paywall, account session or credential is involved.

| New region registry | Exact selectable codes |
| --- | ---: |
| Italy | 126 |
| Spain | 76 |
| Portugal | 328 |
| Romania | 42 |
| Slovenia | 214 |
| Slovakia | 8 |
| **Total** | **794** |

`build.py` produces `contracts/holiday-provider-regions.json` from the captured
metadata and records actual ancestors rather than inferring code prefixes.
All six captured school-group responses are empty; no school group is silently
substituted with an administrative region. Names preserve original locality
spelling; 212 Slovenian entries explicitly document a Slovenian-to-display
fallback because the source has no English name. `name-corrections.json` records
five narrow Spanish label repairs using a different original-language value
within the same identity: Fuerteventura twice, Ávila, Girona and Soria. Original
source bytes and codes remain unchanged.

`verify.py` independently reconstructs the trees and label checks from original
JSON, checks all 142 hashes and original record counts, and rejects seven
deliberate registry corruptions. Three additional checks reject a missing
original file, changed original bytes and an unexpected JSON file. A separate
builder rerun must reproduce the entire registry and availability file byte for
byte. The verified output is `verification.json`; the independent source/tree
checks still total 3,350. `build.py` preserves all 142 response files when copying
a capture into this package; it does not publish just the selected region trees.

```sh
python3 verify.py --product-root /path/to/applied/product --report verification-rerun.json
```

The associated product fixtures contain 32 additional original responses for
16 concrete region queries (301 source rows). Actual adapters and both full
desktop consumers verify independent positive/negative dates for South Tyrol,
Trentino, Tuscany/Florence, Catalonia/Madrid, Portuguese municipalities, Romanian
counties, Slovenian areas and Slovak regions. The tests retain `Optional`,
`BackToSchool`, `EndOfLessons`, comments and original scope annotations.

Parent Public rows apply only to explicitly known descendants, and source rows
are never rewritten in the stored cache. The export/sync projection adds only
the selected justified child for existing exact-scope native consumers. A local
Florence holiday does not become a Tuscan holiday; a Canary ancestor does not
apply to the Balearics.

## Still open

`provider-availability.json` records counts for 2026–2028. Zero rows mean no
positive data in this captured query, not verified nonexistence and not necessarily
an unpublished source year. Other provider regions and school groups still need
their own explicit mapping/review. Portugal exposes grade-specific summer dates
only in comments, so a municipality choice does not select a single pupil cohort.
Polish school retrieval remains blocked for 2026/2027 as in the prior product
patch. All these points remain in the 71-country monitoring inventory.
