"""manuscripta-kdp-description: a book description against what KDP takes.

Every test runs the command through ``main`` on a file under ``tmp_path``
and reads the report, the exit status and the file. The expected lines and
file contents are written out here, none is computed by the module.
"""

import pytest

pytestmark = pytest.mark.unit

import locale
import os
import re
import tomllib
from contextlib import contextmanager
from pathlib import Path

from manuscripta.data.emoji_map import EMOJI_MAP
from manuscripta.project import kdp_description
from manuscripta.project.kdp_description import main

FITS = "<h4>Title</h4>\n<p>Text with <b>bold</b> and <i>italic</i>.</p>\n"

ROCKET = "\U0001f680"  # the bundled map writes an arrow for it
UNICORN = "\U0001f984"  # the bundled map does not know it
ARROW = "\u2192"


def description(tmp_path: Path, text: str) -> Path:
    file = tmp_path / "book-description.html"
    file.write_text(text, encoding="utf-8")
    return file


def check(tmp_path: Path, capsys, text: str, *options: str) -> tuple[int, list[str]]:
    """Exit status and the lines of the report for a description."""
    file = description(tmp_path, text)
    status = main([*options, str(file)])
    assert file.read_text(encoding="utf-8") == text, "a check must not write"
    return status, capsys.readouterr().out.splitlines()


def fix(tmp_path: Path, capsys, text: str) -> tuple[int, str, list[str]]:
    """Exit status, the file afterwards and the lines of the report."""
    file = description(tmp_path, text)
    status = main(["--fix", str(file)])
    return (
        status,
        file.read_text(encoding="utf-8"),
        capsys.readouterr().out.splitlines(),
    )


@contextmanager
def c_locale(monkeypatch):
    """The C locale for the block: its codec is ASCII, so a file read or
    written with the locale default instead of UTF-8 cannot carry an
    umlaut."""
    saved = locale.setlocale(locale.LC_ALL)
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    locale.setlocale(locale.LC_ALL, "C")
    try:
        yield
    finally:
        locale.setlocale(locale.LC_ALL, saved)


# --- A description inside the rules -----------------------------------------


def test_a_description_inside_the_rules_passes(tmp_path, capsys):
    status, report = check(tmp_path, capsys, FITS)

    assert status == 0
    assert report == ["description checked: 63 characters, limit 4000, rules broken: 0"]


def test_the_check_is_what_the_command_does_without_an_option(tmp_path, capsys):
    file = description(tmp_path, "<h1>Title</h1>\n")

    assert main([str(file)]) == main(["--check", str(file)]) == 1
    assert file.read_text(encoding="utf-8") == "<h1>Title</h1>\n"


