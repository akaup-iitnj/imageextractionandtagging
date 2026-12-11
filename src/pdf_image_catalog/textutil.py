"""Caption parsing, file names, and sentence lookup.

These functions are pure so they can be copied without the PDF library.
"""

from __future__ import annotations

import re
import unicodedata

_KIND = {
    "fig": "Figure",
    "figure": "Figure",
    "plate": "Plate",
    "diagram": "Diagram",
    "photo": "Photo",
    "photograph": "Photograph",
    "illustration": "Illustration",
    "chart": "Chart",
    "graph": "Graph",
    "map": "Map",
    "image": "Image",
    "table": "Table",
}

# The separator after the figure number is a colon, dash, or a period that
# ends the number. A dot inside "1.1" stays part of the number, so a sentence
# such as "Figure 1.2 shows the cell" is not treated as a caption.
# OpenStax prints "FIGURE 1.1 Title" with only a space. That is a caption too,
# unless the next word is a verb ("Figure 1.2 shows").
# A number may carry a section letter, as in "Figure C-3." or "Figure I-1." (hyphen or en dash).
_NUMBER = r"(?:[a-z]{1,2}\s?[\u2013\u2014\-]\s?\d+(?:\.\d+)*|\d+(?:[.\-]\d+)+|\d+)"

_CAPTION_RE = re.compile(
    r"""
    ^\s*
    (?P<kind>fig(?:ure)?|plate|diagram|photo(?:graph)?|illustration|chart|graph|map|image|table)
    \.?
    \s*
    (?:
        (?P<num>"""
    + _NUMBER
    + r""")
        \s*
    )?
    (?P<sep>[:\u2013\u2014]|\.(?:\s|$)|\-\s*)
    \s*
    (?P<title>.*)
    $
    """,
    re.IGNORECASE | re.VERBOSE,
)

_CAPTION_BARE_RE = re.compile(
    r"""
    ^\s*
    (?P<kind>fig(?:ure)?|plate|diagram|photo(?:graph)?|illustration|chart|graph|map|image|table)
    \.?\s+
    (?P<num>"""
    + _NUMBER
    + r""")
    \s+
    (?P<title>\S.*)
    $
    """,
    re.IGNORECASE | re.VERBOSE,
)

# "Figure 1.2 shows the cell" mentions a figure. It is not a caption.
_SENTENCE_AFTER = re.compile(
    r"^(?:shows?|illustrates?|depicts?|provides?|presents?|contains?|appears?|demonstrates?|"
    r"indicates?|describes?|explains?|gives?|lists?|see|sees|refers?|has|have|had|is|are|was|were|"
    r"can|will|may|might|does|do|did|above|below|following|preceding)\b",
    re.IGNORECASE,
)

_CREDIT_RE = re.compile(
    r"\s*[\(\[]\s*(?:credit|credits|attribution|source|photo(?:graph)?|image)\s*:",
    re.IGNORECASE,
)

_SECTION_LABEL_RE = re.compile(
    r"^(?:quick launch|learning outcomes?|chapter outline|your turn|another lens|key terms|glance at)\b",
    re.IGNORECASE,
)

_CAPTION_START = re.compile(
    r"^\s*(fig(?:ure)?|plate|diagram|photo(?:graph)?|illustration|chart|graph|map|image|table)\.?\s*"
    + _NUMBER,
    re.IGNORECASE,
)

_LEADING_ARTICLE = re.compile(r"^(a|an|the)\s+", re.IGNORECASE)

_WEAK_PREFIX = (
    "as ",
    "the ",
    "this ",
    "these ",
    "those ",
    "it ",
    "in ",
    "when ",
    "note ",
    "see ",
    "they ",
    "some ",
)

