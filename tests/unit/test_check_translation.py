"""manuscripta-check-translation: what a translation must keep of its original.

Each test writes an original and a translation below ``tmp_path``, calls
``main`` there as the console script does, and reads the report. The tests
with a git ref build a real repository below ``tmp_path``.
"""

import pytest

pytestmark = pytest.mark.unit

import locale
import os
import re
import subprocess
import tomllib
from contextlib import contextmanager
from pathlib import Path

from manuscripta.translation import check_translation
from manuscripta.translation.check_translation import compare, main

NAME = "chapter.md"
CONFIG = "config/translation-check.yaml"
FINE = "files compared with de: 1, with differences: 0\n"
ONE_DIFFERS = "files compared with de: 1, with differences: 1\n"
PREFIX = "manuscripta-check-translation: "
FENCE = "`" * 3


def write(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def as_files(text: dict[str, str] | str) -> dict[str, str]:
    """One text as the one chapter, several as they are."""
    return {NAME: text} if isinstance(text, str) else text


def editions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    original: dict[str, str] | str,
    translation: dict[str, str] | str,
    config: str | None = None,
) -> None:
    """The original below de/, the translation below manuscript/, and the
    config file of the book, with tmp_path as the current directory."""
    write(tmp_path / "de", as_files(original))
    (tmp_path / "manuscript").mkdir(exist_ok=True)
    write(tmp_path / "manuscript", as_files(translation))
    if config is not None:
        write(tmp_path, {CONFIG: config})
    monkeypatch.chdir(tmp_path)


def differences(out: str) -> list[str]:
    """The lines of the report that name a difference, without the indent."""
    return [line.strip() for line in out.splitlines() if line.startswith("  ")]


def code(language: str, *lines: str) -> str:
    return "\n".join([FENCE + language, *lines, FENCE, ""])


@contextmanager
def c_locale(monkeypatch):
    """The C locale for the block: its codec is ASCII, so a file read with
    the locale default instead of UTF-8 cannot carry an umlaut."""
    saved = locale.setlocale(locale.LC_ALL)
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    locale.setlocale(locale.LC_ALL, "C")
    try:
        yield
    finally:
        locale.setlocale(locale.LC_ALL, saved)


# --- a translation that kept everything -----------------------------------


def test_a_translation_with_other_words_and_the_same_facts_passes(
    tmp_path, monkeypatch, capsys
):
    editions(
        tmp_path,
        monkeypatch,
        "# Titel\n\nEs waren 347 Läufe mit `mvn test`.\n",
        "# Title\n\nThere were 347 runs with `mvn test`.\n",
    )

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


@pytest.mark.parametrize(
    ("original", "translation"),
    [
        ("Es waren 1.347 Läufe.\n", "There were 1,347 runs.\n"),
        ("Am 02.12.2026 gemessen.\n", "Measured on 2026-12-02.\n"),
        ("Setze `x = 5` ein.\n", "Put in `x = 5`.\n"),
        (
            "Siehe [Quelle](https://e.example/v2).\n",
            "See the [source](https://e.example/v2).\n",
        ),
        ("# Titel {#kapitel-2}\n", "# Title {#chapter-3}\n"),
        ("Siehe [oben](#abschnitt-1).\n", "See [above](#section-one).\n"),
        (
            '[Seite](https://e.example "Der Titel")\n',
            '[Page](https://e.example "The title")\n',
        ),
    ],
    ids=[
        "thousands-separator",
        "date-order",
        "digits-in-inline-code",
        "digits-in-a-link-target",
        "digits-in-a-heading-anchor",
        "a-link-to-an-anchor",
        "the-title-of-a-link",
    ],
)
def test_what_may_differ(tmp_path, monkeypatch, capsys, original, translation):
    editions(tmp_path, monkeypatch, original, translation)

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


