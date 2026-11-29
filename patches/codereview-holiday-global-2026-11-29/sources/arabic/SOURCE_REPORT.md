# Arabic-language country calendars: reviewed incremental data

Review date: **2026-11-29**. Integration target: the existing Magnolie follow-up patch for Issue #860. This directory changes calendar evidence and generated country data only.

## Result and limits

The generated shard contains **23 country profiles and 259 entries**: **231 public-holiday/administrative-closure periods, 21 informational observances and 7 school-break periods**. The inventory is the 22 Arab League states plus Chad. There are **60 used primary sources**, captured as 45 original HTTP response files and 15 explicitly labelled search-service retrieval-text records. A record is a date or inclusive period; these counts are not counts of days or completed country-years.

All `publicCoverage` and `schoolCoverage` maps are empty. Positive reviewed data does **not** certify a complete year. `publicYears` and `schoolYears` list years with positive entries only. Chad is informational, while the other 22 profiles have partial holiday data. No profile is labelled complete. The application must preserve this distinction in status displays, calculations and caches.

The data deliberately separates country, regional administration, employer sector, religious-community entitlement and school curriculum. Every profile sets `allowAllRegions: false`. A user must select an applicable specific scope where alternatives exist. A nationwide row is used only when the cited rule or announcement supports a general national date, rather than merely a federal or ministerial holiday.

**2027 Islamic dates are not extrapolated.** Country-specific confirmed 2026 announcements are included where retrieved. No common Gulf or pan-Arab lunar date series is applied to every country. Annual fixed Gregorian rules are materialised only where a primary legal/official source supports the recurring date. A later government decision can still amend these dates.

## Country-by-country evidence and scope

