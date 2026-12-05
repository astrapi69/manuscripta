"""Layer-2 integration tests for the print PDF: real WeasyPrint, real pdftoppm.

``manuscripta-print-pdf`` renders through WeasyPrint (the optional extra
``print``) and ``manuscripta-check-margins`` renders through poppler's
``pdftoppm``. The unit tests cover the HTML preparation and the pixel
logic; these tests cross the seam and read the written PDF back with
PyMuPDF. Each skips when its tool is missing.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

fitz = pytest.importorskip("fitz")

from manuscripta.export import check_margins, print_pdf

CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="EPUB/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)
OPF = (
    '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" '
    'version="3.0"><manifest>'
    '<item id="title" href="text/title_page.xhtml" media-type="application/xhtml+xml"/>'
    '<item id="ch1" href="text/ch001.xhtml" media-type="application/xhtml+xml"/>'
    '<item id="css" href="styles/stylesheet1.css" media-type="text/css"/>'
    '</manifest><spine><itemref idref="title"/><itemref idref="ch1"/></spine>'
    "</package>"
)


def page(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE html>'
        '<html xmlns="http://www.w3.org/1999/xhtml" lang="de-DE">'
        f"<head><title>Testbuch</title></head><body>{body}</body></html>"
    )


def write_epub(path: Path, css: str = "body { font-size: 1em; }") -> Path:
    """A two-page EPUB whose own stylesheet is ``css``."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("EPUB/content.opf", OPF)
        archive.writestr("EPUB/styles/stylesheet1.css", css)
        archive.writestr(
            "EPUB/text/title_page.xhtml",
            page(
                '<section class="titlepage"><h1 class="title">Testbuch</h1></section>'
            ),
        )
        archive.writestr(
            "EPUB/text/ch001.xhtml",
            page(
                '<section id="kapitel-1" class="level1"><h1>Kapitel 1</h1>'
                '<p>Mehr dazu auf <a href="https://example.org/mehr">der Seite</a>.</p>'
                "</section>"
            ),
        )
    return path


def test_print_pdf_writes_pages_without_links_or_bookmarks(tmp_path):
    pytest.importorskip("weasyprint")
    epub = write_epub(tmp_path / "book_ebook.epub")
    output = tmp_path / "book_paperback.pdf"

    report = print_pdf.build(epub, output, [])

    assert report.endswith(
        "1 entries in the table of contents, 1 URLs as footnotes, 0 links"
    )
    with fitz.open(output) as pdf:
        assert pdf.page_count == 3  # title page, table of contents, chapter
        first = pdf[0].rect
        assert (round(first.width), round(first.height)) == (432, 648)  # 6 x 9 in
        assert all(p.first_annot is None for p in pdf)
        assert all(not p.get_links() for p in pdf)
        assert pdf.get_toc() == []
        text = "".join(p.get_text() for p in pdf)
    assert "Inhaltsverzeichnis" in text
    assert "https://example.org/mehr" in text  # the footnote


RED = 0xFF0000
BLUE = 0x0000FF
BLACK = 0x000000


def colours(pdf_path: Path, text: str) -> set[int]:
    """The colours of the text spans of the PDF that contain ``text``."""
    with fitz.open(pdf_path) as pdf:
        return {
            span["color"]
            for pdf_page in pdf
            for block in pdf_page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
            if text in span["text"]
        }


def test_the_print_stylesheet_of_the_book_overrides_the_epub_stylesheet(tmp_path):
    """config/print.css wins over the e-book's rule of equal specificity (#59)."""
    pytest.importorskip("weasyprint")
    epub = write_epub(tmp_path / "book_ebook.epub", css="p { color: #ff0000; }")
    book_css = tmp_path / "print.css"
    book_css.write_text("p { color: #0000ff; }", encoding="utf-8")
    output = tmp_path / "book_paperback.pdf"

    print_pdf.build(epub, output, [book_css])

    assert colours(output, "Mehr dazu") == {BLUE}


def test_the_print_stylesheet_of_manuscripta_overrides_the_epub_stylesheet(tmp_path):
    """manuscripta's print.css takes the e-book's link colour away (#59)."""
    pytest.importorskip("weasyprint")
    epub = write_epub(tmp_path / "book_ebook.epub", css="a { color: #ff0000; }")
    output = tmp_path / "book_paperback.pdf"

    print_pdf.build(epub, output, [])

    assert colours(output, "Seite") == {BLACK}


def test_a_missing_book_stylesheet_stops_the_build(tmp_path):
    pytest.importorskip("weasyprint")
    epub = write_epub(tmp_path / "book_ebook.epub")

    with pytest.raises(SystemExit, match="no stylesheet at"):
        print_pdf.build(epub, tmp_path / "book_paperback.pdf", [tmp_path / "no.css"])


def make_pdf(path: Path, x: float) -> Path:
    """A 6 x 9 inch page with one word whose left edge is at ``x`` points."""
    with fitz.open() as pdf:
        pdf.new_page(width=432, height=648).insert_text((x, 324), "Text", fontsize=12)
        pdf.save(path)
    return path


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="pdftoppm not on PATH")
def test_check_margins_finds_ink_at_the_edge_only(tmp_path):
    inside = make_pdf(tmp_path / "inside.pdf", 150)
    outside = make_pdf(tmp_path / "outside.pdf", 405)  # the word ends past 0.5 in

    assert check_margins.check(inside, 0.5, 0.25) == (1, [])
    assert check_margins.check(outside, 0.5, 0.25) == (1, ["page 1: right"])
