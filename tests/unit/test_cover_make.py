import pytest

pytestmark = pytest.mark.unit

import itertools
import tomllib
from pathlib import Path

import fitz
from PIL import Image, ImageFont

from manuscripta.cover import hardcover_size, make
from manuscripta.cover.make import (
    DEFAULT_LOOK,
    Sources,
    balanced_lines,
    find_font,
    make_ebook_cover,
    make_hardcover_cover,
    make_paperback_cover,
    plain_paragraphs,
    read_book,
    read_look,
    wrap_lines,
)

METADATA = """\
title: "Mutation Testing in Practice"
subtitle: "Measuring Test Quality with Java and PIT"
author: "A. Author"
"""


class CharDraw:
    """A draw whose text is as wide as it has characters."""

    def textlength(self, text, font=None):
        return len(text)


@pytest.fixture
def fonts(monkeypatch):
    """Pillow's own font in place of Inter Display; records what was asked."""
    asked: list[str] = []

    def fake_find_font(file_name, size):
        asked.append(file_name)
        return ImageFont.load_default(size)

    monkeypatch.setattr(make, "find_font", fake_find_font)
    return asked


@pytest.fixture
def book(tmp_path) -> Sources:
    """The files of a book: metadata, back text, author text, a background."""
    config = tmp_path / "config"
    config.mkdir()
    (config / "metadata.yaml").write_text(METADATA, encoding="utf-8")
    (config / "back.md").write_text(
        "**Green isn't tested.**\n\nCoverage shows what ran.\n\nThe last word.",
        encoding="utf-8",
    )
    (config / "author.md").write_text("A. Author writes code.", encoding="utf-8")
    return Sources(
        metadata=config / "metadata.yaml",
        back_text=config / "back.md",
        author_text=config / "author.md",
        author_photo=tmp_path / "author.jpeg",
    )


@pytest.fixture
def background(tmp_path) -> Path:
    path = tmp_path / "cover.png"
    Image.new("RGB", (800, 1280), (40, 120, 90)).save(path)
    return path


# ---- The look -----------------------------------------------------------------


def test_the_look_without_cover_look_is_manuscriptas():
    assert read_look({}, "metadata.yaml") == DEFAULT_LOOK
    assert DEFAULT_LOOK.claim == ""
    assert DEFAULT_LOOK.accent_colour == (255, 92, 205)
    assert DEFAULT_LOOK.font_bold == "InterDisplay-Bold.otf"


def test_cover_look_sets_what_it_names_and_keeps_the_rest():
    look = read_look(
        {
            "cover_look": {
                "claim": "Green isn't tested.",
                "accent_colour": "#00FF80",
                "font_regular": "Gelasio-Regular.ttf",
            }
        },
        "metadata.yaml",
    )
    assert look.claim == "Green isn't tested."
    assert look.accent_colour == (0, 255, 128)
    assert look.font_regular == "Gelasio-Regular.ttf"
    assert look.title_colour == DEFAULT_LOOK.title_colour
    assert look.font_bold == DEFAULT_LOOK.font_bold


def test_an_unknown_key_in_cover_look_stops_and_names_it():
    with pytest.raises(SystemExit, match="accent_color") as stop:
        read_look({"cover_look": {"accent_color": "#ffffff"}}, "metadata.yaml")
    assert "accent_colour" in str(stop.value.code)  # the keys it knows


def test_a_colour_that_is_not_hex_stops():
    with pytest.raises(SystemExit, match="#rrggbb"):
        read_look({"cover_look": {"shade_colour": "black"}}, "metadata.yaml")


def test_cover_look_that_is_no_mapping_stops():
    with pytest.raises(SystemExit, match="cover_look"):
        read_look({"cover_look": "pink"}, "metadata.yaml")


def test_read_book_joins_several_authors_and_reads_the_look(tmp_path):
    path = tmp_path / "metadata.yaml"
    path.write_text(
        'title: T\nsubtitle: S\nauthor: [A, B]\ncover_look:\n  claim: "C"\n',
        encoding="utf-8",
    )
    book = read_book(path)
    assert (book.title, book.subtitle, book.author) == ("T", "S", "A, B")
    assert book.look.claim == "C"


def test_read_book_of_an_empty_file_has_empty_fields(tmp_path):
    path = tmp_path / "metadata.yaml"
    path.write_text("", encoding="utf-8")
    book = read_book(path)
    assert (book.title, book.subtitle, book.author) == ("", "", "")
    assert book.look == DEFAULT_LOOK