# --- numbers ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("original", "translation", "expected"),
    [
        (
            "Es waren 347 Läufe.\n",
            "There were runs.\n",
            ["numbers missing in the translation: 347 (1x)"],
        ),
        (
            "Es waren Läufe.\n",
            "There were 348 runs.\n",
            ["numbers only in the translation: 348 (1x)"],
        ),
        (
            "Es waren 347 Läufe.\n",
            "There were 348 runs.\n",
            [
                "numbers missing in the translation: 347 (1x)",
                "numbers only in the translation: 348 (1x)",
            ],
        ),
        (
            "Erst 5, dann 5, dann 12.\n",
            "First 5, then 12.\n",
            ["numbers missing in the translation: 5 (1x)"],
        ),
        (
            "Von 10 bis 2.\n",
            "From 2 to 9 and 10 and 10.\n",
            ["numbers only in the translation: 10 (1x), 9 (1x)"],
        ),
    ],
    ids=["missing", "extra", "changed", "one-of-two", "sorted-as-text"],
)
def test_numbers_outside_code(
    tmp_path, monkeypatch, capsys, original, translation, expected
):
    editions(tmp_path, monkeypatch, original, translation)

    assert main(["--source-dir", "de"]) == 1
    out = capsys.readouterr().out
    assert differences(out) == expected
    assert out.splitlines()[0] == NAME
    assert out.endswith(ONE_DIFFERS)


def test_a_number_in_inline_code_counts_as_inline_code(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, "Setze `x = 5` ein.\n", "Put in `x = 6`.\n")

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "inline code missing in the translation: x = 5 (1x)",
        "inline code only in the translation: x = 6 (1x)",
    ]


# --- code blocks -------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "original", "translation"),
    [
        ("java", ["int a = 1; // zählt"], ["int a = 1; // counts"]),
        ("java", ["/* Zähler */", "int a = 1;"], ["/* counter */", "int a = 1;"]),
        ("python", ["a = 1  # zählt"], ["a = 1  # counts"]),
        ("bash", ["# bauen", "mvn verify"], ["# build", "mvn verify"]),
        ("xml", ["<!-- Schwelle -->", "<a>1</a>"], ["<!-- threshold -->", "<a>1</a>"]),
        ("latex", [r"\frac{a}{b} \text{erkannt}"], [r"\frac{a}{b} \text{detected}"]),
        ("java", ["int a = 1;", "", "int b = 2;"], ["int a = 1;", "int b = 2;  "]),
        ("", ["plain text"], ["plain text"]),
        # a comment that only one edition has is a comment all the same
        ("java", ["int a = 1;"], ["// added for the reader", "int a = 1;"]),
        ("java", ["int a = 1;"], ["/* added for the reader */", "int a = 1;"]),
        ("python", ["a = 1"], ["# added for the reader", "a = 1"]),
        ("xml", ["<a>1</a>"], ["<!-- added for the reader -->", "<a>1</a>"]),
    ],
    ids=[
        "line-comment",
        "block-comment",
        "hash-comment",
        "comment-line",
        "markup-comment",
        "formula-words",
        "blank-lines-and-trailing-spaces",
        "no-language",
        "a-line-comment-of-one-edition",
        "a-block-comment-of-one-edition",
        "a-hash-comment-of-one-edition",
        "a-markup-comment-of-one-edition",
    ],
)
def test_code_that_differs_only_in_comments_passes(
    tmp_path, monkeypatch, capsys, language, original, translation
):
    editions(
        tmp_path, monkeypatch, code(language, *original), code(language, *translation)
    )

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


@pytest.mark.parametrize(
    ("language", "original", "translation", "expected"),
    [
        ("java", ["int a = 1;"], ["int a = 2;"], "code block 1 (java) differs"),
        ("", ["# bauen"], ["# build"], "code block 1 (no language) differs"),
        ("text", ["3 von 4"], ["3 of 4"], "code block 1 (text) differs"),
        ("bash", ["#!/bin/sh"], ["#!/bin/bash"], "code block 1 (bash) differs"),
        ("latex", [r"\frac{a}{b}"], [r"\frac{a}{c}"], "code block 1 (latex) differs"),
    ],
    ids=["code", "comment-of-no-language", "words", "shebang", "formula"],
)
def test_code_that_differs_outside_comments(
    tmp_path, monkeypatch, capsys, language, original, translation, expected
):
    editions(
        tmp_path, monkeypatch, code(language, *original), code(language, *translation)
    )

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [f"{expected} outside comments"]


def test_the_second_code_block_is_named_by_its_number(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        code("java", "int a = 1;") + "\n" + code("yaml", "a: 1"),
        code("java", "int a = 1;") + "\n" + code("yaml", "a: 2"),
    )

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "code block 2 (yaml) differs outside comments"
    ]


