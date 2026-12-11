import io
import json
from pathlib import Path

import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw

from pdf_image_catalog.models import CatalogError
from pdf_image_catalog.pipeline import catalog_pdf
from pdf_image_catalog.sample import build_sample_pdf


def _png(color, size=(80, 60)):
    image = Image.new("RGB", size, color)
    ImageDraw.Draw(image).rectangle((8, 8, size[0] - 8, size[1] - 8), outline=(0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _worksheet():
    """A light form. Thin rules must not be treated as a blank page texture."""

    image = Image.new("RGB", (200, 260), (252, 252, 252))
    draw = ImageDraw.Draw(image)
    for top in range(30, 240, 28):
        draw.line((16, top, 184, top), fill=(20, 20, 20), width=2)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _figures(catalog):
    return [image for chapter in catalog["chapters"] for image in chapter["images"]]


def test_sample_textbook_is_split_by_chapter_with_captions_and_tags(tmp_path):
    pdf = tmp_path / "sample.pdf"
    build_sample_pdf(pdf)
    catalog = catalog_pdf(pdf, tmp_path / "out")

    assert catalog["summary"]["chapters_from"] == "outline"
    assert catalog["summary"]["figure_count"] == 5
    assert catalog["summary"]["chapter_count"] == 2
    assert catalog["summary"]["decoration_count"] == 1
    assert "placement_hint" in catalog["usage"]

    chapters = {chapter["title"]: chapter for chapter in catalog["chapters"]}
    assert set(chapters) == {"Introduction to Cells", "Tissues"}
    intro = chapters["Introduction to Cells"]
    tissues = chapters["Tissues"]
    assert intro["start_page"] == 1 and intro["end_page"] == 2
    assert tissues["start_page"] == 3 and tissues["end_page"] == 5
    assert [image["figure_label"] for image in intro["images"]] == ["Figure 1.1", "Figure 1.2"]
    assert [image["caption"] for image in tissues["images"]] == [
        "Figure 2.1: Epithelial tissue under a microscope.",
        "Figure 2.2: Red blood cells.",
        "Root hair cells.",
    ]

    cell = intro["images"][0]
    assert cell["file"] == "01-introduction-to-cells/p001-figure-1-1-simple-animal-cell.png"
    assert cell["width"] == 480 and cell["height"] == 340
    assert cell["extraction"] == "raster"
    assert "animal cell" in cell["tags"]
    assert "figure 1.1" in cell["tags"]
    assert "membrane" in cell["placement_hint"]
    assert any("Figure 1.1" in sentence for sentence in cell["relevant_sentences"])

    diagram = intro["images"][1]
    assert diagram["extraction"] == "rendered-region"
    assert diagram["width"] > 500
    assert diagram["file"] == "01-introduction-to-cells/p002-figure-1-2-mitochondrion.png"
    assert "diagram" in diagram["tags"]
    assert "folds" in diagram["placement_hint"]
    _assert_blue(tmp_path / "out" / diagram["file"])

    tissue = tissues["images"][0]
    assert "micrograph" in tissue["tags"]
    assert "epithelial tissue" in tissue["tags"]

    root = tissues["images"][2]
    assert root["figure_label"] is None
    assert root["file"].endswith("p005-root-hair-cells.png")
    assert "absorb water" in root["context"]

    decoration = catalog["decorations"][0]
    assert decoration["role"] == "decoration"
    assert decoration["tags"] == ["header", "decoration", "not-a-lesson-figure"]
    assert decoration["file"] == "decorations/repeated-header.png"
    assert [item["page"] for item in decoration["occurrences"]] == [1, 2, 3, 4, 5]
    assert "not-a-lesson-figure" not in {tag for image in _figures(catalog) for tag in image["tags"]}

    out = tmp_path / "out"
    for image in _figures(catalog) + [decoration]:
        image_path = out / image["file"]
        tags_path = out / image["tags_file"]
        assert image_path.is_file()
        sidecar = json.loads(tags_path.read_text(encoding="utf-8"))
        assert sidecar["caption"] == image["caption"]
        assert sidecar["tags"] == image["tags"]
        with Image.open(image_path) as saved:
            assert saved.info.get("Title") == image["title"]
            assert saved.info.get("Keywords")

    with Image.open(out / cell["file"]) as saved:
        assert "animal cell" in saved.info["Keywords"]

    stored = json.loads((out / "catalog.json").read_text(encoding="utf-8"))
    assert stored["summary"]["figure_count"] == 5


def test_headings_create_chapter_folders_and_front_matter(tmp_path):
    pdf = tmp_path / "notes.pdf"
    _heading_pdf(pdf)
    catalog = catalog_pdf(pdf, tmp_path / "out")
    assert catalog["summary"]["chapters_from"] == "headings"
    titled = [chapter["title"] for chapter in catalog["chapters"]]
    assert titled == ["Front matter", "Water", "Air"]
    front = catalog["chapters"][0]
    assert front["folder"] is None
    assert not (tmp_path / "out" / "00-front-matter").exists()
    water = catalog["chapters"][1]
    assert water["folder"] == "01-water"
    assert water["images"][0]["file"].startswith("01-water/")
    assert "water cycle" in water["images"][0]["tags"]


def test_smaller_type_under_a_photo_is_the_caption(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 90), "Trucks need a permit before they park.", fontsize=15)
    page.insert_image(fitz.Rect(72, 120, 420, 300), stream=_png((40, 90, 160), (480, 300)))
    caption = (
        "The Border Grill Truck serves up gourmet tacos, quesadillas, and other "
        "Mexican favorites in and around the Los Angeles area."
    )
    page.insert_text((72, 322), caption, fontsize=10)
    page.insert_text(
        (72, 420),
        "Gourmet food trucks cost more to stock than a hot-dog cart, and the menu changes with the season.",
        fontsize=15,
    )
    page.insert_image(fitz.Rect(72, 480, 420, 640), stream=_png((180, 40, 40), (480, 300)))
    page.insert_text(
        (72, 680),
        "Compared to a restaurant, a food truck has a much smaller kitchen and a shorter menu, which changes how the owner buys ingredients.",
        fontsize=15,
    )
    pdf = tmp_path / "photos.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 2
    named = next(item for item in figures if "Border Grill" in item["caption"])
    assert named["title"].startswith("The Border Grill Truck")
    assert named["caption"].startswith("The Border Grill Truck")
    bare = next(item for item in figures if item is not named)
    assert bare["caption"] == ""


def test_small_callout_icons_are_not_lesson_figures(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 100, 106, 134), stream=_png((255, 200, 0), (45, 45)))
    page.insert_text((120, 124), "tip Start with a short menu you can cook well.", fontsize=12)
    page.insert_image(fitz.Rect(72, 180, 400, 340), stream=_png((20, 80, 140), (400, 260)))
    page.insert_text((72, 362), "Figure 1.1: A taco truck at lunch.", fontsize=12)
    pdf = tmp_path / "icons.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    assert catalog["summary"]["figure_count"] == 1
    assert catalog["summary"]["decoration_count"] == 1
    assert catalog["decorations"][0]["decoration_kind"] == "icon"
    assert catalog["chapters"][0]["images"][0]["figure_label"] == "Figure 1.1"


