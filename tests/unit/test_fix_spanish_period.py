import pytest

pytestmark = pytest.mark.unit

import sys

from manuscripta.markdown import german_quotes
from manuscripta.markdown.german_quotes import (
    GERMAN,
    SPANISH,
    make_stats,
    print_stats,
    process_block,
)

# The RAE (Ortografía 2010, 3.4.8) places the sentence period after the
# closing guillemet, also when the quotation is a whole sentence; question
# and exclamation marks stay inside (issue #47).
PERIOD_CASES = [
    pytest.param(
        '"Voy a tomarme tiempo."', "«Voy a tomarme tiempo».", 1, id="straight-pair"
    ),
    pytest.param("«Voy a tomarme tiempo.»", "«Voy a tomarme tiempo».", 1, id="typo"),
    pytest.param(
        "> _«El tiempo nunca se puede recuperar.»_",
        "> _«El tiempo nunca se puede recuperar»._",
        1,
        id="closing-emphasis-stays-before-the-period",
    ),
    pytest.param(
        "Dijo: **«Basta.»** Y se fue.",
        "Dijo: **«Basta»**. Y se fue.",
        1,
        id="closing-strong-emphasis",
    ),
    pytest.param(
        "Dijo «basta.» y se fue.",
        "Dijo «basta.» y se fue.",
        0,
        id="sentence-goes-on-in-lowercase",
    ),
    pytest.param("«¿Cómo sobreviven?»", "«¿Cómo sobreviven?»", 0, id="question"),
    pytest.param("«¡Basta!»", "«¡Basta!»", 0, id="exclamation"),
    pytest.param("«No sé...»", "«No sé...»", 0, id="ellipsis-stays"),
    pytest.param("Ya «está».", "Ya «está».", 0, id="already-outside"),
    pytest.param(
        "«Uno.» Y «dos.»\n«tres.»",
        "«Uno». Y «dos».\n«tres».",
        3,
        id="several-and-at-a-line-break",
    ),
    pytest.param("`«a.»` y texto", "`«a.»` y texto", 0, id="inline-code"),
    pytest.param("### .» Título", "### .» Título", 0, id="lone-guillemet"),
]


@pytest.mark.parametrize("text, expected, moved", PERIOD_CASES)
def test_spanish_puts_the_period_after_the_closing_guillemet(text, expected, moved):
    stats = make_stats()
    assert process_block(text, 1, stats, [], SPANISH) == expected
    assert stats["period_after_guillemet"] == moved


def test_german_keeps_the_period_inside():
    stats = make_stats()
    assert process_block('"Ein Satz."', 1, stats, [], GERMAN) == "„Ein Satz.“"
    assert stats["period_after_guillemet"] == 0


def test_summary_of_the_spanish_run_names_the_moved_periods(capsys):
    stats = make_stats()
    stats["period_after_guillemet"] = 2
    print_stats(stats, SPANISH)
    out = capsys.readouterr().out
    assert "Period after »:" in out and "2 correction(s)" in out
    print_stats(make_stats(), GERMAN)
    assert "Period after" not in capsys.readouterr().out


def test_period_inside_option_keeps_a_house_style(tmp_path, monkeypatch, capsys):
    book = tmp_path / "cap.md"
    book.write_text("«Voy a tomarme tiempo.»\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv", ["fix-spanish-quotes", str(book), "--period-inside", "--no-backup"]
    )
    german_quotes.main_spanish()
    assert book.read_text(encoding="utf-8") == "«Voy a tomarme tiempo.»\n"


def test_by_default_the_command_moves_the_period(tmp_path, monkeypatch):
    book = tmp_path / "cap.md"
    book.write_text("«Voy a tomarme tiempo.»\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["fix-spanish-quotes", str(book), "--no-backup"])
    german_quotes.main_spanish()
    assert book.read_text(encoding="utf-8") == "«Voy a tomarme tiempo».\n"


def test_the_option_exists_only_where_the_period_moves(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["fix-german-quotes", "x.md", "--period-inside"])
    with pytest.raises(SystemExit):
        german_quotes.parse_args(GERMAN)