def test_a_code_block_that_the_translation_lacks(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        code("java", "int a = 1;") + "\n" + code("yaml", "a: 1"),
        code("java", "int a = 1;"),
    )

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "code blocks differ in number: original 2, translation 1"
    ]


def test_a_tilde_fence_and_a_block_that_is_not_closed(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        "~~~java\nint a = 1;\n~~~\n\n" + FENCE + "text\nopen 1\n",
        "~~~java\nint a = 1;\n~~~\n\n" + FENCE + "text\nopen 2\n",
    )

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "code block 2 (text) differs outside comments"
    ]


def test_what_stands_in_a_code_block_is_no_prose(tmp_path, monkeypatch, capsys):
    block = code("text", "# no heading 7", "| no | table |", "four words in here")
    editions(tmp_path, monkeypatch, "# Titel\n\n" + block, "# Title\n\n" + block)

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


# --- inline code and link targets --------------------------------------------


@pytest.mark.parametrize(
    ("original", "translation", "expected"),
    [
        (
            "Starte `mvn test`.\n",
            "Run `mvn verify`.\n",
            [
                "inline code missing in the translation: mvn test (1x)",
                "inline code only in the translation: mvn verify (1x)",
            ],
        ),
        (
            "Zweimal `a`, einmal `a`.\n",
            "Once `a`.\n",
            ["inline code missing in the translation: a (1x)"],
        ),
        (
            "Siehe [Seite](https://a.example/de).\n",
            "See the [page](https://a.example/en).\n",
            [
                "link targets missing in the translation: https://a.example/de (1x)",
                "link targets only in the translation: https://a.example/en (1x)",
            ],
        ),
        (
            "Siehe https://a.example/quelle dort.\n",
            "See there.\n",
            ["link targets missing in the translation: https://a.example/quelle (1x)"],
        ),
        (
            "![Bild](img/a.png)\n",
            "![Picture](img/b.png)\n",
            [
                "link targets missing in the translation: img/a.png (1x)",
                "link targets only in the translation: img/b.png (1x)",
            ],
        ),
    ],
    ids=["inline-code", "inline-code-count", "link-target", "bare-url", "image"],
)
def test_inline_code_and_link_targets(
    tmp_path, monkeypatch, capsys, original, translation, expected
):
    editions(tmp_path, monkeypatch, original, translation)

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == expected


# --- structure ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("original", "translation", "expected"),
    [
        (
            "# Eins\n\n## Zwei\n",
            "# One\n\n### Two\n",
            "heading levels differ: original [1, 2], translation [1, 3]",
        ),
        (
            "# Eins\n\n## Zwei\n",
            "# One\n",
            "heading levels differ: original [1, 2], translation [1]",
        ),
        (
            "| A | B |\n|---|---|\n| x | y |\n",
            "| A | B |\n|---|---|\n",
            "table rows differ: original 3, translation 2",
        ),
        (
            "  | A | B |\n  |---|---|\n  | x | y |\n",
            "  | A | B |\n  |---|---|\n",
            "table rows differ: original 3, translation 2",
        ),
    ],
    ids=["heading-level", "heading-missing", "table-row", "indented-table-row"],
)
def test_structure(tmp_path, monkeypatch, capsys, original, translation, expected):
    editions(tmp_path, monkeypatch, original, translation)

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [expected]


# --- lines that nobody translated --------------------------------------------


def test_a_line_that_stands_in_both_is_reported(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        "# Titel\n\nDieser Satz ist übersetzt.\n\nDieser Satz blieb stehen.\n",
        "# Title\n\nThis sentence is translated.\n\nDieser Satz blieb stehen.\n",
    )

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "lines that stand unchanged in both: 5"
    ]


