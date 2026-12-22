"""manuscripta-check-links: every outside link of an EPUB, fetched once.

No test reaches a server. ``requests.get`` and the name lookup are replaced
in the module namespace, and ``main`` runs with a stand-in for ``ask``.
"""

import pytest

pytestmark = pytest.mark.unit

import io
import locale
import re
import socket
import sys
import tomllib
import zipfile
from contextlib import contextmanager
from pathlib import Path

import requests

from helpers.epub import make_epub, xhtml
from manuscripta.export import check_links
from manuscripta.export.check_links import (
    DEAD,
    OK,
    UNVERIFIED,
    USER_AGENT,
    Answer,
    ask,
    check,
    judge,
    main,
    outside_links,
)

QUERY = "https://example.org/a?b=1&c=2"
TWICE = "https://example.org/x"
PLAIN_HTTP = "http://example.net/old"

FINE = Answer(OK, "200", answered=True)
GONE = Answer(DEAD, "404", answered=True)
REFUSED = Answer(UNVERIFIED, "403", answered=True)
NO_CONNECTION = Answer(UNVERIFIED, "ConnectionError", answered=False)
NO_SUCH_HOST = Answer(DEAD, "the host name does not resolve", answered=False)


def unpacked_book(tmp_path: Path) -> Path:
    """An unpacked EPUB whose first chapter links to QUERY and TWICE, and
    whose second links to TWICE again (another fragment), to PLAIN_HTTP, by
    mail and inside the book."""
    root = make_epub(tmp_path / "unpacked")
    (root / "EPUB" / "text" / "ch002.xhtml").write_text(
        xhtml(
            f'<p><a href="{TWICE}#part-2">again, another part</a> '
            f'<a href="{PLAIN_HTTP}">plain http</a> '
            '<a href="mailto:author@example.org">mail</a> '
            '<a href="ch001.xhtml#vorwort">back</a> '
            '<a href="#kapitel-1">here</a></p>'
        ),
        encoding="utf-8",
    )
    return root


def packed(root: Path, epub: Path) -> Path:
    """The unpacked EPUB as a file."""
    with zipfile.ZipFile(epub, "w") as archive:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(root).as_posix())
    return epub


def book(tmp_path: Path) -> Path:
    return packed(unpacked_book(tmp_path), tmp_path / "book_ebook.epub")


class Asked:
    """Stands in for ``ask``: answers from a table and records each call."""

    def __init__(self, answers: dict[str, Answer]):
        self.answers = answers
        self.calls: list[tuple[str, float]] = []

    def __call__(self, target: str, timeout: float) -> Answer:
        self.calls.append((target, timeout))
        return self.answers[target]


def answering(monkeypatch, **verdicts: Answer) -> Asked:
    """Replace ``ask``; a target not named answers FINE."""
    answers = {QUERY: FINE, TWICE: FINE, PLAIN_HTTP: FINE}
    targets = {"query": QUERY, "twice": TWICE, "plain": PLAIN_HTTP}
    answers.update({targets[name]: answer for name, answer in verdicts.items()})
    asked = Asked(answers)
    monkeypatch.setattr(check_links, "ask", asked)
    return asked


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


# --- the links of the EPUB ---------------------------------------------------


def test_outside_links_come_without_fragment_with_every_document_that_links(
    tmp_path,
):
    assert outside_links(unpacked_book(tmp_path)) == {
        QUERY: ["ch001.xhtml"],
        TWICE: ["ch001.xhtml", "ch002.xhtml"],
        PLAIN_HTTP: ["ch002.xhtml"],
    }


def test_a_document_that_links_twice_to_a_target_is_named_once(tmp_path):
    root = make_epub(tmp_path / "unpacked")
    (root / "EPUB" / "text" / "ch002.xhtml").write_text(
        xhtml(f'<p><a href="{TWICE}#a">a</a> <a href="{TWICE}#b">b</a></p>'),
        encoding="utf-8",
    )

    assert outside_links(root)[TWICE] == ["ch001.xhtml", "ch002.xhtml"]


