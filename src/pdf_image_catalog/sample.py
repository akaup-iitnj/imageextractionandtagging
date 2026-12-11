"""Build a small textbook PDF so the catalog can be tried without a real book.

The file has an outline, a repeated header mark, embedded photos, one vector
diagram, and one caption that does not say "Figure".
"""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw


def build_sample_pdf(path: str | Path | None = None) -> bytes:
    logo = _logo()
    cell = _cell()
    tissue = _tissue()
    blood = _blood()
    root = _root_hair()
    document = fitz.open()
    try:
        _page_cell(document, logo, cell)
        _page_mitochondrion(document, logo)
        _page_tissue(document, logo, tissue)
        _page_blood(document, logo, blood)
        _page_root(document, logo, root)
        document.set_toc(
            [
                [1, "Introduction to Cells", 1],
                [1, "Tissues", 3],
            ]
        )
        raw = document.tobytes()
    finally:
        document.close()
    check = fitz.open(stream=raw, filetype="pdf")
    try:
        outline = check.get_toc()
    finally:
        check.close()
    if len(outline) < 2:
        raise RuntimeError(f"Sample textbook outline was not saved: {outline}")
    if path is not None:
        Path(path).write_bytes(raw)
    return raw


def _page_cell(document: fitz.Document, logo: bytes, cell: bytes) -> None:
    page = document.new_page(width=595, height=842)
    _header(page, logo)
    page.insert_text((72, 96), "Chapter 1", fontsize=22, fontname="helv", color=(0.08, 0.16, 0.14))
    page.insert_text(
        (72, 122),
        "Introduction to Cells",
        fontsize=16,
        fontname="helv",
        color=(0.08, 0.16, 0.14),
    )
    _text(
        page,
        fitz.Rect(72, 140, 523, 240),
        "Cells are the basic units of living things. The drawing on this page introduces the parts you will meet in this chapter.",
    )
    page.insert_image(fitz.Rect(90, 260, 500, 490), stream=cell)
    page.insert_text(
        (100, 512),
        "Figure 1.1: A simple animal cell.",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
    )
    _text(
        page,
        fitz.Rect(72, 530, 523, 640),
        "As shown in Figure 1.1, the membrane encloses the cytoplasm. The nucleus sits near the center.",
    )


def _page_mitochondrion(document: fitz.Document, logo: bytes) -> None:
    page = document.new_page(width=595, height=842)
    _header(page, logo)
    page.insert_text((72, 96), "Energy in the cell", fontsize=14, fontname="helv")
    _text(
        page,
        fitz.Rect(72, 115, 523, 185),
        "Mitochondria release energy for the cell. The sketch below is the one used in this section.",
    )
    shape = page.new_shape()
    shape.draw_oval(fitz.Rect(150, 220, 440, 400))
    shape.draw_line(fitz.Point(190, 280), fitz.Point(400, 300))
    shape.draw_line(fitz.Point(200, 320), fitz.Point(390, 340))
    shape.finish(color=(0.1, 0.2, 0.8), width=2.5)
    shape.commit()
    page.insert_text(
        (100, 424),
        "Figure 1.2: A mitochondrion.",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
    )
    _text(
        page,
        fitz.Rect(72, 450, 523, 560),
        "The inner folds in Figure 1.2 are where the cell makes energy.",
    )


def _page_tissue(document: fitz.Document, logo: bytes, tissue: bytes) -> None:
    page = document.new_page(width=595, height=842)
    _header(page, logo)
    page.insert_text((72, 96), "Chapter 2", fontsize=22, fontname="helv", color=(0.08, 0.16, 0.14))
    page.insert_text((72, 122), "Tissues", fontsize=16, fontname="helv", color=(0.08, 0.16, 0.14))
    _text(
        page,
        fitz.Rect(72, 140, 523, 230),
        "Groups of cells form tissues. Epithelial tissue lines the surfaces of the body.",
    )
    page.insert_image(fitz.Rect(110, 250, 470, 490), stream=tissue)
    page.insert_text(
        (110, 512),
        "Figure 2.1: Epithelial tissue under a microscope.",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
    )
    _text(
        page,
        fitz.Rect(72, 530, 523, 640),
        "Figure 2.1 is a microscope view of cells packed into a sheet.",
    )


