# Document Extraction Evals

A document extraction, scoring, and validation pipeline built on real
public PDFs fetched live at run time. It pulls recent documents from
the arXiv API, downloads each PDF, extracts structured fields from the
page content, scores every field against the arXiv API record for the
same document, and routes each extracted record through automated
validation rules that return pass, review, or fail with named reasons.

The default query covers floorplan, document understanding, and
document extraction topics in cs.CV and cs.CL, so the corpus is real
technical documents with varied first-page layouts, two-column bodies,
figures, tables, and references.

## Live data only

- Source: arXiv API at `https://export.arxiv.org/api/query`, plus the
  PDF for each returned entry, fetched live on every run.
- Every run records the exact API URL and the retrieval timestamp in
  its JSON and Markdown reports under `outputs/`.
- There is no bundled, stored, or fallback dataset. If the source
  times out, returns an error, or returns malformed data, the run
  fails loudly and no report is produced. A single document that fails
  is recorded as a named failure in the report, never replaced.
- Embedded PDF metadata is deliberately never read. It often repeats
  the source record, so extracting from it would inflate every score.
  All fields come from positioned page content only.
- Unit test fixtures are tiny, clearly labelled test-only placeholders
  that check parsing and scoring logic. No number in this README comes
  from them.
- Requests are spaced by a configurable delay, 3 seconds by default,
  following the arXiv API terms. Each PDF is capped at 40 MB.

## What it does

1. **Live intake** - queries the arXiv API for the most recent
   documents matching the search query and parses each entry into a
   source record: identifier, version, title, authors, summary,
   categories, dates, and PDF link. Malformed feeds, missing fields,
   and non-PDF responses raise named errors.
2. **Field extraction** - uses pypdf positioned text fragments with
   effective font sizes after transformation matrices. It extracts the
   arXiv stamp, the title as the largest-font block in the top band of
   page one, the author region before the abstract heading, the
   abstract text, numbered section headings, figure and table caption
   counts, reference entry count, page count, and text volume.
   Fragments outside the page box are dropped, because embedded
   figures carry their own coordinate space and their labels can
   otherwise outrank the title. Small-caps titles, where initial
   letters are set larger than the rest of each word, are detected and
   merged, and flagged as low confidence.
3. **Scoring** - multiset token precision, recall, and F1 for title
   and abstract against the source record, exact title match rate,
   author surname recall in the extracted author region, and stamp
   identifier, version, and category match. Surname recall measures
   author-region segmentation; it does not claim a parsed author list,
   because affiliations share the same region. Section, caption, and
   reference counts have no source ground truth, so they are reported
   as extracted structure, never as accuracy.
4. **Automated validation** - rules over the extracted record check
   stamp agreement, title presence and recall, title confidence,
   abstract capture and F1, surname recall, page count against the
   source comment when one states a page count, and section heading
   presence. Each document is routed to pass, review, or fail with the
   exact reasons, so clean extractions can be accepted automatically
   and the rest sent to a human.
5. **Error analysis** - every report counts extraction issues by type,
   lists failures with their errors, and names the documents with the
   lowest abstract F1 together with their issues.

## Verified results

Live run retrieved 2026-12-15T15:42:51 UTC, default query, 12 most
recent matching documents. Full per-document detail is in
`outputs/latest-report.json` and `outputs/latest-report.md`. Numbers
change on every run because the corpus is whatever was submitted most
recently.

| Metric | Result |
| --- | --- |
| Documents attempted / extracted / failed | 12 / 12 / 0 |
| Total pages extracted | 229 |
| Title token F1, mean / median | 0.9222 / 1.0 |
| Title exact match rate | 0.8333 (10 of 12) |
| Author surname recall, mean | 1.0 |
| Abstract token precision / recall / F1, mean | 0.9216 / 0.9365 / 0.9148 |
| Abstract token F1, median | 0.9799 |
| Stamp identifier and version match rate | 1.0 |
| Validation pass / review / fail | 10 / 2 / 0 |
| Section headings detected | 167 |
| Figure / table captions detected | 95 / 99 |

The first live run of this pipeline scored title F1 0.7895, abstract
F1 0.7871, and validation 9 pass, 0 review, 3 fail on the same
12 documents. Error analysis on those failures drove three fixes,
each with a regression test: uppercase ABSTRACT headings were not
recognised, embedded figure labels outside the page box outranked
titles, and small-caps title initials were extracted without the rest
of each word. The verified results above are from the run after those
fixes.

## Error analysis from the verified run

- Both review-routed documents use small-caps first-page templates.
  Merging the larger initial letters with the following fragments
  recovers most of the title, but split words such as a hyphenated
  compound across lines still break some tokens, so title F1 was 0.4
  and 0.6667 on those two documents. Validation correctly routed both
  to review instead of accepting them.
- Three documents had no following section heading on page one, so
  the abstract ran to the page break. The lowest abstract F1, 0.5324,
  was one of these, where two-column reading order interleaves text.
  The other two still scored 0.9735 and 0.9919.
- Three documents carried embedded figures whose labels reported
  coordinates outside the page box, 3, 29, and 44 fragments. Dropping
  off-page fragments fixed the title on all three.
