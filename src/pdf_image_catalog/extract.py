"""Read a PDF page by page and pull out every figure.

For each page this stage:

1. Reads text blocks and embedded images with their positions.
2. Sets aside margin art (logos, running headers) so it is not offered as a
   lesson figure.
3. Pairs each remaining image with the caption above or below it.
4. When a caption has no embedded image, renders that region of the page.
   That is how vector diagrams, which are drawn rather than stored as photos,
   still become files.

The caption, the sentences that cite the figure, and the rest of the page
travel with the file.
"""

from __future__ import annotations

import hashlib
import io
import re
from collections import defaultdict

import pymupdf as fitz
from PIL import Image

from pdf_image_catalog.chapters import looks_like_chapter_heading
from pdf_image_catalog.models import (
    Box,
    CatalogError,
    ExtractedAsset,
    Occurrence,
    PageContent,
    RasterImage,
    TextBlock,
)
from pdf_image_catalog.textutil import (
    caption_is_finished,
    is_choice_label,
    is_contact_line,
    is_contents_entry,
    is_map_title,
    is_small_type_caption,
    is_teacher_instruction,
    is_weak_caption,
    looks_like_caption_start,
    normalize_space,
    parse_strong_caption,
    relevant_sentences,
    same_caption,
    text_about_this_figure,
)

def open_pdf(path: str) -> fitz.Document:
    try:
        document = fitz.open(path)
    except Exception as exc:
        raise CatalogError(f"Could not open this file as a PDF ({exc}).") from exc
    if getattr(document, "needs_pass", False):
        document.close()
        raise CatalogError(
            "This PDF is password-protected. Remove the password and try again."
        )
    if document.page_count == 0:
        document.close()
        raise CatalogError("This PDF has no pages.")
    return document


def read_pages(document: fitz.Document) -> tuple[list[PageContent], list[str]]:
    warnings: list[str] = []
    pages: list[PageContent] = []
    for index in range(document.page_count):
        page = document[index]
        if page.rotation:
            page.remove_rotation()
        label = page.get_label() or str(index + 1)
        texts = _text_blocks(page)
        images, page_warnings = _raster_images(document, page, index + 1)
        warnings.extend(page_warnings)
        pages.append(
            PageContent(
                page_number=index + 1,
                page_label=label,
                width=float(page.rect.width),
                height=float(page.rect.height),
                texts=texts,
                images=images,
            )
        )
    return pages, warnings


def extract_assets(
    document: fitz.Document,
    pages: list[PageContent],
    *,
    zoom: float = 2.0,
) -> tuple[list[ExtractedAsset], list[str]]:
    warnings: list[str] = []
    counts = _page_counts(pages)
    page_count = len(pages)
    figures: list[ExtractedAsset] = []
    decorations: list[ExtractedAsset] = []
    for page in pages:
        page_figures, page_decorations, page_warnings = _assets_on_page(
            document,
            page,
            counts,
            page_count,
            zoom,
        )
        figures.extend(page_figures)
        decorations.extend(page_decorations)
        warnings.extend(page_warnings)
    figures = _group_figures(figures)
    figures.sort(key=_asset_sort)
    grouped = _group_decorations(decorations)
    return figures + grouped, warnings


def _assets_on_page(
    document: fitz.Document,
    page: PageContent,
    counts: dict[str, int],
    page_count: int,
    zoom: float,
) -> tuple[list[ExtractedAsset], list[ExtractedAsset], list[str]]:
    warnings: list[str] = []
    kept = [
        image
        for image in page.images
        if not _is_speck(image)
        and not _is_empty_frame(image)
        and not _is_blank_field(image)
        and not _is_flat_shadow(image)
    ]
    map_figure = _render_map(document, page, kept, zoom, warnings)
    if map_figure is not None:
        kept = [image for image in kept if not _is_map_shard(image)]
    content: list[RasterImage] = []
    decorations: list[ExtractedAsset] = []
    has_full_page = any(_is_full_page(image, page) for image in kept)
    texts = _merge_caption_blocks(page.texts)
    for image in kept:
        if _is_full_page(image, page):
            content.append(image)
            continue
        if has_full_page and _beside_full_page(image, page) and not _has_strong_caption(image, texts, page):
            decorations.append(_decoration_asset(image, page, "icon"))
            continue
        kind = _decoration_kind(image, page, counts, page_count)
        if kind:
            decorations.append(_decoration_asset(image, page, kind))
        else:
            content.append(image)

    stubs, used_text = _pair_images(content, texts, page)
    renders = _render_unpaired_captions(
        document,
        page,
        texts,
        content,
        used_text,
        stubs,
        zoom,
        warnings,
    )
    figures = list(stubs.values()) + renders
    if map_figure is not None:
        figures.append(map_figure)
    lesson: list[ExtractedAsset] = []
    for figure in figures:
        if figure.extraction == "raster" and _is_full_page_box(figure, page):
            figure.extraction = "full-page-scan"
        if _is_quiz_choice(figure):
            figure.role = "decoration"
            figure.decoration_kind = "choice"
            figure.caption = ""
            figure.title = ""
            figure.figure_label = None
            figure.name_source = "page"
            decorations.append(figure)
            continue
        if figure.caption and is_choice_label(figure.caption) and not figure.figure_label:
            # A bare page number under a photo is not its caption.
            page_number = figure.occurrences[0].page_number
            figure.caption = ""
            figure.title = f"Image on page {page_number}"
            figure.name_source = "page"
        lesson.append(figure)
    _name_full_page_figures(lesson, page, texts)
    return lesson, decorations, warnings