def test_an_outside_link_after_a_link_of_another_kind_is_read(tmp_path):
    """A link by mail or into the book is passed over; the document does
    not end there."""
    root = make_epub(tmp_path / "unpacked")
    (root / "EPUB" / "text" / "ch002.xhtml").write_text(
        xhtml(
            '<p><a href="mailto:author@example.org">mail</a> '
            '<a href="ch001.xhtml#vorwort">back</a> '
            f'<a href="{PLAIN_HTTP}">plain http</a></p>'
        ),
        encoding="utf-8",
    )

    assert outside_links(root)[PLAIN_HTTP] == ["ch002.xhtml"]


def test_the_documents_are_read_as_utf_8_whatever_the_locale(tmp_path, monkeypatch):
    """Under LC_ALL=C the locale codec is ASCII and cannot carry the umlaut."""
    root = make_epub(tmp_path / "unpacked")
    (root / "EPUB" / "text" / "ch002.xhtml").write_text(
        xhtml(f'<p><a href="{PLAIN_HTTP}">die alte Größe</a></p>'),
        encoding="utf-8",
    )

    with c_locale(monkeypatch):
        links = outside_links(root)

    assert links[PLAIN_HTTP] == ["ch002.xhtml"]


# --- the verdict -------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "verdict"),
    [
        pytest.param(200, OK, id="200"),
        pytest.param(202, OK, id="202 accepted"),
        pytest.param(299, OK, id="the last 2xx"),
        pytest.param(404, DEAD, id="404 not found"),
        pytest.param(410, DEAD, id="410 gone"),
        pytest.param(199, UNVERIFIED, id="below 2xx"),
        pytest.param(300, UNVERIFIED, id="a redirect that led nowhere"),
        pytest.param(401, UNVERIFIED, id="401 needs a login"),
        pytest.param(403, UNVERIFIED, id="403 refuses the client"),
        pytest.param(429, UNVERIFIED, id="429 too many requests"),
        pytest.param(500, UNVERIFIED, id="500 the server failed"),
        pytest.param(999, UNVERIFIED, id="a status outside the standard"),
    ],
)
def test_the_status_decides_the_verdict(status, verdict):
    assert judge(status) == verdict


# --- one fetch ---------------------------------------------------------------


class Response:
    """What a stubbed ``requests.get`` returns."""

    def __init__(self, status_code: int, url: str):
        self.status_code = status_code
        self.url = url
        self.closed = False

    def close(self) -> None:
        self.closed = True


class Fetched:
    """Stands in for ``requests.get``: returns a response or raises, and
    records each call. ``lookups`` holds what the name lookup was asked."""

    def __init__(self, result):
        self.result = result
        self.calls: list[tuple[str, dict]] = []
        self.lookups: list[tuple[object, object]] = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def fetching(monkeypatch, result, lookup_error: Exception | None = None) -> Fetched:
    """Replace ``requests.get`` and the name lookup of the module."""

    def lookup(host, port):
        fetched.lookups.append((host, port))
        if lookup_error is not None:
            raise lookup_error
        return []

    fetched = Fetched(result)
    monkeypatch.setattr(check_links.requests, "get", fetched)
    monkeypatch.setattr(check_links.socket, "getaddrinfo", lookup)
    return fetched


def test_ask_fetches_once_with_its_client_name_and_follows_redirects(monkeypatch):
    response = Response(200, TWICE)
    fetched = fetching(monkeypatch, response)

    answer = ask(TWICE, timeout=7.5)

    assert answer == Answer(OK, "200", answered=True, moved_to="")
    assert fetched.calls == [
        (
            TWICE,
            {
                "timeout": 7.5,
                "headers": {"User-Agent": USER_AGENT},
                "allow_redirects": True,
                "stream": True,
            },
        )
    ]
    assert response.closed


