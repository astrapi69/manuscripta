"""manuscripta-apply-edits: a reviewed list of replacements, whole or not at all.

Each test builds its files below ``tmp_path``, calls ``main`` as the console
script does, and reads the files back.
"""

import pytest

pytestmark = pytest.mark.unit

import json
import os
import re
import tomllib
from pathlib import Path

from manuscripta.markdown import apply_edits
from manuscripta.markdown.apply_edits import main

CHAPTER = "chapters/03-example.md"
CHAPTER_TEXT = "Teh first run took 3 runs.\nThe second took 3 runs too.\n"


def book(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    """A book folder below tmp_path with the given files."""
    root = tmp_path / "book"
    for name, text in (files or {CHAPTER: CHAPTER_TEXT}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return root


def edit_list(tmp_path: Path, edits: object) -> Path:
    """The list of edits as a JSON file below tmp_path."""
    path = tmp_path / "edits.json"
    path.write_text(json.dumps(edits, ensure_ascii=False), encoding="utf-8")
    return path


def run(tmp_path: Path, edits: object, *options: str) -> int:
    root = tmp_path / "book"
    return main([str(edit_list(tmp_path, edits)), "--root", str(root), *options])


def test_each_edit_replaces_its_text_and_the_file_is_written(tmp_path, capsys):
    root = book(tmp_path, {CHAPTER: CHAPTER_TEXT, "preface.md": "A sentense.\n"})

    code = run(
        tmp_path,
        [
            {"file": CHAPTER, "old": "Teh", "new": "The"},
            {"file": "preface.md", "old": "sentense", "new": "sentence"},
        ],
    )

    assert code == 0
    assert (root / CHAPTER).read_text(encoding="utf-8") == (
        "The first run took 3 runs.\nThe second took 3 runs too.\n"
    )
    assert (root / "preface.md").read_text(encoding="utf-8") == "A sentence.\n"
    assert capsys.readouterr().out == "edits applied: 2, files written: 2\n"


def test_an_edit_with_a_count_replaces_that_many_places(tmp_path):
    root = book(tmp_path)

    code = run(
        tmp_path, [{"file": CHAPTER, "old": "3 runs", "new": "5 runs", "count": 2}]
    )

    assert code == 0
    assert (root / CHAPTER).read_text(encoding="utf-8") == (
        "Teh first run took 5 runs.\nThe second took 5 runs too.\n"
    )


def test_the_edits_of_a_file_apply_in_the_order_of_the_list(tmp_path):
    root = book(tmp_path)

    code = run(
        tmp_path,
        [
            {"file": CHAPTER, "old": "Teh", "new": "The very"},
            {"file": CHAPTER, "old": "The very first", "new": "The first"},
        ],
    )

    assert code == 0
    assert (root / CHAPTER).read_text(encoding="utf-8").startswith("The first run")


def test_bytes_outside_a_replaced_text_stay_as_they_are(tmp_path):
    windows_text = "Teh first line.\r\nThe last line without an end"
    root = book(tmp_path, {CHAPTER: windows_text})

    code = run(tmp_path, [{"file": CHAPTER, "old": "Teh", "new": "The"}])

    assert code == 0
    assert (root / CHAPTER).read_bytes() == (
        b"The first line.\r\nThe last line without an end"
    )


def test_a_note_beside_the_three_keys_is_ignored(tmp_path):
    root = book(tmp_path)

    code = run(
        tmp_path,
        [{"file": CHAPTER, "old": "Teh", "new": "The", "note": "typo, reviewer 3"}],
    )

    assert code == 0
    assert (root / CHAPTER).read_text(encoding="utf-8").startswith("The first")


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        pytest.param(
            {"file": CHAPTER, "old": "3 runs", "new": "5 runs"},
            f"{CHAPTER}: old text stands 2 times, the list says 1: '3 runs'",
            id="stands twice, the list says once",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "4 runs", "new": "5 runs"},
            f"{CHAPTER}: old text stands 0 times, the list says 1: '4 runs'",
            id="stands nowhere",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "3 runs", "new": "5 runs", "count": 3},
            f"{CHAPTER}: old text stands 2 times, the list says 3: '3 runs'",
            id="stands less often than the count",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "Teh", "new": "Teh"},
            "old and new are the same",
            id="old equals new",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "", "new": "The"},
            "old is empty",
            id="empty old",
        ),
        pytest.param(
            {"file": CHAPTER, "new": "The"},
            "has no text for 'old'",
            id="no old",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "Teh", "new": 5},
            "has no text for 'new'",
            id="new is no text",
        ),
        pytest.param(
            "Teh becomes The",
            "is no object with file, old and new",
            id="entry is no object",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "Teh", "new": "The", "count": 0},
            "count must be a whole number from 1, got 0",
            id="count zero",
        ),
        pytest.param(
            {"file": CHAPTER, "old": "Teh", "new": "The", "count": True},
            "count must be a whole number from 1, got True",
            id="count is a truth value",
        ),
        pytest.param(
            {"file": "chapters/04-missing.md", "old": "Teh", "new": "The"},
            "chapters/04-missing.md cannot be read",
            id="no such file",
        ),
        pytest.param(
            {"file": "../outside.md", "old": "Teh", "new": "The"},
            "../outside.md is not below",
            id="path leaves the root",
        ),
    ],
)
def test_an_edit_that_does_not_fit_is_named_and_nothing_is_written(
    tmp_path, capsys, edit, reason
):
    root = book(tmp_path, {CHAPTER: CHAPTER_TEXT, "preface.md": "A sentense.\n"})
    (tmp_path / "outside.md").write_text("Teh outside.\n", encoding="utf-8")

    code = run(
        tmp_path,
        [{"file": "preface.md", "old": "sentense", "new": "sentence"}, edit],
    )

    assert code == 1
    out = capsys.readouterr().out
    assert f"edit 2: {reason}" in out
    assert out.endswith("edits that do not fit: 1 of 2, nothing written\n")
    assert (root / "preface.md").read_text(encoding="utf-8") == "A sentense.\n"
    assert (root / CHAPTER).read_text(encoding="utf-8") == CHAPTER_TEXT
    assert (tmp_path / "outside.md").read_text(encoding="utf-8") == "Teh outside.\n"


