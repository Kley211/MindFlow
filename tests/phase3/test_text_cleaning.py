from apps.api.app.documents.text_cleaning import build_ordered_units, clean_text


def test_clean_text_normalizes_lines_and_preserves_paragraphs() -> None:
    assert clean_text(" alpha  \r\n\r\n\r\n beta \r") == "alpha\n\n beta"


def test_ordered_units_have_stable_character_ranges_and_empty_pages() -> None:
    units = build_ordered_units(
        [(1, "Alpha", "native"), (2, "", "ocr"), (3, "Beta", "ocr")],
        keep_empty=True,
    )
    assert [(unit.unit_index, unit.char_start, unit.char_end) for unit in units] == [
        (0, 0, 5),
        (1, 7, 7),
        (2, 9, 13),
    ]
    assert units[1].page_number == 2