@pytest.mark.parametrize(
    ("status", "answer"),
    [
        pytest.param(404, Answer(DEAD, "404", answered=True), id="gone"),
        pytest.param(403, Answer(UNVERIFIED, "403", answered=True), id="refused"),
    ],
)
def test_ask_judges_the_status_that_came_back(monkeypatch, status, answer):
    fetching(monkeypatch, Response(status, PLAIN_HTTP))

    assert ask(PLAIN_HTTP) == answer


def test_ask_names_where_a_redirect_led(monkeypatch):
    fetching(monkeypatch, Response(200, "https://example.org/new-home"))

    assert ask(TWICE) == Answer(
        OK, "200", answered=True, moved_to="https://example.org/new-home"
    )


SIGNED = "https://files.example.net/report.pdf?X-Signature=abc123&Expires=60#page=2"


def test_ask_names_the_address_a_redirect_led_to_without_its_query(monkeypatch):
    fetching(monkeypatch, Response(200, SIGNED))

    assert ask(TWICE) == Answer(
        OK, "200", answered=True, moved_to="https://files.example.net/report.pdf?..."
    )


@pytest.mark.parametrize(
    ("led_to", "named"),
    [
        pytest.param(
            "https://example.org/new-home",
            "https://example.org/new-home",
            id="no query",
        ),
        pytest.param(
            "https://example.org/new-home#part",
            "https://example.org/new-home",
            id="a fragment",
        ),
        pytest.param(
            "https://example.org:8443/x?id=5",
            "https://example.org:8443/x?...",
            id="a short query and a port",
        ),
        pytest.param("https://example.org", "https://example.org", id="no path"),
        pytest.param(
            f"{TWICE}?utm_source=book",
            f"{TWICE}?...",
            id="the target with a query added",
        ),
    ],
)
def test_ask_names_a_redirect_address_up_to_its_path(monkeypatch, led_to, named):
    fetching(monkeypatch, Response(200, led_to))

    assert ask(TWICE).moved_to == named


def test_a_fragment_alone_is_no_redirect(monkeypatch):
    fetching(monkeypatch, Response(200, f"{TWICE}#part"))

    assert ask(TWICE).moved_to == ""


def test_the_report_prints_the_address_a_redirect_led_to_without_its_query(
    tmp_path, monkeypatch, capsys
):
    fetching(monkeypatch, Response(200, SIGNED))

    main([str(book(tmp_path))])
    out = capsys.readouterr().out

    assert (
        f"200  {TWICE} -> https://files.example.net/report.pdf?...  "
        "(ch001.xhtml, ch002.xhtml)\n"
    ) in out
    assert "X-Signature" not in out
    assert "Expires" not in out


def test_no_answer_in_time_is_unverified(monkeypatch):
    fetching(monkeypatch, requests.exceptions.ReadTimeout("slow"))

    assert ask(TWICE, timeout=20) == Answer(
        UNVERIFIED, "no answer in 20 s", answered=False
    )


def test_a_broken_connection_is_unverified(monkeypatch):
    fetching(monkeypatch, requests.exceptions.ConnectionError("reset"))

    assert ask(TWICE) == NO_CONNECTION


def test_a_host_name_that_does_not_exist_is_dead_and_nothing_is_fetched(
    monkeypatch,
):
    fetched = fetching(
        monkeypatch,
        Response(200, TWICE),
        lookup_error=socket.gaierror(socket.EAI_NONAME, "Name or service not known"),
    )

    assert ask(TWICE) == NO_SUCH_HOST
    assert fetched.calls == []


def test_a_name_lookup_that_failed_is_unverified_not_dead(monkeypatch):
    fetched = fetching(
        monkeypatch,
        Response(200, TWICE),
        lookup_error=socket.gaierror(
            socket.EAI_AGAIN, "Temporary failure in name resolution"
        ),
    )

    assert ask(TWICE) == Answer(
        UNVERIFIED,
        "name lookup failed: Temporary failure in name resolution",
        answered=False,
    )
    assert fetched.calls == []


