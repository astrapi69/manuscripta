"""manuscripta-check-links: every outside link of an EPUB, fetched once.

No test reaches a server. ``requests.get`` and the name lookup are replaced
in the module namespace, and ``main`` runs with a stand-in for ``ask``.
"""

import pytest

pytestmark = pytest.mark.unit

import socket
import tomllib
import zipfile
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
    records each call."""

    def __init__(self, result):
        self.result = result
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def fetching(monkeypatch, result, lookup_error: Exception | None = None) -> Fetched:
    """Replace ``requests.get`` and the name lookup of the module."""

    def lookup(host, port):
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


def test_the_console_script_points_at_the_command():
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["manuscripta-check-links"] == (
        f"{check_links.main.__module__}:{check_links.main.__name__}"
    )
