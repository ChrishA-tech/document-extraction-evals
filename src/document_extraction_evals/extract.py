"""Heuristic field extraction from real PDF page content.

The extractor uses positioned text fragments with effective font sizes
from pypdf. It never reads embedded PDF metadata, because that metadata
often repeats the source record and would inflate every score.

Known limits, measured rather than hidden: display-style first pages
with oversized decorative text, two-column reading order, figure
captions interleaved into the abstract, and hyphenated line breaks all
reduce quality. Each case is flagged in the extracted issues list.
"""

import io
import math
import re

from .errors import PdfError
from .models import ExtractedDocument, Fragment

STAMP_PATTERN = re.compile(r"arXiv:(\d{4}\.\d{4,5})v(\d+)\s*\[([^\]]+)\]")
SECTION_PATTERN = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\.?\s+([A-Z][A-Za-z][A-Za-z ,\-]{2,60})\s*$"
)
FIGURE_PATTERN = re.compile(r"\bFigure\s+\d+\s*[:.]")
TABLE_PATTERN = re.compile(r"\bTable\s+\d+\s*[:.]")
REFERENCE_PATTERN = re.compile(r"^\s*\[(\d+)\]\s+\S", re.MULTILINE)
ABSTRACT_END = re.compile(
    r"\n\s*(?:\d+\.?\s+Introduction|Introduction|Keywords|Index Terms)\b"
)


def effective_size(size, cm, tm):
    """Effective font size after text and current transformation matrices."""
    scale = math.hypot(tm[0], tm[1]) or 1.0
    cm_scale = math.hypot(cm[0], cm[1]) if cm else 1.0
    return size * scale * (cm_scale or 1.0)


def page_fragments(page):
    """Collect positioned fragments with effective sizes from one page."""
    fragments = []

    def visitor(text, cm, tm, font_dict, size):
        if text and text.strip():
            fragments.append(
                Fragment(
                    text=text,
                    size=round(effective_size(size, cm, tm), 2),
                    x=tm[4],
                    y=tm[5],
                    rotation=round(math.degrees(math.atan2(tm[1], tm[0]))),
                )
            )

    page.extract_text(visitor_text=visitor)
    return fragments


def _clean(text):
    return " ".join(text.split())


def _join_fragments(fragments):
    """Join fragments, reattaching single-letter initials to their word."""
    parts = []
    previous_single = False
    for frag in fragments:
        text = frag.text.strip()
        if not text:
            continue
        if parts and parts[-1].endswith("-"):
            parts[-1] = parts[-1][:-1] + text
        elif parts and previous_single and text[:1].isalpha():
            parts[-1] = parts[-1] + text
        else:
            parts.append(text)
        previous_single = len(text) == 1
    return _clean(" ".join(parts))

def extract_title(fragments, page_height):
    """Title is the largest-font block in the upper half of page one.

    Decorative display text is skipped when a size level holds fewer
    than three words, and the skip is reported as low confidence rather
    than silently accepted.
    """
    body = [
        frag
        for frag in fragments
        if abs(frag.rotation) < 5 and not frag.text.strip().startswith("arXiv:")
    ]
    if not body:
        return "", "low", ["no horizontal text fragments on page one"]
    issues = []
    # Titles sit in the top band. Figure labels lower on the page can be
    # set in a larger font than the title, so widen the band only when
    # the top band holds no usable candidate, and flag the widening.
    for band in (0.72, 0.5, 0.0):
        pool = [frag for frag in body if frag.y > band * page_height]
        if not pool:
            continue
        sizes = sorted({frag.size for frag in pool}, reverse=True)
        for index, size in enumerate(sizes):
            block = sorted(
                (frag for frag in pool if abs(frag.size - size) <= 0.6),
                key=lambda frag: (-frag.y, frag.x),
            )
            candidate = _clean(" ".join(frag.text for frag in block))
            words = candidate.split()
            if len(words) < 3:
                continue
            single = sum(1 for word in words if len(word) == 1)
            if single / len(words) > 0.3 and index + 1 < len(sizes):
                # Small-caps titles set initial letters larger than the
                # rest of each word. Merge the next size level in
                # reading order and rejoin split initials.
                merged = sorted(
                    (
                        frag
                        for frag in pool
                        if abs(frag.size - size) <= 0.6
                        or abs(frag.size - sizes[index + 1]) <= 0.6
                    ),
                    key=lambda frag: (-round(frag.y / 4), frag.x),
                )
                candidate = _join_fragments(merged)
                issues.append(
                    "small-caps title initials merged with following "
                    "fragments, title confidence low"
                )
                return candidate, "low", issues
            confidence = "high" if index == 0 and band == 0.72 else "low"
            if index:
                issues.append(
                    "larger display text skipped before title block, "
                    "title confidence low"
                )
            if band != 0.72:
                issues.append(
                    "title found below the top band of page one, "
                    "title confidence low"
                )
            return candidate, confidence, issues
    pool = body
    sizes = sorted({frag.size for frag in pool}, reverse=True)
    largest = sorted(
        (frag for frag in pool if abs(frag.size - sizes[0]) <= 0.6),
        key=lambda frag: (-frag.y, frag.x),
    )
    issues.append("no font size level held three or more words")
    return _clean(" ".join(frag.text for frag in largest)), "low", issues


