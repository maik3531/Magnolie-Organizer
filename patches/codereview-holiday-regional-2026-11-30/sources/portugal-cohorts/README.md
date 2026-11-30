# #860 – Portugal source audit (30.11.2026)

Main 8b319a8fa90a59f3124554b5275a3b340b1cdc62; immutable regional evidence 853c6f61d6d39b321ebf061f4d9df6b358556d52. Source-level work only, no product fix. Four previous CI jobs were confirmed from run 46360249053; not rerun.

Sources actually read:
- https://diariodarepublica.pt/dr/detalhe/despacho/8368-2024-873447631 (annexes I–IV, §§2.3, 4): public mainland baseline through school year 2027/28, separate special-school dates, local Easter adjustments and semester calendars. End of lessons does not guarantee no exams; start ranges are school-specific.
- https://diariodarepublica.pt/dr/detalhe/despacho/9989-2025-932720956: amended Christmas interruption 17 Dec 2025–2 Jan 2026, not captured 16 Dec–5 Jan. Independent confirmation https://calendarioescolar.pt/calendario-escolar-2025-2026/.
- https://diariodarepublica.pt/dr/detalhe/despacho/10430-2026-1160677001: scientific-humanistic secondary courses start 21 Sep 2026; common provider summer end 10 Sep is not full cohort coverage; no extrapolation.
- https://www.madeira.gov.pt/srapa/Pesquisar/ctl/ReadInformcao/mid/15269/InformacaoId/253811/UnidadeOrganicaId/32/LiveSearch/calend%C3%A1rio%20escolar : Madeira preschool has five consecutive working days within Christmas/Easter windows, separately selected; no mainland inheritance.
- https://ebipv.edu.azores.gov.pt/calendario-escolar/ : actual Praia da Vitória school example Christmas 21–31 Dec 2026, younger grades finish 18 Jun 2027; not all Azores.

Result: 21/22 comparisons pass, 1 known stale source interval; 3/3 deliberate mutations detected. Actual captured JSON, not live API; both municipality fixtures contain three identical unscoped cohort alternatives, no structured PT provider groups. 2028 contains three EndOfLessons notices, no summer intervals. V8 controlled source function executed, not Node CLI or native product. Reproduce using node audit.cjs <regional-package-directory from 853c6f61d6d39b321ebf061f4d9df6b358556d52>; nonzero is expected for stale provider input. Exact source blob IDs in results.json.

Next product patch: school authority/type/cohort independent of public holiday municipality; exclusive mainland grade groups, distinct local/semester/special-school/island calendars, explicit stable mappings not localized comment parsing. Source-bound date correction only within verified scope; no cache deletion authority, no global school-year completeness. Distinguish lesson boundaries, school-specific starts, exams and holiday intervals. All actual adapters, setup, country/cohort changes, cached data, 20 UI languages and integrated final revision require tests. PL/CZ work untouched. No new issue, main change or release.
