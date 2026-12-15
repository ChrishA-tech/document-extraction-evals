"""Command line entry point."""

import argparse
import sys

from .errors import DocumentExtractionError
from .pipeline import DEFAULT_QUERY, run, write_report


def build_parser():
    parser = argparse.ArgumentParser(
        prog="document-extraction-evals",
        description=(
            "Fetch real public PDFs live from arXiv, extract structured "
            "fields from page content, score them against the arXiv API "
            "record, and validate every extracted record."
        ),
    )
    parser.add_argument(
        "--query",
        default=DEFAULT_QUERY,
        help="arXiv API search query (default: floorplan and document topics)",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=12,
        help="documents to fetch, 1 to 50 (default: 12)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=3.0,
        help="seconds between live PDF requests (default: 3.0)",
    )
    parser.add_argument(
        "--output-dir",
        default="outputs",
        help="directory for latest-report.json and latest-report.md",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.query.strip():
        parser.error("--query must not be empty")
    if not 1 <= args.max_results <= 50:
        parser.error("--max-results must be between 1 and 50")
    if args.delay < 0:
        parser.error("--delay must not be negative")
    try:
        report = run(
            search_query=args.query,
            max_results=args.max_results,
            delay=args.delay,
        )
        json_path, md_path = write_report(report, args.output_dir)
    except DocumentExtractionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    summary = report["summary"]
    print(f"Retrieved at (UTC): {report['retrieved_at_utc']}")
    print(
        f"Documents: {summary['documents_extracted']} extracted, "
        f"{summary['documents_failed']} failed, "
        f"{summary['total_pages']} pages"
    )
    print(
        f"Title F1 mean {summary['title_f1_mean']}, "
        f"exact rate {summary['title_exact_rate']}, "
        f"surname recall mean {summary['author_surname_recall_mean']}"
    )
    print(
        f"Abstract F1 mean {summary['abstract_f1_mean']} "
        f"(precision {summary['abstract_precision_mean']}, "
        f"recall {summary['abstract_recall_mean']})"
    )
    print(
        "Validation pass/review/fail: "
        f"{summary['validation']['pass']}/{summary['validation']['review']}/"
        f"{summary['validation']['fail']}"
    )
    print(f"Reports written to {json_path} and {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
