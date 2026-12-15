"""Data models for source records, extracted fields, and evaluation."""

from dataclasses import dataclass, field


@dataclass
class SourceRecord:
    """Ground-truth metadata for one document, from the arXiv API."""

    arxiv_id: str
    version: int
    title: str
    authors: list
    summary: str
    categories: list
    primary_category: str
    published: str
    updated: str
    pdf_url: str
    abs_url: str
    comment: str = ""


@dataclass
class Fragment:
    """One positioned text fragment from a PDF page."""

    text: str
    size: float
    x: float
    y: float
    rotation: float = 0.0


@dataclass
class ExtractedDocument:
    """Fields extracted from PDF page content only.

    Embedded PDF metadata is deliberately never read: it often repeats
    the source metadata, so using it would inflate every score.
    """

    stamp_id: str = ""
    stamp_version: int = 0
    stamp_category: str = ""
    title: str = ""
    title_confidence: str = "high"
    author_region_text: str = ""
    abstract: str = ""
    abstract_captured: bool = False
    section_headings: list = field(default_factory=list)
    figure_captions: int = 0
    table_captions: int = 0
    reference_entries: int = 0
    page_count: int = 0
    text_chars: int = 0
    issues: list = field(default_factory=list)


@dataclass
class DocumentResult:
    """Extraction, scores, and validation outcome for one document."""

    record: SourceRecord
    extracted: ExtractedDocument
    pdf_bytes: int
    scores: dict
    validation_status: str
    validation_reasons: list
