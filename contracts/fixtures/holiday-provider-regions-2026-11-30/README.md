# Original regional provider responses — #860

32 unmodified JSON responses from [OpenHolidays API](https://www.openholidaysapi.org/en/),
retrieved 30 November 2026 for sixteen explicit 2026 Public/School scope queries.
`source-manifest.json` binds every query, response status, size and SHA-256.
The actual native Python, C#, Swift and Kotlin parsers consume these bytes in
regression tests. The expected public/school differences are independently
transcribed in the tests; a response is not manufactured from the product catalog.

OpenHolidays processed data is licensed under [ODbL 1.0](https://www.openholidaysapi.org/en/faq/).
See the included licence. These captures contain 301 source rows; row counts
do not assert complete school years, all school types or all local customs.
The larger dated 142-response provider inventory, original regional metadata,
reviewed name corrections and source verifier are in the associated regional
review package.

Distinct public types remain distinct: Portuguese municipal `Optional` rows
are not promoted to `Public`; last-school-day markers do not become holidays.
Portugal's different grade-dependent nationwide summer intervals remain a known
cohort-selection gap, tracked explicitly in the existing monitoring.
