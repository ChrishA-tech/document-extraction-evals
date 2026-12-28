"""Live arXiv client: API metadata plus PDF bytes, fetched at run time.

There is no bundled or fallback dataset. If arXiv cannot be reached, or
returns malformed data, the run fails loudly with a named error.
"""

import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .errors import InputError, SourceDataError, SourceError
from .models import SourceRecord

API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "document-extraction-evals/1.0 (live document extraction evaluation)"
MAX_PDF_BYTES = 40 * 1024 * 1024
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
ID_PATTERN = re.compile(r"arxiv\.org/abs/(.+?)v(\d+)$")


def build_query_url(search_query, max_results):
    """Build the arXiv API URL for a search, validating caller input."""
    if not search_query or not search_query.strip():
        raise InputError("search query must not be empty")
    if not 1 <= max_results <= 50:
        raise InputError("max_results must be between 1 and 50")
    params = urllib.parse.urlencode(
        {
            "search_query": search_query,
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    return f"{API_URL}?{params}"


def fetch_bytes(url, timeout=60, opener=None):
    """Fetch one URL live, raising SourceError on any failure."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=timeout) as response:
            return response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SourceError(f"live fetch failed for {url}: {exc}") from exc


def _text(entry, path):
    node = entry.find(path, ATOM)
    if node is None or node.text is None:
        return ""
    return " ".join(node.text.split())


def parse_atom(payload):
    """Parse an arXiv Atom feed into SourceRecord objects."""
    if (b"<!DOCTYPE" if isinstance(payload, bytes) else "<!DOCTYPE") in payload:
        raise SourceDataError("the feed contains a DOCTYPE, which can hide an entity attack")
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise SourceDataError(f"arXiv API returned malformed XML: {exc}") from exc
    records = []
    for entry in root.findall("a:entry", ATOM):
        abs_url = _text(entry, "a:id")
        match = ID_PATTERN.search(abs_url)
        if not match:
            raise SourceDataError(f"cannot parse arXiv id from {abs_url!r}")
        pdf_url = ""
        for link in entry.findall("a:link", ATOM):
            if link.get("title") == "pdf":
                pdf_url = link.get("href", "")
        title = _text(entry, "a:title")
        authors = [
            _text(author, "a:name") for author in entry.findall("a:author", ATOM)
        ]
        if not title or not authors or not pdf_url:
            raise SourceDataError(
                f"arXiv entry {abs_url} is missing title, authors, or PDF link"
            )
        primary = entry.find("arxiv:primary_category", ATOM)
        records.append(
            SourceRecord(
                arxiv_id=match.group(1),
                version=int(match.group(2)),
                title=title,
                authors=[name for name in authors if name],
                summary=_text(entry, "a:summary"),
                categories=[
                    cat.get("term", "")
                    for cat in entry.findall("a:category", ATOM)
                ],
                primary_category=(
                    primary.get("term", "") if primary is not None else ""
                ),
                published=_text(entry, "a:published"),
                updated=_text(entry, "a:updated"),
                pdf_url=pdf_url,
                abs_url=abs_url,
                comment=_text(entry, "arxiv:comment"),
            )
        )
    if not records:
        raise SourceDataError("arXiv API returned no entries for this query")
    return records


def fetch_records(search_query, max_results, opener=None):
    """Fetch ground-truth metadata live from the arXiv API."""
    url = build_query_url(search_query, max_results)
    return url, parse_atom(fetch_bytes(url, opener=opener))


def fetch_pdf(record, opener=None):
    """Fetch one document PDF live and check it really is a PDF."""
    payload = fetch_bytes(record.pdf_url, timeout=120, opener=opener)
    if len(payload) > MAX_PDF_BYTES:
        raise SourceDataError(
            f"PDF for {record.arxiv_id} is {len(payload)} bytes, "
            f"over the {MAX_PDF_BYTES} byte safety cap"
        )
    if not payload.startswith(b"%PDF"):
        raise SourceDataError(
            f"response for {record.arxiv_id} does not start with %PDF"
        )
    return payload


def pause(delay_seconds):
    """Wait between live requests, as the arXiv API terms request."""
    if delay_seconds < 0:
        raise InputError("delay must not be negative")
    if delay_seconds:
        time.sleep(delay_seconds)