def test_repeated_callout_mascots_are_decorations(tmp_path):
    # A callout picture about an inch across, used on several pages beside "Tip".
    mascot = _png((255, 220, 0), (200, 150))
    document = fitz.open()
    for number in range(3):
        page = document.new_page()
        page.insert_image(fitz.Rect(90, 100, 190, 175), stream=mascot)
        page.insert_text((200, 130), "Tip", fontsize=24)
        page.insert_text((200, 160), f"Short hint number {number}.", fontsize=12)
    page = document[0]
    page.insert_image(fitz.Rect(150, 300, 450, 500), stream=_png((20, 80, 140), (600, 400)))
    page.insert_text((200, 514), "Figure C-1. A recovery cylinder", fontsize=11)
    page.insert_text((72, 540), "The cylinder holds the recovered refrigerant.", fontsize=12)
    pdf = tmp_path / "mascots.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 1
    assert figures[0]["caption"] == "Figure C-1. A recovery cylinder"
    assert catalog["decorations"][0]["decoration_kind"] == "icon"
    assert len(catalog["decorations"][0]["occurrences"]) == 3


def test_transparent_picture_is_put_on_white(tmp_path):
    picture = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    ImageDraw.Draw(picture).rectangle((100, 50, 200, 150), fill=(200, 0, 0, 255))
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(150, 200, 450, 400), stream=buffer.getvalue())
    page.insert_text((200, 414), "Figure 1: A red square", fontsize=11)
    pdf = tmp_path / "alpha.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figure = _figures(catalog)[0]
    image = Image.open(tmp_path / "out" / figure["file"]).convert("RGB")
    assert image.getpixel((5, 5)) == (255, 255, 255)


