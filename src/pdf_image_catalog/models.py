"""Data the rest of the pipeline can rely on.

A figure record is the contract between this step and later lesson or video
steps. File names are ASCII. Captions, tags, and placement hints keep the
textbook's own words.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class CatalogError(Exception):
    """The PDF could not be turned into a figure catalog."""


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def area(self) -> float:
        return self.width * self.height

    def expand_x(self, pad: float, limit: "Box") -> "Box":
        return Box(
            max(limit.x0, self.x0 - pad),
            self.y0,
            min(limit.x1, self.x1 + pad),
            self.y1,
        )

    def clamp(self, limit: "Box") -> "Box | None":
        x0 = max(self.x0, limit.x0)
        y0 = max(self.y0, limit.y0)
        x1 = min(self.x1, limit.x1)
        y1 = min(self.y1, limit.y1)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        return Box(x0, y0, x1, y1)

    def rounded(self) -> tuple[float, float, float, float]:
        return (
            round(self.x0, 2),
            round(self.y0, 2),
            round(self.x1, 2),
            round(self.y1, 2),
        )


@dataclass
class TextBlock:
    box: Box
    text: str
    font_size: float


@dataclass
class RasterImage:
    box: Box
    xref: int
    png: bytes
    width: int
    height: int
    image_sha256: str


@dataclass
class PageContent:
    page_number: int
    page_label: str
    width: float
    height: float
    texts: list[TextBlock]
    images: list[RasterImage]

    @property
    def box(self) -> Box:
        return Box(0.0, 0.0, self.width, self.height)


@dataclass
class Chapter:
    kind: str
    title: str
    heading: str
    start_page: int
    end_page: int
    index: int = 0
    folder_name: str | None = None


@dataclass
class Occurrence:
    page_number: int
    page_label: str
    box: tuple[float, float, float, float]


@dataclass
class ExtractedAsset:
    role: str
    extraction: str
    decoration_kind: str | None
    caption: str
    figure_label: str | None
    title: str
    context: str
    nearby_text: str
    relevant_sentences: list[str]
    image_png: bytes
    width: int
    height: int
    image_sha256: str
    name_source: str
    occurrences: list[Occurrence]
    chapter_title: str = ""
    chapter_index: int = 0
    chapter_folder: str | None = None
    chapter_kind: str = ""


@dataclass
class TagInput:
    """What a tagger is allowed to see for one figure."""

    caption: str
    title: str
    figure_label: str | None
    chapter_title: str
    page_number: int
    page_text: str
    nearby_text: str
    relevant_sentences: list[str]
    extraction: str
    name_source: str
    image_png: bytes


@dataclass
class TagResult:
    title: str
    tags: list[str]
    description: str
    placement_hint: str
    warning: str | None = None


@dataclass
class TaggedAsset:
    asset: ExtractedAsset
    tag: TagResult
    warnings: list[str] = field(default_factory=list)