def test_the_default_file_is_the_description_of_the_project(
    tmp_path, capsys, monkeypatch
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "book-description.html").write_text(FITS, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert main([]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "description checked: 63 characters, limit 4000, rules broken: 0"
    ]


# --- Tags -------------------------------------------------------------------


@pytest.mark.parametrize(
    "tag",
    ["br", "p", "b", "em", "i", "u", "h4", "h5", "h6", "ol", "ul", "li"],
)
def test_a_tag_kdp_takes_passes(tmp_path, capsys, tag):
    status, report = check(tmp_path, capsys, f"Some <{tag}>text</{tag}> here.\n")

    assert status == 0
    assert report[-1].endswith("rules broken: 0")


@pytest.mark.parametrize(
    "tag",
    ["h1", "h2", "h3", "strong", "blockquote", "a", "div", "span", "table", "script"],
)
def test_a_tag_kdp_does_not_take_is_reported_with_its_line(tmp_path, capsys, tag):
    status, report = check(
        tmp_path, capsys, f"<p>Fine.</p>\n<{tag}>text</{tag}>\n<p>Fine.</p>\n"
    )

    assert status == 1
    assert report == [
        f"tags KDP does not take: {tag} (line 2)",
        f"description checked: {len(tag) * 2 + 36} characters, limit 4000, rules broken: 1",
    ]


@pytest.mark.parametrize(
    "written",
    ["<hr>", "<hr/>", "<hr />", "<img src='a.png'>"],
    ids=["hr", "hr-closed", "hr-closed-with-space", "img"],
)
def test_a_tag_without_an_end_is_reported_too(tmp_path, capsys, written):
    status, report = check(tmp_path, capsys, f"<p>One.</p>\n{written}\n")

    assert status == 1
    assert report[0].startswith("tags KDP does not take: ")
    assert "(line 2)" in report[0]


def test_every_line_of_a_tag_is_named_and_the_tags_are_sorted(tmp_path, capsys):
    status, report = check(
        tmp_path,
        capsys,
        "<h2>One</h2>\n<p><strong>Two</strong></p>\n<h2>Three</h2>\n<h1>Four</h1>\n",
    )

    assert status == 1
    assert report[0] == (
        "tags KDP does not take: h1 (line 4), h2 (lines 1, 3), strong (line 2)"
    )


def test_a_tag_spread_over_lines_is_reported_where_it_starts(tmp_path, capsys):
    status, report = check(tmp_path, capsys, "<p>One.</p>\n<h1\n>Two</h1\n>\n")

    assert status == 1
    assert report[0] == "tags KDP does not take: h1 (lines 2, 3)"


@pytest.mark.parametrize(
    "written",
    ["<br>", "<br/>", "<br />", "<BR>", "<P>Text</P>", "<B>Text</B>"],
    ids=["br", "br-closed", "br-closed-with-space", "br-upper", "p-upper", "b-upper"],
)
def test_the_spelling_of_a_tag_kdp_takes_does_not_matter(tmp_path, capsys, written):
    status, _ = check(tmp_path, capsys, f"One{written}Two\n")

    assert status == 0


@pytest.mark.parametrize(
    ("written", "name"),
    [
        ("<!-- a note -->", "comment"),
        ("<!--\nover\nlines\n-->", "comment"),
        ("<!DOCTYPE html>", "declaration"),
        ("<?xml version='1.0'?>", "declaration"),
    ],
    ids=["comment", "comment-over-lines", "doctype", "processing-instruction"],
)
def test_a_comment_and_a_declaration_are_reported(tmp_path, capsys, written, name):
    status, report = check(tmp_path, capsys, f"<p>One.</p>\n{written}\n<p>Two.</p>\n")

    assert status == 1
    assert report[0] == f"tags KDP does not take: {name} (line 2)"


# --- Attributes -------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "tag"),
    [
        ('<p class="lead">Text</p>', "p"),
        ("<p style='color:red'>Text</p>", "p"),
        ("<b id=x>Text</b>", "b"),
        ("<li hidden>Text</li>", "li"),
        ('<p\n  class="lead">Text</p>', "p"),
        # only white space and the slash of <br/> are no attribute; a name is
        # one whatever its letters
        ("<b X>Text</b>", "b"),
    ],
    ids=[
        "double-quotes",
        "single-quotes",
        "no-quotes",
        "no-value",
        "next-line",
        "one-capital-letter",
    ],
)
def test_an_attribute_is_reported_with_its_tag(tmp_path, capsys, written, tag):
    status, report = check(tmp_path, capsys, f"<p>One.</p>\n{written}\n")

    assert status == 1
    assert report[0] == f"attributes: {tag} (line 2)"
    assert report[-1].endswith("rules broken: 1")


def test_an_attribute_of_a_tag_kdp_does_not_take_breaks_both_rules(tmp_path, capsys):
    status, report = check(
        tmp_path, capsys, '<p>See <a href="https://example.org">the page</a>.</p>\n'
    )

    assert status == 1
    assert report[:2] == [
        "tags KDP does not take: a (line 1)",
        "attributes: a (line 1)",
    ]
    assert report[-1].endswith("rules broken: 2")


def test_a_closing_bracket_inside_a_quoted_value_does_not_end_the_tag(tmp_path, capsys):
    status, report = check(tmp_path, capsys, '<p title="a > b">Text</p>\n')

    assert status == 1
    assert report == [
        "attributes: p (line 1)",
        "description checked: 26 characters, limit 4000, rules broken: 1",
    ]


# --- Angle brackets ---------------------------------------------------------


@pytest.mark.parametrize(
    "written",
    ["<>", "< >", "<><>", "<<", ">>", "< text", "1 < 2", "<3", "<p"],
    ids=[
        "empty",
        "empty-with-space",
        "empty-twice",
        "two-opening",
        "two-closing",
        "opening-before-a-space",
        "less-than",
        "before-a-digit",
        "tag-that-never-closes",
    ],
)
def test_an_angle_bracket_that_opens_no_tag_is_reported(tmp_path, capsys, written):
    status, report = check(tmp_path, capsys, f"<p>One.</p>\nSome {written}\n")

    assert status == 1
    assert report[0] == "angle brackets that open no tag: line 2"
    assert report[-1].endswith("rules broken: 1")


@pytest.mark.parametrize(
    "written",
    ["2 > 1", "a -> b", "1 &lt; 2", "&lt;&lt; and &gt;&gt;"],
    ids=["greater-than", "arrow", "written-as-reference", "doubled-as-references"],
)
def test_a_single_closing_bracket_and_a_reference_pass(tmp_path, capsys, written):
    status, _ = check(tmp_path, capsys, f"<p>Some {written}</p>\n")

    assert status == 0


def test_the_lines_of_several_brackets_are_named_once_each(tmp_path, capsys):
    status, report = check(tmp_path, capsys, "a <> b <>\nfine\nc << d\n")

    assert status == 1
    assert report[0] == "angle brackets that open no tag: lines 1, 3"


