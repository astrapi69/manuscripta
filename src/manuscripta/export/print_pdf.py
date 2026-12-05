"""Set the print interior of a book from its EPUB.

The interior of a paperback or a hardcover is the e-book on paper: the
EPUB's XHTML files in reading order and the EPUB's own stylesheet, rendered
on pages by WeasyPrint. manuscripta's print stylesheet
(``manuscripta/data/print.css``) adds what paper needs and an e-reader does
not: a 6 x 9 inch page for KDP with margins and page numbers, a table of
contents with page numbers, URLs as footnotes. A book adds its own print
stylesheet on top (``config/print.css`` by default), for a body font or a
different page. Both go into the page after the EPUB's stylesheet, so they
win over its rules at equal specificity; a more specific selector of the
EPUB still wins.

The HTML is prepared here:

- the documents of the spine in one page, each starting on a new page,
  the cover page left out (the print cover is a file of its own);
- a table of contents with page numbers after the title page;
- the URL of each link whose text is not the URL itself, as a footnote;
- tables with column widths from the Markdown separator line keep them.

The written PDF has no link annotations and no bookmarks, so that KDP finds
no "non-printable marks" to remove.

WeasyPrint is an optional dependency: ``pip install "manuscripta[print]"``.
It needs Pango on the system (WeasyPrint documentation, "First steps").

Usage::

    manuscripta-print-pdf output/book_ebook.epub
    manuscripta-print-pdf output/book_ebook.epub --css config/print.css -o book.pdf
"""

from __future__ import annotations

import argparse
import html
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Sequence

CONTAINER_NS = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
OPF_NS = {"opf": "http://www.idpf.org/2007/opf"}

BODY = re.compile(r"<body([^>]*)>(.*)</body>", re.DOTALL)
TITLE = re.compile(r"<title>(.*?)</title>", re.DOTALL)
LANG = re.compile(r'<html[^>]*\blang="([^"]+)"')
LINK = re.compile(r'<a\s[^>]*?href="([^"]*)"[^>]*>(.*?)</a>', re.DOTALL)
HREF = re.compile(r'href="([^"]*)"')
IMG_SRC = re.compile(r'(<img\s[^>]*?src=")([^"]+)(")')
# A table with column widths from the Markdown separator line
TABLE_WITH_WIDTHS = re.compile(r"<table([^>]*)>(\s*<colgroup>)")
LEVEL1 = re.compile(
    r'<section id="([^"]+)" class="level1[^"]*"[^>]*>\s*<h1[^>]*>(.*?)</h1>',
    re.DOTALL,
)
COVER_BODY = re.compile(r'\bid="cover"|epub:type="cover"')
TAG = re.compile(r"<[^>]+>")

# The heading of the table of contents by the book's language
TOC_TITLES = {
    "de": "Inhaltsverzeichnis",
    "el": "Περιεχόμενα",
    "en": "Contents",
    "es": "Índice",
    "fr": "Table des matières",
    "it": "Indice",
}
DEFAULT_TOC_TITLE = "Contents"

INSTALL_HINT = (
    "the print PDF needs WeasyPrint: pip install 'manuscripta[print]' "
    "(and Pango on the system, see the WeasyPrint documentation)"
)


@dataclass(frozen=True)
class Assembled:
    """The book as one HTML page, and what was added to it."""

    html: str
    toc_entries: int
    url_notes: int


def read_spine(root: Path) -> tuple[list[Path], list[Path]]:
    """The content documents in reading order without the navigation
    document, and the stylesheets of an unpacked EPUB."""
    container = ET.parse(root / "META-INF" / "container.xml")
    rootfile = container.find(".//c:rootfile", CONTAINER_NS)
    if rootfile is None:
        raise ValueError("EPUB without rootfile in META-INF/container.xml")
    opf = root / rootfile.get("full-path", "")
    package = ET.parse(opf)
    manifest = {
        item.get("id"): item
        for item in package.findall(".//opf:manifest/opf:item", OPF_NS)
    }
    documents = []
    for ref in package.findall(".//opf:spine/opf:itemref", OPF_NS):
        item = manifest[ref.get("idref")]
        if "nav" in (item.get("properties") or "").split():
            continue
        documents.append(opf.parent / item.get("href", ""))
    stylesheets = [
        opf.parent / item.get("href", "")
        for item in manifest.values()
        if item.get("media-type") == "text/css"
    ]
    return documents, stylesheets