def _pair_images(
    images: list[RasterImage],
    texts: list[TextBlock],
    page: PageContent,
) -> tuple[dict[int, ExtractedAsset], set[int]]:
    body_size = _body_font_size(texts)
    candidates: list[tuple[float, int, int, TextBlock]] = []
    for image_index, image in enumerate(images):
        for text_index, text in enumerate(texts):
            score = _caption_score(image.box, text, page, body_size)
            if score is not None:
                candidates.append((score, image_index, text_index, text))
    candidates.sort(key=lambda item: item[0], reverse=True)
    assigned: dict[int, tuple[int, TextBlock]] = {}
    used_text: set[int] = set()
    for _score, image_index, text_index, text in candidates:
        if image_index in assigned or text_index in used_text:
            continue
        # One credit line under a row of pictures does not name every picture.
        if not parse_strong_caption(text.text) and _shared_label(text.box, images[image_index].box, images):
            continue
        assigned[image_index] = (text_index, text)
        used_text.add(text_index)

    stubs: dict[int, ExtractedAsset] = {}
    for image_index, image in enumerate(images):
        caption_block = assigned.get(image_index)
        text = caption_block[1] if caption_block else None
        others = [other.box for index, other in enumerate(images) if index != image_index]
        stubs[image_index] = _figure_from_raster(
            image,
            page,
            text.text if text else "",
            others,
        )
    _drop_repeated_captions(stubs)
    return stubs, used_text


def _render_unpaired_captions(
    document: fitz.Document,
    page: PageContent,
    texts: list[TextBlock],
    content: list[RasterImage],
    used_text: set[int],
    stubs: dict[int, ExtractedAsset],
    zoom: float,
    warnings: list[str],
) -> list[ExtractedAsset]:
    renders: list[ExtractedAsset] = []
    pdf_page = document[page.page_number - 1]
    for text_index, text in enumerate(texts):
        if text_index in used_text:
            continue
        parsed = parse_strong_caption(text.text)
        if not parsed:
            continue
        label, _title = parsed
        region = _region_for_caption(text, texts, page)
        if region is None:
            continue
        inside = [
            index
            for index, image in enumerate(content)
            if index in stubs
            and not stubs[index].caption
            and _mostly_inside(image.box, region)
        ]
        if len(inside) == 1 and _coverage(content[inside[0]].box, region) >= 0.55:
            others = [item.box for index, item in enumerate(content) if index != inside[0]]
            stubs[inside[0]] = _figure_from_raster(content[inside[0]], page, text.text, others)
            used_text.add(text_index)
            continue
        # A text table is not a picture. Do not photograph the paragraph under it.
        if label.startswith("Table"):
            continue
        try:
            image = _trim_margin(_render_clip(pdf_page, region, zoom))
        except Exception as exc:
            warnings.append(
                f"Page {page.page_number}: could not render a figure region ({exc.__class__.__name__})."
            )
            continue
        png, digest, width, height = _encode(image)
        label, title = parsed
        context = _page_text(page.texts)
        asset = _make_asset(
            role="figure",
            extraction="rendered-region",
            decoration_kind=None,
            caption=normalize_space(text.text),
            figure_label=label,
            title=title,
            context=context,
            nearby=_nearby(
                _body_texts(page),
                region,
                text.text,
                [image.box for image in content],
                label,
            ),
            relevant=relevant_sentences(context, text.text, label),
            name_source="caption",
            png=png,
            width=width,
            height=height,
            digest=digest,
            occurrence=Occurrence(page.page_number, page.page_label, region.rounded()),
        )
        renders.append(asset)
        for index in inside:
            stubs.pop(index, None)
        used_text.add(text_index)
    return renders


def _figure_from_raster(
    image: RasterImage,
    page: PageContent,
    caption_text: str,
    obstacles: list[Box],
) -> ExtractedAsset:
    # The scorer already decided this block is the caption.
    if caption_text:
        parsed = parse_strong_caption(caption_text)
        if parsed:
            label, title = parsed
        else:
            label = None
            title = normalize_space(caption_text).rstrip(".").strip()
        caption = normalize_space(caption_text)
    else:
        label = None
        caption = ""
        # Nearby sentences stay in nearby_text. They are not the picture's name.
        title = f"Image on page {page.page_number}"
        name_source = "page"
    if caption_text:
        name_source = "caption"
    context = _page_text(page.texts)
    return _make_asset(
        role="figure",
        extraction="raster",
        decoration_kind=None,
        caption=caption,
        figure_label=label,
        title=title,
        context=context,
        nearby=_nearby(_body_texts(page), image.box, caption, obstacles, label),
        relevant=relevant_sentences(context, caption, label),
        name_source=name_source,
        png=image.png,
        width=image.width,
        height=image.height,
        digest=image.image_sha256,
        occurrence=Occurrence(page.page_number, page.page_label, image.box.rounded()),
    )