def test_a_host_name_that_cannot_be_encoded_is_unverified(monkeypatch):
    fetched = fetching(
        monkeypatch,
        Response(200, TWICE),
        lookup_error=UnicodeError("label empty or too long"),
    )

    assert ask(TWICE) == Answer(
        UNVERIFIED, "the host name cannot be encoded", answered=False
    )
    assert fetched.calls == []


WITH_PORT = "https://www.example.org:8443/x"
NO_HOST = "https:///x"


def test_ask_looks_up_the_host_name_of_the_target(monkeypatch):
    """The name alone: no scheme, no port, no path."""
    fetched = fetching(monkeypatch, Response(200, WITH_PORT))

    ask(WITH_PORT)

    assert fetched.lookups == [("www.example.org", None)]


def test_a_target_without_a_host_name_is_looked_up_under_the_empty_name(
    monkeypatch,
):
    """Under the empty name, which is a name: not under None, and not under
    a name that was made up."""
    fetched = fetching(
        monkeypatch,
        Response(200, NO_HOST),
        lookup_error=socket.gaierror(socket.EAI_NONAME, "Name or service not known"),
    )

    assert ask(NO_HOST) == NO_SUCH_HOST
    assert fetched.lookups == [("", None)]
    assert fetched.calls == []


# --- the report as it is written ---------------------------------------------


class Flushes(io.StringIO):
    """A stream that keeps what it held at each flush."""

    def __init__(self):
        super().__init__()
        self.flushed: list[str] = []

    def flush(self) -> None:
        self.flushed.append(self.getvalue())
        super().flush()


def test_the_line_of_a_target_is_out_before_the_next_target_is_fetched(monkeypatch):
    """A fetch can take as long as the timeout; the lines before it are
    flushed, not kept in a buffer until the end."""
    stream = Flushes()
    monkeypatch.setattr(sys, "stdout", stream)
    seen: list[list[str]] = []

    def fetch(target: str) -> Answer:
        seen.append(list(stream.flushed))
        return FINE

    check({TWICE: ["ch001.xhtml"], PLAIN_HTTP: ["ch002.xhtml"]}, fetch)

    first = f"ok          200  {PLAIN_HTTP}  (ch002.xhtml)\n"
    second = f"ok          200  {TWICE}  (ch001.xhtml)\n"
    assert seen == [[], [first]]
    assert stream.flushed == [first, first + second]


# --- the command -------------------------------------------------------------


def test_every_distinct_target_is_fetched_once_and_reported(
    tmp_path, monkeypatch, capsys
):
    asked = answering(monkeypatch)

    code = main([str(book(tmp_path))])

    assert code == 0
    assert asked.calls == [(PLAIN_HTTP, 20.0), (QUERY, 20.0), (TWICE, 20.0)]
    assert capsys.readouterr().out == (
        f"ok          200  {PLAIN_HTTP}  (ch002.xhtml)\n"
        f"ok          200  {QUERY}  (ch001.xhtml)\n"
        f"ok          200  {TWICE}  (ch001.xhtml, ch002.xhtml)\n"
        "links checked: 3, ok: 3, dead: 0, unverified: 0\n"
    )


def test_a_dead_link_fails_the_command(tmp_path, monkeypatch, capsys):
    answering(monkeypatch, plain=GONE)

    code = main([str(book(tmp_path))])

    assert code == 1
    out = capsys.readouterr().out
    assert f"dead        404  {PLAIN_HTTP}  (ch002.xhtml)\n" in out
    assert out.endswith("links checked: 3, ok: 2, dead: 1, unverified: 0\n")


@pytest.mark.parametrize(
    ("options", "code"),
    [
        pytest.param([], 0, id="listed and counted"),
        pytest.param(["--strict"], 1, id="fails with --strict"),
    ],
)
def test_an_unverified_link_fails_only_with_strict(
    tmp_path, monkeypatch, capsys, options, code
):
    answering(monkeypatch, query=REFUSED)

    assert main([str(book(tmp_path)), *options]) == code
    out = capsys.readouterr().out
    assert f"unverified  403  {QUERY}  (ch001.xhtml)\n" in out
    assert out.endswith("links checked: 3, ok: 2, dead: 0, unverified: 1\n")