def test_stacked_figures_do_not_borrow_a_neighbor(tmp_path):
    top = _png((30, 80, 140), (400, 220))
    bottom = _png((140, 80, 30), (400, 220))
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 64), "The tag is attached to the cylinder.", fontsize=12)
    page.insert_image(fitz.Rect(72, 80, 480, 220), stream=top)
    page.insert_text(
        (72, 240),
        "Figure C-18. Photo of DOT classification tag",
        fontsize=11,
    )
    page.insert_text(
        (72, 280),
        "You must also properly complete the shipping paperwork as shown in Figure C-19.",
        fontsize=12,
    )
    page.insert_image(fitz.Rect(72, 310, 480, 470), stream=bottom)
    page.insert_text(
        (72, 490),
        "Figure C-19. Typical shipping paperwork",
        fontsize=11,
    )
    page.insert_text(
        (72, 540),
        "The compressor sits on the left of the cabinet.",
        fontsize=12,
    )
    page.insert_text(
        (72, 580),
        "Figure I-9 shows a small appliance with two service stubs.",
        fontsize=12,
    )
    pdf = tmp_path / "stacked.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert [item["figure_label"] for item in figures] == ["Figure C-18", "Figure C-19"]
    upper, lower = figures
    assert upper["caption"] == "Figure C-18. Photo of DOT classification tag"
    assert lower["caption"] == "Figure C-19. Typical shipping paperwork"
    for item in figures:
        blob = " ".join(
            [
                item["nearby_text"],
                item["placement_hint"],
                " ".join(item["relevant_sentences"]),
            ]
        )
        assert "Figure C-19" not in blob or item is lower
        assert "Figure I-9" not in blob
        assert "shipping paperwork" not in blob or item is lower
        assert "compressor sits" not in upper["nearby_text"]
    assert "attached to the cylinder" in upper["nearby_text"]
    assert "compressor sits" not in upper["placement_hint"]
    assert "Figure I-9" not in lower["nearby_text"]
    assert "Figure I-9" not in lower["placement_hint"]


def test_table_caption_above_an_image_is_kept(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 80),
        "Table C-1 provides a list of refrigerant classes.",
        fontsize=12,
    )
    page.insert_text((72, 140), "Table C-6. Refrigerant Tank Color Coding", fontsize=11)
    page.insert_image(fitz.Rect(72, 160, 480, 400), stream=_png((200, 200, 210), (480, 300)))
    document.set_toc([[1, "Core Section", 1]])
    pdf = tmp_path / "table.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figure = _figures(catalog)[0]
    assert figure["figure_label"] == "Table C-6"
    assert figure["caption"] == "Table C-6. Refrigerant Tank Color Coding"
    assert figure["title"] == "Refrigerant Tank Color Coding"
    assert "provides a list" not in figure["caption"]
    assert "provides a list" not in figure["nearby_text"]
    assert "provides a list" not in figure["placement_hint"]
    assert "core section" not in figure["tags"]
    assert figure["chapter_title"] == "Core Section"


def test_page_text_names_an_image_that_has_no_caption(tmp_path):
    pdf = tmp_path / "bare.pdf"
    _bare_pdf(pdf)
    catalog = catalog_pdf(pdf, tmp_path / "out")
    images = _figures(catalog)
    assert len(images) == 1
    assert images[0]["caption"] == ""
    assert images[0]["title"] == "Image on page 1"
    assert images[0]["name_source"] == "page"
    assert images[0]["chapter_title"] == "Document"
    assert images[0]["tags"] == ["no-printed-caption"]
    assert "no printed caption" in images[0]["placement_hint"]
    assert "Root hair cells absorb water" in images[0]["nearby_text"]
    assert "Root hair cells absorb water" in images[0]["placement_hint"]


def test_unicode_caption_stays_in_the_tags(tmp_path):
    pdf = tmp_path / "hindi.pdf"
    _unicode_pdf(pdf)
    catalog = catalog_pdf(pdf, tmp_path / "out")
    image = _figures(catalog)[0]
    assert image["title"] == "भारत"
    assert "भारत" in image["tags"]
    assert image["file"].endswith("p001-figure-3-1.png")
    sidecar = json.loads((tmp_path / "out" / image["tags_file"]).read_text(encoding="utf-8"))
    assert sidecar["title"] == "भारत"