- Abstract precision below 1.0 comes mainly from caption and keyword
  text captured with the abstract. Abstract recall below 1.0 comes
  mainly from abstracts that continue past page one and from
  hyphenated or mathematical tokens that normalise differently from
  the source summary.

## Limitations

- This is heuristic extraction from born-digital PDFs with a text
  layer. Scanned documents without a text layer produce very little
  extractable text and are flagged, not OCR processed.
- Title extraction assumes the title is the largest-font block near
  the top of page one. Display-style first pages can break that
  assumption; the extractor flags low confidence instead of hiding it.
- Author output is region segmentation scored by surname recall, not
  a parsed author and affiliation list.
- Section, caption, and reference counts are extracted structure with
  no ground truth, so no accuracy is claimed for them.
- The corpus is recent arXiv documents in the queried topics. Scores
  describe this corpus and will move as new documents are submitted.

## Company identity checks (KYB)

**Question:** can a know-your-business (KYB) check accept genuine company documents automatically without accepting a mismatched or altered one?

**What this is not:** no real forged documents and no personal identity (KYC) documents were used. The genuine documents are real SEC filings; the 434 attacks are synthetic: 380 pair a real filing with the wrong company and 54 change one field.

For each company, `kyc.py` downloads the latest annual report from SEC EDGAR, reads the identity details printed on its cover, and compares them with the SEC's own company record. It then attacks itself with documents from the wrong company and with one detail changed. Machine-readable tags in the filing are ignored, because reading them would give away the answers.

The rules were written on 10 development companies. These are the results on **20 other companies**, live on 2026-12-27:

**Genuine documents:** 14 accepted, 6 sent to a person, 0 rejected.

| Synthetic attack | Tried | Accepted | Sent to a person | Rejected |
|---|---:|---:|---:|---:|
| Wrong company | 380 | **0** | 14 | 366 |
| Altered legal name | 19 | **0** | 19 | 0 |
| Altered state of incorporation | 16 | **0** | 16 | 0 |
| Altered tax number | 19 | **0** | 0 | 19 |

**0 of 434 synthetic attacks were accepted.** With 0 of 380 wrong-company pairs drawn from only 20 companies, this is encouraging rather than proof of a zero error rate.

| Detail | Matches the register |
|---|---:|
| Legal name | 95% |
| State of incorporation | 80% |
| Tax number | 95% |
| Street | 90% |
| Postcode | 90% |
| Phone | 90% |

### Why 6 genuine documents needed a person
- **Three were extraction misses.** Procter & Gamble and 3M: the state was not found. Disney: the state was read as the company name.
- **Three were gaps or differences in the register.** Boeing has no tax number or postcode there, General Motors has no state, and Starbucks lists a PO box.

Sending these to a person is the intended behaviour. The misses were left unfixed, because tuning on test companies would make the result meaningless.

### Limits
- It covers company checks on US annual reports. It does not process passports, faces or other personal identity documents, which should not be collected for a public project.
- The covers are digital text, so there is no scanning, photo or image-tampering problem here.
- The attacks are simple and generated automatically. A careful forger who copies the register exactly would pass, so this is one check among several, not a decision on its own.

```bash
pip install .
python -m document_extraction_evals.kyc --split test --out outputs
```

CI repeats both splits on live filings and fails if any attack is accepted. This run is saved in [`outputs/kyc-test.json`](outputs/kyc-test.json).

## Run it

Requires Python 3.12 or later and pypdf, the only dependency.

```bash
pip install "pypdf>=4.0"
PYTHONPATH=src python -m document_extraction_evals --max-results 12
```

Options:

- `--query` - arXiv API search query. Default covers floorplan,
  document understanding, and document extraction in cs.CV and cs.CL.
- `--max-results` - documents to fetch, 1 to 50, default 12.
- `--delay` - seconds between live PDF requests, default 3.0.
- `--output-dir` - report directory, default `outputs`.

Invalid input exits with code 2 and a usage message. A live source
failure exits with code 1 and a named error, and writes no report.

## Tests

```bash
pip install "pypdf>=4.0"
python scripts/run_coverage.py --fail-under 85
```

53 tests, 92.4 percent line coverage, measured with a standard
library tracer so there is no test-only dependency. Tests use tiny
labelled fixtures and fake openers only; they never touch the network
and no reported metric comes from them. Continuous integration runs
the same command on every push and pull request.

## Architecture

```text
arXiv API (live) --> source records (ground truth)
                          |
arXiv PDFs (live) --> extraction --> scoring --> validation routing
                          |             |              |
                          +------ error analysis ------+
                                          |
                              JSON and Markdown reports
```

- `src/document_extraction_evals/client.py` - live fetching, Atom
  parsing, input validation, PDF checks.
- `src/document_extraction_evals/extract.py` - positioned-fragment
  field extraction from page content.
- `src/document_extraction_evals/evaluate.py` - token scoring against
  the source record.
- `src/document_extraction_evals/validate.py` - pass, review, and
  fail routing rules with named reasons.
- `src/document_extraction_evals/pipeline.py` - end-to-end run,
  aggregation, error analysis, report rendering.
- `src/document_extraction_evals/cli.py` - command line interface.

## Licence

MIT. See `LICENSE`. Documents fetched at run time remain under their
own arXiv licences; this project stores only extracted fields, scores,
and source links in its reports, never the PDFs.