def test_an_absolute_path_outside_the_root_does_not_fit(tmp_path, capsys):
    book(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("Teh outside.\n", encoding="utf-8")

    code = run(tmp_path, [{"file": str(outside), "old": "Teh", "new": "The"}])

    assert code == 1
    assert "is not below" in capsys.readouterr().out
    assert outside.read_text(encoding="utf-8") == "Teh outside.\n"


def test_a_file_that_is_not_utf_8_does_not_fit(tmp_path, capsys):
    root = book(tmp_path)
    (root / "latin1.md").write_bytes("Größe".encode("latin-1"))

    code = run(tmp_path, [{"file": "latin1.md", "old": "Gr", "new": "gr"}])

    assert code == 1
    assert "edit 1: latin1.md is not UTF-8" in capsys.readouterr().out
    assert (root / "latin1.md").read_bytes() == "Größe".encode("latin-1")


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write a read-only file")
def test_a_file_that_cannot_be_written_does_not_fit(tmp_path, capsys):
    root = book(tmp_path, {CHAPTER: CHAPTER_TEXT, "preface.md": "A sentense.\n"})
    (root / CHAPTER).chmod(0o444)

    code = run(
        tmp_path,
        [
            {"file": "preface.md", "old": "sentense", "new": "sentence"},
            {"file": CHAPTER, "old": "Teh", "new": "The"},
        ],
    )

    assert code == 1
    assert f"edit 2: {CHAPTER} cannot be written" in capsys.readouterr().out
    assert (root / "preface.md").read_text(encoding="utf-8") == "A sentense.\n"


def test_every_edit_that_does_not_fit_is_listed(tmp_path, capsys):
    book(tmp_path)

    code = run(
        tmp_path,
        [
            {"file": CHAPTER, "old": "4 runs", "new": "5 runs"},
            {"file": CHAPTER, "old": "Teh", "new": "The"},
            {"file": CHAPTER, "old": "6 runs", "new": "5 runs"},
        ],
    )

    assert code == 1
    out = capsys.readouterr().out
    assert "edit 1: " in out and "edit 3: " in out and "edit 2: " not in out
    assert out.endswith("edits that do not fit: 2 of 3, nothing written\n")


def test_a_long_old_text_is_shown_shortened(tmp_path, capsys):
    book(tmp_path)
    long_text = "x" * 200

    run(tmp_path, [{"file": CHAPTER, "old": long_text, "new": "y"}])

    out = capsys.readouterr().out
    assert repr("x" * 70) in out
    assert "x" * 71 not in out


def test_check_reports_and_writes_nothing(tmp_path, capsys):
    root = book(tmp_path)

    code = run(tmp_path, [{"file": CHAPTER, "old": "Teh", "new": "The"}], "--check")

    assert code == 0
    assert (root / CHAPTER).read_text(encoding="utf-8") == CHAPTER_TEXT
    assert capsys.readouterr().out == (
        "edits that fit: 1, files: 1, nothing written (--check)\n"
    )


def test_check_fails_on_an_edit_that_does_not_fit(tmp_path):
    book(tmp_path)

    code = run(tmp_path, [{"file": CHAPTER, "old": "4 runs", "new": "5"}], "--check")

    assert code == 1


def test_without_root_the_files_are_read_below_the_current_directory(
    tmp_path, monkeypatch
):
    root = book(tmp_path)
    monkeypatch.chdir(root)

    code = main(
        [str(edit_list(tmp_path, [{"file": CHAPTER, "old": "Teh", "new": "The"}]))]
    )

    assert code == 0
    assert (root / CHAPTER).read_text(encoding="utf-8").startswith("The first")


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        pytest.param("[{", "is no JSON in UTF-8", id="no JSON"),
        pytest.param('{"file": "a"}', "must hold a JSON list", id="no list"),
        pytest.param("[]", "holds no edit", id="empty list"),
    ],
)
def test_a_list_that_cannot_be_read_stops_with_its_own_exit_code(
    tmp_path, capsys, content, reason
):
    root = book(tmp_path)
    list_path = tmp_path / "edits.json"
    list_path.write_text(content, encoding="utf-8")

    code = main([str(list_path), "--root", str(root)])

    assert code == 2
    captured = capsys.readouterr()
    assert reason in captured.err
    assert str(list_path) in captured.err
    assert captured.out == ""


