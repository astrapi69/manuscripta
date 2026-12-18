"""Check that a translation kept what its original holds beside the words.

A translation may change every word of a manuscript, but no number, no code,
no link target and no structure. For each Markdown file of the original the
command reads the file of the same path in the translation and reports:

- numbers outside code that one side has and the other lacks. They count by
  their digits, so separators and the order of a date may differ: ``1.347``
  and ``1,347`` both count as 1 and 347;
- fenced code blocks that differ outside their comments. A comment may be
  translated, by the comment syntax of the block's language, and so may the
  words of a formula inside ``\\text{...}``;
- inline code, link targets and bare URLs that differ. A link to an
  ``#anchor`` may differ, since headings are translated;
- the levels of the headings in their order, and the number of table rows;
- lines of prose that stand letter for letter in both: a line that nobody
  translated passes every check above. A line counts when it holds four
  words or more outside code, link targets and HTML tags, two of them not
  beginning with a capital letter, since a row of names stands in both
  editions by right; what lies in an HTML comment does not count.

No check knows a language. The original comes from a git ref
(``--source-ref``, since each edition of a book lives on its own branch) or
from a directory (``--source-dir``); the translation is read below ``--root``.

What differs between the editions on purpose stands in a file of the book,
``config/translation-check.yaml``::

    targets:      # link targets and inline code that differ by edition
      "https://example.org/set-de": "https://example.org/set-en"
    wording:      # text in code that the translation words in its language
      - source: '(\\d+) von (\\d+) erkannt'
        translation: '\\1 of \\2 detected'
    unchanged:    # lines that stand in both editions on purpose
      - "Mutation Testing in Practice and its companion project"

A ``wording`` is a regular expression matched in the original's code blocks,
inline code and link targets, and what the translation has in its place.

Exit codes:

- 0: no difference;
- 1: a difference, or a file the translation lacks;
- 2: nothing could be compared (no original, no file, a file or a config
  file that cannot be read).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Protocol, TypeVar

import yaml

DEFAULT_ROOT = "manuscript"
DEFAULT_CONFIG = "config/translation-check.yaml"
CONFIG_KEYS = frozenset({"targets", "wording", "unchanged"})
WORDING_KEYS = frozenset({"source", "translation"})
UNCHANGED_WORDS = 4
UNCHANGED_PLAIN_WORDS = 2
COMMENT_OPENS = "<!--"
COMMENT_CLOSES = "-->"

EXIT_NO_DIFFERENCE = 0
EXIT_DIFFERENCE = 1
EXIT_CANNOT_COMPARE = 2

T = TypeVar("T", str, int)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([\w+-]*)")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK_TARGET = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
BARE_URL = re.compile(r"https?://[^\s)>\]]+")
ANCHOR = re.compile(r"\{#[^}]*\}")
HEADING = re.compile(r"^(#{1,6})\s")
DIGITS = re.compile(r"\d+")
HTML_TAG = re.compile(r"<[a-zA-Z/!][^>]*>?")
MAIL_ADDRESS = re.compile(r"\S+@\S+")
WORD = re.compile(r"[^\W\d_]{2,}")

SLASH_COMMENTS = frozenset(
    {
        "java",
        "kotlin",
        "groovy",
        "gradle",
        "javascript",
        "js",
        "typescript",
        "ts",
        "c",
        "cpp",
    }
)
MARKUP_COMMENTS = frozenset({"xml", "html", "pom"})
HASH_COMMENTS = frozenset(
    {
        "bash",
        "sh",
        "shell",
        "console",
        "yaml",
        "yml",
        "properties",
        "toml",
        "python",
        "ini",
    }
)
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
LINE_COMMENT = re.compile(r"(?m)(^|\s)//.*$")
MARKUP_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HASH_COMMENT = re.compile(r"(?m)(^|\s)#(?!!).*$")
# In a formula, the words inside \text{...} are prose that the reader sees.
FORMULA = frozenset({"latex", "tex", "math"})
FORMULA_TEXT = re.compile(r"\\text\{[^}]*\}")


class CannotCompare(Exception):
    """Nothing can be compared; the message says why."""


@dataclass(frozen=True)
class Exceptions:
    """What differs between the editions of one book on purpose."""

    targets: Mapping[str, str] = field(default_factory=dict)
    wording: tuple[tuple[re.Pattern[str], str], ...] = ()
    unchanged: frozenset[str] = frozenset()

    def worded(self, text: str) -> str:
        """Code of the original as the translation must word it."""
        for pattern, replacement in self.wording:
            text = pattern.sub(replacement, text)
        return text

    def target(self, target: str) -> str:
        """A link target or inline code of the original as the translation
        must have it."""
        return self.worded(self.targets.get(target, target))


NO_EXCEPTIONS = Exceptions()


@dataclass
class CodeBlock:
    language: str
    text: str


@dataclass
class Parsed:
    """A Markdown file as prose lines, each with its line number, and fenced
    code blocks."""

    prose: list[tuple[int, str]] = field(default_factory=list)
    code: list[CodeBlock] = field(default_factory=list)


def parse(markdown: str) -> Parsed:
    """Split Markdown into prose lines and fenced code blocks."""
    parsed = Parsed()
    fence: str | None = None
    language = ""
    block: list[str] = []
    for number, line in enumerate(markdown.splitlines(), start=1):
        if fence is None:
            match = FENCE.match(line)
            if match:
                fence, language, block = match.group(1), match.group(2).lower(), []
            else:
                parsed.prose.append((number, line))
        elif closes(line, fence):
            parsed.code.append(CodeBlock(language, "\n".join(block)))
            fence = None
        else:
            block.append(line)
    if fence is not None:
        parsed.code.append(CodeBlock(language, "\n".join(block)))
    return parsed


def closes(line: str, fence: str) -> bool:
    """Whether the line closes the code block that the fence opened."""
    stripped = line.strip()
    return stripped.startswith(fence) and not stripped.strip(fence[0])


def without_comments(block: CodeBlock) -> list[str]:
    """The lines of a code block without comments, formula words and blank
    lines."""
    text = block.text
    if block.language in FORMULA:
        text = FORMULA_TEXT.sub(r"\\text{}", text)
    elif block.language in SLASH_COMMENTS:
        text = LINE_COMMENT.sub(r"\1", BLOCK_COMMENT.sub("", text))
    elif block.language in MARKUP_COMMENTS:
        text = MARKUP_COMMENT.sub("", text)
    elif block.language in HASH_COMMENTS:
        text = HASH_COMMENT.sub(r"\1", text)
    return [line.rstrip() for line in text.splitlines() if line.strip()]


@dataclass
class Facts:
    """What a translation must keep, taken from one Markdown file."""

    numbers: Counter[int]
    inline_code: Counter[str]
    links: Counter[str]
    headings: list[int]
    table_rows: int
    code: list[CodeBlock]
    prose: list[tuple[int, str]]


def facts(markdown: str) -> Facts:
    parsed = parse(markdown)
    lines = [line for _number, line in parsed.prose]
    prose = "\n".join(lines)
    inline_code = Counter(match.group(2) for match in INLINE_CODE.finditer(prose))
    prose = INLINE_CODE.sub(" ", prose)
    targets = [match.group(1) for match in LINK_TARGET.finditer(prose)]
    prose = LINK_TARGET.sub("] ", prose)
    targets += BARE_URL.findall(prose)
    prose = ANCHOR.sub(" ", BARE_URL.sub(" ", prose))
    return Facts(
        numbers=Counter(int(digits) for digits in DIGITS.findall(prose)),
        inline_code=inline_code,
        links=Counter(target for target in targets if not target.startswith("#")),
        headings=[len(m.group(1)) for line in lines if (m := HEADING.match(line))],
        table_rows=sum(1 for line in lines if line.lstrip().startswith("|")),
        code=parsed.code,
        prose=parsed.prose,
    )


def render(counter: Counter[T]) -> str:
    return ", ".join(
        f"{item} ({count}x)"
        for item, count in sorted(counter.items(), key=lambda kv: str(kv[0]))
    )


def counter_problems(
    what: str, original: Counter[T], translation: Counter[T]
) -> list[str]:
    problems: list[str] = []
    missing = original - translation
    extra = translation - original
    if missing:
        problems.append(f"{what} missing in the translation: {render(missing)}")
    if extra:
        problems.append(f"{what} only in the translation: {render(extra)}")
    return problems


def words_of(line: str) -> list[str]:
    """The words of a prose line outside inline code, link targets, anchors,
    mail addresses and HTML tags."""
    line = INLINE_CODE.sub(" ", line)
    line = LINK_TARGET.sub("] ", line)
    line = ANCHOR.sub(" ", BARE_URL.sub(" ", line))
    line = HTML_TAG.sub(" ", MAIL_ADDRESS.sub(" ", line))
    return WORD.findall(line)


def reads_as_prose(line: str) -> bool:
    """Whether a line holds enough words to be a sentence and not a row of
    names: UNCHANGED_WORDS words, UNCHANGED_PLAIN_WORDS of them not beginning
    with a capital letter."""
    words = words_of(line)
    plain = [word for word in words if not word[0].isupper()]
    return len(words) >= UNCHANGED_WORDS and len(plain) >= UNCHANGED_PLAIN_WORDS


def outside_comments(prose: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """The prose lines without what lies in an HTML comment of several
    lines, which no reader sees."""
    kept: list[tuple[int, str]] = []
    inside = False
    for number, line in prose:
        if inside:
            _comment, closed, rest = line.partition(COMMENT_CLOSES)
            if not closed:
                continue
            inside, line = False, rest
        opened = line.rfind(COMMENT_OPENS)
        if opened != -1 and COMMENT_CLOSES not in line[opened:]:
            inside, line = True, line[:opened]
        kept.append((number, line))
    return kept


def unchanged_lines(
    original: Facts, translation: Facts, exceptions: Exceptions
) -> list[int]:
    """The lines of the translation that stand letter for letter in the
    original and read as prose."""
    theirs = {line.strip() for _number, line in outside_comments(original.prose)}
    return [
        number
        for number, line in outside_comments(translation.prose)
        if line.strip() in theirs
        and line.strip() not in exceptions.unchanged
        and reads_as_prose(line)
    ]


def compare(
    original: str, translation: str, exceptions: Exceptions = NO_EXCEPTIONS
) -> list[str]:
    """The differences between an original and its translation; empty if
    there is none."""
    theirs, ours = facts(original), facts(translation)
    problems = counter_problems("numbers", theirs.numbers, ours.numbers)
    problems += counter_problems(
        "inline code",
        Counter(exceptions.target(code) for code in theirs.inline_code.elements()),
        ours.inline_code,
    )
    problems += counter_problems(
        "link targets",
        Counter(exceptions.target(link) for link in theirs.links.elements()),
        ours.links,
    )
    if theirs.headings != ours.headings:
        problems.append(
            f"heading levels differ: original {theirs.headings}, "
            f"translation {ours.headings}"
        )
    if theirs.table_rows != ours.table_rows:
        problems.append(
            f"table rows differ: original {theirs.table_rows}, "
            f"translation {ours.table_rows}"
        )
    if len(theirs.code) != len(ours.code):
        problems.append(
            f"code blocks differ in number: original {len(theirs.code)}, "
            f"translation {len(ours.code)}"
        )
    for index, (their_block, our_block) in enumerate(
        zip(theirs.code, ours.code, strict=False), start=1
    ):
        worded = CodeBlock(their_block.language, exceptions.worded(their_block.text))
        if worded.text != our_block.text and without_comments(
            worded
        ) != without_comments(our_block):
            problems.append(
                f"code block {index} ({their_block.language or 'no language'}) "
                "differs outside comments"
            )
    unchanged = unchanged_lines(theirs, ours, exceptions)
    if unchanged:
        problems.append(
            "lines that stand unchanged in both: "
            + ", ".join(str(number) for number in unchanged)
        )
    return problems


def text_list(value: object, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise CannotCompare(f"{where} must be a list of texts")
    return list(value)


def read_wording(value: object, where: str) -> tuple[tuple[re.Pattern[str], str], ...]:
    if not isinstance(value, list):
        raise CannotCompare(f"{where} must be a list of source and translation")
    wording: list[tuple[re.Pattern[str], str]] = []
    for index, entry in enumerate(value, start=1):
        if (
            not isinstance(entry, dict)
            or set(entry) != WORDING_KEYS
            or not all(isinstance(text, str) for text in entry.values())
        ):
            raise CannotCompare(
                f"{where} {index} must have a source and a translation, both texts"
            )
        try:
            pattern = re.compile(entry["source"])
            pattern.sub(entry["translation"], "")
        except (re.error, IndexError) as error:
            raise CannotCompare(f"{where} {index}: {error}") from error
        wording.append((pattern, entry["translation"]))
    return tuple(wording)


def read_exceptions(path: Path | None) -> Exceptions:
    """The exceptions of the book. Without a path the default file is read
    when it exists; a path that was named has to exist."""
    named = path is not None
    config = path if path is not None else Path(DEFAULT_CONFIG)
    if not config.is_file():
        if named:
            raise CannotCompare(f"the config file {config} does not exist")
        return NO_EXCEPTIONS
    try:
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise CannotCompare(f"cannot read {config}: {error}") from error
    if data is None:
        return NO_EXCEPTIONS
    if not isinstance(data, dict):
        raise CannotCompare(
            f"{config} must hold the keys {', '.join(sorted(CONFIG_KEYS))}"
        )
    unknown = sorted(str(key) for key in data if key not in CONFIG_KEYS)
    if unknown:
        raise CannotCompare(f"{config}: unknown key: {', '.join(unknown)}")
    targets = data.get("targets") or {}
    if not isinstance(targets, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in targets.items()
    ):
        raise CannotCompare(f"{config}: targets must map a text to a text")
    return Exceptions(
        targets=dict(targets),
        wording=read_wording(data.get("wording") or [], f"{config}: wording"),
        unchanged=frozenset(
            line.strip()
            for line in text_list(data.get("unchanged") or [], f"{config}: unchanged")
        ),
    )


class Source(Protocol):
    """Where the original is read from."""

    @property
    def name(self) -> str:
        """How the report names the source."""

    def files(self, root: PurePosixPath) -> list[str]:
        """The Markdown files of the original, as paths below the root."""

    def read(self, root: PurePosixPath, name: str) -> str | None:
        """The text of one file of the original, None when it has none."""


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["git", *args], capture_output=True, check=False)
    except OSError as error:
        raise CannotCompare(f"cannot run git: {error.strerror}") from error


@dataclass
class GitSource:
    """The original at a git ref of the repository of the current directory,
    at the same paths as the translation."""

    ref: str

    @property
    def name(self) -> str:
        return self.ref

    def files(self, root: PurePosixPath) -> list[str]:
        root = as_git_names_it(root)
        listing = git("ls-tree", "-r", "--name-only", "-z", self.ref, "--", str(root))
        if listing.returncode != 0:
            reason = listing.stderr.decode("utf-8", errors="replace").strip()
            raise CannotCompare(f"cannot list {root} at {self.ref}: {reason}")
        names = listing.stdout.decode("utf-8", errors="replace").split("\0")
        return sorted(
            str(PurePosixPath(name).relative_to(root))
            for name in names
            if name.endswith(".md")
        )

    def read(self, root: PurePosixPath, name: str) -> str | None:
        root = as_git_names_it(root)
        shown = git("show", f"{self.ref}:./{root / name}")
        if shown.returncode != 0:
            return None
        return decoded(shown.stdout, f"{root / name} at {self.ref}")


@dataclass
class DirSource:
    """The original in a directory that holds what the root holds."""

    folder: Path

    @property
    def name(self) -> str:
        return str(self.folder)

    def files(self, root: PurePosixPath) -> list[str]:
        if not self.folder.is_dir():
            raise CannotCompare(f"the source directory {self.folder} does not exist")
        return sorted(
            path.relative_to(self.folder).as_posix()
            for path in self.folder.rglob("*.md")
            if path.is_file()
        )

    def read(self, root: PurePosixPath, name: str) -> str | None:
        path = self.folder / name
        if not path.is_file():
            return None
        return text_of(path)


def as_git_names_it(root: PurePosixPath) -> PurePosixPath:
    """The root relative to the current directory and without a detour, the
    form in which git prints the paths below it and takes them."""
    return PurePosixPath(Path(os.path.relpath(root)).as_posix())


def text_of(path: Path) -> str:
    """The text of a file; one that cannot be read cannot be compared."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise CannotCompare(f"cannot read {path}: {error.strerror}") from error
    return decoded(data, str(path))


