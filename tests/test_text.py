from pdf_image_catalog.chapters import collapse_tracking
from pdf_image_catalog.textutil import (
    figure_filename,
    is_choice_label,
    is_contact_line,
    is_contents_entry,
    is_map_title,
    is_teacher_instruction,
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


def test_table_captions_keep_the_number_and_ignore_a_mention():
    assert parse_strong_caption("Table C\u20136. Refrigerant Tank Color Coding") == (
        "Table C\u20136",
        "Refrigerant Tank Color Coding",
    )
    assert parse_strong_caption("Table C\u20131 provides a list of refrigerant classes.") is None


def test_relevant_sentences_drop_a_sentence_about_another_figure():
    page = (
        "Figure C\u201318. Photo of DOT classification tag\n"
        "As shown in Figure C\u201318, the tag lists the hazard class.\n"
        "You must also properly complete the shipping paperwork as shown in Figure C\u201319.\n"
        "Figure C\u201318 and Figure C\u201319 are both required."
    )
    found = relevant_sentences(
        page,
        "Figure C\u201318. Photo of DOT classification tag",
        "Figure C\u201318",
    )
    assert found == ["As shown in Figure C\u201318, the tag lists the hazard class."]


def test_a_sentence_that_mentions_a_figure_is_not_a_caption():
    assert parse_strong_caption("Figure 1.2 shows the folds") is None
    assert parse_strong_caption("The inner folds in Figure 1.2 are where the cell makes energy.") is None
    assert parse_strong_caption("Red blood cells.") is None


def test_contents_contact_instructions_and_quiz_labels_are_not_captions():
    assert is_contents_entry("Chapter 1 Where Do You Live? . . . . . . . . 13")
    assert is_contact_line("AUSTRALIA / NEW ZEALAND P +61 2 9057 9070")
    assert is_contact_line("WWW.PUBLICSECTORNETWORK.CO")
    assert is_teacher_instruction("Distribute copies of the Student Book.")
    assert is_teacher_instruction("Now ask students to look at the image.")
    assert not is_teacher_instruction("This is Earth. Earth is our home in space.")
    assert is_choice_label("3. 4.")
    assert is_choice_label("4. a.")
    assert not is_choice_label("Figure 1.1: A harbor.")
    assert is_map_title("Map of South America")
    assert not is_map_title("Maps help us find our way around.")
    assert collapse_tracking("H istory and G eography") == "History and Geography"
    assert collapse_tracking("A t a G lance") == "At a Glance"
    assert collapse_tracking("Where Do You Live?") == "Where Do You Live?"
    assert collapse_tracking("A simple animal cell") == "A simple animal cell"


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