def plain(fragment: str) -> str:
    """The text of an HTML fragment, without tags and entities."""
    return html.unescape(TAG.sub("", fragment)).strip()


def toc_title(lang: str) -> str:
    """The heading of the table of contents for a language tag like de-DE."""
    return TOC_TITLES.get(lang.split("-")[0].lower(), DEFAULT_TOC_TITLE)


def rewrite_body(
    document: Path, body: str, file_ids: dict[str, str]
) -> tuple[str, int]:
    """Make the body of one content document part of a single page.

    Image sources become absolute file URIs, links between the documents
    become links inside the page, the URL of an external link whose text is
    not the URL follows it as a footnote, and a table with column widths is
    marked for fixed layout. Returns the body and the number of footnotes.
    """

    def image(match: re.Match[str]) -> str:
        source = html.unescape(match.group(2))
        if source.startswith(("http:", "https:", "data:")):
            return match.group(0)
        uri = (document.parent / source).resolve().as_uri()
        return match.group(1) + html.escape(uri) + match.group(3)

    notes = 0

    def link(match: re.Match[str]) -> str:
        nonlocal notes
        anchor = match.group(0)
        target = html.unescape(match.group(1))
        if target.startswith(("http://", "https://")):
            if plain(match.group(2)) == target:
                return anchor
            notes += 1
            note = html.escape(target, quote=False)
            return f'{anchor}<span class="url-note">{note}</span>'
        if ".xhtml" in target:
            name, _, fragment = target.partition("#")
            new = fragment or file_ids.get(Path(name).name, "")
            return HREF.sub(f'href="#{html.escape(new)}"', anchor, count=1)
        return anchor

    body = IMG_SRC.sub(image, body)
    body = LINK.sub(link, body)
    body = TABLE_WITH_WIDTHS.sub(r'<table class="print-fixed"\1>\2', body)
    return body, notes


def assemble(root: Path) -> Assembled:
    """The unpacked EPUB at ``root`` as one HTML page for printing."""
    documents, stylesheets = read_spine(root)
    file_ids = {doc.name: f"file-{doc.stem}" for doc in documents}

    parts: list[str] = []
    entries: list[tuple[str, str]] = []
    notes = 0
    title = "Book"
    lang = "en"
    toc_at = 0
    for doc in documents:
        text = doc.read_text(encoding="utf-8")
        match = BODY.search(text)
        if match is None:
            continue
        body_attrs, body = match.groups()
        if COVER_BODY.search(body_attrs):
            continue  # the print cover is a file of its own
        body, count = rewrite_body(doc, body, file_ids)
        notes += count
        classes = "epub-file"
        if 'class="titlepage"' in body:
            classes += " title-file"
            title_match = TITLE.search(text)
            if title_match:
                title = plain(title_match.group(1))
            toc_at = len(parts) + 1
        else:
            entries += [(i, plain(t)) for i, t in LEVEL1.findall(body)]
        lang_match = LANG.search(text)
        if lang_match:
            lang = lang_match.group(1)
        parts.append(f'<div class="{classes}" id="{file_ids[doc.name]}">{body}</div>')

    items = "\n".join(
        f'<li><a href="#{html.escape(i)}">{html.escape(t)}</a></li>' for i, t in entries
    )
    parts.insert(
        toc_at,
        '<div class="epub-file"><nav class="print-toc">'
        f"<h1>{html.escape(toc_title(lang))}</h1><ol>\n{items}\n</ol></nav></div>",
    )
    links = "\n".join(
        f'<link rel="stylesheet" href="{css.resolve().as_uri()}" />'
        for css in stylesheets
    )
    page = (
        f'<!DOCTYPE html>\n<html lang="{html.escape(lang)}">\n<head>\n'
        f'<meta charset="utf-8" />\n<title>{html.escape(title)}</title>\n'
        f"{links}\n</head>\n<body>\n" + "\n".join(parts) + "\n</body>\n</html>\n"
    )
    return Assembled(page, len(entries), notes)


