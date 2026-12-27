"""Extraction tests on tiny labelled fixtures."""

import unittest

from fixtures import minimal_pdf

from document_extraction_evals.errors import PdfError
from document_extraction_evals.extract import (
    extract_abstract,
    extract_author_region,
    extract_document,
    extract_structure,
    extract_title,
)
from document_extraction_evals.models import Fragment


def frag(text, size, y, x=72):
    return Fragment(text=text, size=size, x=x, y=y)


class TitleTests(unittest.TestCase):
    def test_largest_font_block_is_title(self):
        fragments = [
            frag("A Real Extracted Title Here", 14.35, 700),
            frag("Jane Example", 11.96, 660),
            frag("Body text follows here now", 9.96, 600),
        ]
        title, confidence, issues = extract_title(fragments, 792)
        self.assertEqual(title, "A Real Extracted Title Here")
        self.assertEqual(confidence, "high")
        self.assertEqual(issues, [])

    def test_display_text_is_skipped_and_flagged(self):
        fragments = [
            frag("Big Logo", 50.0, 720),
            frag("The Actual Document Title", 19.9, 700),
            frag("Jane Example", 12.0, 660),
        ]
        title, confidence, issues = extract_title(fragments, 792)
        self.assertEqual(title, "The Actual Document Title")
        self.assertEqual(confidence, "low")
        self.assertTrue(issues)

    def test_stamp_and_rotated_text_ignored(self):
        fragments = [
            frag("arXiv:2601.00001v1 [cs.CV] 1 Jan 2026", 20.0, 750),
            frag("A Proper Title For Testing", 14.0, 700),
        ]
        title, _, _ = extract_title(fragments, 792)
        self.assertEqual(title, "A Proper Title For Testing")

    def test_no_fragments(self):
        title, confidence, issues = extract_title([], 792)
        self.assertEqual(title, "")
        self.assertEqual(confidence, "low")
        self.assertTrue(issues)


class AbstractTests(unittest.TestCase):
    def test_abstract_until_introduction(self):
        text = (
            "Title\nJane Example\nAbstract\n"
            "This abstract has enough words to pass the length check "
            "that the extractor applies to every captured abstract here.\n"
            "1 Introduction\nBody begins."
        )
        abstract, captured, issues = extract_abstract(text)
        self.assertTrue(captured)
        self.assertIn("This abstract", abstract)
        self.assertNotIn("Body begins", abstract)

    def test_abstract_to_page_end_is_flagged(self):
        text = "Abstract\n" + " ".join(["word"] * 30)
        abstract, captured, issues = extract_abstract(text)
        self.assertTrue(captured)
        self.assertTrue(any("page break" in issue for issue in issues))

    def test_missing_abstract_heading(self):
        abstract, captured, issues = extract_abstract("No heading here.")
        self.assertFalse(captured)
        self.assertEqual(abstract, "")

    def test_author_region_before_abstract(self):
        region = extract_author_region("Title\nJane Example\nAbstract\nText")
        self.assertIn("Jane Example", region)
        self.assertNotIn("Text", region)


class StructureTests(unittest.TestCase):
    def test_headings_captions_references(self):
        text = (
            "1 Introduction\nSome text. Figure 1: A caption.\n"
            "2 Method Details\nTable 2: Results.\n"
            "\nReferences\n[1] First entry.\n[2] Second entry.\n"
        )
        structure = extract_structure(text)
        self.assertEqual(len(structure["section_headings"]), 2)
        self.assertEqual(structure["figure_captions"], 1)
        self.assertEqual(structure["table_captions"], 1)
        self.assertEqual(structure["reference_entries"], 2)


class DocumentTests(unittest.TestCase):
    def test_extract_minimal_pdf_fixture(self):
        pdf = minimal_pdf(
            [
                "A Tiny Test Fixture Title",
                "Jane Example",
                "Abstract",
                " ".join(["fixture"] * 25),
            ]
        )
        extracted = extract_document(pdf)
        self.assertEqual(extracted.page_count, 1)
        self.assertIn("Tiny Test Fixture", extracted.title)
        self.assertTrue(extracted.abstract_captured)

    def test_extract_rejects_garbage_bytes(self):
        with self.assertRaises(PdfError):
            extract_document(b"this is not a pdf")


if __name__ == "__main__":
    unittest.main()


class RegressionTests(unittest.TestCase):
    def test_uppercase_abstract_heading(self):
        text = "Title\nABSTRACT\n" + " ".join(["word"] * 30) + "\n1 Introduction\nBody"
        abstract, captured, _ = extract_abstract(text)
        self.assertTrue(captured)
        self.assertIn("word", abstract)

    def test_figure_labels_below_top_band_do_not_become_title(self):
        fragments = [
            frag("The Real Document Title", 14.0, 730),
            frag("Point cloud Floorplan Generated video", 16.0, 500),
            frag("Jane Example", 12.0, 690),
        ]
        title, confidence, _ = extract_title(fragments, 792)
        self.assertEqual(title, "The Real Document Title")
        self.assertEqual(confidence, "high")

    def test_small_caps_title_initials_merged(self):
        fragments = [
            frag("D", 16.0, 730, x=72),
            frag("OCSEAM:", 12.0, 730, x=84),
            frag("B", 16.0, 730, x=180),
            frag("IDIRECTIONAL", 12.0, 730, x=192),
            frag("E", 16.0, 730, x=330),
            frag("NCODING", 12.0, 730, x=342),
        ]
        title, confidence, issues = extract_title(fragments, 792)
        self.assertEqual(title, "DOCSEAM: BIDIRECTIONAL ENCODING")
        self.assertEqual(confidence, "low")
        self.assertTrue(issues)


class JoinFragmentTests(unittest.TestCase):
    def test_hyphenated_title_fragments_rejoined(self):
        fragments = [
            frag("D", 16.0, 730, x=72),
            frag("OCSEAM:", 12.0, 730, x=84),
            frag("C", 16.0, 730, x=180),
            frag("ROSS-", 12.0, 730, x=192),
            frag("P", 16.0, 706, x=72),
            frag("AGE", 12.0, 706, x=84),
            frag("E", 16.0, 706, x=150),
            frag("NCODING", 12.0, 706, x=162),
        ]
        title, confidence, _ = extract_title(fragments, 792)
        self.assertEqual(title, "DOCSEAM: CROSSPAGE ENCODING")
        self.assertEqual(confidence, "low")
