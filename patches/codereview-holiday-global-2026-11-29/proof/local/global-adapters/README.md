# Local verification evidence for Refs #860

This directory contains small test reports and their actual source bindings. It
does not contain downloaded HTML, PDFs, images, generated application packages,
credentials, or copies of the full adapter response stream.

## Completed checks

| Evidence | Actual result | Scope |
| --- | --- | --- |
| `python-global.json` and `python-global.log` | 13/13 tests, zero errors/failures/skips | Actual Python application entry point and official adapter; 254 replies across 36 official profiles and every one of 91 explicit scopes; external HTTP forbidden |
| `global-web-final-report.json` | 240/240 cases | Both complete desktop application scripts; real Python adapter replies; country/language selection, scopes, complete versus partial coverage, information-only dates, partial-day times, saved data, reopen and exports |
| `regional-cache-review-report.json` | 8/8 cases | Targeted CN/DK/NO preservation and regional separation cases; these are a subset of the 240 cases above and are not an additional 8 independent cases |
| `holiday-cultural-motifs.json` | 110/110 cases | Both complete desktop scripts; independent 71-country/52-festival-country matrix, seven explicit IQ/PS/SY scopes, 20 UI languages, real US/GB adapter substitute days, working time and ODS invariance, SaveACK and reopen |
| `existing-appearance-review.json` and four appearance logs | All four existing suites passed | Existing appearance model, UI (40 locale/edition runs), DE/AT national model (68/68 cases) and translated catalog checks; original assertions unchanged |
| `csharp-prepared-source-bindings.json` | Preparation succeeded | Real C# production source and test-host materialization only; compilation and execution were not available locally |
| `kotlin-prepare-only-manifest.json` | Preparation succeeded | Real Kotlin production/test source; 45 planned JUnit methods; manifest explicitly records `executed: false` and `prepareOnly: true` |
| `workflow-static-review.json` | No static errors in the recorded snapshot | YAML parsed; 28 Bash run blocks passed `bash -n`; 7 embedded Python programs parsed; four platform jobs checked |

The reports record source SHA-256 values. They describe those exact inputs and
must not be relabeled as proof for different source bytes. The workflow report
also binds the exact workflow snapshot; the parent may subsequently extend the
workflow and will run the resulting native CI jobs separately.

## Explicit limitations

Local `dotnet`, `swiftc`, and `kotlinc` executables were unavailable. No local C#,
Swift, or Kotlin compilation or execution is claimed. The static review found no
concrete compiler/host defect. The Swift suite contains 36 planned test methods;
its live-network test is opt-in and expected to skip in the offline CI gate.
Native GUI startup, Windows Forms interaction, macOS UI interaction, Android
device tests, installation, signing, and release acceptance are outside these
reports.

The 240 web cases exercise JavaScript application behavior in the established
jsdom host. They are not screenshot-based visual acceptance or native-window
tests. Some deliberately synthetic cache rows are explicitly labeled guard
fixtures; actual provider-response cases use the Python adapter output.

## Cultural-motif follow-up

The user subsequently requested shared festival identities across names and
dates. The earlier all-new-countries-have-no-motif assumption was withdrawn.
The updated suite passed all 110 cases against the final parent-owned registry
(98 rules and 52 countries), using independently recorded expected dates rather
than reading that registry as its test oracle. The component's runtime output,
actual calendar rendering and persisted data were checked in both editions.

DE Christmas Eve and all four Advent Sundays were exercised in 2026, 2027 and
2028 with a real normalized working-time record. The fourth Advent and Christmas
Eve coincide in 2028; both decorations and the Christmas Eve identity survive.
Bank, Observance, School, BackToSchool and EndOfLessons records cannot create or
replace a festival identity. Employment replacement days keep their legal
calendar data while the independent cultural festival stays on its true date.

The adjacent `CULTURAL_DATE_RESEARCH.md`, `cultural-date-research.json` and
`cultural-source-captures.json` record the reviewed Christmas/eve mapping proposal
and source hashes. Full source responses stay outside public review artifacts.

## Review commands

```sh
python3 -B magnolie-organizer/pruefungen/test_holiday_global_catalog.py
MAGNOLIE_HOLIDAY_REPORT="$PROOF/holiday-global-expansion.json" node --expose-gc magnolie-organizer-windows/tests/holiday-global-expansion.js
MAGNOLIE_HOLIDAY_REPORT="$PROOF/holiday-cultural-motifs.json" node --expose-gc magnolie-organizer-windows/tests/holiday-cultural-motifs.js
```

The established host needs jsdom on `NODE_PATH`, generated normative time-zone
assets in both web roots, and the existing Python emitter. The workflow already
prepares those dependencies. Local absolute product paths in the copied appearance
logs were replaced with `<product-root>`; the review report records both original
and redacted log hashes.