def default_stylesheet() -> str:
    """manuscripta's print stylesheet: the page, the table of contents and
    the footnotes."""
    return (resources.files("manuscripta.data") / "print.css").read_text(
        encoding="utf-8"
    )


def default_output(epub: Path) -> Path:
    """``book_ebook.epub`` becomes ``book_paperback.pdf`` next to it."""
    stem = epub.stem
    if stem.endswith("_ebook"):
        stem = stem[: -len("_ebook")] + "_paperback"
    return epub.with_name(stem + ".pdf")


def with_print_stylesheets(page: str, stylesheets: Sequence[Path]) -> str:
    """The page with manuscripta's print stylesheet and the given ones after
    the EPUB's own stylesheets.

    Given to WeasyPrint as ``stylesheets``, they would be user stylesheets
    and lose to every rule of the EPUB (CSS Cascading and Inheritance Level
    4, 6.2 Cascade Origins). In the page they are author stylesheets like the
    EPUB's and win at equal specificity, the given ones last. Those are
    linked, so that their relative URLs (a font file) resolve against their
    own place. WeasyPrint only logs a linked stylesheet it cannot load or
    that is not served as text/css, so both stop here.
    """
    for path in stylesheets:
        if not path.is_file():
            raise SystemExit(f"no stylesheet at {path}")
        if path.suffix.lower() != ".css":
            raise SystemExit(f"a stylesheet needs the suffix .css: {path}")
    links = "".join(
        f'<link rel="stylesheet" href="{html.escape(path.resolve().as_uri())}" />\n'
        for path in stylesheets
    )
    style = f"<style>\n{default_stylesheet()}</style>\n"
    return page.replace("</head>", style + links + "</head>", 1)


def render(page: str, base_url: Path, stylesheets: Sequence[Path], output: Path) -> int:
    """Write the page as PDF with manuscripta's and the given stylesheets.

    Returns the number of pages. Link annotations and bookmarks are removed
    before writing.
    """
    page = with_print_stylesheets(page, stylesheets)
    try:
        from weasyprint import HTML
        from weasyprint.text.fonts import FontConfiguration
    except ImportError as error:
        raise SystemExit(INSTALL_HINT) from error

    # @font-face rules load only with a FontConfiguration given to the
    # rendering, which hands it to the stylesheets of the page (WeasyPrint
    # documentation, "First steps").
    fonts = FontConfiguration()
    document = HTML(string=page, base_url=str(base_url)).render(font_config=fonts)
    for page_ in document.pages:
        page_.links.clear()
        page_.bookmarks.clear()
    output.parent.mkdir(parents=True, exist_ok=True)
    document.write_pdf(output)
    return len(document.pages)


def build(epub: Path, output: Path, stylesheets: Sequence[Path]) -> str:
    """Set the EPUB as print PDF; returns a one-line report."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with zipfile.ZipFile(epub) as archive:
            archive.extractall(root)
        assembled = assemble(root)
        pages = render(assembled.html, root, stylesheets, output)
    return (
        f"{output}: {pages} pages, {assembled.toc_entries} entries in the table "
        f"of contents, {assembled.url_notes} URLs as footnotes, 0 links"
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="manuscripta-print-pdf",
        description="Set the print interior (PDF) of a book from its EPUB.",
    )
    parser.add_argument("epub", type=Path, help="the EPUB of the book")
    parser.add_argument(
        "--css",
        type=Path,
        action="append",
        default=None,
        help="a print stylesheet of the book, applied after manuscripta's; "
        "may be given more than once (default: config/print.css if present)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="the PDF to write (default: book_paperback.pdf next to book_ebook.epub)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.epub.is_file():
        raise SystemExit(f"no EPUB at {args.epub}")
    stylesheets = args.css
    if stylesheets is None:
        book_css = Path("config/print.css")
        stylesheets = [book_css] if book_css.is_file() else []
    output = args.output or default_output(args.epub)
    print(build(args.epub, output, stylesheets))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
