from pdf_image_catalog.chapters import collapse_tracking
from pdf_image_catalog.textutil import (
    figure_filename,
    is_caption_fragment,
    is_choice_label,
    is_contact_line,
    is_contents_entry,
    is_map_title,
    is_section_label,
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


def test_a_figure_number_with_only_a_space_is_a_caption():
    assert parse_strong_caption(
        'FIGURE 1.2 Selena Gomez (credit: "Selena Gomez" by jenniferlinneaphotography/flickr, CC BY 2.0)'
    ) == ("Figure 1.2", "Selena Gomez")
    assert parse_strong_caption(
        "FIGURE 1.7 Concept map (attribution: Copyright Rice University, OpenStax, under CC BY 4.0 license)"
    ) == ("Figure 1.7", "Concept map")
    assert parse_strong_caption("TABLE 1.1 Drafting frame") == ("Table 1.1", "Drafting frame")
    assert parse_strong_caption("Figure 1.2 shows the folds") is None
    assert parse_strong_caption("Table C\u20131 provides a list of refrigerant classes.") is None


def test_a_long_caption_with_a_link_keeps_its_figure_number():
    sentence = "In a 19th-century lithograph, Cherokee leader Sequoyah is shown with the syllabary he created. "
    parsed = parse_strong_caption(
        "FIGURE 2.1 " + sentence * 4 + '(credit: "Sequoyah" by Lehman and Duval, Public Domain)'
    )
    assert parsed is not None
    assert parsed[0] == "Figure 2.1"
    assert "credit" not in parsed[1].lower()
    assert len(parsed[1]) > 180
    label, title = parse_strong_caption(
        "FIGURE 2.4 This map shows the routes of the Trail of Tears "
        "(https://openstax.org/r/trailoftears) (1836-1839), the forced relocation."
    )
    assert label == "Figure 2.4"
    assert "http" not in title
    assert "Trail of Tears" in title


def test_a_sentence_that_mentions_a_figure_is_not_a_caption():
    assert parse_strong_caption("Figure 1.2 shows the folds") is None
    assert parse_strong_caption("Figure 19.10 below provides some editing marks.") is None
    assert parse_strong_caption("FIGURE 16.2 bell hooks") == ("Figure 16.2", "bell hooks")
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
    assert is_caption_fragment("kind of home do you live in?")
    assert is_caption_fragment("Pacific Ocean. Here you can")
    assert is_caption_fragment("You are free:")
    assert not is_caption_fragment("Do you live in a house in a town?")
    assert not is_caption_fragment("This is Earth. Earth is our home in space.")
    assert not is_caption_fragment("ROSS J. ASHMAN Co-Founder, Public Sector Network")
    assert is_section_label("Quick Launch: Start with a Thesis Statement")
    assert is_section_label("Learning Outcomes")
    assert not is_section_label("Selena Gomez")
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
