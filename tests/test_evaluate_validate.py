"""Scoring and validation tests on tiny labelled fixtures."""

import unittest

from document_extraction_evals.evaluate import (
    score_document,
    surname_recall,
    token_scores,
    tokens,
)
from document_extraction_evals.models import ExtractedDocument, SourceRecord
from document_extraction_evals.validate import validate_document


def make_record():
    return SourceRecord(
        arxiv_id="2601.00001",
        version=2,
        title="Test Fixture Title",
        authors=["Jane Example", "John Sample"],
        summary="alpha beta gamma delta",
        categories=["cs.CV"],
        primary_category="cs.CV",
        published="2026-01-01T00:00:00Z",
        updated="2026-01-02T00:00:00Z",
        pdf_url="https://arxiv.org/pdf/2601.00001v2",
        abs_url="http://arxiv.org/abs/2601.00001v2",
        comment="9 pages",
    )


def make_extracted(**overrides):
    extracted = ExtractedDocument(
        stamp_id="2601.00001",
        stamp_version=2,
        stamp_category="cs.CV",
        title="Test Fixture Title",
        author_region_text="Jane Example John Sample",
        abstract="alpha beta gamma delta",
        abstract_captured=True,
        section_headings=["1 Introduction"],
        page_count=9,
    )
    for key, value in overrides.items():
        setattr(extracted, key, value)
    return extracted


class ScoringTests(unittest.TestCase):
    def test_tokens_normalise(self):
        self.assertEqual(tokens("Hello, World! 42"), ["hello", "world", "42"])

    def test_token_scores_perfect_and_empty(self):
        perfect = token_scores("alpha beta", "alpha beta")
        self.assertEqual(perfect["f1"], 1.0)
        empty = token_scores("", "alpha beta")
        self.assertEqual(empty["recall"], 0.0)
        self.assertEqual(empty["f1"], 0.0)

    def test_token_scores_partial(self):
        scores = token_scores("alpha beta extra", "alpha beta gamma")
        self.assertAlmostEqual(scores["precision"], 2 / 3, places=3)
        self.assertAlmostEqual(scores["recall"], 2 / 3, places=3)

    def test_surname_recall(self):
        self.assertEqual(
            surname_recall("Jane Example only", ["Jane Example", "John Sample"]),
            0.5,
        )
        self.assertEqual(surname_recall("anything", []), 0.0)

    def test_score_document(self):
        scores = score_document(make_record(), make_extracted())
        self.assertTrue(scores["title_exact"])
        self.assertTrue(scores["stamp_match"])
        self.assertEqual(scores["abstract_f1"], 1.0)


class ValidationTests(unittest.TestCase):
    def test_clean_document_passes(self):
        record, extracted = make_record(), make_extracted()
        status, reasons = validate_document(
            record, extracted, score_document(record, extracted)
        )
        self.assertEqual(status, "pass")

    def test_stamp_mismatch_fails(self):
        record = make_record()
        extracted = make_extracted(stamp_version=1)
        status, reasons = validate_document(
            record, extracted, score_document(record, extracted)
        )
        self.assertEqual(status, "fail")
        self.assertTrue(any("stamp" in reason for reason in reasons))

    def test_missing_abstract_fails(self):
        record = make_record()
        extracted = make_extracted(abstract="", abstract_captured=False)
        status, _ = validate_document(
            record, extracted, score_document(record, extracted)
        )
        self.assertEqual(status, "fail")

    def test_page_count_mismatch_goes_to_review(self):
        record = make_record()
        extracted = make_extracted(page_count=7)
        status, reasons = validate_document(
            record, extracted, score_document(record, extracted)
        )
        self.assertEqual(status, "review")
        self.assertTrue(any("page count" in reason for reason in reasons))

    def test_low_confidence_title_goes_to_review(self):
        record = make_record()
        extracted = make_extracted(title_confidence="low")
        status, _ = validate_document(
            record, extracted, score_document(record, extracted)
        )
        self.assertEqual(status, "review")


if __name__ == "__main__":
    unittest.main()