def test_every_unchanged_line_is_named(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        "## Vier Wörter stehen hier\n\nNeu.\n\n  Noch vier Wörter hier.\n",
        "## Vier Wörter stehen hier\n\nNew.\n\nNoch vier Wörter hier.  \n",
    )

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "lines that stand unchanged in both: 1, 5"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "one two three",
        "| mutmut | Python | BSD-3-Clause | <https://github.example/boxed/mutmut> |",
        "Mutation Testing With Great Names",
        "`mvn clean verify install deploy`",
        "see `one two three four five`",
        '<img src="assets/logo/some-long-file-name.png" alt="logo of the house">',
        "<!-- this note stays as it is -->",
        "write to some.long.name\\@mail.example",
        "a b c d e 1 2 3",
        "[PIT](https://pitest.example/quick/start/for/maven) 1.2.3",
        "<!--\nthis note stays as it is\nand this line of it too\n-->",
        # three words stay three words beside what is no word
        "one two three `Foo.bar()`",
        "[one two three](https://e.example/x)",
        "one two three {#anchor-id}",
        "one two three https://e.example/x",
        "one two three<br>",
        "a <!-- one --> b <!-- two\nthis line was left alone\n-->",
    ],
    ids=[
        "three-words",
        "a-row-of-names",
        "capitals-only",
        "inline-code",
        "one-word-beside-code",
        "an-html-tag",
        "a-comment",
        "a-mail-address",
        "letters-and-digits",
        "a-link-target",
        "a-comment-of-several-lines",
        "three-words-beside-code",
        "three-words-in-a-link",
        "three-words-before-an-anchor",
        "three-words-before-a-url",
        "three-words-before-a-tag",
        "a-comment-of-several-lines-after-a-short-one",
    ],
)
def test_a_line_that_does_not_read_as_prose_may_stand_in_both(
    tmp_path, monkeypatch, capsys, line
):
    editions(tmp_path, monkeypatch, f"# Titel\n\n{line}\n", f"# Title\n\n{line}\n")

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        ("this line was left alone <!-- a note\nof two lines -->", "3"),
        ("<!-- a note\nof two lines --> this line was left alone", "4"),
        ("<!-- one --> this line was left alone <!-- two\nlines -->", "3"),
        ("<!-- a note\nof three\nlines -->\nthis line was left alone", "6"),
        ("<!-- a note\nof two lines --> this line was left alone <!-- one -->", "4"),
    ],
    ids=[
        "before-a-comment",
        "after-a-comment",
        "between-comments",
        "on-the-line-after-a-comment-of-three-lines",
        "between-the-end-of-a-comment-and-a-short-one",
    ],
)
def test_prose_beside_a_comment_of_several_lines_counts(
    tmp_path, monkeypatch, capsys, lines, expected
):
    editions(tmp_path, monkeypatch, f"# Titel\n\n{lines}\n", f"# Title\n\n{lines}\n")

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        f"lines that stand unchanged in both: {expected}"
    ]


def test_a_line_the_book_keeps_on_purpose(tmp_path, monkeypatch, capsys):
    line = "Mutation Testing in Practice and more"
    editions(
        tmp_path,
        monkeypatch,
        f"# Titel\n\n{line}\n",
        f"# Title\n\n{line}\n",
        config=f'unchanged:\n  - "{line}"\n',
    )

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


# --- what differs between the editions on purpose ----------------------------

SET_DE = "Siehe [Set](https://example.org/set-de) und `https://example.org/set-de`.\n"
SET_EN = "See the [set](https://example.org/set-en) and `https://example.org/set-en`.\n"
TARGETS = 'targets:\n  "https://example.org/set-de": "https://example.org/set-en"\n'
WORDING = (
    "wording:\n"
    "  - source: '(\\d+) von (\\d+) erkannt'\n"
    "    translation: '\\1 of \\2 detected'\n"
)
WORDED_DE = (
    code("text", "3 von 4 erkannt")
    + "\nSiehe `3 von 4 erkannt` in [a](x/7-von-9-erkannt).\n"
)
WORDED_EN = (
    code("text", "3 of 4 detected")
    + "\nSee `3 of 4 detected` in [a](x/7-von-9-erkannt).\n"
)


def test_a_target_of_the_other_edition_is_a_difference(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, SET_DE, SET_EN)

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "inline code missing in the translation: https://example.org/set-de (1x)",
        "inline code only in the translation: https://example.org/set-en (1x)",
        "link targets missing in the translation: https://example.org/set-de (1x)",
        "link targets only in the translation: https://example.org/set-en (1x)",
    ]


def test_targets_of_the_config_file_map_links_and_inline_code(
    tmp_path, monkeypatch, capsys
):
    editions(tmp_path, monkeypatch, SET_DE, SET_EN, config=TARGETS)

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


def test_wording_maps_code_blocks_and_inline_code(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, WORDED_DE, WORDED_EN, config=WORDING)

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


