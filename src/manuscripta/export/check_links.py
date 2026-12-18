"""Check the outside links of a book: fetch every target of the EPUB once.

A book links to pages outside itself: sources, a companion project, the
author's pages. A link that died since the last edition ships with the next
one unless something fetches it. This command reads every ``http`` and
``https`` link target from the documents of the EPUB, the file a reader
gets, fetches each distinct target once (the fragment after ``#`` left off,
redirects followed) and judges the answer:

- ``ok``: an answer from 200 to 299;
- ``dead``: 404, 410, or a host name that does not resolve;
- ``unverified``: everything else, such as 401, 403, 429, 5xx, a status
  outside the standard, no answer in time, a refused or broken connection.

A dead link fails the command. An unverified one is listed and counted and
fails it only with ``--strict``: servers that refuse automated clients
answer 403 or 429 for pages a reader opens without trouble, and a check that
fails on live pages gets switched off.

The command prints one line per target, with its verdict, the answer, where
a redirect led and the documents that link to it, then the counts. The
address a redirect led to is printed without its query, which a server may
have signed for the one request; ``?...`` marks a query that was left out.

Usage::

    manuscripta-check-links output/book_ebook.epub
    manuscripta-check-links output/book_ebook.epub --strict --timeout 30

Exit codes: 0 no link is dead (and, with ``--strict``, none unverified);
1 a link is dead (or, with ``--strict``, unverified); 2 nothing could be
checked: no EPUB at the path, a file that is no EPUB, or links but no
server that answered, as on a machine without a network.
"""

from __future__ import annotations

import argparse
import html
import socket
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import urldefrag, urlsplit, urlunsplit

import requests

from manuscripta.export.print_pdf import HREF, read_spine

OK = "ok"
DEAD = "dead"
UNVERIFIED = "unverified"

EXIT_NO_DEAD_LINK = 0
EXIT_DEAD_LINK = 1
EXIT_NOTHING_CHECKED = 2
QUERY_LEFT_OUT = "?..."

DEFAULT_TIMEOUT = 20.0
USER_AGENT = "manuscripta-check-links"
GONE = frozenset({404, 410})


class NoEpubError(ValueError):
    """There is no EPUB to read links from."""


@dataclass(frozen=True)
class Answer:
    """What came back for one link target.

    ``answered`` says whether a server answered with a status at all;
    ``moved_to`` is where redirects led, when that is another address,
    without its query and fragment.
    """

    verdict: str
    detail: str
    answered: bool
    moved_to: str = ""


def outside_links(root: Path) -> dict[str, list[str]]:
    """The http and https link targets of an unpacked EPUB, without their
    fragments, each with the documents that link to it, in reading order."""
    documents, _stylesheets = read_spine(root)
    links: dict[str, list[str]] = {}
    for document in documents:
        text = document.read_text(encoding="utf-8")
        for href in HREF.findall(text):
            target = urldefrag(html.unescape(href)).url
            if urlsplit(target).scheme not in ("http", "https"):
                continue
            where = links.setdefault(target, [])
            if document.name not in where:
                where.append(document.name)
    return links