# --- Emojis -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "named"),
    [
        ("\U0001f4d6", "U+1F4D6 OPEN BOOK"),
        ("\U0001f602", "U+1F602 FACE WITH TEARS OF JOY"),
        ("\u2705", "U+2705 WHITE HEAVY CHECK MARK"),
        ("\u2b50", "U+2B50 WHITE MEDIUM STAR"),
        ("\u231a", "U+231A WATCH"),
        ("\u26a1", "U+26A1 HIGH VOLTAGE SIGN"),
        ("\u00a9\ufe0f", "U+FE0F VARIATION SELECTOR-16"),
        ("\u2764\ufe0f", "U+FE0F VARIATION SELECTOR-16"),
        ("1\u20e3", "U+20E3 COMBINING ENCLOSING KEYCAP"),
    ],
    ids=[
        "pictograph",
        "face",
        "check-mark-button",
        "star",
        "watch",
        "high-voltage",
        "copyright-shown-as-emoji",
        "heart-shown-as-emoji",
        "keycap",
    ],
)
def test_an_emoji_is_reported_with_its_name(tmp_path, capsys, written, named):
    status, report = check(tmp_path, capsys, f"<p>One.</p>\n<p>Two {written}</p>\n")

    assert status == 1
    assert report[0] == f"emojis: {named} (line 2)"
    assert report[-1].endswith("rules broken: 1")


@pytest.mark.parametrize(
    "written",
    ["\u2713", "\u2605", "\u27a4", "\u2192", "\u00a9", "\u2022", "\u00e4\u00df\u00e9"],
    ids=[
        "check-mark",
        "black-star",
        "arrowhead",
        "arrow",
        "copyright",
        "bullet",
        "letters",
    ],
)
def test_a_symbol_that_is_no_emoji_passes(tmp_path, capsys, written):
    status, _ = check(tmp_path, capsys, f"<p>Two {written}</p>\n")

    assert status == 0


def test_no_character_the_bundled_map_writes_is_an_emoji(tmp_path, capsys):
    """Else the conversion would write what the check then reports."""
    written = " ".join(sorted(set(EMOJI_MAP.values())))
    status, report = check(tmp_path, capsys, f"{written}\n", "--dashes")

    assert [line for line in report if line.startswith("emojis")] == []
    assert [line for line in report if line.startswith("characters")] == []
    assert [line for line in report if line.startswith("dashes")] == []


# --- Characters that cannot be seen ------------------------------------------


@pytest.mark.parametrize(
    ("written", "named"),
    [
        ("\u200b", "U+200B ZERO WIDTH SPACE"),
        ("\u200d", "U+200D ZERO WIDTH JOINER"),
        ("\u00ad", "U+00AD SOFT HYPHEN"),
        ("\ufeff", "U+FEFF ZERO WIDTH NO-BREAK SPACE"),
        ("\u202e", "U+202E RIGHT-TO-LEFT OVERRIDE"),
        ("\u2060", "U+2060 WORD JOINER"),
        ("\u2028", "U+2028 LINE SEPARATOR"),
        ("\u2029", "U+2029 PARAGRAPH SEPARATOR"),
        ("\u0007", "U+0007 (a control character)"),
        ("\u007f", "U+007F (a control character)"),
        ("\u0085", "U+0085 (a control character)"),
    ],
    ids=[
        "zero-width-space",
        "zero-width-joiner",
        "soft-hyphen",
        "byte-order-mark",
        "right-to-left-override",
        "word-joiner",
        "line-separator",
        "paragraph-separator",
        "bell",
        "delete",
        "next-line",
    ],
)
def test_a_character_that_cannot_be_seen_is_reported(tmp_path, capsys, written, named):
    status, report = check(tmp_path, capsys, f"<p>One.</p>\n<p>Two{written}words</p>\n")

    assert status == 1
    assert report[0] == f"characters that cannot be seen: {named} (line 2)"
    assert report[-1].endswith("rules broken: 1")


def test_a_character_that_cannot_be_seen_inside_a_tag_is_reported(tmp_path, capsys):
    status, report = check(tmp_path, capsys, "<p\u200b>Text</p>\n")

    assert status == 1
    assert "characters that cannot be seen: U+200B ZERO WIDTH SPACE (line 1)" in report


@pytest.mark.parametrize(
    "written",
    ["\t", "\u00a0", "\u202f", "\u2003"],
    ids=["tab", "no-break-space", "narrow-no-break-space", "em-space"],
)
def test_white_space_a_reader_sees_passes(tmp_path, capsys, written):
    status, _ = check(tmp_path, capsys, f"<p>Quoi{written}?</p>\n")

    assert status == 0


# --- Dashes -----------------------------------------------------------------


@pytest.mark.parametrize("written", ["\u2013", "\u2014"], ids=["en-dash", "em-dash"])
def test_a_dash_passes_unless_asked_for(tmp_path, capsys, written):
    status, _ = check(tmp_path, capsys, f"<p>One {written} two.</p>\n")

    assert status == 0