def test_wording_maps_a_link_target(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        "Siehe [a](x/7-von-9-erkannt.md).\n",
        "See [a](x/7-of-9-detected.md).\n",
        config="wording:\n  - source: '(\\d)-von-(\\d)-erkannt'\n"
        "    translation: '\\1-of-\\2-detected'\n",
    )

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


def test_a_wording_of_the_original_left_in_the_translation(
    tmp_path, monkeypatch, capsys
):
    block = code("text", "3 von 4 erkannt")
    editions(tmp_path, monkeypatch, block, block, config=WORDING)

    assert main(["--source-dir", "de"]) == 1
    assert differences(capsys.readouterr().out) == [
        "code block 1 (text) differs outside comments"
    ]


def test_another_config_file_can_be_named(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, SET_DE, SET_EN)
    write(tmp_path, {"other.yaml": TARGETS})

    assert main(["--source-dir", "de", "--config", "other.yaml"]) == 0
    assert capsys.readouterr().out == FINE


def test_an_empty_config_file_names_no_exception(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, SET_DE, SET_EN, config="# nothing yet\n")

    assert main(["--source-dir", "de"]) == 1
    assert capsys.readouterr().out.endswith(ONE_DIFFERS)


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ("wordings: []\n", f"{CONFIG}: unknown key: wordings"),
        ("a: 1\nb: 2\n", f"{CONFIG}: unknown key: a, b"),
        ("- targets\n", f"{CONFIG} must hold the keys targets, unchanged, wording"),
        ("targets: [a]\n", f"{CONFIG}: targets must map a text to a text"),
        ("targets:\n  a: 1\n", f"{CONFIG}: targets must map a text to a text"),
        ("unchanged: a line\n", f"{CONFIG}: unchanged must be a list of texts"),
        ("unchanged: [1]\n", f"{CONFIG}: unchanged must be a list of texts"),
        (
            "wording:\n  source: a\n",
            f"{CONFIG}: wording must be a list of source and translation",
        ),
        (
            "wording:\n  - source: a\n",
            f"{CONFIG}: wording 1 must have a source and a translation, both texts",
        ),
        (
            "wording:\n  - source: a\n    translation: b\n  - source: 1\n"
            "    translation: b\n",
            f"{CONFIG}: wording 2 must have a source and a translation, both texts",
        ),
        (
            "wording:\n  - source: a\n    translation: b\n    note: c\n",
            f"{CONFIG}: wording 1 must have a source and a translation, both texts",
        ),
    ],
    ids=[
        "unknown-key",
        "unknown-keys",
        "no-mapping",
        "targets-as-list",
        "target-as-number",
        "unchanged-as-text",
        "unchanged-of-numbers",
        "wording-as-mapping",
        "wording-without-translation",
        "wording-source-as-number",
        "wording-with-a-third-key",
    ],
)
def test_a_config_file_that_is_wrong_stops_the_check(
    tmp_path, monkeypatch, capsys, config, message
):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n", config=config)

    assert main(["--source-dir", "de"]) == 2
    captured = capsys.readouterr()
    assert captured.err == f"{PREFIX}{message}\n"
    assert captured.out == ""