STOPWORDS = {
    "a",
    "an",
    "the",
    "of",
    "and",
    "or",
    "to",
    "in",
    "on",
    "for",
    "with",
    "by",
    "from",
    "as",
    "at",
    "into",
    "over",
    "under",
    "this",
    "that",
    "these",
    "those",
    "shown",
    "shows",
    "show",
    "below",
    "above",
    "following",
    "between",
    "during",
    "without",
    "within",
    "its",
    "are",
    "is",
    "was",
    "were",
    "be",
    "been",
}

GENERIC_WORDS = {
    "simple",
    "basic",
    "general",
    "typical",
    "various",
    "different",
    "important",
    "major",
    "minor",
    "common",
}


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def parse_strong_caption(text: str) -> tuple[str, str] | None:
    """Return (label, title) when text is a textbook caption line.

    "Figure 1.1: A simple animal cell." -> ("Figure 1.1", "A simple animal cell")
    A sentence that merely mentions a figure returns None.
    """

    clean = normalize_space(text)
    match = _CAPTION_RE.match(clean)
    if match is None:
        match = _CAPTION_BARE_RE.match(clean)
        if match and _SENTENCE_AFTER.match(match.group("title")):
            return None
    if not match:
        return None
    kind = _KIND[match.group("kind").lower()]
    number = match.group("num")
    label = f"{kind} {number}" if number else kind
    title = _title_without_credit(match.group("title") or "")
    # A chapter-opening caption can be a whole paragraph. Keep it, and only
    # shorten a title that has clearly run into the following section.
    if len(title) > 900:
        title = _clip_title(title, 240)
    if not title:
        title = label
    return label, title