@pytest.mark.parametrize(
    ("written", "named"),
    [("\u2013", "U+2013 EN DASH"), ("\u2014", "U+2014 EM DASH")],
    ids=["en-dash", "em-dash"],
)
def test_a_dash_is_reported_when_asked_for(tmp_path, capsys, written, named):
    status, report = check(
        tmp_path, capsys, f"<p>One.</p>\n<p>One {written} two.</p>\n", "--dashes"
    )

    assert status == 1
    assert report[0] == f"dashes: {named} (line 2)"
    assert report[-1].endswith("rules broken: 1")


def test_a_hyphen_is_no_dash(tmp_path, capsys):
    status, _ = check(tmp_path, capsys, "<p>A well-known one - two.</p>\n", "--dashes")

    assert status == 0


# --- Length -----------------------------------------------------------------


def test_the_limit_itself_passes(tmp_path, capsys):
    status, report = check(tmp_path, capsys, "<p>" + "a" * 3992 + "</p>\n")

    assert status == 0
    assert report == [
        "description checked: 4000 characters, limit 4000, rules broken: 0"
    ]


def test_one_character_over_the_limit_is_reported(tmp_path, capsys):
    status, report = check(tmp_path, capsys, "<p>" + "a" * 3993 + "</p>\n")

    assert status == 1
    assert report == [
        "length: 4001 characters with tags and white space, 1 over the limit of 4000",
        "description checked: 4001 characters, limit 4000, rules broken: 1",
    ]


def test_tags_and_white_space_count(tmp_path, capsys):
    """3,600 letters a reader sees, 5,800 characters in the file."""
    text = "<p><b>" + "a" * 36 + "</b></p>\n\n\n\n\n\n\n\n"
    status, report = check(tmp_path, capsys, text * 100)

    assert status == 1
    assert report[0] == (
        "length: 5800 characters with tags and white space, 1800 over the limit of 4000"
    )


def test_a_character_outside_the_basic_plane_counts_once(tmp_path, capsys):
    status, report = check(tmp_path, capsys, "<p>" + "\U0001d11e" * 3992 + "</p>\n")

    assert status == 0
    assert (
        report[-1]
        == "description checked: 4000 characters, limit 4000, rules broken: 0"
    )


# --- Several rules at once ---------------------------------------------------


def test_the_rules_are_reported_in_one_order_and_counted(tmp_path, capsys):
    text = (
        (
            '<h2 class="t">Title</h2>\n'
            "<p>Book \U0001f4d6 and a\u200bgap.</p>\n"
            "<p>One \u2014 two <> three.</p>\n"
        )
        + "<p>"
        + "a" * 4000
        + "</p>\n"
    )

    status, report = check(tmp_path, capsys, text, "--dashes")

    assert status == 1
    assert report == [
        "tags KDP does not take: h2 (line 1)",
        "attributes: h2 (line 1)",
        "angle brackets that open no tag: line 3",
        "emojis: U+1F4D6 OPEN BOOK (line 2)",
        "characters that cannot be seen: U+200B ZERO WIDTH SPACE (line 2)",
        "dashes: U+2014 EM DASH (line 3)",
        "length: 4085 characters with tags and white space, 85 over the limit of 4000",
        "description checked: 4085 characters, limit 4000, rules broken: 7",
    ]


# --- Nothing checked ---------------------------------------------------------


def test_no_file_at_the_path_is_nothing_checked(tmp_path, capsys):
    status = main([str(tmp_path / "missing.html")])
    captured = capsys.readouterr()

    assert status == 2
    assert captured.out == ""
    assert "missing.html" in captured.err
    assert "nothing was checked" in captured.err


@pytest.mark.parametrize(
    "text", ["", "\n", "  \n\t\n"], ids=["empty", "one-line-end", "white-space"]
)
def test_an_empty_description_is_nothing_checked(tmp_path, capsys, text):
    file = description(tmp_path, text)

    status = main([str(file)])
    captured = capsys.readouterr()

    assert status == 2
    assert captured.out == ""
    assert "is empty, nothing was checked" in captured.err


def test_a_file_that_is_no_text_is_nothing_checked(tmp_path, capsys):
    file = tmp_path / "book-description.html"
    file.write_bytes(b"<p>Gr\xfc\xdfe</p>\n")

    status = main([str(file)])
    captured = capsys.readouterr()

    assert status == 2
    assert captured.out == ""
    assert "nothing was checked" in captured.err


def test_a_directory_is_nothing_checked(tmp_path, capsys):
    status = main([str(tmp_path)])
    captured = capsys.readouterr()

    assert status == 2
    assert captured.out == ""
    assert "nothing was checked" in captured.err


def test_nothing_checked_does_not_write_with_fix_either(tmp_path, capsys):
    file = description(tmp_path, "")

    assert main(["--fix", str(file)]) == 2
    assert file.read_bytes() == b""


def test_check_and_fix_together_are_refused(tmp_path, capsys):
    file = description(tmp_path, "<h1>Title</h1>\n")

    with pytest.raises(SystemExit) as refused:
        main(["--check", "--fix", str(file)])

    assert refused.value.code == 2
    assert file.read_text(encoding="utf-8") == "<h1>Title</h1>\n"