def read_links(epub: Path) -> dict[str, list[str]]:
    """The outside links of an EPUB file."""
    if not epub.is_file():
        raise NoEpubError(f"no EPUB at {epub}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        try:
            with zipfile.ZipFile(epub) as archive:
                archive.extractall(root)
            return outside_links(root)
        except (
            zipfile.BadZipFile,
            ET.ParseError,
            OSError,
            ValueError,
            KeyError,
        ) as error:
            raise NoEpubError(f"{epub} is no EPUB that can be read: {error}") from None


def judge(status: int) -> str:
    """The verdict for an HTTP status after redirects."""
    if 200 <= status <= 299:
        return OK
    if status in GONE:
        return DEAD
    return UNVERIFIED


def resolve(host: str) -> Answer | None:
    """None when the host name resolves, else the answer that stands for
    the link: dead when the name does not exist, unverified when the lookup
    itself failed."""
    try:
        socket.getaddrinfo(host, None)
    except socket.gaierror as error:
        if error.errno == socket.EAI_NONAME:
            return Answer(DEAD, "the host name does not resolve", answered=False)
        return Answer(UNVERIFIED, f"name lookup failed: {error.strerror}", False)
    except UnicodeError:
        return Answer(UNVERIFIED, "the host name cannot be encoded", False)
    return None


def without_query(address: str) -> str:
    """An address without its query and fragment.

    A redirect can lead to an address that is signed for the one request,
    with the id of a key and a signature in its query, and a report is kept.
    A query that was left out is marked with ``?...``.
    """
    parts = urlsplit(address)
    bare = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    return f"{bare}{QUERY_LEFT_OUT}" if parts.query else bare


def ask(target: str, timeout: float = DEFAULT_TIMEOUT) -> Answer:
    """Fetch one link target and judge what comes back."""
    unresolved = resolve(urlsplit(target).hostname or "")
    if unresolved is not None:
        return unresolved
    try:
        response = requests.get(
            target,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=True,
            stream=True,
        )
    except requests.exceptions.Timeout:
        return Answer(UNVERIFIED, f"no answer in {timeout:g} s", answered=False)
    except requests.exceptions.RequestException as error:
        return Answer(UNVERIFIED, type(error).__name__, answered=False)
    status, final = response.status_code, response.url
    response.close()
    moved_to = without_query(final) if urldefrag(final).url != target else ""
    return Answer(judge(status), str(status), answered=True, moved_to=moved_to)


def report_line(target: str, answer: Answer, documents: Sequence[str]) -> str:
    """One line of the report for a link target."""
    moved = f" -> {answer.moved_to}" if answer.moved_to else ""
    return (
        f"{answer.verdict:<10}  {answer.detail}  {target}{moved}  "
        f"({', '.join(documents)})"
    )


def check(
    links: dict[str, list[str]], fetch: Callable[[str], Answer]
) -> dict[str, Answer]:
    """Fetch every target once, in the order of the addresses, and print
    its line as soon as the answer is there."""
    answers: dict[str, Answer] = {}
    for target in sorted(links):
        answers[target] = fetch(target)
        print(report_line(target, answers[target], links[target]), flush=True)
    return answers


def exit_code(answers: dict[str, Answer], strict: bool) -> int:
    """What the answers come to, see the exit codes of the module."""
    verdicts = Counter(answer.verdict for answer in answers.values())
    if answers and not any(answer.answered for answer in answers.values()):
        return EXIT_NOTHING_CHECKED
    if verdicts[DEAD] or (strict and verdicts[UNVERIFIED]):
        return EXIT_DEAD_LINK
    return EXIT_NO_DEAD_LINK


def summary(answers: dict[str, Answer]) -> str:
    """The counts of the report."""
    verdicts = Counter(answer.verdict for answer in answers.values())
    return (
        f"links checked: {len(answers)}, ok: {verdicts[OK]}, "
        f"dead: {verdicts[DEAD]}, unverified: {verdicts[UNVERIFIED]}"
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="manuscripta-check-links",
        description="Fetch every outside link target of an EPUB once; a dead "
        "link (404, 410, a host name that does not resolve) fails the command.",
    )
    parser.add_argument("epub", type=Path, help="the EPUB of the book")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds to wait for a server (default: %(default)g)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail on an unverified link too (any answer that is neither "
        "2xx nor dead, or no answer)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        links = read_links(args.epub)
    except NoEpubError as error:
        print(f"manuscripta-check-links: {error}", file=sys.stderr)
        return EXIT_NOTHING_CHECKED
    answers = check(links, lambda target: ask(target, args.timeout))
    print(summary(answers))
    code = exit_code(answers, args.strict)
    if code == EXIT_NOTHING_CHECKED:
        print(
            "manuscripta-check-links: no server answered for any of the "
            f"{len(answers)} links, so nothing was checked: is this machine "
            "online?",
            file=sys.stderr,
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