| Country | Included evidence and calendar scope | Material remaining limits |
|---|---|---|
|**AE — United Arab Emirates** ([source](https://www.uaelegislation.gov.ae/en/legislations/2595/download)) | Cabinet Resolution 27/2024 supplies general fixed dates. Separate federal and MOHRE private-sector Eid announcements are applied. The Ministry of Education student calendar supplies three fixed 2026–2027 breaks. | Local emirate decisions and other school curricula are not covered. Additional federal 4 December leave never becomes private-sector or nationwide leave. |
|**BH — Bahrain** ([source](https://www.crownprince.bh/news/98539/)) | Dated government circulars confirm New Year, Labour Day and both 2026 Eids, including expressly declared replacement days. The Supreme Council for Islamic Affairs resolves the actual first Eid day. | Other fixed anniversaries remain informational, not automatic private-sector leave. No 2027 substitute schedule is certified. |
|**DJ — Djibouti** ([source](https://www.journalofficiel.dj/arabe/texte-juridique/arrete-n80-0931-pr-portant-rectificatif-de-larrete-n-77-347-pr-mi-du-4-10-1977-reglementant-les-jours-feries-chomes-et-payes-en-republique-de-djibouti/)) | Official gazette arrêté 80-0931/PR provides paid fixed dates, including both 27 and 28 June. | No unconfirmed Islamic, exceptional or bridge-day schedule is inferred. |
|**DZ — Algeria** ([source](https://cggeneva.mfa.gov.dz/fr/embassy/holidays)) | The Foreign Affairs holiday list and original Law 18-12 establish fixed dates, including Yennayer on **12 January**. | The religious date schedule and exceptional administrative decisions require dated announcements. Three-day Eid provisions are known, but uncertain Gregorian dates are not generated. |
|**EG — Egypt** ([source](https://www.presidency.eg/ar/مصر/العطلات-الرسمية/)) | The Presidency's 2026 list is restricted to a government/public-sector scope. A later Cabinet decision overrides the original October anniversary date with actual leave on **8 October**. | No 2027 year or full private-sector schedule. Calendar anniversaries and observed government leave are not interchangeable. |
|**IQ — Iraq** ([source](https://moj.gov.iq/upload/pdf/4777_453.pdf)) | Original Law 12/2024 supplies five annual fixed dates for the explicitly selected federal scope. The KRG's own original 2026 PDF supplies a separate Kurdistan calendar and named community leave. | Provincial emergency closures and 2027 KRG data are not certified. KRG lunar estimates are excluded. A religious-community period is not extended to the other selections. |
|**JO — Jordan** ([source](https://petra.gov.jo/wk/index.php/ar/news/بموجب-بلاغين-لرئيس-الوزراء-عطلة-عيد-الاستقلال-في-25-أيار-وعطلة-عيد-الأضحى-من-26-30-أيار)) | A dated Prime Minister/government announcement certifies 25 May and the 26–30 May 2026 Adha closure for government institutions. Fixed dates from the tourism calendar are informational. | A malformed Fitr period in the tourism page is rejected. No assumed private-sector or complete annual coverage. |
|**KM — Comoros** ([source](https://munganyo.km/storage/K42ZcHuQLS46y1d4dzG50yhDlAlxjH-metaRMOpY3JldCBOwrAyNS0xNDdQUiBkdSAxOSBkw6ljIDIwMjUgZml4YW50IGxhIGxpc3RlIGRlcyBqb3VycyBmw6lyacOpcywgY2jDtG3DqXMgZXQgcGF5w6lzIGVuIFVuaW9uIGRlcyBDb21vcmVzLnBkZg==-.pdf)) | The official administration portal publishes Decree 25-147/PR of 19 December 2025. Six current civil dates are materialised, including **17 February**, **7 July** and **12 November, UN admission**. | Superseded lists are not carried forward. Religious dates and optional bridge days require further official acts. Source capture is retrieval text, not original PDF bytes. |
|**KW — Kuwait** ([source](https://www.kuna.net.kw/ar/News?newsId=3283372)) | The Commerce Ministry employee guide supports its fixed-date scope. Actual 2026 government Fitr and Adha closure announcements apply to government institutions, including that ministry. | Ministry handbook rules are not generalised to every employer. Special-duty institutions and private employment remain outside the selected scopes. |
|**LB — Lebanon** ([source](https://pcm.gov.lb/administration-and-institutions/official-holidays-and-public-holidays/)) | The current Cabinet table explicitly covers public administrations, municipalities and private establishments. It includes fixed holidays and both denominational Good Fridays. The consolidated legal text identifies 4 August as mourning. | Islamic dates and exceptional decisions are incomplete. Mourning is informational. The source's narrowly specified Labour Day and coincident-Good-Friday replacement rules are not replaced with a generic next-Monday rule. |
|**LY — Libya** ([source](https://lana.gov.ly/post.php?id=365520&lang=ar)) | Four dated Government of National Unity holidays are included in a narrowly labelled public-institution scope. **17 September** is separately informational because it is charged to annual leave. | Other authorities, private employers, schools and essential-duty exceptions are not represented as a unified nationwide entitlement. Exam-continuation exceptions are expressly preserved. |
|**MA — Morocco** ([source](https://bdj.mmsp.gov.ma/Ar/Document/9417-Décret-n-2-77-169-du-9-rebia-I-1397-28-février-1.aspx?KeyPath=594%2F596%2F597%2F9417)) | The Ministry of Administration's consolidated public-service decree supports eleven fixed dates, including Amazigh New Year on **14 January** and Unity Day on **31 October**. | Private-sector and Jewish-community rules are not inferred from the general public-service selection. The consolidated page's old amendment metadata is noted below. School sources were located but not admitted to this patch without a fully reviewed primary capture. |
|**MR — Mauritania** ([source](https://fonctionpublique.gov.mr/sites/default/files/2023-10/textes_legislatifs_verision_2021.pdf)) | The Public Service Ministry's official legal compendium includes 1 January, 1 May, 25 May and 28 November. | Religious dates, substitute days and later exceptional decisions are not complete. |
|**OM — Oman** ([source](https://www.omandaily.om/print-article?articleId=1193325)) | Ministry of Labour announcements carried by the official Oman newspaper/ONA give shifted 2026 holidays and Fitr. An original Health Ministry circular corroborates the declared public/private Adha holiday on 26–29 May. | The Saturday after Adha is not added as a holiday solely from a Sunday return date. Necessary services can continue with compensation. No 2027 lunar or shifted-anniversary schedule is projected. |
|**PS — Palestine** ([source](https://info.wafa.ps/files/pdf/f7f1b97f-fee2-4312-b5a8-bad2628ce567.pdf)) | Official Gazette 234, reproduced by the official WAFA agency, supplies dated 2026 civil-service entries under a government scope. | This does not certify every territorial authority or private employer. Separate religious-community tables and other years are not implicitly covered. Easter on 12 April is a 2026 dated row, not an annual fixed rule. |
|**QA — Qatar** ([source](https://www.cm.gov.qa/en/Pages/official_holidays.aspx)) | The Cabinet's recurring government holidays, the second-Tuesday Sports Day rule and dated Amiri Diwan Eid statements are used. | The Diwan explicitly delegates banking/financial-market dates to the central-bank governor; those sectors are excluded from `QA-GOV`. |
|**SA — Saudi Arabia** ([source](https://www.hrsd.gov.sa/sites/default/files/2026-01/lay-ht-almward-albshryt-fy-alkhdmt-almdnyt--mttb-t-29rjb-1447h.pdf)) | Article 127 of the January 2026 civil-service regulations supplies the scope and holiday lengths. Official AIC 02/2026 supplies the Gregorian 2026 Eid periods matching those lengths. | The eleven-day civil-service periods are not applied to private employment or banks. No 2027 lunar conversions are produced. |
|**SD — Sudan** ([source](https://sudan.gov.sd/مجلس-الوزراء-يعلن-عطلة-عيد-الفطر-المبا/)) | Sudan's government site publishes Independence Day, Fitr, Adha and Mawlid 2026, applied only to the named government employee scope. | The announcements expressly reserve banking operations to separate Central Bank instructions. Other authorities, private employment and the full year are not certified. |
|**SO — Somalia** ([source](https://web.mfa.gov.so/public-holidays/)) | The Federal Ministry of Foreign Affairs publishes fixed Labour, Independence and Republic dates. Rows use the federal scope. | Member-state decisions, private employment, religious dates and the full year are not certified. |
|**SY — Syria** ([source](https://sana.sy/presidency/2299819/)) | Decree 188/2025 gives paid holidays for employees under the basic state-employment law; those rows remain `SY-GOV`. Decree 13/2026, Article 5, separately makes Nowruz a paid holiday throughout Syria. | Old Revolution/Liberation dates are not preserved. Other religious dates and additional closures require verification; the state-employee decree is not applied wholesale to private employers. |
|**TD — Chad** ([source](https://mesrsfp.gouv.td/2026/08/11/fete-de-lindependance-2026/)) | The Higher Education Ministry confirms the 11 August Independence anniversary, represented as an informational annual observance. | No holiday entitlement is certified from this commemorative source. Reproductions of the 1997 holiday decree and recent ministry communications were located but not elevated to an authoritative paid-leave dataset without an adequate primary capture. |
|**TN — Tunisia** ([source](https://natlex.ilo.org/dyn/natlex2/natlex2/files/download/112175/TUN-112175.pdf)) | Original JORT pages containing Decree 2021-223 give eight fixed public-administration holidays. The Government's Fitr 2026 statement adds three days. National Radio carries the Ministry's four fixed 2026–2027 student breaks. | Private-sector collective agreements and other school systems are separate. Islamic school breaks remain pending. Revolution Day is **17 December**, not 14 January. |
|**YE — Yemen** ([source](https://agoye.gov.ye/page.php?id=394&lng=arabic)) | Law 2/2000 is corroborated by the current Aden-based government's 2026 Independence holiday announcement. Five fixed dates use the explicit Aden-government scope. | Other authorities, Islamic dates and substitute arrangements are not claimed as a nationwide unified employment calendar. |

Eritrea has not been folded into this inventory merely from references to Arabic as a working language. Its language-status and calendar-source assessment remains a separate unfinished area. This deliverable must therefore not be described as an exhaustive calendar for every country in which Arabic is spoken.

## Important regional and sector checks

### Iraq and Kurdistan

The original KRG PDF was both text-extracted and visually inspected. It distinguishes **National Holidays** from **Key Dates**. The latter category is not imported as days off. The 16 March remembrance date is a fixed holiday in the federal law, while the KRG calendar places the Halabja commemoration in the key-date category. The data therefore does not project the federal row onto the KRG selection.

KRG general rows are explicitly attached to the general KRG selection and the three community variants. Christian 26 December and Ascension leave, Assyrian Nusrdel, and Yazidi Jama/Peak of Summer/Ezi dates are attached only to their named scopes. Yazidi New Year is conservatively restricted to its named community. The page states a three-day Christian Easter holiday while naming only 5 April unambiguously; only that explicit date is materialised. No additional endpoints are invented. Different community variants are not unioned merely because a user chooses Iraq.

### Lebanon and Syria

Lebanon's denominational names describe which calendar establishes a holiday date; the current Cabinet table explicitly includes public and private institutions. Therefore its two Good Fridays can be general rows. Good Friday dates are computed from Gregorian/Julian Easter rules, with the method recorded per row. This does not justify generalising community-specific Iraqi leave.

Syria's 188/2025 decree expressly concerns state employees and retains exceptions for necessary ongoing work. Nowruz comes from a different decree whose Article 5 explicitly states a general paid holiday throughout the country. Only that distinct provision supports a nationwide row.

### Gulf Eid dates in 2026

| Country / selection | Fitr period included | Adha period included | Specific treatment |
|---|---|---|---|
| AE federal | 19–22 March | 25–29 May | Federal additional day starts before the private-sector period. |
| AE MOHRE private | 19–22 March | 26–29 May | The conditional Fitr extension is resolved with the Presidential Court's actual moon-sighting statement. |
| BH government | 20–24 March | 26–29 May plus 31 May | Actual first Eid day plus explicitly granted replacement days. 30 May is not invented as another statutory holiday. |
| KW government | 19–23 March | 26–31 May | The Fitr circular's 30-day Ramadan branch is resolved by the official KUNA confirmation. Declared government rest/closure days are retained. |
| OM public/private | 19–23 March | 26–29 May | Uses the original government circular's four-day Adha period; no inferred Saturday extension. |
| QA government | 17–23 March | 26–30 May | Separate banking and financial-market decisions are excluded. |
| SA civil service | 14–24 March | 22 May–1 June | Eleven-day periods from official AIC 02/2026, cross-checked against the civil-service provision. |

These ranges describe the specific announced leave/closure period. Their length is not inferred from the first religious festival day. This is why the countries and employer sectors have different ranges even when they share an Eid date.

## School breaks

Only seven positive periods meet the evidence threshold in this shard:

| Calendar | Inclusive period | Evidence and distinction |
|---|---|---|
| AE Ministry-curriculum students | 12–16 October 2026 | Latest August 2026 PDF; staff training/leave has different dates. |
| AE Ministry-curriculum students | 14 December 2026–1 January 2027 | Exact published student interval; not an inferred term-end-to-term-start gap. |
| AE Ministry-curriculum students | 5–9 April 2027 | Exact published spring break. |
| TN national Ministry calendar | 26 October–1 November 2026 | Ministry announcement carried by National Radio. |
| TN national Ministry calendar | 14–27 December 2026 | Published winter break. |
| TN national Ministry calendar | 1–7 February 2027 | Published second mid-term break. |
| TN national Ministry calendar | 15–28 March 2027 | Published spring break; religious breaks explicitly reserved for later announcements. |

These are student calendars. University semesters, teacher training, examination dates and school closure inferred from a term-start date are not substituted for published school-holiday periods. Unverified schools remain unverified, even within a supported country.

## Capture integrity and reproduction

`reviewed_facts.json` contains the manually reviewed original data model. `build.py` deterministically expands only its approved recurring dates and creates `arabic-country-shard.json`. It does not scrape dates or calculate a lunar calendar at runtime. Every row carries its source IDs and date basis; some conditional announcements need two independent official source records to establish the final dates.

`sources.json` records actual capture hashes, URLs, publishers, UTC fetch times, lengths and capture methods. A source marked `search-service-retrieval-text` is the exact stored tool retrieval output; its hash is **not** a claim about original server HTML or PDF bytes. This matters for inaccessible sites and client-rendered shells such as KUNA. Merely downloading a title-only shell would not preserve the relevant evidence, so the used KUNA records are explicitly labelled retrieval captures instead.

The Morocco consolidated decree currently contains Unity Day while its page-level last-amendment metadata still says 2023. The data follows the displayed operative holiday text; this metadata inconsistency is disclosed and does not establish a complete legislative update audit. The Comoros PDF capture contains OCR artefacts but clearly identifies the six civil dates; it is honestly stored as retrieval text, not reconstructed PDF bytes.

Reproduce locally with the standard library:

```sh
python build.py --check --require-raw
python verify.py --require-raw --report source-verification-local.json
```

In the public package, original raw captures are intentionally omitted:

```sh
python build.py --check
python verify.py --report verification-on-reviewer-machine.json
```

The public checker still verifies data integrity, source references, named scopes, date ranges, translations and byte-identical regeneration. It explicitly reports missing source bytes as **not independently rechecked**. It cannot turn a previous local hash report into a fresh source-byte audit. Existing raw bytes with a mismatching hash always fail; `--require-raw` also fails if any are absent.

The checked-in local report records 60 matching source hashes. The public-mode report records 60 unavailable raw captures and zero matched hashes. The verifier checks all 259 rows and 57 particularly consequential date/scope checks, including no UAE private-sector federal bridge day, no general Iraqi religious-community entitlement, no Libya annual-leave day counted as a statutory holiday, and no stale Egypt 6 October leave.

Refreshing a source is a new evidence-review operation. `capture_sources.py` only downloads the explicitly listed URLs; it does not revise reviewed dates, establish that a changed page still contains the same facts, or certify a later year. Inspect refreshed content and update the reviewed facts and reports before rebuilding an updated deliverable.

## Rights and distribution

See `SOURCE_LICENSES.md` for the per-source attribution and rights matrix. No general open licence is asserted for third-party government pages, photographs, news articles, legal compilations or PDFs. The **raw directory stays local** and is not part of the public review package. Public deliverables contain our factual calendar entries, translations, provenance metadata, hashes, builder, verifier and review reports. The source URLs permit independent access under each publisher's own terms.

The captured Palestinian gazette includes pages unrelated to this calendar review. They are not redistributed or copied into the product. No source body or page screenshot is needed to use the generated calendar data.