# --- The conversion ----------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            "<h1>Title</h1>\n<h2>Part</h2>\n<h3>Section</h3>\n",
            "<h4>Title</h4>\n<h4>Part</h4>\n<h4>Section</h4>\n",
        ),
        (
            "<p>A <strong>bold</strong> word.</p>\n",
            "<p>A <b>bold</b> word.</p>\n",
        ),
        (
            "<blockquote>\n<p>First.</p>\n<p>Second.</p>\n</blockquote>\n",
            "<p><i>First.</i></p>\n<p><i>Second.</i></p>\n",
        ),
        (
            "<p>Before.</p>\n<blockquote>Bare words.</blockquote>\n<p>After.</p>\n",
            "<p>Before.</p>\n<p><i>Bare words.</i></p>\n<p>After.</p>\n",
        ),
        (
            "<blockquote>One <em>stressed</em> word,<br>then a line.</blockquote>\n",
            "<p><i>One <em>stressed</em> word,<br>then a line.</i></p>\n",
        ),
        (
            "<blockquote>Bare first.<p>Then a paragraph.</p>Bare last.</blockquote>\n",
            "<p><i>Bare first.</i></p>\n<p><i>Then a paragraph.</i></p>\n"
            "<p><i>Bare last.</i></p>\n",
        ),
        (
            "<blockquote><p>One<p>Two</blockquote>\n<p>Three</p>\n",
            "<p><i>One</i></p>\n<p><i>Two</i></p>\n<p>Three</p>\n",
        ),
        (
            "<blockquote><ul><li>One</li><li>Two</li></ul></blockquote>\n",
            "<ul>\n<li>One</li>\n<li>Two</li>\n</ul>\n",
        ),
        (
            "<p>Above.</p>\n<hr>\n<p>Between.</p>\n<hr/>\n<p>Below.</p>\n<hr />\n",
            "<p>Above.</p>\n<p>Between.</p>\n<p>Below.</p>\n",
        ),
        (
            '<p>See <a href="https://example.org">the page</a> for more.</p>\n',
            "<p>See the page for more.</p>\n",
        ),
        (
            "<p class=\"lead\" style='color:red'>Text.</p>\n<ul id=list>\n<li hidden>One</li>\n</ul>\n",
            "<p>Text.</p>\n<ul>\n<li>One</li>\n</ul>\n",
        ),
        (
            "One<br/>Two<br />Three<BR>Four\n",
            "One<br>Two<br>Three<br>Four\n",
        ),
        (
            "<P>Text <B>bold</B>.</P>\n",
            "<p>Text <b>bold</b>.</p>\n",
        ),
        (
            "<h4>Title</h4><p>One.</p><ul><li>a</li><li>b</li></ul><ol><li>c</li></ol>",
            "<h4>Title</h4>\n<p>One.</p>\n<ul>\n<li>a</li>\n<li>b</li>\n</ul>\n"
            "<ol>\n<li>c</li>\n</ol>\n",
        ),
        (
            "<p>\n    Many   spaces\n    and\tlines.\n</p>\n\n\n<p> Next. </p>\n",
            "<p>Many spaces and lines.</p>\n<p>Next.</p>\n",
        ),
        (
            "Intro line. <br>\n<br>\n  Second line.\n",
            "Intro line.<br><br>Second line.\n",
        ),
        (
            "<!-- draft -->\n<p>Text.<!--\nmore\n--></p>\n<!DOCTYPE html>\n",
            "<p>Text.</p>\n",
        ),
        (
            "<p>Zero\u200bwidth, soft\u00adhyphen, a\u0007bell.</p>\n",
            "<p>Zerowidth, softhyphen, abell.</p>\n",
        ),
        (
            "\ufeff<p>One\u2028Two\u2029Three</p>\n",
            "<p>One Two Three</p>\n",
        ),
        (
            "<p>Text <> more < > and <><> end.</p>\n",
            "<p>Text more and end.</p>\n",
        ),
        (
            f"<p>Launch {ROCKET} now, launch {ROCKET}\ufe0f again.</p>\n",
            f"<p>Launch {ARROW} now, launch {ARROW} again.</p>\n",
        ),
        (
            "<p>Rights \u00a9\ufe0f kept.</p>\n",
            "<p>Rights \u00a9 kept.</p>\n",
        ),
    ],
    ids=[
        "headings-one-to-three-become-four",
        "strong-becomes-b",
        "paragraphs-of-a-quote-become-italic",
        "bare-text-of-a-quote-becomes-an-italic-paragraph",
        "bare-text-of-a-quote-keeps-its-inline-tags",
        "bare-text-around-a-paragraph-of-a-quote",
        "a-paragraph-of-a-quote-that-is-never-closed",
        "a-list-in-a-quote-stays-a-list",
        "rules-are-dropped",
        "a-link-is-reduced-to-its-text",
        "attributes-are-removed",
        "line-breaks-get-one-spelling",
        "tags-are-written-in-lower-case",
        "one-block-per-line",
        "white-space-is-collapsed",
        "white-space-around-a-line-break-goes",
        "comments-and-declarations-are-dropped",
        "characters-that-cannot-be-seen-are-removed",
        "separators-become-a-space",
        "empty-brackets-are-removed",
        "an-emoji-of-the-bundled-map-becomes-its-symbol",
        "an-emoji-spelling-of-a-symbol-becomes-the-symbol",
    ],
)
def test_the_conversion(tmp_path, capsys, before, after):
    status, written, report = fix(tmp_path, capsys, before)

    assert written == after
    assert status == 0
    assert report == [
        f"description converted: {len(before)} characters before, {len(after)} after",
        f"description checked: {len(after)} characters, limit 4000, rules broken: 0",
    ]


