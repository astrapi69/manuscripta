import pytest

pytestmark = pytest.mark.unit

from manuscripta.markdown.german_quotes import (
    make_stats,
    mask_protected_regions,
    process_block,
)

# The block of issue #43: a descriptive alt text longer than the wrap width,
# so the attribute value runs over two line breaks inside the tag.
WRAPPED_IMG = (
    '<img src="assets/chapter/10/chapter-10-0.png"\n'
    '     alt="Sequenzdiagramm zwischen Teammitglied und KI mit den Schritten '
    "Teammeeting zusammenfassen,\n"
    '     Aufgabenliste erstellen und Dokumente übersetzen" />'
)


def test_an_attribute_value_wrapped_inside_a_tag_is_protected():
    covered = [
        WRAPPED_IMG[start:end] for start, end in mask_protected_regions(WRAPPED_IMG)
    ]
    assert 'src="assets/chapter/10/chapter-10-0.png"' in covered
    assert any(
        text.startswith('alt="Sequenzdiagramm') and text.endswith('übersetzen"')
        for text in covered
    )


def test_fix_german_quotes_leaves_a_wrapped_attribute_alone():
    stats = make_stats()
    warnings: list[str] = []
    assert process_block(WRAPPED_IMG, 1, stats, warnings) == WRAPPED_IMG
    assert stats["straight_double"] == 0
    assert warnings == []


def test_quotes_in_the_text_after_a_wrapped_tag_are_still_converted():
    block = '<img alt="Ein Bild,\n  zweite Zeile" /> zeigt "Text".'
    stats = make_stats()
    assert process_block(block, 1, stats, []) == (
        '<img alt="Ein Bild,\n  zweite Zeile" /> zeigt „Text“.'
    )
    assert stats["straight_double"] == 1


def test_outside_a_tag_a_value_with_a_line_break_stays_unprotected():
    assert mask_protected_regions('href="a\nb"') == []
