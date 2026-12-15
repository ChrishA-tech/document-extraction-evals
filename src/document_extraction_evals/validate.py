"""Automated validation rules over extracted records.

Each document is routed to pass, review, or fail with named reasons, so
a downstream system can accept clean extractions and send the rest to a
human instead of silently trusting every field.
"""

import re

PAGES_COMMENT = re.compile(r"(\d+)\s*pages", re.IGNORECASE)


def validate_document(record, extracted, scores):
    """Return (status, reasons) for one extracted document."""
    fail = []
    review = []
    if not scores["stamp_match"]:
        fail.append("extracted stamp does not match source id and version")
    if not extracted.title:
        fail.append("no title extracted")
    elif scores["title_recall"] < 0.5:
        fail.append("title recall under 0.5 against source title")
    elif scores["title_recall"] < 0.9:
        review.append("title recall under 0.9 against source title")
    if extracted.title_confidence == "low":
        review.append("title extraction confidence is low")
    if not extracted.abstract_captured:
        fail.append("no abstract captured")
    elif scores["abstract_f1"] < 0.5:
        review.append("abstract F1 under 0.5 against source summary")
    if scores["author_surname_recall"] < 1.0:
        review.append("not every author surname found in author region")
    if extracted.page_count == 0:
        fail.append("document has no pages")
    comment_pages = PAGES_COMMENT.search(record.comment or "")
    if comment_pages and int(comment_pages.group(1)) != extracted.page_count:
        review.append(
            "page count differs from source comment "
            f"({extracted.page_count} extracted, "
            f"{comment_pages.group(1)} in comment)"
        )
    if not extracted.section_headings:
        review.append("no numbered section headings detected")
    if fail:
        return "fail", fail + review
    if review:
        return "review", review
    return "pass", ["all validation rules passed"]