def test_a_redirect_is_shown_in_the_line_of_its_target(tmp_path, monkeypatch, capsys):
    moved = Answer(OK, "200", answered=True, moved_to="https://example.org/y")
    answering(monkeypatch, twice=moved)

    main([str(book(tmp_path))])

    assert (
        f"200  {TWICE} -> https://example.org/y  (ch001.xhtml, ch002.xhtml)\n"
        in capsys.readouterr().out
    )


def test_the_timeout_goes_to_every_fetch(tmp_path, monkeypatch):
    asked = answering(monkeypatch)

    main([str(book(tmp_path)), "--timeout", "5"])

    assert {timeout for _target, timeout in asked.calls} == {5.0}


@pytest.mark.parametrize(
    "no_answer",
    [
        pytest.param(NO_CONNECTION, id="no connection"),
        pytest.param(NO_SUCH_HOST, id="no name resolves"),
    ],
)
def test_links_but_no_server_that_answered_means_nothing_was_checked(
    tmp_path, monkeypatch, capsys, no_answer
):
    answering(monkeypatch, query=no_answer, twice=no_answer, plain=no_answer)

    code = main([str(book(tmp_path))])

    assert code == 2
    assert "no server answered for any of the 3 links" in capsys.readouterr().err


def test_one_server_that_answered_is_enough_to_judge_the_rest(tmp_path, monkeypatch):
    answering(monkeypatch, query=NO_SUCH_HOST, twice=NO_CONNECTION)

    assert main([str(book(tmp_path))]) == 1


def test_a_book_without_outside_links_passes_and_fetches_nothing(
    tmp_path, monkeypatch, capsys
):
    root = make_epub(tmp_path / "unpacked")
    (root / "EPUB" / "text" / "ch001.xhtml").write_text(
        xhtml('<p><a href="ch002.xhtml#kapitel-1">next</a></p>'), encoding="utf-8"
    )
    asked = answering(monkeypatch)

    code = main([str(packed(root, tmp_path / "book_ebook.epub"))])

    assert code == 0
    assert asked.calls == []
    assert capsys.readouterr().out == (
        "links checked: 0, ok: 0, dead: 0, unverified: 0\n"
    )


def test_no_epub_at_the_path_means_nothing_was_checked(tmp_path, capsys):
    code = main([str(tmp_path / "no-such_ebook.epub")])

    assert code == 2
    captured = capsys.readouterr()
    assert "no EPUB at" in captured.err
    assert captured.out == ""


def test_a_file_that_is_no_epub_means_nothing_was_checked(tmp_path, capsys):
    not_an_epub = tmp_path / "book_ebook.epub"
    not_an_epub.write_text("# A book\n", encoding="utf-8")

    code = main([str(not_an_epub)])

    assert code == 2
    assert "is no EPUB that can be read" in capsys.readouterr().err


def test_an_archive_without_the_epub_container_means_nothing_was_checked(
    tmp_path, capsys
):
    archive_path = tmp_path / "book_ebook.epub"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("text/ch001.xhtml", xhtml("<p>no container</p>"))

    code = main([str(archive_path)])

    assert code == 2
    assert "is no EPUB that can be read" in capsys.readouterr().err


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
    pytest.param("--timeout", id="timeout"),
    pytest.param("--strict", id="strict"),
]


@pytest.mark.parametrize("flag", OPTIONS_WITH_HELP)
def test_every_option_has_help_text(flag, monkeypatch, capsys):
    assert option_help_text(help_output(monkeypatch, capsys), flag) != ""


def test_the_epub_has_help_text(monkeypatch, capsys):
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
    assert out.startswith("usage: manuscripta-check-links ")


# --- the console script -------------------------------------------------------


def test_the_console_script_points_at_the_command():
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["manuscripta-check-links"] == (
        f"{check_links.main.__module__}:{check_links.main.__name__}"
    )
