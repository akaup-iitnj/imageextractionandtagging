"""Split a textbook into chapters.

The PDF outline wins when the file has one. Otherwise a prominent line near
the top of a page starts a chapter: "Chapter 1" plus a short subtitle, or a
large section title such as "Europe". A contents line with leader dots is not
a chapter. A later heading closes the previous chapter. Pages before the first
chapter are front matter.
"""

from __future__ import annotations

import hashlib
import re

from pdf_image_catalog.models import Chapter, PageContent, TextBlock
from pdf_image_catalog.textutil import (
    is_contact_line,
    is_contents_entry,
    is_teacher_instruction,
    normalize_space,
    parse_strong_caption,
    slug,
)

CHAPTER_LINE = re.compile(
    r"^(chapter|unit|lesson|module|part)\s+([0-9]+|[ivxlcdm]+)\b\s*(?:[:.\-\u2013\u2014|]\s*)?(.*)$",
    re.IGNORECASE,
)


def looks_like_chapter_heading(text: str) -> bool:
    return CHAPTER_LINE.match(normalize_space(text)) is not None


def display_title(raw: str) -> str:
    match = CHAPTER_LINE.match(normalize_space(raw))
    if match and match.group(3).strip(" :-|\"'“”‘’"):
        return collapse_tracking(match.group(3).strip(" :-|\"'“”‘’"))
    return collapse_tracking(normalize_space(raw).strip("\"'“”‘’"))


def collapse_tracking(text: str) -> str:
    """Join letters a layout program spaced out, as in "G eography".

    This only runs when several tokens are single letters, so a normal title
    such as "A simple animal cell" is left alone.
    """

    clean = normalize_space(text)
    tokens = clean.split()
    singles = sum(1 for token in tokens if len(token) == 1 and token.isalpha())
    if singles < 2 or singles < len(tokens) / 3:
        return clean
    merged: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        nxt = tokens[index + 1] if index + 1 < len(tokens) else ""
        # "H istory" and "A t", but not the word "a" glued to the next word.
        if (
            len(token) == 1
            and token.isalpha()
            and nxt[:1].islower()
            and nxt.lower() not in {"a", "i"}
        ):
            merged.append(token + nxt)
            index += 2
            continue
        merged.append(token)
        index += 1
    collapsed = re.sub(r"\s*'\s*", "'", " ".join(merged))
    return normalize_space(collapsed)


def detect_chapters(pages: list[PageContent], toc: list) -> tuple[list[Chapter], str]:
    page_count = max(len(pages), 1)
    outlined = chapters_from_toc(toc, page_count)
    if outlined:
        return _finish(outlined, page_count), "outline"
    headed = chapters_from_headings(pages)
    if headed:
        return _finish(headed, page_count), "headings"
    document = Chapter(
        kind="document",
        title="Document",
        heading="",
        start_page=1,
        end_page=page_count,
    )
    _assign_folders([document])
    return [document], "document"


def chapter_for_page(chapters: list[Chapter], page_number: int) -> Chapter:
    eligible = [
        chapter
        for chapter in chapters
        if chapter.start_page <= page_number <= chapter.end_page
    ]
    if not eligible:
        return chapters[-1]
    return max(
        eligible,
        key=lambda chapter: (chapter.start_page, chapter.kind != "front-matter"),
    )


def chapters_from_toc(toc: list, page_count: int) -> list[Chapter]:
    if not toc:
        return []
    top_level = min(int(row[0]) for row in toc)
    chapters: list[Chapter] = []
    for row in toc:
        if int(row[0]) != top_level:
            continue
        raw = normalize_space(str(row[1]))
        if not raw:
            continue
        start = int(row[2])
        if start < 1:
            continue
        start = min(start, page_count)
        chapters.append(
            Chapter(
                kind="chapter",
                title=display_title(raw),
                heading=raw,
                start_page=start,
                end_page=start,
            )
        )
    return chapters


def chapters_from_headings(pages: list[PageContent]) -> list[Chapter]:
    body_size = _body_font_size(pages)
    found: list[tuple[int, str, str]] = []
    seen: set[str] = set()
    for page in pages:
        candidates = _heading_candidates(page, body_size)
        if not candidates:
            continue
        # The largest heading on the page decides. A smaller label under a
        # repeated chapter title, such as "Big Question", does not start one.
        title, raw = candidates[0]
        key = _heading_key(title)
        if not key or key in seen:
            continue
        seen.add(key)
        found.append((page.page_number, title, raw))
    return [
        Chapter(
            kind="chapter",
            title=title,
            heading=raw,
            start_page=start,
            end_page=start,
        )
        for start, title, raw in found
    ]


def _finish(chapters: list[Chapter], page_count: int) -> list[Chapter]:
    ordered = sorted(chapters, key=lambda chapter: chapter.start_page)
    _apply_ranges(ordered, page_count)
    if ordered and ordered[0].start_page > 1:
        ordered.insert(
            0,
            Chapter(
                kind="front-matter",
                title="Front matter",
                heading="",
                start_page=1,
                end_page=ordered[0].start_page - 1,
            ),
        )
    _assign_folders(ordered)
    return ordered


def _apply_ranges(chapters: list[Chapter], page_count: int) -> None:
    for index, chapter in enumerate(chapters):
        if index + 1 < len(chapters) and chapters[index + 1].start_page > chapter.start_page:
            chapter.end_page = chapters[index + 1].start_page - 1
        else:
            chapter.end_page = max(chapter.start_page, page_count if index + 1 == len(chapters) else chapter.start_page)