@pytest.mark.parametrize(
    "kept",
    [
        "<p><b>One</b> <i>two</i> <em>three</em> <u>four</u></p>\n",
        "<p>Quoi\u00a0? Oui\u202f!</p>\n",
        "<p>One \u2013 two \u2014 three.</p>\n",
        "<p>A &amp; B&nbsp;C &#8203;D &lt;E&gt; AT&T and Q&A.</p>\n",
        "<p>2 > 1 and a -> b.</p>\n",
        "<p>Stars \u2605, marks \u2713, arrows \u27a4.</p>\n",
        "<h4>Title</h4>\n<h5>Part</h5>\n<h6>Section</h6>\n<p>Text.<br><br>More.</p>\n",
    ],
    ids=[
        "the-space-between-inline-tags",
        "no-break-spaces",
        "dashes",
        "references-and-ampersands",
        "single-closing-brackets",
        "symbols-that-are-no-emojis",
        "a-description-inside-the-rules",
    ],
)
def test_the_conversion_leaves_alone(tmp_path, capsys, kept):
    file = description(tmp_path, kept)
    stamp = file.stat().st_mtime_ns

    status = main(["--fix", str(file)])

    assert status == 0
    assert file.read_text(encoding="utf-8") == kept
    assert file.stat().st_mtime_ns == stamp, "an unchanged description is not written"
    assert capsys.readouterr().out.splitlines() == [
        "description not changed: nothing to convert",
        f"description checked: {len(kept)} characters, limit 4000, rules broken: 0",
    ]


def test_text_after_a_quote_is_not_italic(tmp_path, capsys):
    status, written, _ = fix(
        tmp_path, capsys, "<blockquote>Quoted.</blockquote>Plain <b>after</b>.\n"
    )

    assert status == 0
    assert written == "<p><i>Quoted.</i></p>\nPlain <b>after</b>.\n"


def test_a_quote_inside_a_quote_is_one_run_of_italic_paragraphs(tmp_path, capsys):
    status, written, _ = fix(
        tmp_path,
        capsys,
        "<blockquote>Outer.<blockquote>Inner.</blockquote>Outer again.</blockquote>\n",
    )

    assert status == 0
    assert written == (
        "<p><i>Outer.</i></p>\n<p><i>Inner.</i></p>\n<p><i>Outer again.</i></p>\n"
    )


def test_a_converted_description_passes_the_check(tmp_path, capsys):
    before = (
        '<h1 class="title">The Book</h1>\n'
        "<blockquote>A <strong>bold</strong> claim.</blockquote>\n"
        "<hr>\n"
        f'<p>Read {ROCKET} <a href="https://example.org">more</a>\u200b.</p>\n'
    )
    file = description(tmp_path, before)
    assert main([str(file)]) == 1

    assert main(["--fix", str(file)]) == 0

    assert file.read_text(encoding="utf-8") == (
        "<h4>The Book</h4>\n"
        "<p><i>A <b>bold</b> claim.</i></p>\n"
        f"<p>Read {ARROW} more.</p>\n"
    )
    assert main([str(file)]) == 0


def test_a_second_conversion_changes_nothing(tmp_path, capsys):
    file = description(
        tmp_path,
        "<h2>T</h2><blockquote>Q <i>q</i></blockquote><ul><li> a </li></ul> x <br> y\n",
    )
    assert main(["--fix", str(file)]) == 0
    once = file.read_bytes()
    capsys.readouterr()

    assert main(["--fix", str(file)]) == 0

    assert file.read_bytes() == once
    assert capsys.readouterr().out.splitlines()[0] == (
        "description not changed: nothing to convert"
    )


# --- What the conversion cannot do -------------------------------------------


def test_a_tag_the_conversion_does_not_know_stays_and_is_reported(tmp_path, capsys):
    status, written, report = fix(
        tmp_path, capsys, '<div class="box"><p>Text.</p></div>\n'
    )

    assert status == 1
    assert written == "<div><p>Text.</p>\n</div>\n"
    assert report == [
        "description converted: 36 characters before, 25 after",
        "tags KDP does not take: div (lines 1, 2)",
        "description checked: 25 characters, limit 4000, rules broken: 1",
    ]