def decoded(data: bytes, where: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CannotCompare(f"{where} is not UTF-8") from error


@dataclass
class Report:
    compared: int = 0
    differing: dict[str, list[str]] = field(default_factory=dict)


def check(
    source: Source, root: Path, names: Sequence[str], exceptions: Exceptions
) -> Report:
    """Compare each named file of the original with the translation's."""
    report = Report()
    posix_root = PurePosixPath(root.as_posix())
    for name in names:
        original = source.read(posix_root, name)
        if original is None:
            raise CannotCompare(f"{name}: no original in {source.name}")
        translation = root / name
        report.compared += 1
        if not translation.is_file():
            problems = [f"translation missing: {translation.as_posix()}"]
        else:
            problems = compare(original, text_of(translation), exceptions)
        if problems:
            report.differing[name] = problems
    return report


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="manuscripta-check-translation",
        description="Check that a translation kept the numbers, the code, the "
        "link targets and the structure of its original, and left no line "
        "untranslated. Exit 0: no difference, 1: a difference, 2: nothing "
        "could be compared.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--source-ref",
        metavar="REF",
        help="the git ref that holds the original at the same paths, "
        "for example origin/develop-de",
    )
    source.add_argument(
        "--source-dir",
        type=Path,
        metavar="DIR",
        help="the directory that holds the original's files",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(DEFAULT_ROOT),
        help=f"the directory of the translation's files (default: {DEFAULT_ROOT})",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="the file with what differs between the editions on purpose "
        f"(default: {DEFAULT_CONFIG}, when it exists)",
    )
    parser.add_argument(
        "files",
        nargs="*",
        metavar="FILE",
        help="only these files, as paths below the root "
        "(default: every Markdown file of the original)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    source: Source = (
        GitSource(args.source_ref)
        if args.source_ref is not None
        else DirSource(args.source_dir)
    )
    try:
        exceptions = read_exceptions(args.config)
        if not args.root.is_dir():
            raise CannotCompare(f"the root {args.root} is no directory")
        names = list(args.files) or source.files(PurePosixPath(args.root.as_posix()))
        if not names:
            raise CannotCompare(
                f"no Markdown file of the original found in {source.name}"
            )
        report = check(source, args.root, names, exceptions)
    except CannotCompare as error:
        print(f"manuscripta-check-translation: {error}", file=sys.stderr)
        return EXIT_CANNOT_COMPARE
    for name, problems in report.differing.items():
        print(name)
        for problem in problems:
            print(f"  {problem}")
    print(
        f"files compared with {source.name}: {report.compared}, "
        f"with differences: {len(report.differing)}"
    )
    return EXIT_DIFFERENCE if report.differing else EXIT_NO_DIFFERENCE


if __name__ == "__main__":
    sys.exit(main())
