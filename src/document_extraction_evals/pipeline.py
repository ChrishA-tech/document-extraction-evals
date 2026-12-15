"""End-to-end run: fetch live, extract, score, validate, report."""

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from .client import fetch_pdf, fetch_records, pause
from .errors import DocumentExtractionError
from .evaluate import score_document
from .extract import extract_document
from .models import DocumentResult
from .validate import validate_document

DEFAULT_QUERY = (
    '(all:"floorplan" OR all:"document understanding" '
    'OR all:"document extraction") AND (cat:cs.CV OR cat:cs.CL)'
)


def _mean(values):
    return round(statistics.mean(values), 4) if values else 0.0


def _median(values):
    return round(statistics.median(values), 4) if values else 0.0


def summarise(results, failures):
    """Aggregate metrics and error analysis over one run."""
    scores = [result.scores for result in results]
    issue_counts = {}
    for result in results:
        for issue in result.extracted.issues:
            issue_counts[issue] = issue_counts.get(issue, 0) + 1
    statuses = {"pass": 0, "review": 0, "fail": 0}
    for result in results:
        statuses[result.validation_status] += 1
    worst = sorted(results, key=lambda r: r.scores["abstract_f1"])[:3]
    return {
        "documents_attempted": len(results) + len(failures),
        "documents_extracted": len(results),
        "documents_failed": len(failures),
        "failures": failures,
        "total_pages": sum(r.extracted.page_count for r in results),
        "total_pdf_bytes": sum(r.pdf_bytes for r in results),
        "title_f1_mean": _mean([s["title_f1"] for s in scores]),
        "title_f1_median": _median([s["title_f1"] for s in scores]),
        "title_exact_rate": _mean(
            [1.0 if s["title_exact"] else 0.0 for s in scores]
        ),
        "author_surname_recall_mean": _mean(
            [s["author_surname_recall"] for s in scores]
        ),
        "abstract_precision_mean": _mean(
            [s["abstract_precision"] for s in scores]
        ),
        "abstract_recall_mean": _mean([s["abstract_recall"] for s in scores]),
        "abstract_f1_mean": _mean([s["abstract_f1"] for s in scores]),
        "abstract_f1_median": _median([s["abstract_f1"] for s in scores]),
        "stamp_match_rate": _mean(
            [1.0 if s["stamp_match"] else 0.0 for s in scores]
        ),
        "validation": statuses,
        "issue_counts": dict(
            sorted(issue_counts.items(), key=lambda item: -item[1])
        ),
        "lowest_abstract_f1": [
            {
                "arxiv_id": r.record.arxiv_id,
                "abstract_f1": r.scores["abstract_f1"],
                "issues": r.extracted.issues,
            }
            for r in worst
        ],
    }


def result_to_dict(result):
    """JSON-ready view of one document result."""
    record, extracted = result.record, result.extracted
    return {
        "arxiv_id": record.arxiv_id,
        "version": record.version,
        "abs_url": record.abs_url,
        "pdf_url": record.pdf_url,
        "published": record.published,
        "primary_category": record.primary_category,
        "categories": record.categories,
        "source_title": record.title,
        "source_authors": record.authors,
        "extracted_title": extracted.title,
        "title_confidence": extracted.title_confidence,
        "abstract_captured": extracted.abstract_captured,
        "abstract_words": len(extracted.abstract.split()),
        "section_headings_detected": len(extracted.section_headings),
        "figure_captions_detected": extracted.figure_captions,
        "table_captions_detected": extracted.table_captions,
        "reference_entries_detected": extracted.reference_entries,
        "page_count": extracted.page_count,
        "pdf_bytes": result.pdf_bytes,
        "scores": result.scores,
        "validation_status": result.validation_status,
        "validation_reasons": result.validation_reasons,
        "issues": extracted.issues,
    }


def run(search_query=DEFAULT_QUERY, max_results=12, delay=3.0, opener=None):
    """Run the full live pipeline and return the report dictionary."""
    retrieved_at = datetime.now(timezone.utc).isoformat()
    api_url, records = fetch_records(search_query, max_results, opener=opener)
    results = []
    failures = []
    for index, record in enumerate(records):
        if index:
            pause(delay)
        try:
            pdf_bytes = fetch_pdf(record, opener=opener)
            extracted = extract_document(pdf_bytes)
        except DocumentExtractionError as exc:
            failures.append({"arxiv_id": record.arxiv_id, "error": str(exc)})
            continue
        scores = score_document(record, extracted)
        status, reasons = validate_document(record, extracted, scores)
        results.append(
            DocumentResult(
                record=record,
                extracted=extracted,
                pdf_bytes=len(pdf_bytes),
                scores=scores,
                validation_status=status,
                validation_reasons=reasons,
            )
        )
    if not results:
        raise DocumentExtractionError(
            "every document failed extraction, no report produced: "
            + "; ".join(f["error"] for f in failures)
        )
    return {
        "retrieved_at_utc": retrieved_at,
        "source": "arXiv API and arXiv PDFs, fetched live at run time",
        "api_url": api_url,
        "search_query": search_query,
        "summary": summarise(results, failures),
        "documents": [result_to_dict(result) for result in results],
    }


def render_markdown(report):
    """Human-readable report with the same numbers as the JSON."""
    summary = report["summary"]
    lines = [
        "# Document extraction evaluation report",
        "",
        f"- Retrieved at (UTC): {report['retrieved_at_utc']}",
        f"- Source: {report['source']}",
        f"- API URL: {report['api_url']}",
        f"- Search query: {report['search_query']}",
        "",
        "## Summary",
        "",
        f"- Documents attempted: {summary['documents_attempted']}",
        f"- Documents extracted: {summary['documents_extracted']}",
        f"- Documents failed: {summary['documents_failed']}",
        f"- Total pages: {summary['total_pages']}",
        f"- Title token F1 mean: {summary['title_f1_mean']}",
        f"- Title exact match rate: {summary['title_exact_rate']}",
        f"- Author surname recall mean: {summary['author_surname_recall_mean']}",
        f"- Abstract token precision mean: {summary['abstract_precision_mean']}",
        f"- Abstract token recall mean: {summary['abstract_recall_mean']}",
        f"- Abstract token F1 mean: {summary['abstract_f1_mean']}",
        f"- Stamp match rate: {summary['stamp_match_rate']}",
        f"- Validation pass/review/fail: {summary['validation']['pass']}/"
        f"{summary['validation']['review']}/{summary['validation']['fail']}",
        "",
        "## Error analysis",
        "",
    ]
    if summary["issue_counts"]:
        for issue, count in summary["issue_counts"].items():
            lines.append(f"- {count} document(s): {issue}")
    else:
        lines.append("- No extraction issues recorded.")
    for failure in summary["failures"]:
        lines.append(f"- Failed {failure['arxiv_id']}: {failure['error']}")
    lines += ["", "## Documents", ""]
    lines.append(
        "| arXiv id | Pages | Title F1 | Surname recall | Abstract F1 | "
        "Validation |"
    )
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for doc in report["documents"]:
        scores = doc["scores"]
        lines.append(
            f"| {doc['arxiv_id']}v{doc['version']} | {doc['page_count']} | "
            f"{scores['title_f1']} | {scores['author_surname_recall']} | "
            f"{scores['abstract_f1']} | {doc['validation_status']} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_report(report, output_dir):
    """Write JSON and Markdown reports, returning their paths."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "latest-report.json"
    md_path = directory / "latest-report.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path
