# #860 – Czech school-holiday source acceptance

Checked 28 November 2026; Magnolie basis `8ee499806c1be41cf394045ce8bb4b0489bc31dc`.

The Czech ministry assigns spring breaks by school district and two separate Prague school areas, not by the 14 top-level regions or UI language. Official calendars: [2026/27](https://msmt.gov.cz/organizace-skolniho-roku) and [2027/28](https://msmt.gov.cz/vzdelavani/organizace-roku/organizace-skolniho-roku-2027-2028-v-zs-ss-zus-a-konzervatorich). The periods in the audit are independently transcribed from those calendars; provider codes mapped to district identities through the subdivision file. Coverage concerns primary/secondary/art schools and conservatories in the cited calendars, not preschool or every individual school.

Source: OpenHolidays API Data, ODbL 1.0, [commit a42b397470b265d3f588fe4d8ec59db04e1e9678](https://github.com/openpotato/openholidaysapi.data/tree/a42b397470b265d3f588fe4d8ec59db04e1e9678), `src/cz/subdivisions.csv` (Git blob `a439d86a75aa24e4ab2e644b752fd69cb86a732c`) and `src/cz/holidays/holidays.school.csv` (Git blob `519d22057a52f545e6e5e12de93840d5132fd1fb`). Provider data not bundled; obtain the files separately under the provider's license. See [license/FAQ](https://www.openholidaysapi.org/de/faq/). Source data is continually updated; repeat audit against a newly pinned revision before considering availability. No claim of a fixed publication cadence.

## Confirmed source-level results

- All 76 non-Prague districts have a distinct provider key and ISO key; all assigned spring periods in 2027 and 2028 match the official district group dates. Fourteen top-level administrative areas are not enough for school holiday selection.
- Prague uses only one subdivision `CZ-PR` (ISO `CZ-10`); two different school-area periods share short code PR, distinguished only by CSV comments. 2027: 22–28 February and 1–7 March; 2028: 6–12 March and 13–19 March. The ministry explicitly lists the municipal districts belonging to each area; a postal address or Prague city code does not establish school area. Do not enable a Prague-specific complete calendar on this basis. No inferred membership from names or language.
- Christmas intervals cross the calendar year; summer 2028 really ends 3 September under the official calendar. The 2027 provider autumn interval 27–29 October includes the 28 October public holiday; the ministry designates 27 and 29 October as school holidays. Keep public and school identities separate; no arbitrary subtraction in the product before the intended semantics are agreed.

## Reproduction and limits

```sh
node magnolie-organizer/pruefungen/audit_cz_school_source_860.cjs /path/to/subdivisions.csv /path/to/holidays.school.csv
```

Executed the exact audit function used in the proposed script in the JavaScript host against the two pinned GitHub source files: 37/37 checks passed; 5/5 deliberate corruptions detected. These are source acceptance checks, NOT proof of live API responses or product behavior; the successful comparison explicitly does not authorize Prague coverage. The test harness uses only the simple semicolon format present in the pinned inputs; it fails on changed header/field shape rather than silently accepting it. No native runtime, cache or product regression test was run. The actual API request could not be read via the available web interface. Both desktop application JS files returned empty content despite their blob IDs; git checkout DNS failed. No unbound product change is proposed. Windows provider `OpenHolidayData.cs` reads region codes and names, not this CSV comment; the Swift provider likewise works with explicit response scope. That inspection is not a reproduction of live API loss.

Next: inspect actual Prague and district API responses, including group metadata if offered; require explicit, verified school-area identity and conservative cache scope. Separate national holiday request from school scope. Do not enable a district menu or discard existing data before the GUI, native providers, setup, coverage, translations and handbuch are verified. This is an isolated source-check/test-infrastructure patch, not a complete #860 product patch.