def test_read_book_without_metadata_stops(tmp_path):
    with pytest.raises(SystemExit, match="no metadata at"):
        read_book(tmp_path / "metadata.yaml")


# ---- Text ---------------------------------------------------------------------


def test_wrap_lines_fills_each_line_as_far_as_it_goes():
    lines = wrap_lines(CharDraw(), "Mutation Testing in der Praxis", None, 20)
    assert lines == ["Mutation Testing in", "der Praxis"]


def test_wrap_lines_keeps_a_word_longer_than_the_line():
    assert wrap_lines(CharDraw(), "Mutationstestwerkzeug", None, 5) == [
        "Mutationstestwerkzeug"
    ]


def test_balanced_lines_keep_the_count_and_shorten_the_longest():
    lines = balanced_lines(CharDraw(), "Mutation Testing in der Praxis", None, 20)
    assert lines == ["Mutation Testing", "in der Praxis"]


def test_balanced_lines_leave_one_line_alone():
    assert balanced_lines(CharDraw(), "Mutation Testing", None, 20) == [
        "Mutation Testing"
    ]


def test_plain_paragraphs_drop_markdown_and_see_bold_paragraphs(tmp_path):
    path = tmp_path / "back.md"
    path.write_text(
        "**All bold.**\n\nSome *emphasis* and `code`\nover two lines.\n\n\n",
        encoding="utf-8",
    )
    assert plain_paragraphs(path) == [
        ("All bold.", True),
        ("Some emphasis and code over two lines.", False),
    ]


# ---- Fonts --------------------------------------------------------------------