_URL_PAREN_RE = re.compile(r"\s*\(\s*https?://[^)]*\)", re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_CLOSED_CREDIT_RE = re.compile(
    r"\((?:credit|credits|attribution|source)\s*:[^)]*\)",
    re.IGNORECASE,
)


def caption_is_finished(text: str) -> bool:
    """True once a caption has closed its credit or attribution parenthesis."""

    return _CLOSED_CREDIT_RE.search(normalize_space(text)) is not None


def _title_without_credit(title: str) -> str:
    """Drop a trailing credit and any parenthetical web address from the file name."""

    title = _CREDIT_RE.split(title.strip(), maxsplit=1)[0]
    title = _URL_PAREN_RE.sub("", title)
    title = _URL_RE.sub("", title)
    title = re.sub(r"[\s\-\u2013\u2014]*[\(\[]\s*$", "", title)
    title = re.sub(r"\s{2,}", " ", title)
    return title.strip().rstrip(".").strip()


def _clip_title(title: str, limit: int) -> str:
    cut = title[:limit].rsplit(" ", 1)[0].strip()
    return cut or title[:limit].strip()


def looks_like_caption_start(text: str) -> bool:
    return _CAPTION_START.match(normalize_space(text)) is not None


def is_small_type_caption(text: str, font_size: float, body_size: float) -> bool:
    """A caption set in smaller type directly under a photo.

    Many textbooks do this instead of writing "Figure 1". The line can start
    with "The" and run longer than a label, as long as it is clearly smaller
    than the body text.
    """

    clean = normalize_space(text)
    if not _can_be_printed_caption(clean):
        return False
    if len(clean) < 8 or len(clean) > 240 or len(clean.split()) > 45:
        return False
    if body_size <= 0 or font_size <= 0:
        return False
    return font_size <= body_size - 1.5 and font_size <= body_size * 0.92


def is_weak_caption(text: str) -> bool:
    """A short line sitting under a figure, with no "Figure" label."""

    clean = normalize_space(text)
    if parse_strong_caption(clean):
        return False
    if not _can_be_printed_caption(clean):
        return False
    if len(clean) < 3 or len(clean) > 90:
        return False
    lowered = clean.lower()
    if lowered.startswith(_WEAK_PREFIX):
        return False
    if len(clean.split()) > 12:
        return False
    return True


def is_contents_entry(text: str) -> bool:
    """A table-of-contents line, with leader dots and a page number."""

    clean = normalize_space(text)
    return re.search(r"\.{3,}|\u2026|(?:\.\s){3,}", clean) is not None


_CONTACT_RE = re.compile(
    r"(\+\d|\b\d{2,}[\s\-)]\d{3,}|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|\bhttps?://|\bwww\.|\bABN\b)",
    re.IGNORECASE,
)

_INSTRUCTION_RE = re.compile(
    r"^(?:now[, ]+)?(?:ask|tell|have|help|encourage|remind|invite|distribute|point|explain|show|introduce)\b",
    re.IGNORECASE,
)

# "3. 4." and "4. a." label a quiz thumbnail, not a figure.
_CHOICE_RE = re.compile(
    r"^(?:\d{1,2}\.?\s+){1,8}\d{1,2}\.?$"
    r"|^\d{1,2}\.\s*[a-z]\.?$"
    r"|^\d{1,2}\.?$"
    r"|^(?:[a-z]\.?\s+){1,8}[a-z]\.?$",
    re.IGNORECASE,
)

_MAP_TITLE_RE = re.compile(r"^maps?\s+of\s+\S", re.IGNORECASE)


def is_contact_line(text: str) -> bool:
    """A phone number, email, URL, or address line is page furniture."""

    return _CONTACT_RE.search(normalize_space(text)) is not None


def is_teacher_instruction(text: str) -> bool:
    """A line that tells the teacher what to do, not what the picture shows."""

    clean = normalize_space(text)
    if _INSTRUCTION_RE.match(clean):
        return True
    lowered = clean.lower()
    return "ask students" in lowered or "distribute copies" in lowered


def is_choice_label(text: str) -> bool:
    """A number or letter that marks a quiz choice, such as "3. 4." or "4. a."."""

    return _CHOICE_RE.match(normalize_space(text)) is not None


def is_section_label(text: str) -> bool:
    """A textbook section heading, such as "Quick Launch" or "Learning Outcomes"."""

    return _SECTION_LABEL_RE.match(normalize_space(text)) is not None


def is_map_title(text: str) -> bool:
    """A page title such as "Map of South America", not a sentence about a map."""

    clean = normalize_space(text)
    if not (8 <= len(clean) <= 60) or clean.endswith("."):
        return False
    return _MAP_TITLE_RE.match(clean) is not None


_LICENSE_RE = re.compile(
    r"^(?:you are free|creative commons|this work is licensed|all rights reserved)\b",
    re.IGNORECASE,
)
_DANGLING_END_RE = re.compile(
    r"\b(?:a|an|the|of|in|on|to|for|and|or|with|from|by|as|at|into|can|their|his|her|its|since|than)\s*$",
    re.IGNORECASE,
)
_MID_SENTENCE_RE = re.compile(r"[a-z]{2,}[.?!]\s+\S")


def is_caption_fragment(text: str) -> bool:
    """A cut-off line from the paragraph, not a caption printed under the picture."""

    clean = normalize_space(text)
    if not clean or clean[0].islower():
        return True
    if _LICENSE_RE.match(clean):
        return True
    if clean[-1] in ",:;":
        return True
    if _DANGLING_END_RE.search(clean):
        return True
    if _MID_SENTENCE_RE.search(clean) and clean[-1] not in ".!?":
        return True
    return False


def _can_be_printed_caption(text: str) -> bool:
    if is_contents_entry(text) or is_contact_line(text) or is_teacher_instruction(text):
        return False
    if is_section_label(text) or is_caption_fragment(text):
        return False
    return True


def strip_leading_article(text: str) -> str:
    return _LEADING_ARTICLE.sub("", text.strip())


def slug(text: str, max_len: int = 50) -> str:
    """ASCII file-name piece. Empty when the text has no ASCII letters or digits."""

    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    piece = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if len(piece) <= max_len:
        return piece
    cut = piece[:max_len].rstrip("-")
    if "-" in cut:
        cut = cut.rsplit("-", 1)[0]
    return cut or piece[:max_len].rstrip("-")


def figure_filename(page: int, label: str | None, title: str) -> str:
    parts = [f"p{page:03d}"]
    label_slug = slug(label or "", 30)
    title_slug = slug(strip_leading_article(title), 42)
    if label_slug:
        parts.append(label_slug)
    if title_slug and title_slug != label_slug:
        parts.append(title_slug)
    if len(parts) == 1:
        parts.append("image")
    return "-".join(parts) + ".png"


def split_sentences(text: str) -> list[str]:
    flat = normalize_space(text.replace("\n", " "))
    if not flat:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", flat)
    return [part.strip() for part in parts if part.strip()]


def same_caption(text: str, caption: str) -> bool:
    left = normalize_space(text)
    right = normalize_space(caption)
    if not left or not right:
        return False
    if left == right:
        return True
    if len(left) >= 12 and left in right:
        return True
    if len(right) >= 12 and right in left:
        return True
    return False


def _label_number(label: str) -> str:
    parts = normalize_space(label).split()
    if len(parts) < 2:
        return ""
    return _norm_number(parts[-1])


def _norm_number(number: str) -> str:
    return (
        number.replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace(" ", "")
        .casefold()
    )


def mentions_other_figure(text: str, own_label: str | None) -> bool:
    """True when a sentence cites a figure or table other than this one.

    "As shown in Figure C-19" is about C-19. It must not be stored as nearby
    text or a citing sentence for Figure C-18.
    """

    own = _label_number(own_label or "")
    if not own:
        return False
    for match in _CITE_RE.finditer(text):
        if _norm_number(match.group("num")) != own:
            return True
    return False


def text_about_this_figure(text: str, own_label: str | None) -> str:
    """Drop sentences that cite a different figure or table."""

    kept = [
        sentence
        for sentence in split_sentences(text)
        if not mentions_other_figure(sentence, own_label)
    ]
    return " ".join(kept)


_CITE_RE = re.compile(
    r"\b(?:fig(?:ure)?|table|plate|diagram|photo(?:graph)?|illustration|chart|graph|map)\.?\s*"
    r"(?P<num>" + _NUMBER + r")(?!\d)",
    re.IGNORECASE,
)


def relevant_sentences(page_text: str, caption: str, label: str | None) -> list[str]:
    """Sentences on the page that cite this figure, excluding the caption itself."""

    if not label:
        return []
    parts = label.split()
    kind = parts[0]
    number = parts[-1] if len(parts) > 1 else ""
    if not number or number == kind:
        pattern = re.compile(rf"\b{re.escape(label)}\b", re.IGNORECASE)
    else:
        kind_re = r"fig(?:ure)?" if kind.lower() == "figure" else re.escape(kind)
        pattern = re.compile(
            rf"\b{kind_re}\.?\s*{re.escape(number)}(?!\d)",
            re.IGNORECASE,
        )
    found: list[str] = []
    # Split each text block on its own, so one figure's caption is never glued
    # onto the next figure's label ("Schematic of ... manifold Figure C-4.")
    # and quoted as a sentence about the next figure.
    for block in page_text.split("\n"):
        for sentence in split_sentences(block):
            if same_caption(sentence, caption):
                continue
            if mentions_other_figure(sentence, label):
                continue
            # "Figure C-3." alone is the label of a caption, not a sentence.
            if not pattern.sub("", sentence).strip(" .:;,\u2013\u2014-"):
                continue
            if pattern.search(sentence):
                found.append(sentence)
    return found


def content_words(text: str) -> list[str]:
    words = re.findall(r"[^\W\d_]{3,}", text.lower(), flags=re.UNICODE)
    return [word for word in words if word not in STOPWORDS]


def unique_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.casefold()
        if not item or key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result