def _decoration_asset(image: RasterImage, page: PageContent, kind: str) -> ExtractedAsset:
    return _make_asset(
        role="decoration",
        extraction="raster",
        decoration_kind=kind,
        caption="",
        figure_label=None,
        title="",
        context="",
        nearby="",
        relevant=[],
        name_source="page",
        png=image.png,
        width=image.width,
        height=image.height,
        digest=image.image_sha256,
        occurrence=Occurrence(page.page_number, page.page_label, image.box.rounded()),
    )


def _make_asset(
    *,
    role: str,
    extraction: str,
    decoration_kind: str | None,
    caption: str,
    figure_label: str | None,
    title: str,
    context: str,
    nearby: str,
    relevant: list[str],
    name_source: str,
    png: bytes,
    width: int,
    height: int,
    digest: str,
    occurrence: Occurrence,
) -> ExtractedAsset:
    return ExtractedAsset(
        role=role,
        extraction=extraction,
        decoration_kind=decoration_kind,
        caption=caption,
        figure_label=figure_label,
        title=title,
        context=context,
        nearby_text=nearby,
        relevant_sentences=relevant,
        image_png=png,
        width=width,
        height=height,
        image_sha256=digest,
        name_source=name_source,
        occurrences=[occurrence],
    )


def _text_blocks(page: fitz.Page) -> list[TextBlock]:
    try:
        data = page.get_text("dict", sort=True)
    except TypeError:
        data = page.get_text("dict")
    blocks: list[TextBlock] = []
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        lines: list[str] = []
        boxes: list[tuple[float, float, float, float]] = []
        max_size = 0.0
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            line_text = "".join(span.get("text", "") for span in spans)
            # A blank line (a lone space left by the layout program) must not
            # stretch the block's box or set its type size. Otherwise a caption
            # set just under a photo looks like it overlaps the photo.
            if not line_text.strip():
                continue
            lines.append(line_text)
            boxes.append(tuple(line["bbox"]))
            for span in spans:
                if span.get("text", "").strip():
                    max_size = max(max_size, float(span.get("size", 0)))
        text = normalize_space(" ".join(lines))
        if not text:
            continue
        x0 = min(box[0] for box in boxes)
        y0 = min(box[1] for box in boxes)
        x1 = max(box[2] for box in boxes)
        y1 = max(box[3] for box in boxes)
        blocks.append(TextBlock(Box(x0, y0, x1, y1), text, max_size or 11.0))
    return blocks


def _raster_images(
    document: fitz.Document,
    page: fitz.Page,
    page_number: int,
) -> tuple[list[RasterImage], list[str]]:
    warnings: list[str] = []
    masks = _soft_masks(page)
    mask_of = _mask_by_image(page)
    found: list[RasterImage] = []
    try:
        info_list = page.get_image_info(xrefs=True)
    except TypeError:
        info_list = page.get_image_info()
    seen: set[tuple] = set()
    for info in info_list:
        xref = int(info.get("xref") or 0)
        if xref and xref in masks:
            continue
        bbox = info.get("bbox")
        if not bbox:
            continue
        box = Box(*[float(value) for value in bbox])
        key = (xref, round(box.x0, 1), round(box.y0, 1), round(box.x1, 1), round(box.y1, 1))
        if key in seen:
            continue
        seen.add(key)
        if xref <= 0:
            continue
        try:
            image = _load_xref_image(document, xref, mask_of.get(xref, 0))
        except Exception as exc:
            warnings.append(
                f"Page {page_number}: skipped an embedded image ({exc.__class__.__name__})."
            )
            continue
        png, digest, width, height = _encode(image)
        found.append(RasterImage(box, xref, png, width, height, digest))
    _add_inline_images(page, found, page_number, warnings)
    return found, warnings


def _add_inline_images(
    page: fitz.Page,
    found: list[RasterImage],
    page_number: int,
    warnings: list[str],
) -> None:
    try:
        data = page.get_text("dict")
    except Exception:
        return
    for block in data.get("blocks", []):
        if block.get("type") != 1 or not block.get("image"):
            continue
        box = Box(*[float(value) for value in block["bbox"]])
        if any(_iou(box, image.box) > 0.85 for image in found):
            continue
        try:
            image = Image.open(io.BytesIO(block["image"])).convert("RGB")
        except Exception as exc:
            warnings.append(
                f"Page {page_number}: skipped an inline image ({exc.__class__.__name__})."
            )
            continue
        png, digest, width, height = _encode(image)
        found.append(RasterImage(box, 0, png, width, height, digest))


def _soft_masks(page: fitz.Page) -> set[int]:
    masks: set[int] = set()
    try:
        items = page.get_images(full=True)
    except Exception:
        return masks
    for item in items:
        if len(item) > 1 and item[1]:
            masks.add(int(item[1]))
    return masks


