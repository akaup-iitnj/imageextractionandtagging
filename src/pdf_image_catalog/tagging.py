"""Name a figure from its caption and the page around it.

The default tagger does not call a model. It uses the caption, sentences that
cite the figure, and the chapter title. Swap in another tagger by implementing
tag(TagInput) -> TagResult. See llm_tagger.py for an optional model-backed one.
"""

from __future__ import annotations

from typing import Protocol

from pdf_image_catalog.models import TagInput, TagResult
import re

from pdf_image_catalog.textutil import (
    GENERIC_WORDS,
    STOPWORDS,
    content_words,
    normalize_space,
    strip_leading_article,
    unique_keep_order,
)

TYPE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("micrograph", ("microscope", "micrograph", "magnification")),
    ("photograph", ("photograph", "photo")),
    ("map", ("map",)),
    ("graph", ("graph", "plot")),
    ("chart", ("chart", "bar chart", "pie chart")),
    ("diagram", ("diagram", "schematic", "cross section", "cross-section")),
)


class Tagger(Protocol):
    def tag(self, figure: TagInput) -> TagResult:
        """Return the title, tags, description, and placement hint for one figure."""


class HeuristicTagger:
    """Tags from the caption and nearby textbook sentences."""

    def tag(self, figure: TagInput) -> TagResult:
        title = figure.title.strip() or f"Image on page {figure.page_number}"
        tags = _tags(figure, title)
        description = _description(title, figure.relevant_sentences)
        hint = _placement_hint(figure, title)
        return TagResult(
            title=title,
            tags=tags,
            description=description,
            placement_hint=hint,
        )


def adjacent_content_bigrams(text: str) -> list[str]:
    tokens = re.findall(r"[^\W\d_]{2,}", text.lower(), flags=re.UNICODE)
    phrases = []
    for left, right in zip(tokens, tokens[1:]):
        if left in STOPWORDS or right in STOPWORDS:
            continue
        if len(left) < 3 or len(right) < 3:
            continue
        phrases.append(f"{left} {right}")
    return phrases


def _tags(figure: TagInput, title: str) -> list[str]:
    # A guessed name must not be tagged as if the nearby sentence described the picture.
    if figure.name_source == "page":
        return ["no-printed-caption"]
    tags: list[str] = []
    stripped = strip_leading_article(title).rstrip(".")
    if stripped:
        tags.append(stripped.lower())
    for phrase in adjacent_content_bigrams(stripped):
        tags.append(phrase)
    blob = " ".join(
        [
            figure.caption,
            title,
            figure.nearby_text,
            " ".join(figure.relevant_sentences),
        ]
    ).lower()
    for tag, needles in TYPE_RULES:
        if any(needle in blob for needle in needles):
            tags.append(tag)
    if figure.extraction == "rendered-region" and figure.name_source != "map" and "diagram" not in tags:
        tags.append("diagram")
    if figure.extraction == "full-page-scan":
        tags.append("full-page-scan")
    if figure.name_source == "heading":
        tags.append("no-printed-caption")
    if figure.name_source == "map":
        tags.append("map")
    chapter = figure.chapter_title.strip()
    if chapter and chapter not in {"Document", "Front matter"}:
        # The chapter title already lives on chapter_title. Repeating it on
        # every figure does not help a later step choose among them.
        if figure.figure_label:
            tags.append(figure.figure_label.lower())
        for word in content_words(stripped):
            if len(word) >= 4 and word not in GENERIC_WORDS:
                tags.append(word)
    return unique_keep_order(tags)[:8]


def _description(title: str, relevant: list[str]) -> str:
    clean = title.rstrip(".")
    if relevant:
        return f"{clean}. {relevant[0]}"
    return clean


def _placement_hint(figure: TagInput, title: str) -> str:
    subject = title.rstrip(".")
    where = ""
    if figure.chapter_title and figure.chapter_title not in {"Document", "Front matter"}:
        where = f" in {figure.chapter_title}"
    if figure.name_source == "page":
        hint = f"This picture has no printed caption. It is on page {figure.page_number}{where}."
        return hint + _nearby_clause(figure)
    if figure.name_source == "heading":
        hint = (
            f"This picture fills the page. Its name is the page heading, {subject}, "
            f"not a caption of what the picture shows. It is on page {figure.page_number}{where}."
        )
        return hint + _nearby_clause(figure)
    if figure.name_source == "map":
        return f"Use this map when the lesson is about {subject}{where}."
    label = f" ({figure.figure_label})" if figure.figure_label else ""
    hint = f"Use this figure when the lesson is about {subject}{where}{label}."
    if figure.relevant_sentences:
        hint += " The textbook says: " + figure.relevant_sentences[0]
    elif figure.nearby_text:
        hint += _nearby_clause(figure)
    return hint


def _nearby_clause(figure: TagInput) -> str:
    if figure.relevant_sentences:
        return ""
    snippet = normalize_space(figure.nearby_text)
    if not snippet:
        return ""
    if len(snippet) > 280:
        snippet = snippet[:277].rstrip() + "..."
    return " Nearby text: " + snippet
