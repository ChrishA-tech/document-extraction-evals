"""Score extracted fields against the source record, token by token."""

import re
from collections import Counter

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


def tokens(text):
    """Normalised word tokens: lowercase, punctuation removed."""
    return TOKEN_PATTERN.findall(text.lower())


def token_scores(extracted_text, truth_text):
    """Multiset token precision, recall, and F1 for one field."""
    extracted = Counter(tokens(extracted_text))
    truth = Counter(tokens(truth_text))
    overlap = sum((extracted & truth).values())
    precision = overlap / sum(extracted.values()) if extracted else 0.0
    recall = overlap / sum(truth.values()) if truth else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def surname_recall(author_region_text, authors):
    """Share of author surnames present in the extracted author region.

    This measures author-region segmentation. It does not claim a
    parsed author list, because affiliations share the same region.
    """
    if not authors:
        return 0.0
    region = author_region_text.lower()
    hits = sum(
        1 for name in authors if name.split() and name.split()[-1].lower() in region
    )
    return round(hits / len(authors), 4)


def score_document(record, extracted):
    """All per-document scores against the source record."""
    title = token_scores(extracted.title, record.title)
    abstract = token_scores(extracted.abstract, record.summary)
    return {
        "title_precision": title["precision"],
        "title_recall": title["recall"],
        "title_f1": title["f1"],
        "title_exact": tokens(extracted.title) == tokens(record.title),
        "author_surname_recall": surname_recall(
            extracted.author_region_text, record.authors
        ),
        "abstract_precision": abstract["precision"],
        "abstract_recall": abstract["recall"],
        "abstract_f1": abstract["f1"],
        "stamp_match": (
            extracted.stamp_id == record.arxiv_id
            and extracted.stamp_version == record.version
        ),
        "stamp_category_match": extracted.stamp_category == record.primary_category,
    }