def test_a_shared_credit_does_not_name_every_picture(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 160, 250, 300), stream=_png((180, 40, 40), (200, 160)))
    page.insert_image(fitz.Rect(280, 160, 480, 300), stream=_png((40, 80, 160), (200, 160)))
    page.insert_text((72, 320), "Koalas Monument Valley, USA", fontsize=11)
    page.insert_text((280, 320), "Koalas Monument Valley, USA", fontsize=11)
    pdf = tmp_path / "credits.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 2
    assert {item["caption"] for item in figures} == {""}
    assert {item["title"] for item in figures} == {"Image on page 1"}
    assert all("Koalas" not in item["title"] for item in figures)


def test_teacher_instructions_stay_out_of_the_title(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 80),
        "Distribute copies of the Student Book. Ask students to look at the image.",
        fontsize=12,
    )
    page.insert_image(fitz.Rect(72, 140, 420, 340), stream=_png((40, 120, 180), (400, 240)))
    page.insert_text((72, 360), "This is Earth. Earth is our home in space.", fontsize=9)
    pdf = tmp_path / "teacher.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figure = _figures(catalog)[0]
    assert figure["title"].startswith("This is Earth")
    assert "Distribute" not in figure["title"]
    assert "Ask students" not in figure["caption"]


def test_a_phone_line_is_not_a_caption(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 160, 360, 280), stream=_png((20, 20, 20), (300, 80)))
    page.insert_text((72, 300), "AUSTRALIA / NEW ZEALAND P +61 2 9057 9070", fontsize=10)
    pdf = tmp_path / "contact.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figure = _figures(catalog)[0]
    assert figure["caption"] == ""
    assert figure["title"] == "Image on page 1"
    assert "+61" not in figure["title"]


def test_quiz_thumbnails_are_furniture(tmp_path):
    document = fitz.open()
    page = document.new_page()
    labels = ["1. 2.", "3. 4.", "5. 6."]
    for index, label in enumerate(labels):
        left = 72 + index * 150
        page.insert_image(fitz.Rect(left, 160, left + 110, 250), stream=_png((40 + index * 40, 80, 90), (120, 90)))
        page.insert_text((left, 268), label, fontsize=11)
    page.insert_image(fitz.Rect(72, 360, 420, 520), stream=_png((20, 80, 140), (400, 200)))
    page.insert_text((72, 536), "10", fontsize=11)
    page.insert_text((72, 620), "Figure 1.1: A real lesson photo.", fontsize=12)
    page.insert_image(fitz.Rect(72, 640, 420, 780), stream=_png((180, 80, 40), (400, 180)))
    pdf = tmp_path / "quiz.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 2
    real = next(item for item in figures if item["figure_label"] == "Figure 1.1")
    numbered = next(item for item in figures if item is not real)
    assert real["figure_label"] == "Figure 1.1"
    assert numbered["caption"] == ""
    assert numbered["title"] == "Image on page 1"
    choices = [item for item in catalog["decorations"] if item["decoration_kind"] == "choice"]
    assert len(choices) == 3
    assert all("not-a-lesson-figure" in item["tags"] for item in choices)


def test_openstax_figure_line_names_the_photo_and_drops_the_credit(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 120, 360, 360), stream=_png((40, 80, 160), (320, 240)))
    page.insert_text((72, 378), "FIGURE 1.2 Selena Gomez (credit: \"Selena Gomez\"", fontsize=9)
    page.insert_text((72, 392), "by jenniferlinneaphotography/flickr, CC BY 2.0)", fontsize=9)
    page.insert_image(fitz.Rect(72, 460, 280, 560), stream=_png((180, 40, 40), (200, 100)))
    page.insert_text((72, 576), "Quick Launch: Start with a Thesis Statement", fontsize=11)
    pdf = tmp_path / "openstax.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 2
    named = next(item for item in figures if item["figure_label"] == "Figure 1.2")
    assert named["title"] == "Selena Gomez"
    assert "credit" in named["caption"].lower()
    assert "credit" not in named["title"].lower()
    other = next(item for item in figures if item is not named)
    assert other["caption"] == ""
    assert "Quick Launch" not in other["title"]


