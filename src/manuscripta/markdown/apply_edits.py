"""Apply a reviewed list of text replacements, whole or not at all.

A review of a manuscript ends in a list of corrections: in this file, this
text becomes that text. This command applies such a list the way it was
read. Every old text has to stand in its file exactly as often as the list
says (once, unless the edit names a count) when its turn comes; the edits of
one file apply in the order of the list, each to the result of the one
before. When one edit does not fit, every edit that does not fit is listed
and no file is written, as ``git apply`` fails a whole patch when one of its
hunks does not apply.

The list is a JSON file::

    [
      {"file": "manuscript/chapters/03-example.md", "old": "teh", "new": "the"},
      {"file": "manuscript/chapters/03-example.md", "old": "3 runs",
       "new": "5 runs", "count": 2}
    ]

``file`` is a path below the root (``--root``, by default the current
directory). Other keys of an edit, such as a note on its reason, are
ignored, so the list can stay as the record of what was changed and why.
The files are read and written as UTF-8, and every byte outside a replaced
text stays as it is, line endings included.

Usage::

    manuscripta-apply-edits review/edits.json
    manuscripta-apply-edits review/edits.json --root ../book --check

Exit codes: 0 every edit fits (and, without ``--check``, is applied); 1 at
least one edit does not fit, nothing was written; 2 there is nothing to
apply the list to or no list (no file, no JSON, no list, an empty list, a
root that is no directory).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

EXIT_FITS = 0
EXIT_DOES_NOT_FIT = 1
EXIT_NOTHING_TO_APPLY = 2

# How much of an old text a message shows
SHOWN = 70


class EditListError(ValueError):
    """There is no list of edits to apply, or nothing to apply it to."""


@dataclass(frozen=True)
class Edit:
    """One replacement: ``old`` stands ``count`` times in ``file``, and
    becomes ``new``."""

    file: str
    old: str
    new: str
    count: int = 1


@dataclass
class Outcome:
    """What a list comes to: the new texts of its files, and the reasons why
    edits do not fit."""

    edits: int
    texts: dict[Path, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def read_entries(list_path: Path) -> list[object]:
    """The entries of the list as the JSON file has them."""
    try:
        entries = json.loads(list_path.read_bytes().decode("utf-8"))
    except OSError as error:
        raise EditListError(
            f"cannot read the list of edits {list_path}: {error.strerror}"
        ) from None
    except ValueError as error:
        raise EditListError(f"{list_path} is no JSON in UTF-8: {error}") from None
    if not isinstance(entries, list):
        raise EditListError(
            f"{list_path} must hold a JSON list of edits, "
            f"got {type(entries).__name__}"
        )
    if not entries:
        raise EditListError(f"{list_path} holds no edit")
    return entries


def as_edit(entry: object) -> Edit | str:
    """The entry as an edit, or the reason why it is none."""
    if not isinstance(entry, dict):
        return "is no object with file, old and new"
    for key in ("file", "old", "new"):
        if not isinstance(entry.get(key), str):
            return f"has no text for {key!r}"
    count = entry.get("count", 1)
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        return f"count must be a whole number from 1, got {count!r}"
    if not entry["old"]:
        return "old is empty"
    if entry["old"] == entry["new"]:
        return "old and new are the same"
    return Edit(entry["file"], entry["old"], entry["new"], count)


def file_below(root: Path, name: str) -> Path | None:
    """The file an edit names, or None when its path leaves the root."""
    path = (root / name).resolve()
    return path if path.is_relative_to(root.resolve()) else None


def read_for_edit(path: Path, name: str) -> str:
    """The text of a file that can be written back; ValueError names why
    it cannot be edited."""
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError as error:
        raise ValueError(f"{name} cannot be read: {error.strerror}") from None
    except UnicodeDecodeError:
        raise ValueError(f"{name} is not UTF-8") from None
    if not os.access(path, os.W_OK):
        raise ValueError(f"{name} cannot be written")
    return text


def fit_entry(root: Path, entry: object, texts: dict[Path, str]) -> str | None:
    """Apply one entry to the texts in memory; the reason when it does not
    fit."""
    edit = as_edit(entry)
    if isinstance(edit, str):
        return edit
    path = file_below(root, edit.file)
    if path is None:
        return f"{edit.file} is not below {root}"
    if path not in texts:
        try:
            texts[path] = read_for_edit(path, edit.file)
        except ValueError as error:
            return str(error)
    found = texts[path].count(edit.old)
    if found != edit.count:
        return (
            f"{edit.file}: old text stands {found} times, the list says "
            f"{edit.count}: {edit.old[:SHOWN]!r}"
        )
    texts[path] = texts[path].replace(edit.old, edit.new)
    return None


def fit_edits(root: Path, entries: Sequence[object]) -> Outcome:
    """Apply the entries in memory, in the order of the list; no file is
    written."""
    outcome = Outcome(edits=len(entries))
    for number, entry in enumerate(entries, start=1):
        problem = fit_entry(root, entry, outcome.texts)
        if problem:
            outcome.problems.append(f"edit {number}: {problem}")
    return outcome


def write_texts(texts: dict[Path, str]) -> None:
    """Write the new texts, byte for byte as they are."""
    for path, text in texts.items():
        path.write_bytes(text.encode("utf-8"))


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="manuscripta-apply-edits",
        description="Apply a reviewed list of text replacements: each old text "
        "has to stand exactly as often as the list says, and when one edit "
        "does not fit, no file is written.",
    )
    parser.add_argument(
        "edits",
        type=Path,
        help='the list: a JSON file [{"file": ..., "old": ..., "new": ...}, ...], '
        'an edit may name a "count" (default 1)',
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="the folder the file paths of the list start from "
        "(default: the current directory)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report whether every edit fits, and write nothing",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root if args.root is not None else Path.cwd()
    try:
        if not root.is_dir():
            raise EditListError(f"the root {root} is no directory")
        entries = read_entries(args.edits)
    except EditListError as error:
        print(f"manuscripta-apply-edits: {error}", file=sys.stderr)
        return EXIT_NOTHING_TO_APPLY
    outcome = fit_edits(root, entries)
    if outcome.problems:
        print("\n".join(outcome.problems))
        print(
            f"edits that do not fit: {len(outcome.problems)} of "
            f"{outcome.edits}, nothing written"
        )
        return EXIT_DOES_NOT_FIT
    if args.check:
        print(
            f"edits that fit: {outcome.edits}, files: {len(outcome.texts)}, "
            "nothing written (--check)"
        )
        return EXIT_FITS
    write_texts(outcome.texts)
    print(f"edits applied: {outcome.edits}, files written: {len(outcome.texts)}")
    return EXIT_FITS


if __name__ == "__main__":
    raise SystemExit(main())
