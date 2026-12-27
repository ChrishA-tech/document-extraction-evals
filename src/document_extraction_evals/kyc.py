"""Know-your-business check: does a company's document match the official register?

For each company the pipeline downloads its latest annual report (Form 10-K) from SEC EDGAR, reads the
identity details printed on the cover page, and compares them with the SEC's own company record. It then
attacks the check: a document from the wrong company, and documents with one detail altered, must not pass.

    python -m document_extraction_evals.kyc --split test --out outputs
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from .errors import DocumentExtractionError, SourceDataError, SourceError

SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{document}"
# the SEC asks automated clients to say who they are and how to reach them
USER_AGENT = "ChrishA-tech document-extraction-evals chrishpepfelixa@gmail.com"
DELAY_SECONDS = 0.3

# Extraction rules were written while looking at the dev companies only. Results are reported on test.
COMPANIES = {
    "dev": [320193, 789019, 19617, 104169, 21344, 78003, 50863, 320187, 1318605, 1018724],
    "test": [
        1045810, 34088, 93410, 80424, 12927, 18230, 37996, 1467858, 1744489, 909832,
        354950, 63908, 829224, 886982, 1403161, 1326801, 1652044, 200406, 310158, 66740,
    ],
}  # fmt: skip

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
STATE_NAMES = {name.upper(): code for code, name in STATES.items()}


@dataclass(frozen=True)
class Identity:
    """The details a compliance team would check. Empty means not found."""

    legal_name: str = ""
    incorporated_in: str = ""
    tax_id: str = ""
    street: str = ""
    postcode: str = ""
    phone: str = ""


CRITICAL = ("legal_name", "incorporated_in", "tax_id")
FIELDS = tuple(f.name for f in fields(Identity))


# ---------------------------------------------------------------- live sources


def fetch(url, opener=urllib.request.urlopen, sleep=time.sleep, attempts=4):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(attempts):
        try:
            with opener(request, timeout=60) as response:
                return response.read()
        except OSError as e:
            permanent = isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429
            if permanent or attempt == attempts - 1:
                raise SourceError(f"cannot read {url}: {e}") from e
            sleep(2**attempt)


def register_entry(payload):
    """Read the official record and find the latest annual report in it."""
    try:
        address = payload["addresses"]["business"]
        recent = payload["filings"]["recent"]
        latest = recent["form"].index("10-K")
        truth = Identity(
            legal_name=payload["name"] or "",
            incorporated_in=payload["stateOfIncorporation"] or "",
            tax_id=payload["ein"] or "",
            street=address["street1"] or "",
            postcode=address["zipCode"] or "",
            phone=payload["phone"] or "",
        )
        folder = recent["accessionNumber"][latest].replace("-", "")
        document = recent["primaryDocument"][latest]
        filed = recent["filingDate"][latest]
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise SourceDataError(f"unexpected company record: {type(e).__name__} {e}") from e
    return truth, ARCHIVE.format(cik=int(payload["cik"]), folder=folder, document=document), filed


# ----------------------------------------------------------------- extraction


class _VisibleText(HTMLParser):
    """Text as a reader sees it, one line per block or table cell.

    The filing also carries machine-readable tags that name each field. They are ignored on purpose,
    because reading them would answer the question without any extraction.
    """

    BLOCKS = {"p", "div", "td", "th", "tr", "table", "br", "li", "h1", "h2", "h3", "h4", "hr"}
    VOID = {"br", "hr", "img", "input", "meta", "link", "col"}

    def __init__(self, limit):
        super().__init__(convert_charrefs=True)
        self.lines, self.current, self.hidden, self.limit = [], [], [], limit

    def _break(self):
        line = re.sub(r"\s+", " ", "".join(self.current)).strip()
        if line:
            self.lines.append(line)
        self.current = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self._break()
        if tag in self.VOID:
            return
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        if self.hidden or tag in ("ix:header", "script", "style", "title") or "display:none" in style:
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden:
            if tag in self.hidden:
                while self.hidden.pop() != tag:
                    pass
        elif tag in self.BLOCKS:
            self._break()

    def handle_data(self, data):
        if not self.hidden and len(self.lines) < self.limit:
            self.current.append(data)


def visible_lines(html, limit=400):
    parser = _VisibleText(limit)
    parser.feed(html)
    parser._break()
    return parser.lines


NAME_LABEL = re.compile(r"exact\s+name\s+of\s+(the\s+)?registrant", re.I)
FILE_NUMBER = re.compile(r"commission\s+file\s+n", re.I)
ADDRESS_LABEL = re.compile(r"address(es)?\s+of\s+(the\s+)?(registrant.s\s+)?principal", re.I)
PHONE_LABEL = re.compile(r"telephone\s+number", re.I)
COVER_END = re.compile(r"securities\s+registered\s+pursuant", re.I)
EIN = re.compile(r"\b\d{2}\s?[-\u2010-\u2015]\s?\d{7}\b")
ZIP = re.compile(r"\b\d{5}(?:-\d{4})?\b")
PHONE = re.compile(r"\(?\b\d{3}\)?[\s.\-\u2010-\u2015]*\d{3}[\s.\-\u2010-\u2015]+\d{4}\b")
STREET = re.compile(r"^(\d+[\w-]*|One|Two|Three|P\.?\s?O\.?\s+Box)\s+\S", re.I)


def _find(pattern, lines, start=0):
    return next((i for i in range(start, len(lines)) if pattern.search(lines[i])), None)


def read_cover(lines):
    """Pull the identity details out of a cover page, where each value sits just above its label."""
    name_at = _find(NAME_LABEL, lines)
    if name_at is None:  # some covers print the name without a label, straight after the file number
        file_number_at = _find(FILE_NUMBER, lines)
        if file_number_at is None:
            return Identity()
        after = range(file_number_at + 1, min(file_number_at + 6, len(lines)))
        name_at = next((i + 1 for i in after if re.search(r"[A-Za-z]{3}", lines[i])), len(lines))
        if name_at >= len(lines):
            return Identity()
    end = _find(COVER_END, lines, name_at) or min(len(lines), name_at + 60)
    cover = lines[name_at:end]
    text = "\n".join(cover)

    labelled = NAME_LABEL.search(lines[name_at])
    before_label = lines[name_at][: labelled.start()].strip(" (") if labelled else ""
    name = before_label or next((x for x in reversed(lines[:name_at]) if re.search(r"[A-Za-z]{2}", x)), "")

    state = ""
    for line in cover:
        code = STATE_NAMES.get(re.sub(r"[^A-Za-z ]", "", line).strip().upper())
        if code:
            state = code
            break
        if ADDRESS_LABEL.search(line):
            break

    ein = EIN.search(text)
    phone_at = _find(PHONE_LABEL, cover)
    phones = PHONE.findall("\n".join(cover[: phone_at + 3] if phone_at is not None else cover))
    phones = [p for p in phones if not EIN.search(p)]

    label_at = _find(ADDRESS_LABEL, cover)
    window = cover[1 if labelled else 0 : (label_at if label_at is not None else len(cover)) + 6]
    street = next((x for x in window if STREET.match(x) and not PHONE.search(x) and not EIN.search(x)), "")
    zips = [z for z in ZIP.findall("\n".join(x for x in window if not EIN.search(x) and x != street))]
    if not zips and street:
        zips = ZIP.findall(street)[-1:]
    return Identity(
        legal_name=name,
        incorporated_in=state,
        tax_id=re.sub(r"\D", "", ein.group()) if ein else "",
        street=street,
        postcode=zips[0] if zips else "",
        phone=phones[-1] if phones else "",
    )


# ------------------------------------------------------------------ comparison

_STREET_WORDS = {
    "ST": "STREET", "AVE": "AVENUE", "AV": "AVENUE", "BLVD": "BOULEVARD", "RD": "ROAD", "DR": "DRIVE",
    "PKWY": "PARKWAY", "PKY": "PARKWAY", "PLZ": "PLAZA", "LN": "LANE", "CTR": "CENTER", "SQ": "SQUARE",
    "HWY": "HIGHWAY", "N": "NORTH", "S": "SOUTH", "E": "EAST", "W": "WEST", "ONE": "1", "TWO": "2", "THREE": "3",
}  # fmt: skip
_NAME_WORDS = {
    "CORP": "CORPORATION", "CO": "COMPANY", "INC": "INCORPORATED", "COS": "COMPANIES", "LTD": "LIMITED",
}  # fmt: skip


def normalise(field, value):
    value = value.upper().strip()
    if field in ("tax_id", "phone"):
        return re.sub(r"\D", "", value)[-10:]
    if field == "postcode":
        return re.sub(r"\D", "", value)[:5]
    if field == "incorporated_in":
        return STATE_NAMES.get(value, value)
    value = re.sub(r"/[A-Z]{2,3}/?", " ", value)  # the register adds suffixes such as /DE/
    value = re.sub(r"(?<=\w\w)\.(?=\w\w)", " ", value)  # example.com and EXAMPLE COM are the same name
    value = re.sub(r"[.'\u2019]", "", value).replace("&", " AND ")
    words = re.findall(r"[A-Z0-9]+", value)
    if field == "street":
        return " ".join(_STREET_WORDS.get(w, w) for w in words)
    words = [_NAME_WORDS.get(w, w) for w in words if w != "THE"]
    return " ".join(words)


def compare(document, register):
    """Each field is match, mismatch, missing (not in the document) or unverified (not in the register)."""
    result = {}
    for field in FIELDS:
        found, truth = (normalise(field, getattr(x, field)) for x in (document, register))
        if not found:
            result[field] = "missing"
        elif not truth:
            result[field] = "unverified"
        elif found == truth or (field == "street" and truth and (found.startswith(truth) or truth.startswith(found))):
            result[field] = "match"
        else:
            result[field] = "mismatch"
    return result


def decide(checks):
    """Accept only when every critical detail matches and at most one other needs a look.

    A different tax number, or two critical mismatches, is rejected. Anything else goes to a person.
    """
    critical = [checks[f] for f in CRITICAL]
    if checks["tax_id"] == "mismatch" or critical.count("mismatch") >= 2:
        return "reject"
    others = sum(checks[f] != "match" for f in FIELDS if f not in CRITICAL)
    return "accept" if critical == ["match"] * 3 and others <= 1 else "review"


# --------------------------------------------------------------------- attacks


def altered(identity, field):
    """The same document with one detail changed, as in a doctored copy."""
    value = getattr(identity, field)
    if field == "tax_id":
        changed = value[:-1] + str((int(value[-1]) + 1) % 10)
    elif field == "incorporated_in":
        changed = "NV" if value != "NV" else "DE"
    else:
        changed = value + " Holdings"
    return Identity(**{**asdict(identity), field: changed})


def attack(cases):
    """Count how many forged documents each decision lets through."""
    outcomes = {"wrong company": [], **{f"altered {f}": [] for f in CRITICAL}}
    for i, (document, _) in enumerate(cases):
        for j, (_, register) in enumerate(cases):
            if i != j:
                outcomes["wrong company"].append(decide(compare(document, register)))
    for document, register in cases:
        for field in CRITICAL:
            if compare(document, register)[field] == "match":
                outcomes[f"altered {field}"].append(decide(compare(altered(document, field), register)))
    return {
        name: {"attempts": len(d), "accepted": d.count("accept"), "review": d.count("review"),
               "rejected": d.count("reject")}
        for name, d in outcomes.items()
    }  # fmt: skip


# ------------------------------------------------------------------------- run


def run(ciks, get=fetch, sleep=time.sleep):
    companies, failures, cases = [], [], []
    for cik in ciks:
        try:
            truth, url, filed = register_entry(json.loads(get(SUBMISSIONS.format(cik=cik))))
            sleep(DELAY_SECONDS)
            found = read_cover(visible_lines(get(url).decode("utf-8", errors="replace")))
        except (DocumentExtractionError, json.JSONDecodeError) as e:
            failures.append({"cik": cik, "error": str(e)})
            continue
        sleep(DELAY_SECONDS)
        checks = compare(found, truth)
        cases.append((found, truth))
        companies.append(
            {
                "cik": cik, "document": url, "filed": filed, "decision": decide(checks), "checks": checks,
                "differences": {
                    f: {"document": getattr(found, f), "register": getattr(truth, f)}
                    for f, r in checks.items() if r != "match"
                },
            }
        )  # fmt: skip
    if not companies:
        raise SourceError(f"no company could be read: {failures[:2]}")
    n = len(companies)
    decisions = [c["decision"] for c in companies]
    return {
        "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "companies": n,
        "failures": failures,
        "field_match_rate": {f: round(sum(c["checks"][f] == "match" for c in companies) / n, 3) for f in FIELDS},
        "genuine_documents": {d: decisions.count(d) for d in ("accept", "review", "reject")},
        "forged_documents": attack(cases),
        "details": companies,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=sorted(COMPANIES), default="test")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        report = {"split": args.split, **run(COMPANIES[args.split])}
    except DocumentExtractionError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / f"kyc-{args.split}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    forged = report["forged_documents"].values()
    if any(f["accepted"] for f in forged):
        print("error: a forged document was accepted", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