def _mask_by_image(page: fitz.Page) -> dict[int, int]:
    try:
        items = page.get_images(full=True)
    except Exception:
        return {}
    return {int(item[0]): int(item[1]) for item in items if len(item) > 1 and item[1]}


def _load_xref_image(document: fitz.Document, xref: int, smask: int = 0) -> Image.Image:
    if smask:
        # The page shows this picture through a soft mask (transparency).
        # Without the mask the clear parts come out black and can hide the
        # labels, so put the picture on white as the page shows it.
        try:
            return _masked_on_white(document, xref, smask)
        except Exception:
            pass
    info = document.extract_image(xref)
    try:
        return Image.open(io.BytesIO(info["image"])).convert("RGB")
    except Exception:
        pixmap = fitz.Pixmap(document, xref)
        if pixmap.colorspace and pixmap.colorspace.n not in (1, 3):
            pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
        return Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")


def _masked_on_white(document: fitz.Document, xref: int, smask: int) -> Image.Image:
    base = fitz.Pixmap(document, xref)
    if base.alpha:
        base = fitz.Pixmap(base, 0)
    if not base.colorspace or base.colorspace.n != 3:
        base = fitz.Pixmap(fitz.csRGB, base)
    mask = fitz.Pixmap(document, smask)
    picture = Image.frombytes("RGB", (base.width, base.height), base.samples)
    alpha = Image.frombytes("L", (mask.width, mask.height), mask.samples[:: mask.n])
    if alpha.size != picture.size:
        alpha = alpha.resize(picture.size)
    white = Image.new("RGB", picture.size, (255, 255, 255))
    return Image.composite(picture, white, alpha)


def _encode(image: Image.Image) -> tuple[bytes, str, int, int]:
    rgb = image.convert("RGB")
    digest = hashlib.sha256(rgb.tobytes()).hexdigest()
    buffer = io.BytesIO()
    rgb.save(buffer, format="PNG")
    return buffer.getvalue(), digest, rgb.width, rgb.height


def _trim_margin(image: Image.Image) -> Image.Image:
    """Drop the empty page margin around a rendered diagram."""

    rgb = image.convert("RGB")
    mask = rgb.convert("L").point(lambda value: 255 if value < 242 else 0)
    bbox = mask.getbbox()
    if not bbox:
        return rgb
    pad = 12
    return rgb.crop(
        (
            max(0, bbox[0] - pad),
            max(0, bbox[1] - pad),
            min(rgb.width, bbox[2] + pad),
            min(rgb.height, bbox[3] + pad),
        )
    )


def _render_clip(page: fitz.Page, region: Box, zoom: float) -> Image.Image:
    matrix = fitz.Matrix(zoom, zoom)
    pixmap = page.get_pixmap(
        matrix=matrix,
        clip=fitz.Rect(region.x0, region.y0, region.x1, region.y1),
        alpha=False,
        annots=False,
    )
    return Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")


def _merge_caption_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
    ordered = sorted(blocks, key=lambda block: (block.box.y0, block.box.x0))
    merged: list[TextBlock] = []
    index = 0
    while index < len(ordered):
        current = ordered[index]
        end = index
        if parse_strong_caption(current.text) or looks_like_caption_start(current.text):
            while (
                end + 1 < len(ordered)
                and end - index < 3
                and _caption_continues(ordered[end], ordered[end + 1])
            ):
                end += 1
            if end > index:
                current = _combine_blocks(ordered[index : end + 1])
        merged.append(current)
        index = end + 1
    return merged


def _caption_continues(left: TextBlock, right: TextBlock) -> bool:
    gap = right.box.y0 - left.box.y1
    # Tight leading can make a caption's second line start a little above the
    # bottom of the first line's box.
    if gap < -4 or gap > 12:
        return False
    # Body text set in a different size after the caption is a new paragraph,
    # not the rest of the caption.
    if abs(left.font_size - right.font_size) > 0.5:
        return False
    if _overlap_x(left.box, right.box) < 0.4:
        return False
    if parse_strong_caption(right.text) or looks_like_chapter_heading(right.text):
        return False
    # The credit parenthesis closes the caption. The next paragraph is body text.
    if caption_is_finished(left.text):
        return False
    if right.text[:1].isupper() and left.text.endswith("."):
        return False
    return True


def _combine_blocks(blocks: list[TextBlock]) -> TextBlock:
    text = normalize_space(" ".join(block.text for block in blocks))
    box = Box(
        min(block.box.x0 for block in blocks),
        min(block.box.y0 for block in blocks),
        max(block.box.x1 for block in blocks),
        max(block.box.y1 for block in blocks),
    )
    size = max(block.font_size for block in blocks)
    return TextBlock(box, text, size)


def _body_font_size(texts: list[TextBlock]) -> float:
    weights = [(block.font_size, max(len(block.text), 1)) for block in texts]
    if not weights:
        return 12.0
    weights.sort(key=lambda item: item[0])
    total = sum(weight for _, weight in weights)
    running = 0
    for size, weight in weights:
        running += weight
        if running >= total / 2:
            return size
    return weights[-1][0]