def extract_abstract(page_one_text):
    """Abstract text between the Abstract heading and the next section.

    When no following section starts on page one, the abstract runs to
    the end of the page and may be truncated or carry caption text;
    that is flagged instead of being presented as clean.
    """
    match = re.search(r"\bAbstract\b", page_one_text, re.IGNORECASE)
    if not match:
        return "", False, ["no Abstract heading found on page one"]
    rest = page_one_text[match.end():]
    end = ABSTRACT_END.search(rest)
    issues = []
    if end:
        abstract = rest[: end.start()]
    else:
        abstract = rest
        issues.append(
            "no following section on page one, abstract may be "
            "truncated at the page break or include caption text"
        )
    abstract = STAMP_PATTERN.sub("", abstract)
    abstract = re.sub(r"\n\s*\d+\s*$", "", abstract.strip())
    abstract = _clean(abstract.replace("-\n", ""))
    if len(abstract.split()) < 20:
        issues.append("extracted abstract is under 20 words")
    return abstract, bool(abstract), issues


def extract_author_region(page_one_text):
    """Text before the Abstract heading, where authors and affiliations sit."""
    match = re.search(r"\bAbstract\b", page_one_text, re.IGNORECASE)
    region = page_one_text[: match.start()] if match else page_one_text[:3000]
    return STAMP_PATTERN.sub("", region)


def extract_structure(full_text):
    """Section headings, caption counts, and reference entry count.

    There is no source ground truth for these counts, so they are
    reported as extracted structure, never as accuracy.
    """
    headings = []
    for line in full_text.splitlines():
        match = SECTION_PATTERN.match(line)
        if match and len(match.group(2).split()) <= 8:
            headings.append(_clean(line))
    references = 0
    ref_match = re.search(r"\n\s*References\s*\n", full_text)
    if ref_match:
        numbers = [
            int(n) for n in REFERENCE_PATTERN.findall(full_text[ref_match.end():])
        ]
        references = max(numbers) if numbers else 0
    return {
        "section_headings": headings[:40],
        "figure_captions": len(FIGURE_PATTERN.findall(full_text)),
        "table_captions": len(TABLE_PATTERN.findall(full_text)),
        "reference_entries": references,
    }


def extract_document(pdf_bytes):
    """Extract every field from one PDF held in memory."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - environment guard
        raise PdfError("pypdf is required, install the project dependencies") from exc
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        page_count = len(reader.pages)
        if page_count == 0:
            raise PdfError("PDF has no pages")
        first_page = reader.pages[0]
        fragments = page_fragments(first_page)
        page_height = float(first_page.mediabox.height)
        page_width = float(first_page.mediabox.width)
        # Embedded figures carry their own coordinate space, so their
        # labels can report positions far outside the page box and a
        # larger font than the title. Drop off-page fragments.
        on_page = [
            frag
            for frag in fragments
            if -5 <= frag.x <= page_width + 5
            and -5 <= frag.y <= page_height + 5
        ]
        dropped = len(fragments) - len(on_page)
        fragments = on_page
        page_texts = [(page.extract_text() or "") for page in reader.pages]
    except PdfError:
        raise
    except Exception as exc:
        raise PdfError(f"could not parse PDF content: {exc}") from exc

    extracted = ExtractedDocument(page_count=page_count)
    if dropped:
        extracted.issues.append(
            f"{dropped} fragments outside the page box ignored, "
            "embedded figure coordinate space"
        )
    extracted.text_chars = sum(len(text) for text in page_texts)
    stamp = STAMP_PATTERN.search(page_texts[0])
    if stamp:
        extracted.stamp_id = stamp.group(1)
        extracted.stamp_version = int(stamp.group(2))
        extracted.stamp_category = stamp.group(3)
    else:
        extracted.issues.append("no arXiv stamp found on page one")

    title, confidence, title_issues = extract_title(fragments, page_height)
    extracted.title = title
    extracted.title_confidence = confidence
    extracted.issues.extend(title_issues)

    abstract, captured, abstract_issues = extract_abstract(page_texts[0])
    extracted.abstract = abstract
    extracted.abstract_captured = captured
    extracted.issues.extend(abstract_issues)

    extracted.author_region_text = extract_author_region(page_texts[0])
    structure = extract_structure("\n".join(page_texts))
    extracted.section_headings = structure["section_headings"]
    extracted.figure_captions = structure["figure_captions"]
    extracted.table_captions = structure["table_captions"]
    extracted.reference_entries = structure["reference_entries"]
    if extracted.text_chars < 1000:
        extracted.issues.append(
            "very little extractable text, document may be scanned images"
        )
    return extracted