def test_the_paragraph_after_a_credit_is_not_part_of_the_caption(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 80, 520, 300), stream=_png((40, 80, 160), (480, 220)))
    page.insert_text((72, 318), "FIGURE 2.4 This map shows the Trail of Tears", fontsize=9)
    page.insert_text(
        (72, 332),
        '(credit: "Trails of Tears" by Nikator/Wikimedia Commons, Public Domain)',
        fontsize=9,
    )
    page.insert_text(
        (72, 360),
        "Oppression is not just a historical problem in this chapter.",
        fontsize=9,
    )
    pdf = tmp_path / "caption-then-body.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figure = _figures(catalog)[0]
    assert figure["figure_label"] == "Figure 2.4"
    assert "Oppression" not in figure["caption"]
    assert "credit" in figure["caption"].lower()
    assert "credit" not in figure["title"].lower()


def test_a_second_picture_on_a_full_page_stays_a_figure(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(0, 0, 595, 842), stream=_png((18, 52, 74), (600, 800)))
    page.insert_text((72, 80), "Writing Guide", fontsize=28)
    page.insert_image(fitz.Rect(72, 200, 420, 480), stream=_png((180, 40, 40), (400, 280)))
    page.insert_text((80, 500), "FIGURE 1.1 Students posting online", fontsize=11)
    page.insert_image(fitz.Rect(500, 40, 560, 80), stream=_png((20, 90, 40), (64, 40)))
    pdf = tmp_path / "cover.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    labels = {item["figure_label"] for item in figures}
    assert "Figure 1.1" in labels
    assert catalog["summary"]["figure_count"] == 2
    assert catalog["summary"]["decoration_count"] == 1


def test_the_same_photo_is_one_file(tmp_path):
    photo = _png((30, 90, 140), (240, 160))
    document = fitz.open()
    first = document.new_page()
    first.insert_image(fitz.Rect(72, 160, 400, 360), stream=photo)
    first.insert_text((72, 380), "Figure 1.1: The harbor.", fontsize=12)
    second = document.new_page()
    second.insert_image(fitz.Rect(72, 160, 400, 360), stream=photo)
    pdf = tmp_path / "repeat.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 1
    assert figures[0]["caption"] == "Figure 1.1: The harbor."
    assert [item["page"] for item in figures[0]["occurrences"]] == [1, 2]


def test_a_full_page_picture_keeps_the_page_heading(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(0, 0, 595, 842), stream=_png((18, 52, 74), (600, 800)))
    page.insert_text((72, 620), "How to sell to the public sector", fontsize=28)
    page.insert_image(fitz.Rect(480, 36, 544, 100), stream=_png((20, 90, 40), (64, 64)))
    page.insert_text((72, 700), "WWW.PUBLICSECTORNETWORK.CO", fontsize=12)
    pdf = tmp_path / "cover.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 1
    assert figures[0]["title"] == "How to sell to the public sector"
    assert figures[0]["name_source"] == "heading"
    assert "not a caption of what the picture shows" in figures[0]["placement_hint"]
    assert figures[0]["extraction"] == "full-page-scan"
    assert catalog["summary"]["decoration_count"] == 1
    assert "WWW." not in figures[0]["title"]


def test_a_drawn_map_is_one_picture(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 80), "Map of South America", fontsize=16)
    page.draw_rect(fitz.Rect(140, 160, 400, 620), color=(0, 0, 0), width=3)
    page.draw_line(fitz.Point(180, 200), fitz.Point(260, 560), color=(0, 0, 0), width=2)
    for index in range(10):
        left = 150 + index * 12
        page.insert_image(
            fitz.Rect(left, 300, left + 8, 340),
            stream=_png((80, 80, 80), (20, 40)),
        )
    pdf = tmp_path / "map.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    assert len(figures) == 1
    assert figures[0]["title"] == "Map of South America"
    assert figures[0]["name_source"] == "map"
    assert figures[0]["extraction"] == "rendered-region"
    assert catalog["summary"]["decoration_count"] == 0
    image = Image.open(tmp_path / "out" / figures[0]["file"]).convert("RGB")
    assert image.width > 200 and image.height > 200


def test_a_cut_off_line_does_not_name_the_picture(tmp_path):
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 80, 280, 220), stream=_png((30, 90, 40), (200, 140)))
    page.insert_text((72, 240), "kind of home do you live in?", fontsize=9)
    pdf = tmp_path / "fragment.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figure = _figures(catalog)[0]
    assert figure["title"] == "Image on page 1"
    assert figure["caption"] == ""


