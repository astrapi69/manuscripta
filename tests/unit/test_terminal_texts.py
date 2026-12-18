"""What three commands tell the person at the terminal, word for word.

``manuscripta-tag`` asks again after an answer it cannot use,
``manuscripta-export-comic`` reports what it wrote, and both it and
``normalize-toc`` describe their options under ``--help``. Each test reads the
text as the person does and compares it with a literal.
"""

import pytest

pytestmark = pytest.mark.unit

import subprocess
from pathlib import Path

import manuscripta.export.comic as comic
import manuscripta.markdown.normalize_toc as normalize_toc
import manuscripta.project.tag_message as tag_message

CHOICES = ["Alpha", "Beta", "Gamma"]

# Each sentence stands in what ``manuscripta-export-comic --help`` prints
COMIC_HELP = [
    "📚 Comic HTML-Kapitel kombinieren und optional als PDF exportieren",
    "Pfad zum Kapitelverzeichnis",
    "Ziel-HTML-Datei",
    "Ziel-PDF-Datei (wenn --pdf verwendet wird)",
    "Pfad zur CSS-Datei",
    "Titel der Seite",
    "Sprache der Seite (lang-Attribut)",
    "Auch ein PDF mit Pandoc erzeugen",
]

# Each sentence stands in what ``normalize-toc --help`` prints
TOC_HELP = [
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
    return capsys.readouterr().out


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
        "  Bitte y/n eingeben (erkannt: ('y', 'yes', 'j', 'ja', 'true', '1',"
        " 'n', 'no', 'nein', 'false', '0')).\n"
    )


def test_choice_asks_again_after_a_number_out_of_range_and_after_another_text(
    typed, capsys
):
    typed("5", "delta", "2")
    assert tag_message.ask_choice("Pick:", CHOICES) == "Beta"
    assert capsys.readouterr().out == (
        "\nPick:\n  1. Alpha\n  2. Beta\n  3. Gamma\n"
        "  Nummer muss zwischen 1 und 3 liegen.\n"
        "  Ungueltige Eingabe. Bitte Zahl (1-3) oder exakten Text eingeben.\n"
    )


def test_number_asks_again_below_the_minimum_and_after_a_text(typed, capsys):
    typed("0", "many", "2")
    assert tag_message.ask_int("Count:", default=3, minimum=1) == 2
    assert capsys.readouterr().out == (
        "  Wert muss mindestens 1 sein.\n"
        "  Ungueltige Eingabe: 'many' ist keine Zahl.\n"
    )


# manuscripta-export-comic and normalize-toc: the options under --help


@pytest.mark.parametrize("sentence", COMIC_HELP)
def test_comic_export_describes_itself_and_its_options(sentence, monkeypatch, capsys):
    assert sentence in help_text(lambda: comic.main(["--help"]), monkeypatch, capsys)


@pytest.mark.parametrize("sentence", TOC_HELP)
def test_normalize_toc_describes_its_options(sentence, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["normalize-toc", "--help"])
    assert sentence in help_text(normalize_toc.main, monkeypatch, capsys)


# manuscripta-export-comic: what it reports


def test_comic_export_reports_the_html_file(tmp_path, capsys):
    assert comic_export(tmp_path) == 0
    assert capsys.readouterr().out == (
        f"✅ HTML kombiniert in: {tmp_path / 'book.html'}\n"
    )


def test_comic_export_reports_the_pdf_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(comic.subprocess, "run", lambda command, check: None)
    assert comic_export(tmp_path, "--pdf") == 0
    assert capsys.readouterr().out == (
        f"✅ HTML kombiniert in: {tmp_path / 'book.html'}\n"
        f"✅ PDF erfolgreich erstellt: {tmp_path / 'book.pdf'}\n"
    )


def test_comic_export_reports_a_pdf_export_that_failed(tmp_path, monkeypatch, capsys):
    def fails(command, check):
        raise subprocess.CalledProcessError(1, "pandoc")

    monkeypatch.setattr(comic.subprocess, "run", fails)
    assert comic_export(tmp_path, "--pdf") == 2
    assert capsys.readouterr().out == (
        f"✅ HTML kombiniert in: {tmp_path / 'book.html'}\n"
        "❌ Fehler beim PDF-Export: Command 'pandoc' returned non-zero exit"
        " status 1.\n"
    )
