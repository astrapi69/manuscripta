"""What three commands tell the person at the terminal.

``manuscripta-tag`` asks again after an answer it cannot use,
``manuscripta-export-comic`` reports what it wrote, and both it and
``normalize-toc`` describe their options under ``--help``. The texts are
English, as the code and the docs are, whatever language a book is in; they
were German up to 0.14.0.

The questions and the reports are compared with a literal, as the person
reads them. The wording under ``--help`` is not pinned (docs/TESTING.md
§14.8.1 leaves it free): those tests hold only that the German sentences of
0.14.0 are gone.
"""

import pytest

pytestmark = pytest.mark.unit

import subprocess
from pathlib import Path

import manuscripta.export.comic as comic
import manuscripta.markdown.normalize_toc as normalize_toc
import manuscripta.project.tag_message as tag_message

CHOICES = ["Alpha", "Beta", "Gamma"]

# What ``manuscripta-export-comic --help`` said up to 0.14.0
COMIC_HELP_ONCE = [
    "Comic HTML-Kapitel kombinieren und optional als PDF exportieren",
    "Pfad zum Kapitelverzeichnis",
    "Ziel-HTML-Datei",
    "Ziel-PDF-Datei (wenn --pdf verwendet wird)",
    "Pfad zur CSS-Datei",
    "Titel der Seite",
    "Sprache der Seite (lang-Attribut)",
    "Auch ein PDF mit Pandoc erzeugen",
]

# What ``normalize-toc --help`` said up to 0.14.0
TOC_HELP_ONCE = [
    "Pfad zur TOC-Datei",
    "Links zu reinen Ankern machen ODER nur Dateiendungen ersetzen",
    "Ziel-Endung, wenn mode=replace-ext",
]


@pytest.fixture
def typed(monkeypatch):
    """Answers typed at the plain prompt, the one used without questionary."""
    monkeypatch.setattr(tag_message, "questionary", None)

    def answers(*lines: str) -> None:
        replies = iter(lines)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))

    return answers


def help_text(run, monkeypatch, capsys) -> str:
    """What ``--help`` prints on a terminal wide enough to break no sentence."""
    monkeypatch.setenv("COLUMNS", "200")
    with pytest.raises(SystemExit) as stop:
        run()
    assert stop.value.code == 0
    printed = capsys.readouterr().out
    assert printed.startswith("usage: ")
    return printed


def comic_export(tmp_path: Path, *more: str) -> int:
    """The comic export of one chapter into ``tmp_path / "book.html"``."""
    chapters = tmp_path / "chapters"
    chapters.mkdir()
    (chapters / "01.html").write_bytes(b"<body>A</body>")
    return comic.main(
        [
            "--chapter-dir",
            str(chapters),
            "--output-html",
            str(tmp_path / "book.html"),
            "--output-pdf",
            str(tmp_path / "book.pdf"),
            *more,
        ]
    )


# manuscripta-tag: the questions asked again


def test_confirm_asks_again_after_an_answer_that_is_neither_yes_nor_no(typed, capsys):
    typed("maybe", "y")
    assert tag_message.ask_confirm("Continue?") is True
    assert capsys.readouterr().out == (
        "  Please answer y or n (accepted: ('y', 'yes', 'j', 'ja', 'true', '1',"
        " 'n', 'no', 'nein', 'false', '0')).\n"
    )


def test_choice_asks_again_after_a_number_out_of_range_and_after_another_text(
    typed, capsys
):
    typed("5", "delta", "2")
    assert tag_message.ask_choice("Pick:", CHOICES) == "Beta"
    assert capsys.readouterr().out == (
        "\nPick:\n  1. Alpha\n  2. Beta\n  3. Gamma\n"
        "  The number must be between 1 and 3.\n"
        "  Invalid input. Enter a number (1-3) or the exact text.\n"
    )


def test_number_asks_again_below_the_minimum_and_after_a_text(typed, capsys):
    typed("0", "many", "2")
    assert tag_message.ask_int("Count:", default=3, minimum=1) == 2
    assert capsys.readouterr().out.splitlines() == [
        "  The value must be at least 1.",
        "  Invalid input: 'many' is not a number.",
    ]


# manuscripta-export-comic and normalize-toc: no German under --help


@pytest.mark.parametrize("german", COMIC_HELP_ONCE)
def test_comic_export_help_holds_none_of_its_german_sentences(
    german, monkeypatch, capsys
):
    printed = help_text(lambda: comic.main(["--help"]), monkeypatch, capsys)
    assert german not in printed


@pytest.mark.parametrize("german", TOC_HELP_ONCE)
def test_normalize_toc_help_holds_none_of_its_german_sentences(
    german, monkeypatch, capsys
):
    monkeypatch.setattr("sys.argv", ["normalize-toc", "--help"])
    assert german not in help_text(normalize_toc.main, monkeypatch, capsys)


# manuscripta-export-comic: what it reports


def test_comic_export_reports_the_html_file(tmp_path, capsys):
    assert comic_export(tmp_path) == 0
    assert capsys.readouterr().out == (
        f"✅ HTML combined into: {tmp_path / 'book.html'}\n"
    )


def test_comic_export_reports_the_pdf_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(comic.subprocess, "run", lambda command, check: None)
    assert comic_export(tmp_path, "--pdf") == 0
    assert capsys.readouterr().out == (
        f"✅ HTML combined into: {tmp_path / 'book.html'}\n"
        f"✅ PDF created: {tmp_path / 'book.pdf'}\n"
    )


def test_comic_export_reports_a_pdf_export_that_failed(tmp_path, monkeypatch, capsys):
    def fails(command, check):
        raise subprocess.CalledProcessError(1, "pandoc")

    monkeypatch.setattr(comic.subprocess, "run", fails)
    assert comic_export(tmp_path, "--pdf") == 2
    assert capsys.readouterr().out == (
        f"✅ HTML combined into: {tmp_path / 'book.html'}\n"
        "❌ PDF export failed: Command 'pandoc' returned non-zero exit"
        " status 1.\n"
    )