def test_a_blank_page_texture_is_omitted(tmp_path):
    blank = Image.new("RGB", (400, 500), (248, 248, 246))
    buffer = io.BytesIO()
    blank.save(buffer, format="PNG")
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(0, 0, 595, 842), stream=buffer.getvalue())
    page.insert_image(fitz.Rect(40, 180, 250, 360), stream=_png((180, 40, 40), (220, 180)))
    page.insert_text((40, 160), "Study where you want", fontsize=28)
    page.insert_image(fitz.Rect(300, 180, 520, 460), stream=_worksheet())
    page.insert_text((300, 480), "Figure 2.1: Personal goals.", fontsize=11)
    pdf = tmp_path / "texture.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    figures = _figures(catalog)
    labels = {item["figure_label"] for item in figures}
    assert "Figure 2.1" in labels
    assert all(item["title"] != "Study where you want" for item in figures)
    assert catalog["summary"]["figure_count"] == 2


def test_a_flat_drop_shadow_is_omitted(tmp_path):
    shadow = Image.new("RGB", (300, 200), (255, 255, 255))
    ImageDraw.Draw(shadow).rectangle((40, 40, 260, 160), fill=(8, 8, 8))
    buffer = io.BytesIO()
    shadow.save(buffer, format="PNG")
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 80, 400, 300), stream=buffer.getvalue())
    page.insert_image(fitz.Rect(72, 340, 280, 500), stream=_png((40, 80, 160), (200, 140)))
    page.insert_text((72, 520), "Figure 1.1: A harbor.", fontsize=12)
    pdf = tmp_path / "shadow.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    assert catalog["summary"]["figure_count"] == 1
    assert _figures(catalog)[0]["figure_label"] == "Figure 1.1"


def test_empty_frames_and_specks_are_omitted(tmp_path):
    frame = Image.new("RGB", (200, 150), (255, 255, 255))
    ImageDraw.Draw(frame).rounded_rectangle((4, 4, 195, 145), radius=16, outline=(0, 0, 0), width=4)
    frame_bytes = io.BytesIO()
    frame.save(frame_bytes, format="PNG")
    speck_image = Image.new("RGB", (4, 4), (0, 0, 0))
    speck_buffer = io.BytesIO()
    speck_image.save(speck_buffer, format="PNG")
    speck = speck_buffer.getvalue()
    document = fitz.open()
    page = document.new_page()
    page.insert_image(fitz.Rect(72, 120, 280, 280), stream=frame_bytes.getvalue())
    page.insert_image(fitz.Rect(72, 300, 78, 306), stream=speck)
    page.insert_image(fitz.Rect(72, 360, 360, 560), stream=_png((40, 90, 160), (320, 220)))
    page.insert_text((72, 580), "Figure 1.1: A harbor.", fontsize=12)
    pdf = tmp_path / "frames.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    assert catalog["summary"]["figure_count"] == 1
    assert catalog["summary"]["decoration_count"] == 0
    assert _figures(catalog)[0]["figure_label"] == "Figure 1.1"


def test_large_headings_split_chapters_and_contents_lines_do_not(tmp_path):
    document = fitz.open()
    contents = document.new_page()
    contents.insert_text((72, 80), "Chapter 1 Europe . . . . . . . . . . 3", fontsize=12)
    contents.insert_text((72, 220), "A t a G lance", fontsize=28)
    review = document.new_page()
    review.insert_text((72, 72), "Chapter 5", fontsize=12)
    review.insert_text((72, 100), "A list of what that chapter covered in the student book.", fontsize=12)
    review.insert_image(fitz.Rect(72, 180, 320, 340), stream=_png((20, 80, 140), (240, 160)))
    review.insert_text((72, 360), "Figure 5.1: A review photo.", fontsize=12)
    europe = document.new_page()
    europe.insert_text((72, 90), "Europe", fontsize=28)
    europe.insert_image(fitz.Rect(72, 180, 360, 400), stream=_png((180, 40, 40), (300, 200)))
    europe.insert_text((72, 420), "Figure 6.1: The Eiffel Tower.", fontsize=12)
    africa = document.new_page()
    africa.insert_text((72, 90), "Africa", fontsize=28)
    africa.insert_image(fitz.Rect(72, 180, 360, 400), stream=_png((40, 140, 40), (300, 200)))
    africa.insert_text((72, 420), "Figure 7.1: A lion.", fontsize=12)
    pdf = tmp_path / "sections.pdf"
    pdf.write_bytes(document.tobytes())
    document.close()

    catalog = catalog_pdf(pdf, tmp_path / "out")
    titled = [(chapter["title"], chapter["start_page"], chapter["end_page"]) for chapter in catalog["chapters"]]
    assert titled[0][0] == "At a Glance"
    assert ("Europe", 3, 3) in titled
    assert ("Africa", 4, 4) in titled
    assert all("Chapter 5" not in title for title, _start, _end in titled)
    assert all("." * 3 not in title for title, _start, _end in titled)
    europe_chapter = next(chapter for chapter in catalog["chapters"] if chapter["title"] == "Europe")
    assert europe_chapter["images"][0]["figure_label"] == "Figure 6.1"
    assert europe_chapter["end_page"] == 3