def test_a_missing_list_stops_with_its_own_exit_code(tmp_path, capsys):
    root = book(tmp_path)

    code = main([str(tmp_path / "no-such-list.json"), "--root", str(root)])

    assert code == 2
    assert "no-such-list.json" in capsys.readouterr().err


def test_a_root_that_is_no_directory_stops_with_its_own_exit_code(tmp_path, capsys):
    list_path = edit_list(tmp_path, [{"file": CHAPTER, "old": "Teh", "new": "The"}])

    code = main([str(list_path), "--root", str(tmp_path / "no-such-book")])

    assert code == 2
    assert "no-such-book" in capsys.readouterr().err


def test_each_edit_that_does_not_fit_has_a_line_of_its_own(tmp_path, capsys):
    book(tmp_path)

    code = run(
        tmp_path,
        [
            {"file": CHAPTER, "old": "4 runs", "new": "5 runs"},
            {"file": CHAPTER, "old": "6 runs", "new": "5 runs"},
        ],
    )

    assert code == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("edit 1: ") and "4 runs" in lines[0]
    assert lines[1].startswith("edit 2: ") and "6 runs" in lines[1]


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


# Each row: an argument whose --help entry must carry some help text; what the
# text says is not asserted (TESTING.md §14.8.1)
OPTIONS_WITH_HELP = [
    pytest.param("edits", id="edits"),
    pytest.param("--root", id="root"),
    pytest.param("--check", id="check"),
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
    assert out.startswith("usage: manuscripta-apply-edits ")


# --- the console script -------------------------------------------------------


def test_the_console_script_points_at_the_command():
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["manuscripta-apply-edits"] == (
        f"{apply_edits.main.__module__}:{apply_edits.main.__name__}"
    )
