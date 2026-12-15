"""Typed errors so failures are loud and named, never silently replaced."""


class DocumentExtractionError(Exception):
    """Base class for every error this package raises on purpose."""


class SourceError(DocumentExtractionError):
    """The live source could not be reached or returned an error."""


class SourceDataError(DocumentExtractionError):
    """The live source returned data that does not match the expected shape."""


class PdfError(DocumentExtractionError):
    """A fetched document is not a readable PDF."""


class InputError(DocumentExtractionError):
    """Caller supplied invalid input."""