def _caption_score(image: Box, text: TextBlock, page: PageContent, body_size: float) -> float | None:
    if looks_like_chapter_heading(text.text):
        return None
    if is_contents_entry(text.text):
        return None
    # A real caption often cites a web address. A phone line or a teacher
    # instruction does not, and those still are not captions.
    strong = parse_strong_caption(text.text) is not None
    if not strong and (is_contact_line(text.text) or is_teacher_instruction(text.text)):
        return None
    # A large heading names the page. It does not caption the logo beside it.
    if (
        text.font_size >= max(body_size + 4, 16)
        and image.area < page.width * page.height * 0.5
    ):
        return None
    below = _gap_below(image, text.box)
    above = _gap_above(image, text.box)
    if below is None and above is None:
        return None
    gap = below if below is not None else above
    assert gap is not None
    if gap > 80:
        return None
    padded = image.expand_x(24, page.box)
    if _overlap_x(image, text.box) < 0.25 and _overlap_x(padded, text.box) < 0.25:
        return None
    if is_map_title(text.text) and not strong:
        return None
    small = (
        below is not None
        and below <= 18
        and is_small_type_caption(text.text, text.font_size, body_size)
    )
    weak = below is not None and below <= 22 and is_weak_caption(text.text)
    choice = below is not None and below <= 22 and is_choice_label(text.text)
    if not strong and not small and not weak and not choice:
        return None
    if strong:
        score = 10.0
    elif small:
        score = 8.0
    else:
        score = 4.0
    if below is not None:
        score += 3
    score -= gap / 20
    return score


def _region_for_caption(caption: TextBlock, texts: list[TextBlock], page: PageContent) -> Box | None:
    ceilings = [
        block.box.y1
        for block in texts
        if block is not caption
        and block.box.y1 <= caption.box.y0 + 1
        and _overlap_x(block.box, caption.box) >= 0.2
    ]
    x0, x1 = _column_bounds(caption, texts)
    if ceilings and caption.box.y0 - max(ceilings) >= 40:
        region = Box(x0, max(ceilings) + 2, x1, caption.box.y0 - 2)
        return region.clamp(page.box)
    floors = [
        block.box.y0
        for block in texts
        if block is not caption
        and block.box.y0 >= caption.box.y1 - 1
        and _overlap_x(block.box, caption.box) >= 0.2
    ]
    if not floors or min(floors) - caption.box.y1 < 40:
        return None
    region = Box(x0, caption.box.y1 + 2, x1, min(floors) - 2)
    return region.clamp(page.box)


def _column_bounds(caption: TextBlock, texts: list[TextBlock]) -> tuple[float, float]:
    """Use the text column, not the caption line, so a wide diagram is not cropped."""

    peers = [caption.box]
    peers.extend(
        block.box
        for block in texts
        if block is not caption and _overlap_x(block.box, caption.box) >= 0.15
    )
    return min(box.x0 for box in peers) - 6, max(box.x1 for box in peers) + 6


def _body_texts(page: PageContent) -> list[TextBlock]:
    """Text outside the running header and footer bands.

    A running footer such as "88 Core Section" is the nearest text under a
    figure that runs to the bottom margin, but it says nothing about the figure.
    The caption of a neighboring figure is skipped for the same reason.
    """

    top = page.height * 0.06
    bottom = page.height * 0.94
    # Another figure's caption is not text about this figure either.
    return [
        block
        for block in page.texts
        if block.box.y1 > top and block.box.y0 < bottom and not parse_strong_caption(block.text)
    ]


def _nearby(
    texts: list[TextBlock],
    box: Box,
    caption: str,
    obstacles: list[Box] | None = None,
    own_label: str | None = None,
) -> str:
    """The nearest text above and below this figure.

    Text on the far side of another lesson image is about that other image.
    A sentence that names a different figure, such as "as shown in Figure C-19"
    under Figure C-18, is left out as well.
    """

    obstacles = obstacles or []

    def usable(block: TextBlock) -> str:
        if same_caption(block.text, caption):
            return ""
        if any(_image_between(box, block.box, other) for other in obstacles):
            return ""
        return text_about_this_figure(block.text, own_label)

    parts: list[str] = []
    above = [block for block in texts if block.box.y1 <= box.y0 + 4]
    below = [block for block in texts if block.box.y0 >= box.y1 - 4]
    for group, newest_first in ((above, True), (below, False)):
        ordered = sorted(
            group,
            key=lambda block: block.box.y1 if newest_first else block.box.y0,
            reverse=newest_first,
        )
        for block in ordered:
            cleaned = usable(block)
            if cleaned:
                parts.append(cleaned)
                break
    return "\n".join(parts)


def _image_between(figure: Box, text: Box, other: Box) -> bool:
    """True when `other` sits in the gap between the figure and the text."""

    if other.height < 8 or other.width < 8:
        return False
    if _overlap_x(other, figure) < 0.15 and _overlap_x(other, text) < 0.15:
        return False
    if text.y0 >= figure.y1 - 4:
        return other.y0 >= figure.y1 - 2 and other.y1 <= text.y0 + 2
    if text.y1 <= figure.y0 + 4:
        return other.y1 <= figure.y0 + 2 and other.y0 >= text.y1 - 2
    return False


