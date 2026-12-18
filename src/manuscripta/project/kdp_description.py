"""Check and convert the book description for KDP.

``manuscripta-init`` creates ``config/book-description.html``, the text of
the book's page in the shop. KDP takes only a small subset of HTML in it and
refuses the whole description, not only the offending part, when it holds
anything else. This command checks the file against the rules and converts
what can be converted without a decision.

The rules, from KDP's help page "Supported HTML for Book Description"
(https://kdp.amazon.com/en_US/help/topic/G201189630, read 2026-12-18) and
from descriptions KDP refused:

- tags: only ``br``, ``p``, ``b``, ``em``, ``i``, ``u``, ``h4``, ``h5``,
  ``h6``, ``ol``, ``ul`` and ``li``; a comment and a declaration are no such
  tag;
- attributes: none;
- angle brackets: none that opens no tag, such as ``<>``, ``<<``, ``< text``
  or ``>>``; a single ``>`` after text passes, as the page allows it;
- emojis: none. An emoji is a character Unicode shows as an emoji by default
  (the property Emoji_Presentation), any character of the pictograph blocks
  U+1F000 to U+1FAFF, the variation selector U+FE0F that asks for the emoji
  form of the character before it, and the keycap U+20E3. A symbol such as
  U+2713 CHECK MARK is no emoji;
- characters that cannot be seen: none. These are the control characters
  other than tab and line end, the format characters such as U+200B ZERO
  WIDTH SPACE, U+00AD SOFT HYPHEN and the byte order mark, and the line and
  paragraph separators (the Unicode categories Cc, Cf, Zl and Zp). A no-break
  space is white space a reader sees and passes;
- length: at most 4,000 characters, counted with the tags and the white
  space, the line end at the end of the file included, since KDP counts
  what is pasted.

With ``--dashes`` the check also reports en and em dashes. KDP takes them;
a house style may not.

``--fix`` converts the file in place and keeps what a reader sees: ``h1``
to ``h3`` become ``h4``, ``strong`` becomes ``b``, the paragraphs and the
bare text of a ``blockquote`` become italic paragraphs, ``hr`` is dropped,
``a`` is reduced to its text, attributes, comments and declarations are
removed, an emoji of the bundled map becomes its symbol, the characters
that cannot be seen and empty brackets are removed, white space is
collapsed and every block stands on its own line. Whatever the conversion
cannot decide stays and is reported: another tag, an emoji the map does not
know, a bracket that opens no tag, a description that is too long, and
dashes, which are never rewritten. Character references such as ``&amp;``
are left as written.

Usage::

    manuscripta-kdp-description
    manuscripta-kdp-description --fix config/book-description.html
    manuscripta-kdp-description --check --dashes config/book-description.html

Exit codes: 0 the description breaks no rule; 1 it breaks one, after
``--fix`` one the conversion could not mend; 2 nothing was checked: no file
at the path, a file that is no UTF-8 text or cannot be written, an empty
description, or one the conversion would leave empty, which is not written.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Mapping, Sequence

from manuscripta.markdown.emojis import (
    load_mapping_from_module,
    replace_emojis_in_text,
)

DEFAULT_FILE = "config/book-description.html"
LIMIT = 4000
ALLOWED_TAGS = frozenset(
    {"br", "p", "b", "em", "i", "u", "h4", "h5", "h6", "ol", "ul", "li"}
)

EXIT_BREAKS_NO_RULE = 0
EXIT_BREAKS_A_RULE = 1
EXIT_NOTHING_CHECKED = 2

# The rules, in the order of the report.
TAGS = "tags"
ATTRIBUTES = "attributes"
BRACKETS = "brackets"
EMOJIS = "emojis"
UNSEEN = "unseen"
DASHES = "dashes"
LENGTH = "length"

HEADINGS = {
    TAGS: "tags KDP does not take",
    ATTRIBUTES: "attributes",
    BRACKETS: "angle brackets that open no tag",
    EMOJIS: "emojis",
    UNSEEN: "characters that cannot be seen",
    DASHES: "dashes",
}

# The property Emoji_Presentation below U+10000, from emoji-data.txt of
# Unicode 18.0.0 (https://www.unicode.org/Public/UCD/latest/ucd/emoji/emoji-data.txt,
# dated 2026-01-30). Every entry of that property above U+FFFF lies in
# U+1F004 to U+1FAFA, inside PICTOGRAPHS.
EMOJI_PRESENTATION = (
    (0x231A, 0x231B),
    (0x23E9, 0x23EC),
    (0x23F0, 0x23F0),
    (0x23F3, 0x23F3),
    (0x25FD, 0x25FE),
    (0x2614, 0x2615),
    (0x2648, 0x2653),
    (0x267F, 0x267F),
    (0x2693, 0x2693),
    (0x26A1, 0x26A1),
    (0x26AA, 0x26AB),
    (0x26BD, 0x26BE),
    (0x26C4, 0x26C5),
    (0x26CE, 0x26CE),
    (0x26D4, 0x26D4),
    (0x26EA, 0x26EA),
    (0x26F2, 0x26F3),
    (0x26F5, 0x26F5),
    (0x26FA, 0x26FA),
    (0x26FD, 0x26FD),
    (0x2705, 0x2705),
    (0x270A, 0x270B),
    (0x2728, 0x2728),
    (0x274C, 0x274C),
    (0x274E, 0x274E),
    (0x2753, 0x2755),
    (0x2757, 0x2757),
    (0x2795, 0x2797),
    (0x27B0, 0x27B0),
    (0x27BF, 0x27BF),
    (0x2B1B, 0x2B1C),
    (0x2B50, 0x2B50),
    (0x2B55, 0x2B55),
)
PICTOGRAPHS = (0x1F000, 0x1FAFF)
VARIATION_SELECTOR_16 = "\ufe0f"
KEYCAP = "\u20e3"

REMOVED_CATEGORIES = frozenset({"Cc", "Cf"})
SEPARATOR_CATEGORIES = frozenset({"Zl", "Zp"})
WHITE = " \t\n\r"
DASH_CHARACTERS = "\u2013\u2014"

# The conversion.
RENAMED = {"h1": "h4", "h2": "h4", "h3": "h4", "strong": "b"}
REDUCED_TO_TEXT = frozenset({"a"})
DROPPED = frozenset({"hr"})
QUOTE = "blockquote"
PARAGRAPH = "p"
BLOCKS = ("p", "h4", "h5", "h6", "ul", "ol", "li")

TEXT = "text"
START = "start"
END = "end"
COMMENT = "comment"
DECLARATION = "declaration"

# A comment, a declaration or processing instruction, or a tag. A quoted
# attribute value may hold ">"; an unquoted "<" ends the try, so that a tag
# that never closes is text and its bracket is reported.
MARKUP = re.compile(
    r"""
      (?P<comment><!--.*?-->)
    | (?P<declaration><[!?][^>]*>)
    | <(?P<end>/?)(?P<name>[a-zA-Z][^\s/<>]*)
      (?P<rest>(?:[^<>"']|"[^"]*"|'[^']*')*)>
    """,
    re.DOTALL | re.VERBOSE,
)
STRAY_BRACKET = re.compile(r"<|>>+")
EMPTY_BRACKETS = re.compile(r"<[ \t\n\r]*>")
_BLOCK_NAMES = "|".join(BLOCKS)
RUN_OF_WHITE = re.compile(r"[ \t\n\r]+")
AROUND_A_BLOCK = re.compile(rf"[ \t\n\r]*(</?(?:{_BLOCK_NAMES})>|<br>)[ \t\n\r]*")
END_OF_A_LINE = re.compile(rf"(</(?:{_BLOCK_NAMES})>|<(?:ul|ol)>)")


class NothingChecked(Exception):
    """The description could not be read or written; the message says why."""


@dataclass(frozen=True)
class Token:
    """A piece of the description: text as written, or the name of a tag."""

    kind: str
    value: str
    line: int
    attributes: bool = False


@dataclass(frozen=True)
class Finding:
    """One place where the description breaks a rule."""

    rule: str
    line: int
    what: str = ""


def tokens(text: str) -> Iterator[Token]:
    """The text and the markup of a description, in order, each with its line."""
    position = 0
    line = 1
    for found in MARKUP.finditer(text):
        if found.start() > position:
            yield Token(TEXT, text[position : found.start()], line)
            line += text.count("\n", position, found.start())
        if found.group("comment"):
            yield Token(COMMENT, COMMENT, line)
        elif found.group("declaration"):
            yield Token(DECLARATION, DECLARATION, line)
        else:
            yield Token(
                END if found.group("end") else START,
                found.group("name").lower(),
                line,
                bool(found.group("rest").strip(WHITE + "/")),
            )
        line += text.count("\n", found.start(), found.end())
        position = found.end()
    if position < len(text):
        yield Token(TEXT, text[position:], line)


def is_emoji(char: str) -> bool:
    """Whether a character is an emoji or asks for the emoji form of another."""
    code = ord(char)
    return (
        char in (VARIATION_SELECTOR_16, KEYCAP)
        or PICTOGRAPHS[0] <= code <= PICTOGRAPHS[1]
        or any(first <= code <= last for first, last in EMOJI_PRESENTATION)
    )


def cannot_be_seen(char: str) -> bool:
    """Whether a reader cannot see the character: a control, a format
    character or a line or paragraph separator."""
    if char in WHITE:
        return False
    category = unicodedata.category(char)
    return category in REMOVED_CATEGORIES or category in SEPARATOR_CATEGORIES


def describe(char: str) -> str:
    """``U+200B ZERO WIDTH SPACE``; a control character has no name."""
    name = unicodedata.name(char, "(a control character)")
    return f"U+{ord(char):04X} {name}"


def findings(text: str, dashes: bool = False) -> list[Finding]:
    """Every place where a description breaks a rule."""
    found: list[Finding] = []
    for token in tokens(text):
        if token.kind == TEXT:
            for stray in STRAY_BRACKET.finditer(token.value):
                line = token.line + token.value.count("\n", 0, stray.start())
                found.append(Finding(BRACKETS, line))
            continue
        if token.kind != START and token.kind != END:
            found.append(Finding(TAGS, token.line, token.value))
        elif token.value not in ALLOWED_TAGS:
            found.append(Finding(TAGS, token.line, token.value))
        if token.attributes:
            found.append(Finding(ATTRIBUTES, token.line, token.value))
    for number, line_text in enumerate(text.split("\n"), start=1):
        for char in line_text:
            if is_emoji(char):
                found.append(Finding(EMOJIS, number, describe(char)))
            elif cannot_be_seen(char):
                found.append(Finding(UNSEEN, number, describe(char)))
            elif dashes and char in DASH_CHARACTERS:
                found.append(Finding(DASHES, number, describe(char)))
    if len(text) > LIMIT:
        found.append(Finding(LENGTH, 0))
    return found


def _lines(numbers: Iterable[int]) -> str:
    ordered = sorted(set(numbers))
    word = "line" if len(ordered) == 1 else "lines"
    return f"{word} {', '.join(str(number) for number in ordered)}"


def report(found: Sequence[Finding], length: int) -> list[str]:
    """One line per broken rule: what breaks it and on which lines."""
    lines: list[str] = []
    for rule, heading in HEADINGS.items():
        places: dict[str, list[int]] = {}
        for finding in found:
            if finding.rule == rule:
                places.setdefault(finding.what, []).append(finding.line)
        if not places:
            continue
        if rule == BRACKETS:
            lines.append(f"{heading}: {_lines(places[''])}")
            continue
        named = ", ".join(f"{what} ({_lines(places[what])})" for what in sorted(places))
        lines.append(f"{heading}: {named}")
    if any(finding.rule == LENGTH for finding in found):
        lines.append(
            f"length: {length} characters with tags and white space, "
            f"{length - LIMIT} over the limit of {LIMIT}"
        )
    return lines


def summary(found: Sequence[Finding], length: int) -> str:
    broken = len({finding.rule for finding in found})
    return (
        f"description checked: {length} characters, limit {LIMIT}, "
        f"rules broken: {broken}"
    )


class _Writer:
    """Writes the tags of a description as KDP takes them.

    Inside a ``blockquote`` a paragraph, and text that stands in no
    paragraph, is written as an italic paragraph; a list or a heading in a
    quote stays what it is.
    """

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.quotes = 0  # the quotes that are open
        self.blocks = 0  # the lists, items and headings open inside a quote
        self.italic = False  # an italic paragraph of a quote is open

    def _open(self) -> None:
        self.parts.append("<p><i>")
        self.italic = True

    def _close(self) -> None:
        if self.italic:
            self.parts.append("</i></p>")
            self.italic = False

    def start(self, name: str) -> None:
        if name == QUOTE:
            self._close()
            self.quotes += 1
            return
        if name in DROPPED or name in REDUCED_TO_TEXT:
            return
        name = RENAMED.get(name, name)
        if self.quotes:
            if name == PARAGRAPH and not self.blocks:
                self._close()
                self._open()
                return
            if name in BLOCKS:
                self._close()
                self.blocks += 1
            elif not self.blocks and not self.italic:
                self._open()
        self.parts.append(f"<{name}>")

    def end(self, name: str) -> None:
        if name == QUOTE:
            self._close()
            self.quotes = max(0, self.quotes - 1)
            if not self.quotes:
                self.blocks = 0
            return
        if name in DROPPED or name in REDUCED_TO_TEXT:
            return
        name = RENAMED.get(name, name)
        if self.quotes:
            if name == PARAGRAPH and not self.blocks:
                self._close()
                return
            if name in BLOCKS:
                self._close()
                self.blocks = max(0, self.blocks - 1)
        self.parts.append(f"</{name}>")

    def text(self, written: str) -> None:
        written = EMPTY_BRACKETS.sub("", written)
        if self.quotes and not self.blocks and not self.italic and written.strip(WHITE):
            self._open()
        self.parts.append(written)


def _lay_out(text: str) -> str:
    """Collapse the white space and put every block on its own line."""
    text = RUN_OF_WHITE.sub(" ", text)
    text = AROUND_A_BLOCK.sub(r"\1", text)
    text = END_OF_A_LINE.sub(r"\1\n", text)
    lines = [line.strip(WHITE) for line in text.split("\n")]
    return "".join(f"{line}\n" for line in lines if line)


def convert(text: str, emojis: Mapping[str, str]) -> str:
    """The description as KDP takes it, as far as no decision is needed."""
    text, _ = replace_emojis_in_text(text, dict(emojis))
    text = text.replace(VARIATION_SELECTOR_16, "")
    kept: list[str] = []
    for char in text:
        if char in WHITE:
            kept.append(char)
            continue
        category = unicodedata.category(char)
        if category in SEPARATOR_CATEGORIES:
            kept.append(" ")
        elif category not in REMOVED_CATEGORIES:
            kept.append(char)
    writer = _Writer()
    for token in tokens("".join(kept)):
        if token.kind == TEXT:
            writer.text(token.value)
        elif token.kind == START:
            writer.start(token.value)
        elif token.kind == END:
            writer.end(token.value)
    return _lay_out("".join(writer.parts))


def read(path: Path) -> str:
    """The description at the path; NothingChecked when there is none."""
    if not path.is_file():
        raise NothingChecked(f"no file at {path}, nothing was checked")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise NothingChecked(f"{path} is not UTF-8 text, nothing was checked")
    except OSError as error:
        raise NothingChecked(f"{path} cannot be read ({error}), nothing was checked")
    if not text.strip(WHITE):
        raise NothingChecked(f"{path} is empty, nothing was checked")
    return text


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="manuscripta-kdp-description",
        description=(
            "Check the book description against what KDP takes, or convert it. "
            "Exit status 0: it breaks no rule; 1: it breaks one; "
            "2: nothing was checked."
        ),
    )
    parser.add_argument(
        "file",
        nargs="?",
        default=DEFAULT_FILE,
        help=f"the description (default: {DEFAULT_FILE})",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="report the rules the description breaks and write nothing (the default)",
    )
    mode.add_argument(
        "--fix",
        action="store_true",
        help="convert the file in place, then report what the conversion left",
    )
    parser.add_argument(
        "--dashes",
        action="store_true",
        help="also report en and em dashes, which KDP takes and a house style may not",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    path = Path(args.file)
    try:
        text = read(path)
        if args.fix:
            converted = convert(text, load_mapping_from_module(None))
            if not converted:
                raise NothingChecked(
                    f"{path} holds nothing a reader sees, nothing was converted"
                )
            if converted == text:
                print("description not changed: nothing to convert")
            else:
                try:
                    path.write_text(converted, encoding="utf-8")
                except OSError as error:
                    raise NothingChecked(
                        f"{path} cannot be written ({error}), nothing was converted"
                    )
                print(
                    f"description converted: {len(text)} characters before, "
                    f"{len(converted)} after"
                )
                text = converted
    except NothingChecked as nothing:
        print(f"manuscripta-kdp-description: {nothing}", file=sys.stderr)
        return EXIT_NOTHING_CHECKED
    found = findings(text, dashes=args.dashes)
    for line in report(found, len(text)):
        print(line)
    print(summary(found, len(text)))
    return EXIT_BREAKS_A_RULE if found else EXIT_BREAKS_NO_RULE


if __name__ == "__main__":
    raise SystemExit(main())
