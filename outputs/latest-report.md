# Document extraction evaluation report

- Retrieved at (UTC): 2026-12-15T15:42:51.084512+00:00
- Source: arXiv API and arXiv PDFs, fetched live at run time
- API URL: https://export.arxiv.org/api/query?search_query=%28all%3A%22floorplan%22+OR+all%3A%22document+understanding%22+OR+all%3A%22document+extraction%22%29+AND+%28cat%3Acs.CV+OR+cat%3Acs.CL%29&start=0&max_results=12&sortBy=submittedDate&sortOrder=descending
- Search query: (all:"floorplan" OR all:"document understanding" OR all:"document extraction") AND (cat:cs.CV OR cat:cs.CL)

## Summary

- Documents attempted: 12
- Documents extracted: 12
- Documents failed: 0
- Total pages: 229
- Title token F1 mean: 0.9222
- Title exact match rate: 0.8333
- Author surname recall mean: 1.0
- Abstract token precision mean: 0.9216
- Abstract token recall mean: 0.9365
- Abstract token F1 mean: 0.9148
- Stamp match rate: 1.0
- Validation pass/review/fail: 10/2/0

## Error analysis

- 3 document(s): no following section on page one, abstract may be truncated at the page break or include caption text
- 2 document(s): small-caps title initials merged with following fragments, title confidence low
- 1 document(s): 3 fragments outside the page box ignored, embedded figure coordinate space
- 1 document(s): 29 fragments outside the page box ignored, embedded figure coordinate space
- 1 document(s): 44 fragments outside the page box ignored, embedded figure coordinate space

## Documents

| arXiv id | Pages | Title F1 | Surname recall | Abstract F1 | Validation |
| --- | --- | --- | --- | --- | --- |
| 2612.21446v1 | 16 | 1.0 | 1.0 | 0.9797 | pass |
| 2612.16161v1 | 18 | 1.0 | 1.0 | 0.9544 | pass |
| 2612.08174v1 | 22 | 1.0 | 1.0 | 0.8197 | pass |
| 2612.01873v1 | 21 | 1.0 | 1.0 | 0.9735 | pass |
| 2611.40623v1 | 14 | 1.0 | 1.0 | 0.9928 | pass |
| 2611.38814v1 | 22 | 1.0 | 1.0 | 1.0 | pass |
| 2611.37700v1 | 34 | 1.0 | 1.0 | 0.9919 | pass |
| 2611.37351v1 | 15 | 1.0 | 1.0 | 0.76 | pass |
| 2611.35610v1 | 18 | 1.0 | 1.0 | 0.993 | pass |
| 2611.34420v1 | 28 | 0.4 | 1.0 | 0.5324 | review |
| 2611.34120v1 | 8 | 0.6667 | 1.0 | 1.0 | review |
| 2611.32446v3 | 13 | 1.0 | 1.0 | 0.9802 | pass |