def test_an_emoji_the_bundled_map_does_not_know_stays_and_is_reported(tmp_path, capsys):
    status, written, report = fix(tmp_path, capsys, f"<p>A {UNICORN} here.</p>\n")

    assert status == 1
    assert written == f"<p>A {UNICORN} here.</p>\n"
    assert report == [
        "description not changed: nothing to convert",
        "emojis: U+1F984 UNICORN FACE (line 1)",
        "description checked: 17 characters, limit 4000, rules broken: 1",
    ]


def test_an_emoji_the_bundled_map_writes_as_empty_brackets_goes(tmp_path, capsys):
    status, written, _ = fix(tmp_path, capsys, "<p>Deal \U0001f91d done.</p>\n")

    assert status == 0
    assert written == "<p>Deal done.</p>\n"


def test_an_emoji_the_bundled_map_writes_with_a_bracket_is_reported(tmp_path, capsys):
    status, written, report = fix(tmp_path, capsys, "<p>Love \U0001f49e it.</p>\n")

    assert status == 1
    assert written == "<p>Love <3 it.</p>\n"
    assert report == [
        "description converted: 18 characters before, 19 after",
        "angle brackets that open no tag: line 1",
        "description checked: 19 characters, limit 4000, rules broken: 1",
    ]


@pytest.mark.parametrize(
    "text",
    ["<!-- only a note -->\n", "<hr>\n", "\ufeff\u200b\n", "<>\n"],
    ids=["a-comment", "a-rule", "characters-that-cannot-be-seen", "empty-brackets"],
)
def test_a_description_the_conversion_would_empty_is_not_written(
    tmp_path, capsys, text
):
    file = description(tmp_path, text)

    status = main(["--fix", str(file)])
    captured = capsys.readouterr()

    assert status == 2
    assert file.read_text(encoding="utf-8") == text
    assert captured.out == ""
    assert "nothing was converted" in captured.err


def test_a_bracket_that_opens_no_tag_stays_and_is_reported(tmp_path, capsys):
    status, written, report = fix(tmp_path, capsys, "<p>If 1 < 2 then.</p>\n")

    assert status == 1
    assert written == "<p>If 1 < 2 then.</p>\n"
    assert report[1] == "angle brackets that open no tag: line 1"


def test_a_description_that_is_too_long_stays_too_long(tmp_path, capsys):
    status, written, report = fix(tmp_path, capsys, "<p>" + "a " * 2100 + "</p>\n")

    assert status == 1
    assert written == "<p>" + "a " * 2099 + "a</p>\n"
    assert report == [
        "description converted: 4208 characters before, 4207 after",
        "length: 4207 characters with tags and white space, 207 over the limit of 4000",
        "description checked: 4207 characters, limit 4000, rules broken: 1",
    ]


def test_the_conversion_makes_a_description_fit_that_was_too_long(tmp_path, capsys):
    before = ("<p>" + "a" * 30 + "</p>\n\n\n\n" + " " * 12) * 80
    status, written, report = fix(tmp_path, capsys, before)

    assert status == 0
    assert written == ("<p>" + "a" * 30 + "</p>\n") * 80
    assert report == [
        "description converted: 4240 characters before, 3040 after",
        "description checked: 3040 characters, limit 4000, rules broken: 0",
    ]


def test_dashes_are_reported_after_a_conversion_and_never_rewritten(tmp_path, capsys):
    file = description(tmp_path, "<h1>One \u2014 two</h1>\n")

    status = main(["--fix", "--dashes", str(file)])

    assert status == 1
    assert file.read_text(encoding="utf-8") == "<h4>One \u2014 two</h4>\n"
    assert capsys.readouterr().out.splitlines() == [
        "description converted: 19 characters before, 19 after",
        "dashes: U+2014 EM DASH (line 1)",
        "description checked: 19 characters, limit 4000, rules broken: 1",
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes to a read-only file")
def test_a_file_that_cannot_be_written_is_nothing_converted(tmp_path, capsys):
    file = description(tmp_path, "<h1>Title</h1>\n")
    file.chmod(0o444)

    status = main(["--fix", str(file)])
    captured = capsys.readouterr()

    assert status == 2
    assert file.read_text(encoding="utf-8") == "<h1>Title</h1>\n"
    assert "cannot be written" in captured.err


# --- What mutation testing asked for -------------------------------------------


@pytest.mark.parametrize("code", [0x1F000, 0x1FAFF], ids=["first", "last"])
def test_both_ends_of_the_pictograph_blocks_are_emojis(tmp_path, capsys, code):
    """U+1F000 opens the block Mahjong Tiles and U+1FAFF closes Symbols and
    Pictographs Extended-A; the range of the pictographs holds both ends."""
    status, report = check(tmp_path, capsys, f"<p>One {chr(code)}</p>\n")

    assert status == 1
    assert report[0].startswith(f"emojis: U+{code:04X} ")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            "<blockquote><b>Bold</b> first.</blockquote>\n",
            "<p><i><b>Bold</b> first.</i></p>\n",
        ),
        (
            "<blockquote><ul><li>One</li></ul>After.</blockquote>\n",
            "<ul>\n<li>One</li>\n</ul>\n<p><i>After.</i></p>\n",
        ),
        (
            "<blockquote><ul><li>One<ul><li>Inner</li></ul>after</li></ul>"
            "</blockquote>\n",
            "<ul>\n<li>One<ul>\n<li>Inner</li>\n</ul>\nafter</li>\n</ul>\n",
        ),
        (
            "<blockquote><ul><li>Open</blockquote><blockquote>Next.</blockquote>\n",
            "<ul>\n<li>Open<p><i>Next.</i></p>\n",
        ),
        (
            "<blockquote>One.</blockquote>"
            "<blockquote><ul><li>Two</li></ul></blockquote>\n",
            "<p><i>One.</i></p>\n<ul>\n<li>Two</li>\n</ul>\n",
        ),
    ],
    ids=[
        "a-quote-that-begins-with-a-tag-inside-a-line",
        "text-after-a-list-is-a-paragraph-of-the-quote-again",
        "text-after-a-list-inside-an-item-stays-in-the-item",
        "a-list-left-open-does-not-reach-into-the-next-quote",
        "a-list-in-a-second-quote",
    ],
)
def test_what_is_open_inside_a_quote(tmp_path, capsys, before, after):
    """Inside a quote, text that stands in no list, item or heading is an
    italic paragraph; the count of what is open there ends with the quote."""
    status, written, _ = fix(tmp_path, capsys, before)

    assert written == after
    assert status == 0