def _page_blood(document: fitz.Document, logo: bytes, blood: bytes) -> None:
    page = document.new_page(width=595, height=842)
    _header(page, logo)
    _text(
        page,
        fitz.Rect(72, 110, 523, 180),
        "Blood is a tissue. The cells below carry oxygen.",
    )
    page.insert_image(fitz.Rect(110, 210, 470, 450), stream=blood)
    page.insert_text(
        (120, 472),
        "Figure 2.2: Red blood cells.",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
    )
    _text(
        page,
        fitz.Rect(72, 500, 523, 600),
        "The cells in Figure 2.2 have no nucleus in this view.",
    )


def _page_root(document: fitz.Document, logo: bytes, root: bytes) -> None:
    page = document.new_page(width=595, height=842)
    _header(page, logo)
    _text(page, fitz.Rect(72, 110, 523, 180), "Roots are covered in fine hairs.")
    page.insert_image(fitz.Rect(120, 210, 420, 420), stream=root)
    page.insert_text(
        (120, 442),
        "Root hair cells.",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
    )
    page.insert_text(
        (72, 490),
        "They absorb water from soil.",
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
    )


def _header(page: fitz.Page, logo: bytes) -> None:
    page.insert_image(fitz.Rect(520, 16, 568, 64), stream=logo)


def _text(page: fitz.Page, rect: fitz.Rect, text: str) -> None:
    leftover = page.insert_textbox(
        rect,
        text,
        fontsize=12,
        fontname="helv",
        color=(0.1, 0.12, 0.14),
        align=fitz.TEXT_ALIGN_LEFT,
    )
    if isinstance(leftover, str) and leftover.strip():
        raise RuntimeError(f"Sample text did not fit in {rect}: {leftover!r}")
    if isinstance(leftover, (int, float)) and leftover < 0:
        raise RuntimeError(f"Sample text did not fit in {rect}: {leftover}")


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _logo() -> bytes:
    image = Image.new("RGB", (64, 64), (22, 56, 44))
    draw = ImageDraw.Draw(image)
    draw.ellipse((16, 16, 48, 48), fill=(244, 241, 234))
    return _png(image)


def _cell() -> bytes:
    image = Image.new("RGB", (480, 340), (215, 230, 245))
    draw = ImageDraw.Draw(image)
    draw.ellipse((40, 30, 440, 310), outline=(29, 78, 137), width=6)
    draw.ellipse((190, 120, 290, 220), fill=(123, 63, 140))
    draw.text((200, 160), "nucleus", fill=(255, 255, 255))
    return _png(image)


def _tissue() -> bytes:
    image = Image.new("RGB", (400, 300), (229, 242, 228))
    draw = ImageDraw.Draw(image)
    for row in range(3):
        for col in range(4):
            x = 40 + col * 90
            y = 40 + row * 80
            draw.ellipse((x, y, x + 70, y + 60), outline=(47, 125, 74), width=4)
    return _png(image)


def _blood() -> bytes:
    image = Image.new("RGB", (360, 240), (248, 232, 200))
    draw = ImageDraw.Draw(image)
    spots = ((30, 40), (120, 30), (210, 50), (60, 120), (160, 110), (250, 130))
    for x, y in spots:
        draw.ellipse((x, y, x + 70, y + 48), fill=(193, 59, 59))
    return _png(image)


def _root_hair() -> bytes:
    image = Image.new("RGB", (300, 220), (243, 230, 212))
    draw = ImageDraw.Draw(image)
    draw.rectangle((40, 90, 260, 130), fill=(196, 123, 45))
    for x in range(50, 250, 28):
        draw.line((x, 130, x - 10, 190), fill=(160, 90, 30), width=3)
    return _png(image)
