from pdf_image_catalog.textutil import (
    figure_filename,
    parse_strong_caption,
    relevant_sentences,
    slug,
)


def test_strong_captions_keep_dotted_numbers():
    assert parse_strong_caption("Figure 1.1: A simple animal cell.") == (
        "Figure 1.1",
        "A simple animal cell",
    )
    assert parse_strong_caption("Fig. 2.3 - Epithelial tissue") == (
        "Figure 2.3",
        "Epithelial tissue",
    )
    assert parse_strong_caption("Plate 4: The harbor") == ("Plate 4", "The harbor")
    assert parse_strong_caption("Figure 1.1.") == ("Figure 1.1", "Figure 1.1")


def test_strong_captions_accept_a_section_letter():
    assert parse_strong_caption("Figure C\u20133. Schematic of two-valve, three-hose manifold") == (
        "Figure C\u20133",
        "Schematic of two-valve, three-hose manifold",
    )
    assert parse_strong_caption("Figure I-1. Example of flammability limits") == (
        "Figure I-1",
        "Example of flammability limits",
    )
    assert parse_strong_caption("Figure C\u201314 shows a typical two-stage vacuum pump") is None


def test_a_sentence_that_mentions_a_figure_is_not_a_caption():
    assert parse_strong_caption("Figure 1.2 shows the folds") is None
    assert parse_strong_caption("The inner folds in Figure 1.2 are where the cell makes energy.") is None
    assert parse_strong_caption("Red blood cells.") is None


def test_filenames_are_ascii_and_keep_the_figure_number():
    assert figure_filename(1, "Figure 1.1", "A simple animal cell") == (
        "p001-figure-1-1-simple-animal-cell.png"
    )
    assert figure_filename(1, "Figure 3.1", "जल चक्र") == "p001-figure-3-1.png"
    assert slug("जल चक्र") == ""


def test_relevant_sentences_skip_the_caption_and_other_numbers():
    page = (
        "Figure 1.1: A simple animal cell. "
        "As shown in Figure 1.1, the membrane encloses the cytoplasm. "
        "Figure 1.10 is a different drawing."
    )
    found = relevant_sentences(page, "Figure 1.1: A simple animal cell.", "Figure 1.1")
    assert found == ["As shown in Figure 1.1, the membrane encloses the cytoplasm."]
