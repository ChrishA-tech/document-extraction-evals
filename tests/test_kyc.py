"""Checks on the company identity pipeline. Every company here is invented and test-only."""

import io
import json
import unittest
import urllib.error

from document_extraction_evals import kyc
from document_extraction_evals.errors import SourceDataError, SourceError

COVER = """<html><head><title>x</title></head><body>
<div style="display:none"><ix:header>Hidden Name Inc 99-9999999</ix:header></div>
<p>FORM 10-K</p><p>Commission file number 001-00001</p>
<p><b>{name}</b></p><p>(Exact name of registrant as specified in its charter)</p>
<table><tr><td>{state}</td><td>{ein}</td></tr>
<tr><td>(State or other jurisdiction of incorporation)</td><td>(I.R.S. Employer Identification No.)</td></tr></table>
<p>{street}</p><p>Springfield, Ohio</p><p>{zip}</p>
<p>(Address of principal executive offices) (Zip Code)</p>
<p>{phone}</p><p>(Registrant&#8217;s telephone number, including area code)</p>
<p>Securities registered pursuant to Section 12(b)</p></body></html>"""

FIRMS = {
    1: ("Example Widgets, Inc.", "Delaware", "12-3456789", "One Sample Way", "45501", "(937) 555-0100"),
    2: ("Test Tools Corporation", "Ohio", "98-7654321", "200 Fixture Ave.", "45502", "937-555-0199"),
}
REGISTER = {
    1: ("EXAMPLE WIDGETS INC", "DE", "123456789", "1 SAMPLE WAY", "45501-1234", "9375550100"),
    2: ("Test Tools Corp /OH/", "OH", "987654321", "200 FIXTURE AVENUE", "45502", "937-555-0199"),
}


def page(cik):
    return COVER.format(**dict(zip(("name", "state", "ein", "street", "zip", "phone"), FIRMS[cik], strict=True)))


def record(cik):
    name, state, ein, street, postcode, phone = REGISTER[cik]
    return {
        "cik": str(cik), "name": name, "stateOfIncorporation": state, "ein": ein, "phone": phone,
        "addresses": {"business": {"street1": street, "zipCode": postcode}},
        "filings": {"recent": {"form": ["8-K", "10-K"], "accessionNumber": ["0-0-1", "0-0-2"],
                               "primaryDocument": ["a.htm", "b.htm"], "filingDate": ["2026-02-01", "2026-01-01"]}},
    }  # fmt: skip


def fake_get(url):
    if "submissions" in url:
        return json.dumps(record(int(url[-15:-5]))).encode()
    return page(int(url.split("/data/")[1].split("/")[0])).encode()


class CoverPage(unittest.TestCase):
    def test_reads_every_field_from_visible_text_only(self):
        got = kyc.read_cover(kyc.visible_lines(page(1)))
        self.assertEqual(
            got, kyc.Identity("Example Widgets, Inc.", "DE", "123456789", "One Sample Way", "45501", "(937) 555-0100")
        )

    def test_name_printed_without_a_label_is_still_read(self):
        lines = ["FORM 10-K", "Commission File Number 0-1", "EXAMPLE CORPORATION", "OHIO", "12-3456789",
                 "(STATE OF INCORPORATION)", "(I.R.S. ID)", "ONE EXAMPLE WAY, SPRINGFIELD, OHIO 45501",
                 "(937) 555-0100", "Securities registered pursuant to Section 12(b)"]  # fmt: skip
        got = kyc.read_cover(lines)
        self.assertEqual((got.legal_name, got.incorporated_in, got.tax_id), ("EXAMPLE CORPORATION", "OH", "123456789"))
        self.assertEqual((got.street, got.postcode), ("ONE EXAMPLE WAY, SPRINGFIELD, OHIO 45501", "45501"))

    def test_a_dot_inside_a_name_is_a_space(self):
        self.assertEqual(kyc.normalise("legal_name", "Shop.com, Inc."), kyc.normalise("legal_name", "SHOP COM INC"))
        self.assertEqual(kyc.normalise("legal_name", "A.B. Tools Co"), "AB TOOLS COMPANY")

    def test_page_without_the_label_gives_nothing(self):
        self.assertEqual(kyc.read_cover(["Quarterly newsletter"]), kyc.Identity())


class Decisions(unittest.TestCase):
    def setUp(self):
        self.register = kyc.Identity(*REGISTER[1])
        self.document = kyc.read_cover(kyc.visible_lines(page(1)))

    def test_formatting_differences_still_match(self):
        self.assertEqual(set(kyc.compare(self.document, self.register).values()), {"match"})

    def test_each_altered_critical_detail_is_stopped(self):
        for field in kyc.CRITICAL:
            forged = kyc.altered(self.document, field)
            self.assertNotEqual(kyc.decide(kyc.compare(forged, self.register)), "accept", field)

    def test_a_gap_in_the_register_is_not_treated_as_a_match(self):
        payload = {**record(1), "phone": None, "ein": None}
        register, _, _ = kyc.register_entry(payload)
        checks = kyc.compare(self.document, register)
        self.assertEqual((checks["phone"], checks["tax_id"]), ("unverified", "unverified"))
        self.assertEqual(kyc.decide(checks), "review")

    def test_a_missing_tax_number_goes_to_a_person(self):
        blank = kyc.Identity(**{**self.document.__dict__, "tax_id": ""})
        self.assertEqual(kyc.decide(kyc.compare(blank, self.register)), "review")


class Run(unittest.TestCase):
    def test_report_counts_genuine_and_forged_documents(self):
        report = kyc.run([1, 2], get=fake_get, sleep=lambda s: None)
        self.assertEqual(report["genuine_documents"], {"accept": 2, "review": 0, "reject": 0})
        self.assertEqual(report["forged_documents"]["wrong company"]["rejected"], 2)
        self.assertTrue(report["details"][0]["document"].endswith("/1/002/b.htm"))

    def test_one_bad_company_is_reported_and_the_rest_continue(self):
        def get(url):
            return b"{}" if "0000000002" in url else fake_get(url)

        report = kyc.run([1, 2], get=get, sleep=lambda s: None)
        self.assertEqual((report["companies"], report["failures"][0]["cik"]), (1, 2))

    def test_nothing_readable_is_an_error(self):
        with self.assertRaises(SourceError):
            kyc.run([1], get=lambda url: b"{}", sleep=lambda s: None)
        with self.assertRaises(SourceDataError):
            kyc.register_entry({"name": "x"})


class Fetch(unittest.TestCase):
    def test_retries_temporary_errors_only(self):
        for code, expected in ((503, 2), (403, 1)):
            calls = []

            def opener(request, timeout, code=code, calls=calls):
                calls.append(request)
                if len(calls) == 1:
                    raise urllib.error.HTTPError(request.full_url, code, "", None, None)
                return io.BytesIO(b"ok")

            if code == 503:
                self.assertEqual(kyc.fetch("https://example.test", opener, lambda s: None), b"ok")
            else:
                with self.assertRaises(SourceError):
                    kyc.fetch("https://example.test", opener, lambda s: None)
            self.assertEqual(len(calls), expected)
            self.assertIn("@", calls[0].get_header("User-agent"))


if __name__ == "__main__":
    unittest.main()