def test_the_description_is_read_as_utf_8_whatever_the_locale(
    tmp_path, capsys, monkeypatch
):
    """Under LC_ALL=C the locale codec is ASCII and cannot carry the umlauts."""
    file = description(tmp_path, "<p>Größe zählt.</p>\n")

    with c_locale(monkeypatch):
        status = main([str(file)])

    assert status == 0
    assert capsys.readouterr().out.splitlines()[-1].endswith("rules broken: 0")


def test_the_conversion_writes_utf_8_whatever_the_locale(tmp_path, capsys, monkeypatch):
    """Under LC_ALL=C the locale codec is ASCII and cannot carry the umlauts."""
    file = description(tmp_path, "<p><strong>Größe</strong> zählt.</p>\n")

    with c_locale(monkeypatch):
        status = main(["--fix", str(file)])

    assert status == 0
    assert file.read_bytes() == "<p><b>Größe</b> zählt.</p>\n".encode("utf-8")


# --- The help page -------------------------------------------------------------


def help_output(monkeypatch, capsys) -> str:
    """The --help page, rendered wide enough that no entry wraps."""
    monkeypatch.setenv("COLUMNS", "200")
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    return capsys.readouterr().out


def option_help_text(help_out: str, flag: str) -> str:
    """The help text argparse attached to the listing entry of ``flag`` (""
    when the entry carries none)."""
    sections = re.split(
        r"^(?:positional arguments|options):$", help_out, maxsplit=1, flags=re.M
    )
    lines = sections[1].splitlines()
    for i, line in enumerate(lines):
        entry = line.strip()
        if re.match(re.escape(flag) + r"(?=[\s,]|$)", entry):
            parts = re.split(r"\s{2,}", entry, maxsplit=1)
            if len(parts) > 1:
                return parts[1]
            # a wide invocation pushes its text onto a deeper-indented line;
            # without text the next line is the next entry, indented alike
            following = lines[i + 1] if i + 1 < len(lines) else ""
            deeper = indentation(following) > indentation(line)
            return following.strip() if deeper else ""
    raise AssertionError(f"{flag} is not listed")


def indentation(line: str) -> int:
    return len(line) - len(line.lstrip())


# Each row: an argument whose --help entry must carry some help text; what the
# text says is not asserted (TESTING.md §14.8.1)
OPTIONS_WITH_HELP = [
    pytest.param("file", id="file"),
    pytest.param("--check", id="check"),
    pytest.param("--fix", id="fix"),
    pytest.param("--dashes", id="dashes"),
]


@pytest.mark.parametrize("flag", OPTIONS_WITH_HELP)
def test_every_option_has_help_text(flag, monkeypatch, capsys):
    assert option_help_text(help_output(monkeypatch, capsys), flag) != ""


def test_help_has_a_description_paragraph(monkeypatch, capsys):
    out = help_output(monkeypatch, capsys)
    paragraphs = [p.strip() for p in out.split("\n\n") if p.strip()]
    assert not paragraphs[1].startswith(("positional arguments:", "options:"))


def test_the_usage_names_the_command(monkeypatch, capsys):
    """The usage names the command as it is installed, whatever program
    started it; under pytest that program is another."""
    out = help_output(monkeypatch, capsys)
    assert out.startswith("usage: manuscripta-kdp-description ")


# --- The command -------------------------------------------------------------


def test_the_command_is_installed_under_its_name():
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["manuscripta-kdp-description"] == (
        f"{kdp_description.main.__module__}:{kdp_description.main.__name__}"
    )
