# #860 – Scotland / Edinburgh: actual desktop classification and time-export projection

03.12.2026, bounded follow-up to source audit [7371883098](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7371883098); reservation [7373806064](https://github.com/maik3531/Magnolie-Organizer/issues/860#issuecomment-7373806064).
Pinned product main: `48cb36626967053dc7a2274b953ad49edd143e73`. No changes to product code, source catalog, selector, transport or motives.

## Executed

The pure V8 probe extracts 13 exact function declarations plus the actual LAENDER and holidaySourceRouting declarations from each of the two product anwendung.js blobs. The only injected context is minimal DATEN (selected region and actual canonical GB rows), identity translation helpers and no DOM. The real classifier and zeitKalenderProjektion code execute, not a reimplementation. Input blobs:
- Linux ec5f3fe5fb9328e273182517ba65ac4bf3fd8eca
- Windows 290a30d5d5772b3f8628e70acb93848a4fa9d4a1
- canonical catalog 8cc2b34395bd5b57cbb66de9bf695a01008a7007

118/118 assertions (59 per edition); all eight controlled mutations of product function bodies detected (four each: ignore public subtype, partial-day scope, classifier in time export, region selection). Mutations are only in ephemeral strings, never in the repository. The final script corrects an initial test-harness flaw: an optional call of a function not exported by the fixture was replaced by a mandatory actual region predicate. All results rerun after the correction. The stored JSON has every actual/expected value and mutation failure list.

The actual 15 June 2026 row is Public/FullDay, not Bank, in the canonical GOV.UK profile. Both Scotland and Edinburgh council-school selection project that row to the time report; England, Wales, Northern Ireland, Leeds, country-only GB and Germany/Saxony do not. The original source scopes are retained. The published Edinburgh pupil closure on 14 September is classified as a school day off only in the Edinburgh selection and does not enter the time export. The 12 August return-to-school marker is not a vacation or a time-export holiday. The canonical data contains no Edinburgh school closure on 15 June. Synthetic Bank/Optional/Observance/HalfDay and School controls are not exported. Turning holidays off suppresses export; stored records are unchanged.

## Boundary / open decision

This is verification of the **existing selected bank-calendar model**, not verification of an employee's legal day off. GB bank holidays are intentionally recorded as Public in the current canonical contract, and the existing desktop integration tests expect the 15 June date to be public in Scotland. The previous source audit documented Edinburgh's decision not to grant an extra local public holiday, and the NHS's different employee rule. The current time projection has no per-employer selection. Thus a selected Edinburgh school scope still inherits the Scottish bank-calendar row in its time projection. That cannot be interpreted as universal work-time entitlement. Do not silently retype the national bank calendar, invent an employer rule, or alter existing user data; a separate employer-scope product decision and actual downstream work-time test remain open. No reproduction of incorrect actual personal Sollzeit totals is claimed here.

Prior source evidence: [Scottish Government](https://www.gov.scot/publications/bank-holidays/pages/current-year/), [Edinburgh committee decision](https://democracy.edinburgh.gov.uk/documents/s103709/8.14%20Additional%20Days%20Leave%20-%20response%20to%20motion%20by%20Cllr%20Watt.html?CT=2), [NHS Scotland](https://www.gov.scot/news/nhs-staff-to-benefit-from-world-cup-bank-holiday-2/). No new legal source or dataset activated.

Reproduction from a checkout (Node wrapper provided, not separately executed here):
`node patches/codereview-holiday-multisource-2026-11-30/sources/gb-scotland-bank-2026/product-scope-probe.cjs /path/to/checkout 48cb36626967053dc7a2274b953ad49edd143e73`

Actual run was the identical audit and mutation functions in V8, with connector-read pinned source strings. Node filesystem/git wrapper, full native provider/JS import, DOM settings, actual printed/ODS bytes, installed GUI and individual employment schedule remain untested. No jsdom/dotnet or local checkout present in the current container. No new CI, no source-year completeness claim, no product patch needed for the observed narrow region/type behavior. Next: if ownership allows, extend existing integrated desktop/ODS matrix with the exact Edinburgh rows and clarify the employment-calendar boundary; otherwise select an independent source scope. No new issue, main merge or release.