def _assign_folders(chapters: list[Chapter]) -> None:
    number = 1
    used: set[str] = set()
    for chapter in chapters:
        if chapter.kind == "front-matter":
            chapter.index = 0
            name = "00-front-matter"
        else:
            chapter.index = number
            piece = slug(chapter.title, 40)
            if not piece:
                digest = hashlib.sha1(chapter.title.encode("utf-8")).hexdigest()[:6]
                piece = f"chapter-{digest}"
            name = f"{number:02d}-{piece}"
            number += 1
        base = name
        suffix = 2
        while name in used:
            name = f"{base}-{suffix}"
            suffix += 1
        used.add(name)
        chapter.folder_name = name


def _body_font_size(pages: list[PageContent]) -> float:
    weights: list[tuple[float, int]] = []
    for page in pages:
        for block in page.texts:
            weights.append((block.font_size, max(len(block.text), 1)))
    if not weights:
        return 11.0
    weights.sort(key=lambda item: item[0])
    total = sum(weight for _, weight in weights)
    running = 0
    for size, weight in weights:
        running += weight
        if running >= total / 2:
            return size
    return weights[-1][0]


def _heading_key(title: str) -> str:
    text = collapse_tracking(title).strip(" \"'“”‘’.:")
    text = re.sub(
        r"^(chapter|unit|lesson|module|part)\s+([0-9]+|[ivxlcdm]+)\s*[:.\-\u2013\u2014|]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return normalize_space(text.strip(" \"'“”‘’.:")).casefold()


def _heading_candidates(page: PageContent, body_size: float) -> list[tuple[str, str]]:
    """Headings on this page, best first.

    A contents line is skipped. A body-sized "Chapter 5" in a review list is
    skipped. A large title such as "Europe" counts, and the next one closes it.
    """

    found: list[tuple[str, str]] = []
    chapter = _chapter_heading(page, body_size)
    if chapter:
        found.append(chapter)
    found.extend(_large_headings(page, body_size))
    return found


def _chapter_heading(page: PageContent, body_size: float) -> tuple[str, str] | None:
    ordered = sorted(page.texts, key=lambda block: (block.box.y0, block.box.x0))
    top = page.height * 0.35
    for index, block in enumerate(ordered):
        if block.box.y0 > top:
            break
        if not _usable_heading_text(block.text) or not looks_like_chapter_heading(block.text):
            continue
        match = CHAPTER_LINE.match(normalize_space(block.text))
        rest = match.group(3).strip(" :-|\"'“”‘’") if match else ""
        if rest and not _usable_heading_text(rest):
            continue
        subtitle = ""
        subtitle_size = 0.0
        if rest and len(rest) <= 80:
            subtitle = rest
            subtitle_size = block.font_size
        else:
            following = _subtitle(ordered[index + 1 :], page, body_size)
            if following:
                subtitle, subtitle_size = following
        if not _prominent(block.font_size, body_size) and not _prominent(subtitle_size, body_size):
            continue
        title = display_title(subtitle or block.text)
        if not title or not _usable_heading_text(title):
            continue
        return title, block.text
    return None


def _large_headings(page: PageContent, body_size: float) -> list[tuple[str, str]]:
    top = page.height * 0.32
    blocks = [
        block
        for block in sorted(page.texts, key=lambda item: (item.box.y0, item.box.x0))
        if block.box.y0 <= top
        and _large_enough(block.font_size, body_size)
        and _usable_heading_text(block.text)
        and 2 <= len(normalize_space(block.text)) <= 90
        and len(normalize_space(block.text).split()) <= 16
        and not parse_strong_caption(block.text)
    ]
    groups: list[list[TextBlock]] = []
    for block in blocks:
        if (
            groups
            and block.box.y0 - groups[-1][-1].box.y1 < 20
            and abs(block.font_size - groups[-1][-1].font_size) <= 4
        ):
            groups[-1].append(block)
        else:
            groups.append([block])
    groups.sort(key=lambda group: max(item.font_size for item in group), reverse=True)
    headings: list[tuple[str, str]] = []
    for group in groups:
        raw = normalize_space(" ".join(item.text for item in group))
        title = collapse_tracking(raw).strip(" \"'“”‘’")
        if title and _usable_heading_text(title):
            headings.append((title, raw))
    return headings


def _usable_heading_text(text: str) -> bool:
    clean = normalize_space(text)
    if not clean or is_contents_entry(clean):
        return False
    if is_contact_line(clean) or is_teacher_instruction(clean):
        return False
    if re.fullmatch(r"\d+", clean):
        return False
    # A sentence at the top of an answer-key page is not a chapter title.
    if ". " in clean:
        return False
    if re.match(r"^\d+\s+\S", clean) and len(clean.split()) > 8:
        return False
    return True


def _prominent(size: float, body_size: float) -> bool:
    return size >= 14 and size >= body_size + 3


def _large_enough(size: float, body_size: float) -> bool:
    # Clearly bigger than the body. A 16-point "Big Question" label is not a
    # new chapter when the chapter title on the opener page is far larger.
    return size >= 20 and size >= body_size + 6 and size >= body_size * 1.45


def _subtitle(blocks: list[TextBlock], page: PageContent, body_size: float) -> tuple[str, float] | None:
    limit = page.height * 0.45
    for block in blocks:
        if block.box.y0 > limit:
            return None
        if looks_like_chapter_heading(block.text) or parse_strong_caption(block.text):
            continue
        if not _usable_heading_text(block.text) or len(block.text) > 80:
            continue
        if block.font_size < body_size:
            continue
        return block.text.strip(" :-|\"'“”‘’"), block.font_size
    return None