def _drop_repeated_captions(stubs: dict[int, ExtractedAsset]) -> None:
    """The same credit line must not name every picture on the page."""

    groups: dict[str, list[ExtractedAsset]] = defaultdict(list)
    for asset in stubs.values():
        if asset.figure_label or not asset.caption:
            continue
        groups[normalize_space(asset.caption).casefold()].append(asset)
    for assets in groups.values():
        if len(assets) < 2:
            continue
        for asset in assets:
            page_number = asset.occurrences[0].page_number
            asset.caption = ""
            asset.figure_label = None
            asset.title = f"Image on page {page_number}"
            asset.name_source = "page"


def _shared_label(text: Box, image: Box, images: list[RasterImage]) -> bool:
    """True when this line sits equally close under or over more than one picture."""

    own_below = _gap_below(image, text)
    own_above = _gap_above(image, text)
    for other in images:
        if other.box == image:
            continue
        if _overlap_x(other.box, text) < 0.25:
            continue
        if own_below is not None:
            other_below = _gap_below(other.box, text)
            if other_below is not None and abs(other_below - own_below) <= 16:
                return True
        if own_above is not None:
            other_above = _gap_above(other.box, text)
            if other_above is not None and abs(other_above - own_above) <= 16:
                return True
    return False


def _page_text(blocks: list[TextBlock]) -> str:
    ordered = sorted(blocks, key=lambda block: (round(block.box.y0 / 6) * 6, block.box.x0))
    return "\n".join(block.text for block in ordered)


def _is_flat_shadow(image: RasterImage) -> bool:
    """A flat black shape on white, such as a cover drop shadow."""

    if image.width < 40 or image.height < 40:
        return False
    try:
        picture = Image.open(io.BytesIO(image.png)).convert("L")
    except Exception:
        return False
    histogram = picture.histogram()
    total = picture.size[0] * picture.size[1]
    dark_count = sum(histogram[:40])
    if total <= 0 or dark_count == 0:
        return False
    dark = dark_count / total
    white = sum(histogram[230:]) / total
    if not (0.15 <= dark <= 0.55 and white > 0.25):
        return False
    mean = sum(index * histogram[index] for index in range(40)) / dark_count
    variance = sum(histogram[index] * (index - mean) ** 2 for index in range(40)) / dark_count
    return variance < 9


def _is_blank_field(image: RasterImage) -> bool:
    """A nearly uniform light field, such as a paper texture behind a cover."""

    if image.width < 40 or image.height < 40:
        return False
    try:
        picture = Image.open(io.BytesIO(image.png)).convert("L")
    except Exception:
        return False
    # Thin type on a form is still ink. A paper texture has almost none.
    ink = sum(picture.histogram()[:180])
    if ink >= 800:
        return False
    small = picture.resize((24, 24))
    values = list(small.get_flattened_data())
    mean = sum(values) / len(values)
    if mean < 225:
        return False
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return variance < 64


def _is_speck(image: RasterImage) -> bool:
    """A few pixels, or a hairline, is not a picture and not worth storing."""

    if image.width <= 8 or image.height <= 8:
        return True
    if image.width * image.height < 80:
        return True
    if image.box.width < 4 or image.box.height < 4:
        return True
    if image.box.height < 6 and image.box.width > 40:
        return True
    if image.box.width < 6 and image.box.height > 40:
        return True
    return False


