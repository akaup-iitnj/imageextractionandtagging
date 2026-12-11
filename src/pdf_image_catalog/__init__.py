"""Extract textbook figures into chapter folders with captions and tags."""

from pdf_image_catalog.models import CatalogError, TagInput, TagResult
from pdf_image_catalog.pipeline import catalog_pdf
from pdf_image_catalog.tagging import HeuristicTagger

__version__ = "0.1.0"

__all__ = [
    "CatalogError",
    "HeuristicTagger",
    "TagInput",
    "TagResult",
    "catalog_pdf",
    "__version__",
]