def test_find_font_takes_the_first_folder_that_has_it(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second" / "inter"
    first.mkdir()
    second.mkdir(parents=True)
    (second / "InterDisplay-Bold.otf").write_bytes(b"")
    monkeypatch.setattr(make, "FONT_FOLDERS", [str(first), str(tmp_path / "second")])
    opened = []
    monkeypatch.setattr(
        make.ImageFont, "truetype", lambda path, size: opened.append((path, size))
    )

    find_font("InterDisplay-Bold.otf", 40)

    assert opened == [(str(second / "InterDisplay-Bold.otf"), 40)]


def test_find_font_stops_when_no_folder_has_it(tmp_path, monkeypatch):
    monkeypatch.setattr(make, "FONT_FOLDERS", [str(tmp_path)])
    with pytest.raises(SystemExit, match="font not found: InterDisplay-Bold.otf"):
        find_font("InterDisplay-Bold.otf", 40)


# ---- The covers ---------------------------------------------------------------


def test_the_ebook_cover_is_the_size_kdp_recommends(tmp_path, fonts, book, background):
    output = tmp_path / "cover.jpg"

    report = make_ebook_cover(background, output, book)

    assert report == f"{output}: 1600 x 2560 px"
    with Image.open(output) as image:
        assert (image.format, image.mode, image.size) == ("JPEG", "RGB", (1600, 2560))
        assert tuple(round(d) for d in image.info["dpi"]) == (300, 300)


def test_a_claim_is_set_in_the_medium_font(tmp_path, fonts, book, background):
    make_ebook_cover(background, tmp_path / "plain.jpg", book)
    assert DEFAULT_LOOK.font_medium not in fonts

    book.metadata.write_text(
        METADATA + 'cover_look:\n  claim: "Green isn\'t tested."\n', encoding="utf-8"
    )
    make_ebook_cover(background, tmp_path / "claim.jpg", book)
    assert DEFAULT_LOOK.font_medium in fonts


def test_the_paperback_cover_for_252_pages(tmp_path, fonts, book, background):
    output = tmp_path / "cover-paperback.pdf"

    report = make_paperback_cover(252, background, output, book)

    # 2 x 6 in trim + 252 x 0.002252 in spine + 2 x 0.125 in bleed, at 300 dpi
    assert report == (
        f"{output}: 3845 x 2775 px, 12.8167 x 9.2500 in, "
        "spine 0.5675 in, edge 0.1250 in"
    )
    with fitz.open(output) as pdf:
        assert pdf.page_count == 1
        assert pdf[0].rect.width == pytest.approx(922.8)
        assert pdf[0].rect.height == pytest.approx(666.0)


def test_the_hardcover_cover_at_the_size_kdp_named(tmp_path, fonts, book, background):
    Image.new("RGB", (300, 400), (200, 180, 160)).save(book.author_photo)
    output = tmp_path / "cover-hardcover.pdf"

    report = make_hardcover_cover("14.336x10.417", background, output, book)

    assert report == (
        f"{output}: 4301 x 3125 px, 14.3367 x 10.4167 in, "
        "spine 0.9190 in, edge 0.7085 in"
    )
    with fitz.open(output) as pdf:
        assert pdf[0].rect.width == pytest.approx(1032.24)
        assert pdf[0].rect.height == pytest.approx(750.0)


def test_a_long_title_and_its_spine_line_shrink_until_they_fit(
    tmp_path, monkeypatch, book, background
):
    sizes: dict[str, list[int]] = {}

    def recording_find_font(file_name, size):
        sizes.setdefault(file_name, []).append(size)
        return ImageFont.load_default(size)

    monkeypatch.setattr(make, "find_font", recording_find_font)
    # Four words, each wider than a line: few ways to break, many lines.
    title = (
        "Mutationstestwerkzeugvergleich Fehlerinjektionsanalyseverfahren "
        "Testqualitätsmessungsgrundlagen Softwarezuverlässigkeitsnachweis"
    )
    book.metadata.write_text(f'title: "{title}"\nauthor: A. Author\n', encoding="utf-8")

    make_paperback_cover(252, background, tmp_path / "out.pdf", book)

    # The title steps down by 4 while it takes more than three lines, the
    # spine line by 2 while it runs into the top or the bottom edge.
    steps = itertools.pairwise
    assert any(a - b == 4 for a, b in steps(sizes[DEFAULT_LOOK.font_bold]))
    assert any(a - b == 2 for a, b in steps(sizes[DEFAULT_LOOK.font_semibold]))


@pytest.mark.parametrize("size", ["14.336 by 10.417", "14.336x", "x10.417"])
def test_a_hardcover_size_that_is_not_width_x_height_stops(tmp_path, size, book):
    with pytest.raises(SystemExit, match="WIDTHxHEIGHT"):
        make_hardcover_cover(size, tmp_path / "bg.png", tmp_path / "out.pdf", book)


def test_a_hardcover_size_too_small_for_6_x_9_stops(tmp_path, book):
    with pytest.raises(SystemExit, match="no hardcover cover for a 6 x 9 inch book"):
        make_hardcover_cover("12x9", tmp_path / "bg.png", tmp_path / "out.pdf", book)


def test_a_back_text_too_long_for_the_back_stops(tmp_path, fonts, book, background):
    book.back_text.write_text("word " * 4000, encoding="utf-8")
    with pytest.raises(SystemExit, match="does not fit above the author"):
        make_paperback_cover(252, background, tmp_path / "out.pdf", book)


# ---- The command --------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["bg.png", "cover.jpg"], ("ebook", "bg.png", "cover.jpg")),
        (["--wrap", "252", "bg.png", "p.pdf"], ("paperback", 252, "bg.png", "p.pdf")),
        (
            ["--hardcover", "14.336x10.417", "bg.png", "h.pdf"],
            ("hardcover", "14.336x10.417", "bg.png", "h.pdf"),
        ),
    ],
)
def test_main_runs_the_cover_it_is_asked_for(argv, expected, monkeypatch, capsys):
    calls = []

    def recorder(kind):
        def run(*args):
            calls.append((kind, *(str(a) if isinstance(a, Path) else a for a in args)))
            return "report"

        return run

    monkeypatch.setattr(make, "make_ebook_cover", recorder("ebook"))
    monkeypatch.setattr(make, "make_paperback_cover", recorder("paperback"))
    monkeypatch.setattr(make, "make_hardcover_cover", recorder("hardcover"))

    assert make.main(argv) == 0

    assert [call[: len(expected)] for call in calls] == [expected]
    assert capsys.readouterr().out == "report\n"


@pytest.mark.parametrize(
    ("script", "function"),
    [
        ("manuscripta-cover", make.main),
        ("manuscripta-hardcover-size", hardcover_size.main),
    ],
)
def test_the_console_scripts_point_at_the_commands(script, function):
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts[script] == f"{function.__module__}:{function.__name__}"


def test_main_takes_either_wrap_or_hardcover(capsys):
    with pytest.raises(SystemExit) as stop:
        make.main(["--wrap", "252", "--hardcover", "14x10", "bg.png", "out.pdf"])
    assert stop.value.code == 2
    assert "not allowed with" in capsys.readouterr().err