def _is_empty_frame(image: RasterImage) -> bool:
    """A white box with a stroke, such as an empty rounded rectangle."""

    if image.width < 30 or image.height < 30:
        return False
    try:
        picture = Image.open(io.BytesIO(image.png)).convert("RGB")
    except Exception:
        return False
    width, height = picture.size
    inner = picture.crop(
        (
            int(width * 0.25),
            int(height * 0.25),
            max(int(width * 0.25) + 1, int(width * 0.75)),
            max(int(height * 0.25) + 1, int(height * 0.75)),
        )
    )
    if any(high - low > 15 for low, high in inner.getextrema()):
        return False
    sample = inner.getpixel((inner.width // 2, inner.height // 2))
    if any(channel < 235 for channel in sample):
        return False
    # The stroke often sits a few pixels in from the edge, not on the outer row.
    band = max(3, int(min(width, height) * 0.08))
    dark = 0
    checked = 0
    step_x = max(1, width // 24)
    step_y = max(1, height // 24)
    ys = list(range(0, band)) + list(range(height - band, height))
    xs = list(range(0, band)) + list(range(width - band, width))
    for x in range(0, width, step_x):
        for y in ys:
            checked += 1
            if sum(picture.getpixel((x, y))) < 700:
                dark += 1
    for y in range(0, height, step_y):
        for x in xs:
            checked += 1
            if sum(picture.getpixel((x, y))) < 700:
                dark += 1
    return checked > 0 and dark / checked >= 0.08


def _is_map_shard(image: RasterImage) -> bool:
    return image.box.area < 15000 or image.width < 80 or image.height < 80


def _render_map(
    document: fitz.Document,
    page: PageContent,
    images: list[RasterImage],
    zoom: float,
    warnings: list[str],
) -> ExtractedAsset | None:
    """Render a drawn "Map of …" page as one picture instead of coastline shards."""

    title = _map_title_block(page)
    if title is None:
        return None
    if any(image.box.area > 20000 and image.width >= 80 and image.height >= 80 for image in images):
        return None
    region = Box(36, title.box.y1 + 4, page.width - 36, page.height * 0.92)
    clipped = region.clamp(page.box)
    if clipped is None:
        return None
    try:
        rendered = _trim_margin(_render_clip(document[page.page_number - 1], clipped, zoom))
    except Exception as exc:
        warnings.append(
            f"Page {page.page_number}: could not render a map ({exc.__class__.__name__})."
        )
        return None
    if _ink_is_sparse(rendered):
        return None
    png, digest, width, height = _encode(rendered)
    text = normalize_space(title.text)
    context = _page_text(page.texts)
    return _make_asset(
        role="figure",
        extraction="rendered-region",
        decoration_kind=None,
        caption=text,
        figure_label=None,
        title=text.rstrip("."),
        context=context,
        nearby="",
        relevant=[],
        name_source="map",
        png=png,
        width=width,
        height=height,
        digest=digest,
        occurrence=Occurrence(page.page_number, page.page_label, clipped.rounded()),
    )


def _map_title_block(page: PageContent) -> TextBlock | None:
    for block in sorted(page.texts, key=lambda item: item.box.y0):
        if block.box.y0 > page.height * 0.5:
            break
        if is_map_title(block.text):
            return block
    return None


def _ink_is_sparse(image: Image.Image) -> bool:
    """A blank worksheet has almost no dark pixels. A line map has some."""

    histogram = image.convert("L").histogram()
    ink = sum(histogram[:180])
    return ink < 800


def _is_quiz_choice(figure: ExtractedAsset) -> bool:
    if figure.name_source == "map" or figure.figure_label:
        return False
    if not figure.caption or not is_choice_label(figure.caption):
        return False
    box = figure.occurrences[0].box
    width = box[2] - box[0]
    height = box[3] - box[1]
    return width <= 220 and height <= 200


def _beside_full_page(image: RasterImage, page: PageContent) -> bool:
    """A small logo sitting on a full-page picture, not a second photograph."""

    return image.box.width <= 140 and image.box.height <= 90


def _has_strong_caption(image: RasterImage, texts: list[TextBlock], page: PageContent) -> bool:
    body_size = _body_font_size(texts)
    for text in texts:
        if parse_strong_caption(text.text) is None:
            continue
        if _caption_score(image.box, text, page, body_size) is not None:
            return True
    return False


def _name_full_page_figures(
    figures: list[ExtractedAsset],
    page: PageContent,
    texts: list[TextBlock],
) -> None:
    heading = _page_heading_text(texts)
    for figure in figures:
        if figure.figure_label or figure.name_source == "map":
            continue
        if figure.extraction != "full-page-scan" and not _is_full_page_box(figure, page):
            continue
        if heading:
            figure.title = heading
            figure.caption = ""
            figure.name_source = "heading"
        else:
            figure.title = f"Image on page {page.page_number}"
            figure.caption = ""
            figure.name_source = "page"


def _page_heading_text(texts: list[TextBlock]) -> str | None:
    """The largest line on a full-page picture, when it is clearly a heading."""

    candidates = [
        block
        for block in texts
        if 3 <= len(normalize_space(block.text)) <= 90
        and len(normalize_space(block.text).split()) <= 16
        and not is_contact_line(block.text)
        and not is_contents_entry(block.text)
        and not is_teacher_instruction(block.text)
        and not parse_strong_caption(block.text)
    ]
    if not candidates:
        return None
    best = max(candidates, key=lambda block: (block.font_size, -block.box.y0))
    others = [block.font_size for block in texts if block is not best]
    if others:
        others.sort()
        typical = others[len(others) // 2]
        if best.font_size < typical + 4 or best.font_size < 16:
            return None
    elif best.font_size < 16:
        return None
    return normalize_space(best.text).strip(" \"'“”‘’")


def _group_figures(items: list[ExtractedAsset]) -> list[ExtractedAsset]:
    """The same photo on several pages is one file, with every page listed."""

    groups: dict[str, ExtractedAsset] = {}
    order: list[ExtractedAsset] = []
    for asset in items:
        existing = groups.get(asset.image_sha256)
        if existing is None:
            groups[asset.image_sha256] = asset
            order.append(asset)
            continue
        existing.occurrences.extend(asset.occurrences)
        if _better_name(asset, existing):
            _adopt_name(existing, asset)
    for asset in order:
        asset.occurrences.sort(key=lambda item: (item.page_number, item.box[1], item.box[0]))
    return order


def _better_name(candidate: ExtractedAsset, current: ExtractedAsset) -> bool:
    return _name_rank(candidate) > _name_rank(current)


def _name_rank(asset: ExtractedAsset) -> tuple:
    source = {"caption": 3, "map": 3, "heading": 2, "page": 1}.get(asset.name_source, 0)
    return (source, 1 if asset.figure_label else 0, len(asset.caption), -asset.occurrences[0].page_number)


def _adopt_name(target: ExtractedAsset, source: ExtractedAsset) -> None:
    target.caption = source.caption
    target.figure_label = source.figure_label
    target.title = source.title
    target.context = source.context
    target.nearby_text = source.nearby_text
    target.relevant_sentences = source.relevant_sentences
    target.name_source = source.name_source
    target.extraction = source.extraction


def _decoration_kind(
    image: RasterImage,
    page: PageContent,
    counts: dict[str, int],
    page_count: int,
) -> str | None:
    if image.width < 16 or image.height < 16 or image.box.width < 8 or image.box.height < 8:
        return "ornament"
    if image.box.height < 6 and image.box.width > page.width * 0.45:
        return "ornament"
    in_header = image.box.y1 <= page.height * 0.12
    in_footer = image.box.y0 >= page.height * 0.88
    if not in_header and not in_footer:
        # Tip, warning, and similar callout marks are small squares in the text.
        # A lesson photo is much larger than this. Margin marks stay header/footer.
        if (
            image.width <= 128
            and image.height <= 128
            and image.box.width <= 48
            and image.box.height <= 48
        ):
            return "icon"
        # Larger callout mascots (about 1 to 1.5 inches) are still marks, not
        # lesson figures: the same picture repeats through the book, or a
        # callout word such as "Tip" or "Caution" sits right beside it.
        if image.box.width <= 120 and image.box.height <= 100:
            if counts[image.image_sha256] >= 3 or _beside_callout_word(image.box, page):
                return "icon"
        return None
    displayed_small = image.box.width <= 140 and image.box.height <= 80
    repeated = counts[image.image_sha256] >= 3 or (
        page_count >= 3 and counts[image.image_sha256] == page_count
    )
    if displayed_small or repeated:
        return "header" if in_header else "footer"
    return None


_CALLOUT_WORDS = re.compile(
    r"^(tips?|notes?|cautions?|warnings?|examples?|important|remember|danger)\b",
    re.IGNORECASE,
)


def _beside_callout_word(box: Box, page: PageContent) -> bool:
    for block in page.texts:
        if block.box.x0 < box.x1 - 4 or block.box.x0 - box.x1 > 24:
            continue
        if block.box.y1 < box.y0 or block.box.y0 > box.y1:
            continue
        if _CALLOUT_WORDS.match(block.text):
            return True
    return False


def _is_full_page(image: RasterImage, page: PageContent) -> bool:
    return image.box.area >= page.width * page.height * 0.80


def _is_full_page_box(asset: ExtractedAsset, page: PageContent) -> bool:
    box = asset.occurrences[0].box
    width = box[2] - box[0]
    height = box[3] - box[1]
    return width * height >= page.width * page.height * 0.80


def _page_counts(pages: list[PageContent]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for page in pages:
        for digest in {image.image_sha256 for image in page.images}:
            counts[digest] += 1
    return counts


def _group_decorations(items: list[ExtractedAsset]) -> list[ExtractedAsset]:
    groups: dict[tuple[str | None, str], ExtractedAsset] = {}
    order: list[ExtractedAsset] = []
    for asset in items:
        key = (asset.decoration_kind, asset.image_sha256)
        existing = groups.get(key)
        if existing is None:
            groups[key] = asset
            order.append(asset)
        else:
            existing.occurrences.extend(asset.occurrences)
    for asset in order:
        asset.occurrences.sort(key=lambda item: (item.page_number, item.box[1], item.box[0]))
    return order


def _asset_sort(asset: ExtractedAsset) -> tuple:
    box = asset.occurrences[0].box
    return (asset.occurrences[0].page_number, box[1], box[0])


def _gap_below(image: Box, text: Box) -> float | None:
    if text.y0 >= image.y1 - 3:
        return text.y0 - image.y1
    return None


def _gap_above(image: Box, text: Box) -> float | None:
    if text.y1 <= image.y0 + 3:
        return image.y0 - text.y1
    return None


def _overlap_x(left: Box, right: Box) -> float:
    x0 = max(left.x0, right.x0)
    x1 = min(left.x1, right.x1)
    if x1 <= x0:
        return 0.0
    denom = min(left.width, right.width)
    if denom <= 0:
        return 0.0
    return (x1 - x0) / denom


def _intersection_area(left: Box, right: Box) -> float:
    x0 = max(left.x0, right.x0)
    y0 = max(left.y0, right.y0)
    x1 = min(left.x1, right.x1)
    y1 = min(left.y1, right.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def _iou(left: Box, right: Box) -> float:
    shared = _intersection_area(left, right)
    if shared <= 0:
        return 0.0
    union = left.area + right.area - shared
    return shared / union if union else 0.0


def _mostly_inside(image: Box, region: Box) -> bool:
    if image.area <= 0:
        return False
    return _intersection_area(image, region) >= 0.5 * image.area


def _coverage(image: Box, region: Box) -> float:
    if region.area <= 0:
        return 0.0
    return _intersection_area(image, region) / region.area
