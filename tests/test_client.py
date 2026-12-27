"""Client tests with tiny labelled fixtures and fake openers."""

import io
import unittest
import urllib.error

from fixtures import ATOM_FIXTURE

from document_extraction_evals.client import (
    build_query_url,
    fetch_bytes,
    fetch_pdf,
    parse_atom,
    pause,
)
from document_extraction_evals.errors import (
    InputError,
    SourceDataError,
    SourceError,
)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


class ClientTests(unittest.TestCase):
    def test_parse_atom_fixture(self):
        records = parse_atom(ATOM_FIXTURE)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record.arxiv_id, "2601.00001")
        self.assertEqual(record.version, 2)
        self.assertEqual(record.authors, ["Jane Example", "John Sample"])
        self.assertEqual(record.primary_category, "cs.CV")
        self.assertTrue(record.pdf_url.endswith("2601.00001v2"))

    def test_parse_atom_rejects_malformed_xml(self):
        with self.assertRaises(SourceDataError):
            parse_atom(b"not xml at all")

    def test_parse_atom_rejects_empty_feed(self):
        empty = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        with self.assertRaises(SourceDataError):
            parse_atom(empty)

    def test_build_query_url_validates_input(self):
        with self.assertRaises(InputError):
            build_query_url("", 5)
        with self.assertRaises(InputError):
            build_query_url("all:test", 0)
        with self.assertRaises(InputError):
            build_query_url("all:test", 51)
        self.assertIn("max_results=5", build_query_url("all:test", 5))

    def test_fetch_bytes_wraps_network_failure(self):
        def failing_opener(request, timeout):
            raise urllib.error.URLError("offline test double")

        with self.assertRaises(SourceError):
            fetch_bytes("https://example.invalid", opener=failing_opener)

    def test_fetch_pdf_rejects_non_pdf(self):
        record = parse_atom(ATOM_FIXTURE)[0]

        def html_opener(request, timeout):
            return FakeResponse(b"<html>not a pdf</html>")

        with self.assertRaises(SourceDataError):
            fetch_pdf(record, opener=html_opener)

    def test_fetch_pdf_accepts_pdf_magic(self):
        record = parse_atom(ATOM_FIXTURE)[0]

        def pdf_opener(request, timeout):
            return FakeResponse(b"%PDF-1.4 test double")

        self.assertTrue(fetch_pdf(record, opener=pdf_opener).startswith(b"%PDF"))

    def test_pause_rejects_negative(self):
        with self.assertRaises(InputError):
            pause(-1)
        pause(0)


if __name__ == "__main__":
    unittest.main()