def test_replace_refuses_a_full_folder_until_asked(tmp_path):
    pdf = tmp_path / "sample.pdf"
    build_sample_pdf(pdf)
    output = tmp_path / "out"
    catalog_pdf(pdf, output)
    with pytest.raises(CatalogError):
        catalog_pdf(pdf, output)
    again = catalog_pdf(pdf, output, replace=True)
    assert again["summary"]["figure_count"] == 5


def test_rejects_a_file_that_is_not_a_pdf(tmp_path):
    bad = tmp_path / "notes.pdf"
    bad.write_text("not a pdf", encoding="utf-8")
    with pytest.raises(CatalogError):
        catalog_pdf(bad, tmp_path / "out")


def _heading_pdf(path: Path) -> None:
    photo = _png((180, 210, 230))
    document = fitz.open()
    try:
        title = document.new_page(width=595, height=842)
        title.insert_text((72, 90), "Biology Notes", fontsize=13, fontname="helv")
        title.insert_textbox(
            fitz.Rect(72, 120, 520, 180),
            "A short set of notes.",
            fontsize=12,
            fontname="helv",
        )
        water = document.new_page(width=595, height=842)
        water.insert_text((72, 90), "Chapter 1", fontsize=22, fontname="helv")
        water.insert_text((72, 120), "Water", fontsize=16, fontname="helv")
        water.insert_image(fitz.Rect(100, 220, 400, 420), stream=photo)
        water.insert_text((100, 440), "Figure 1.1: The water cycle.", fontsize=12, fontname="helv")
        air = document.new_page(width=595, height=842)
        air.insert_text((72, 90), "Chapter 2", fontsize=22, fontname="helv")
        air.insert_text((72, 120), "Air", fontsize=16, fontname="helv")
        air.insert_image(fitz.Rect(100, 220, 400, 420), stream=_png((80, 140, 90)))
        air.insert_text((100, 440), "Figure 2.1: Wind patterns.", fontsize=12, fontname="helv")
        document.save(path)
    finally:
        document.close()


def _bare_pdf(path: Path) -> None:
    photo = _png((210, 180, 140), (120, 90))
    document = fitz.open()
    try:
        page = document.new_page(width=595, height=842)
        page.insert_text((72, 160), "Root hair cells absorb water.", fontsize=12, fontname="helv")
        page.insert_image(fitz.Rect(100, 220, 360, 420), stream=photo)
        document.save(path)
    finally:
        document.close()


def _unicode_pdf(path: Path) -> None:
    font_dir = Path("/usr/share/fonts/truetype/noto")
    if not (font_dir / "NotoSansDevanagari-Regular.ttf").is_file():
        pytest.skip("Devanagari font is not installed")
    photo = _png((140, 180, 210), (100, 80))
    css = """
    @font-face { font-family: deva; src: url(NotoSansDevanagari-Regular.ttf); }
    body { font-family: deva; font-size: 14px; }
    """
    document = fitz.open()
    try:
        page = document.new_page(width=595, height=842)
        page.insert_image(fitz.Rect(100, 180, 400, 400), stream=photo)
        page.insert_htmlbox(
            fitz.Rect(100, 410, 500, 460),
            "<p>Figure 3.1: भारत.</p>",
            css=css,
            archive=fitz.Archive(str(font_dir)),
        )
        document.save(path)
    finally:
        document.close()


def _assert_blue(path: Path) -> None:
    image = Image.open(path).convert("RGB")
    pixels = image.tobytes()
    for offset in range(0, len(pixels), 3):
        red, green, blue = pixels[offset : offset + 3]
        if blue > 80 and blue > red + 30 and blue > green + 30:
            return
    raise AssertionError(f"{path.name} does not contain the vector diagram")