@pytest.mark.parametrize(
    ("config", "start"),
    [
        ("wording:\n  - source: '('\n    translation: b\n", f"{CONFIG}: wording 1: "),
        ("wording:\n  - source: a\n    translation: '\\2'\n", f"{CONFIG}: wording 1: "),
        ("targets: [\n", f"cannot read {CONFIG}: "),
    ],
    ids=["pattern", "group-reference", "yaml"],
)
def test_a_config_file_that_cannot_be_read_stops_the_check(
    tmp_path, monkeypatch, capsys, config, start
):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n", config=config)

    assert main(["--source-dir", "de"]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith(PREFIX + start)
    assert captured.out == ""


def test_a_named_config_file_has_to_exist(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n")

    assert main(["--source-dir", "de", "--config", "other.yaml"]) == 2
    assert capsys.readouterr().err == (
        f"{PREFIX}the config file other.yaml does not exist\n"
    )


# --- the files of the original -----------------------------------------------


def test_every_markdown_file_of_the_original_is_compared(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        {
            "chapters/02.md": "Zwei: 2.\n",
            "chapters/01.md": "Eins: 1.\n",
            "front/toc.md": "Inhalt.\n",
            "notes.txt": "keine 9\n",
        },
        {
            "chapters/02.md": "Two: 3.\n",
            "chapters/01.md": "One: 1.\n",
            "front/toc.md": "Contents 4.\n",
            "only-here.md": "A file of the translation alone.\n",
        },
    )

    assert main(["--source-dir", "de"]) == 1
    assert capsys.readouterr().out == (
        "chapters/02.md\n"
        "  numbers missing in the translation: 2 (1x)\n"
        "  numbers only in the translation: 3 (1x)\n"
        "front/toc.md\n"
        "  numbers only in the translation: 4 (1x)\n"
        "files compared with de: 3, with differences: 2\n"
    )


def test_a_file_the_translation_lacks(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        {"a.md": "Eins.\n", "b.md": "Zwei.\n"},
        {"a.md": "One.\n"},
    )

    assert main(["--source-dir", "de"]) == 1
    assert capsys.readouterr().out == (
        "b.md\n"
        "  translation missing: manuscript/b.md\n"
        "files compared with de: 2, with differences: 1\n"
    )


def test_only_the_files_named(tmp_path, monkeypatch, capsys):
    editions(
        tmp_path,
        monkeypatch,
        {"a.md": "Eins: 1.\n", "b.md": "Zwei: 2.\n"},
        {"a.md": "One: 7.\n", "b.md": "Two: 2.\n"},
    )

    assert main(["--source-dir", "de", "b.md"]) == 0
    assert capsys.readouterr().out == FINE


def test_a_named_file_without_an_original(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, {"a.md": "Eins.\n"}, {"a.md": "One.\n"})

    assert main(["--source-dir", "de", "b.md"]) == 2
    captured = capsys.readouterr()
    assert captured.err == f"{PREFIX}b.md: no original in de\n"
    assert captured.out == ""


def test_the_root_of_the_translation_can_be_named(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, "Eins: 1.\n", "One: 2.\n")
    write(tmp_path / "en", {NAME: "One: 1.\n"})

    assert main(["--source-dir", "de", "--root", "en"]) == 0
    assert capsys.readouterr().out == FINE


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--source-dir", "de", "--root", "en"], "the root en is no directory"),
        (["--source-dir", "fr"], "the source directory fr does not exist"),
        (["--source-dir", "empty"], "no Markdown file of the original found in empty"),
    ],
    ids=["no-root", "no-source-directory", "no-markdown-file"],
)
def test_nothing_to_compare(tmp_path, monkeypatch, capsys, options, message):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n")
    (tmp_path / "empty").mkdir()

    assert main(options) == 2
    captured = capsys.readouterr()
    assert captured.err == f"{PREFIX}{message}\n"
    assert captured.out == ""


@pytest.mark.parametrize(
    ("folder", "where"),
    [("manuscript", f"manuscript/{NAME}"), ("de", f"de/{NAME}")],
    ids=["translation", "original"],
)
def test_a_file_that_is_not_utf_8(tmp_path, monkeypatch, capsys, folder, where):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n")
    (tmp_path / folder / NAME).write_bytes(b"\xff\xfe broken")

    assert main(["--source-dir", "de"]) == 2
    assert capsys.readouterr().err == f"{PREFIX}{where} is not UTF-8\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file without the right")
@pytest.mark.parametrize(
    "folder", ["manuscript", "de"], ids=["translation", "original"]
)
def test_a_file_that_cannot_be_read(tmp_path, monkeypatch, capsys, folder):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n")
    (tmp_path / folder / NAME).chmod(0)

    assert main(["--source-dir", "de"]) == 2
    captured = capsys.readouterr()
    assert captured.err == (f"{PREFIX}cannot read {folder}/{NAME}: Permission denied\n")
    assert captured.out == ""


@pytest.mark.parametrize(
    "options",
    [[], ["--source-dir", "de", "--source-ref", "main"]],
    ids=["no-source", "two-sources"],
)
def test_exactly_one_source_has_to_be_named(tmp_path, monkeypatch, capsys, options):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n")

    with pytest.raises(SystemExit) as stopped:
        main(options)

    assert stopped.value.code == 2
    assert capsys.readouterr().out == ""


