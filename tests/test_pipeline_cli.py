"""Pipeline and CLI tests with fake live openers, test doubles only."""

import json
import tempfile
import unittest
from pathlib import Path

from fixtures import ATOM_FIXTURE, minimal_pdf
from test_client import FakeResponse

from document_extraction_evals.cli import main
from document_extraction_evals.errors import DocumentExtractionError
from document_extraction_evals.pipeline import render_markdown, run, write_report

PDF_FIXTURE = minimal_pdf(
    [
        "Test Fixture Title For Parsing",
        "Jane Example John Sample",
        "Abstract",
        "A short test fixture summary with several words in it.",
        "arXiv:2601.00001v2 [cs.CV] 2 Jan 2026",
    ]
)


def fake_opener(request, timeout):
    url = request.full_url
    if "export.arxiv.org" in url:
        return FakeResponse(ATOM_FIXTURE)
    return FakeResponse(PDF_FIXTURE)


class PipelineTests(unittest.TestCase):
    def test_run_end_to_end_with_test_doubles(self):
        report = run(max_results=1, delay=0, opener=fake_opener)
        self.assertEqual(report["summary"]["documents_extracted"], 1)
        self.assertEqual(report["summary"]["documents_failed"], 0)
        self.assertIn("retrieved_at_utc", report)
        document = report["documents"][0]
        self.assertEqual(document["arxiv_id"], "2601.00001")
        self.assertTrue(document["scores"]["stamp_match"])

    def test_run_fails_loudly_when_every_document_fails(self):
        def broken_opener(request, timeout):
            if "export.arxiv.org" in request.full_url:
                return FakeResponse(ATOM_FIXTURE)
            return FakeResponse(b"<html>error page</html>")

        with self.assertRaises(DocumentExtractionError):
            run(max_results=1, delay=0, opener=broken_opener)

    def test_write_and_render_report(self):
        report = run(max_results=1, delay=0, opener=fake_opener)
        markdown = render_markdown(report)
        self.assertIn("Document extraction evaluation report", markdown)
        with tempfile.TemporaryDirectory() as tmp:
            json_path, md_path = write_report(report, tmp)
            loaded = json.loads(Path(json_path).read_text(encoding="utf-8"))
            self.assertEqual(loaded["summary"]["documents_extracted"], 1)
            self.assertTrue(Path(md_path).exists())


class CliTests(unittest.TestCase):
    def test_invalid_max_results_exits_with_error(self):
        with self.assertRaises(SystemExit) as caught:
            main(["--max-results", "0"])
        self.assertEqual(caught.exception.code, 2)

    def test_empty_query_exits_with_error(self):
        with self.assertRaises(SystemExit) as caught:
            main(["--query", "   "])
        self.assertEqual(caught.exception.code, 2)

    def test_negative_delay_exits_with_error(self):
        with self.assertRaises(SystemExit) as caught:
            main(["--delay", "-1"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()


class CliSuccessTests(unittest.TestCase):
    def test_main_success_with_patched_run(self):
        from unittest import mock

        import document_extraction_evals.cli as cli

        report = run(max_results=1, delay=0, opener=fake_opener)
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(cli, "run", return_value=report):
                code = cli.main(["--max-results", "1", "--output-dir", tmp])
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / "latest-report.json").exists())

    def test_main_reports_live_failure(self):
        from unittest import mock

        import document_extraction_evals.cli as cli

        with mock.patch.object(
            cli, "run", side_effect=DocumentExtractionError("source down")
        ):
            self.assertEqual(cli.main(["--max-results", "1"]), 1)
