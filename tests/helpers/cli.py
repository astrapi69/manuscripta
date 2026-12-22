"""Helpers for the tests of the command-line entry points: the ``--help``
page of a command, the help text of one of its options, and a block that
runs under the C locale."""

from __future__ import annotations

import locale
import re
from contextlib import contextmanager

import pytest


@contextmanager
def c_locale(monkeypatch):
    """The C locale for the block: its codec is ASCII, so a file read or
    written with the locale default instead of the encoding given cannot
    carry an umlaut or any other non-ASCII text."""
    saved = locale.setlocale(locale.LC_ALL)
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    locale.setlocale(locale.LC_ALL, "C")
    try:
        yield
    finally:
        locale.setlocale(locale.LC_ALL, saved)


def help_page(entry, monkeypatch, capsys) -> str:
    """The --help page of a command, rendered wide enough that no entry
    wraps. ``entry`` takes the arguments as a list (``main``, or the
    function that parses them) and leaves with exit code 0."""
    monkeypatch.setenv("COLUMNS", "200")
    with pytest.raises(SystemExit) as exit_info:
        entry(["--help"])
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