# --- the original at a git ref ------------------------------------------------


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def repository(
    tmp_path: Path,
    original: dict[str, str],
    translation: dict[str, str],
    book: str = ".",
) -> Path:
    """A repository whose branch ``original`` holds the original, with the
    translation in the working tree of a second branch. Returns the folder of
    the book."""
    repo = tmp_path / "repo"
    folder = repo / book
    folder.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "original")
    write(folder, original)
    git(repo, "add", "--all")
    git(repo, "commit", "-q", "-m", "the original")
    git(repo, "checkout", "-q", "-b", "translation")
    write(folder, translation)
    return folder


def test_the_original_at_a_ref(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(
        repository(
            tmp_path,
            {"manuscript/a.md": "Eins: 1.\n", "manuscript/sub/b.md": "Zwei: 2.\n"},
            {"manuscript/a.md": "One: 1.\n", "manuscript/sub/b.md": "Two: 3.\n"},
        )
    )

    assert main(["--source-ref", "original"]) == 1
    assert capsys.readouterr().out == (
        "sub/b.md\n"
        "  numbers missing in the translation: 2 (1x)\n"
        "  numbers only in the translation: 3 (1x)\n"
        "files compared with original: 2, with differences: 1\n"
    )


def test_a_book_in_a_folder_of_the_repository(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(
        repository(
            tmp_path,
            {"manuscript/a.md": "Eins: 1.\n", "manuscript/übersicht.md": "Zwei: 2.\n"},
            {"manuscript/a.md": "One: 1.\n", "manuscript/übersicht.md": "Two: 2.\n"},
            book="books/first",
        )
    )

    assert main(["--source-ref", "original"]) == 0
    assert capsys.readouterr().out == (
        "files compared with original: 2, with differences: 0\n"
    )


def test_a_named_file_at_a_ref(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(
        repository(
            tmp_path,
            {"en/a.md": "Eins: 1.\n", "en/b.md": "Zwei: 2.\n"},
            {"en/a.md": "One: 5.\n", "en/b.md": "Two: 2.\n"},
        )
    )

    assert main(["--source-ref", "original", "--root", "en", "b.md"]) == 0
    assert capsys.readouterr().out == (
        "files compared with original: 1, with differences: 0\n"
    )


@pytest.mark.parametrize("detour", [False, True], ids=["absolute", "with-a-detour"])
def test_a_root_that_git_names_otherwise(tmp_path, monkeypatch, capsys, detour):
    book = repository(
        tmp_path, {"manuscript/a.md": "Eins: 1.\n"}, {"manuscript/a.md": "One: 1.\n"}
    )
    monkeypatch.chdir(book)
    root = "manuscript/../manuscript" if detour else str(book / "manuscript")

    assert main(["--source-ref", "original", "--root", root]) == 0
    assert capsys.readouterr().out == (
        "files compared with original: 1, with differences: 0\n"
    )


def test_a_named_file_below_an_absolute_root(tmp_path, monkeypatch, capsys):
    book = repository(
        tmp_path, {"manuscript/a.md": "Eins: 1.\n"}, {"manuscript/a.md": "One: 1.\n"}
    )
    monkeypatch.chdir(book)

    assert (
        main(["--source-ref", "original", "--root", str(book / "manuscript"), "a.md"])
        == 0
    )
    assert capsys.readouterr().out == (
        "files compared with original: 1, with differences: 0\n"
    )


@pytest.mark.parametrize(
    ("options", "start"),
    [
        (["--source-ref", "no-such-ref"], "cannot list manuscript at no-such-ref: "),
        (["--source-ref", "original", "c.md"], "c.md: no original in original\n"),
        (
            ["--source-ref", "original", "--root", "notes"],
            "no Markdown file of the original found in original\n",
        ),
    ],
    ids=["unknown-ref", "file-not-at-the-ref", "no-markdown-file-at-the-ref"],
)
def test_nothing_to_compare_at_a_ref(tmp_path, monkeypatch, capsys, options, start):
    monkeypatch.chdir(
        repository(
            tmp_path,
            {"manuscript/a.md": "Eins.\n", "notes/a.txt": "nichts\n"},
            {"manuscript/a.md": "One.\n"},
        )
    )

    assert main(options) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith(PREFIX + start)
    assert captured.out == ""


def test_without_git_nothing_is_compared(tmp_path, monkeypatch, capsys):
    editions(tmp_path, monkeypatch, "Eins.\n", "One.\n")

    def no_git(*_args, **_kwargs):
        raise FileNotFoundError(2, "No such file or directory", "git")

    monkeypatch.setattr(check_translation.subprocess, "run", no_git)

    assert main(["--source-ref", "original"]) == 2
    assert capsys.readouterr().err == (
        f"{PREFIX}cannot run git: No such file or directory\n"
    )


# --- what mutation testing asked for ---------------------------------------------


def test_a_code_block_that_the_end_of_the_file_closes_is_a_code_block(
    tmp_path, monkeypatch, capsys
):
    editions(
        tmp_path,
        monkeypatch,
        FENCE + "java\nint a = 1;\n// der Zähler\n",
        FENCE + "java\nint a = 1;\n// the counter\n",
    )

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


@pytest.mark.parametrize(
    ("original", "translation"),
    [
        (
            "Siehe https://example.org/set-de\nund mehr dazu.\n",
            "See https://example.org/set-en\nand more on it.\n",
        ),
        (
            "[https://example.org/set-de](https://example.org/set-de)\n",
            "[https://example.org/set-en](https://example.org/set-en)\n",
        ),
    ],
    ids=["a-bare-url-at-the-end-of-a-line", "a-link-that-shows-its-url"],
)
def test_a_target_of_the_config_is_mapped_wherever_it_stands(
    tmp_path, monkeypatch, capsys, original, translation
):
    editions(tmp_path, monkeypatch, original, translation, config=TARGETS)

    assert main(["--source-dir", "de"]) == 0
    assert capsys.readouterr().out == FINE


def test_the_config_file_is_read_as_utf_8_whatever_the_locale(
    tmp_path, monkeypatch, capsys
):
    """Under LC_ALL=C the locale codec is ASCII and cannot carry the umlaut."""
    line = "Die Größe bleibt hier wie sie ist"
    editions(
        tmp_path,
        monkeypatch,
        f"# Titel\n\n{line}\n",
        f"# Title\n\n{line}\n",
        config=f'unchanged:\n  - "{line}"\n',
    )

    with c_locale(monkeypatch):
        status = main(["--source-dir", "de"])

    assert status == 0
    assert capsys.readouterr().out == FINE


# --- the help page -----------------------------------------------------------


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


# Each row: an option whose --help entry must carry some help text; what the
# text says is not asserted (TESTING.md §14.8.1)
OPTIONS_WITH_HELP = [
    pytest.param("--source-ref", id="source-ref"),
    pytest.param("--source-dir", id="source-dir"),
    pytest.param("--root", id="root"),
    pytest.param("--config", id="config"),
]


@pytest.mark.parametrize("flag", OPTIONS_WITH_HELP)
def test_every_option_has_help_text(flag, monkeypatch, capsys):
    assert option_help_text(help_output(monkeypatch, capsys), flag) != ""


def test_the_files_have_help_text(monkeypatch, capsys):
    """The one positional argument, under whatever name the page shows it."""
    out = help_output(monkeypatch, capsys)
    listing = out.split("positional arguments:\n", 1)[1].split("\n\n", 1)[0]
    shown_as = listing.split()[0]

    assert option_help_text(out, shown_as) != ""


def test_help_has_a_description_paragraph(monkeypatch, capsys):
    out = help_output(monkeypatch, capsys)
    paragraphs = [p.strip() for p in out.split("\n\n") if p.strip()]
    assert not paragraphs[1].startswith(("positional arguments:", "options:"))


def test_the_usage_names_the_command(monkeypatch, capsys):
    """The usage names the command as it is installed, whatever program
    started it; under pytest that program is another."""
    out = help_output(monkeypatch, capsys)
    assert out.startswith("usage: manuscripta-check-translation ")


# --- the function and the console script --------------------------------------


def test_compare_gives_the_differences_of_two_texts():
    assert compare("Eins: 1.\n", "One: 1.\n") == []
    assert compare("# A\n\nEins: 1.\n", "One: 2.\n") == [
        "numbers missing in the translation: 1 (1x)",
        "numbers only in the translation: 2 (1x)",
        "heading levels differ: original [1], translation []",
    ]


def test_the_console_script_points_at_the_command():
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["manuscripta-check-translation"] == (
        f"{check_translation.main.__module__}:{check_translation.main.__name__}"
    )
