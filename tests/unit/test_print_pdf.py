import pytest

pytestmark = pytest.mark.unit

import sys
from pathlib import Path

from manuscripta.export import print_pdf
from manuscripta.export.print_pdf import (
    assemble,
    default_output,
    default_stylesheet,
    plain,
    read_spine,
    rewrite_body,
    toc_title,
    with_print_stylesheets,
)

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

OPF = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="cover_xhtml" href="text/cover.xhtml" media-type="application/xhtml+xml"/>
    <item id="title_page_xhtml" href="text/title_page.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch001_xhtml" href="text/ch001.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch002_xhtml" href="text/ch002.xhtml" media-type="application/xhtml+xml"/>
    <item id="stylesheet1" href="styles/stylesheet1.css" media-type="text/css"/>
  </manifest>
  <spine>
    <itemref idref="cover_xhtml"/>
    <itemref idref="title_page_xhtml"/>
    <itemref idref="nav"/>
    <itemref idref="ch001_xhtml"/>
    <itemref idref="ch002_xhtml"/>
  </spine>
</package>
"""


def xhtml(body: str, title: str = "doc", body_attrs: str = "") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" lang="de-DE">\n'
        f"<head><title>{title}</title></head>\n"
        f"<body{body_attrs}>\n{body}\n</body>\n</html>\n"
    )


def make_epub(root: Path) -> Path:
    """An unpacked EPUB as Pandoc writes it: cover, title page, nav, two chapters."""
    (root / "META-INF").mkdir(parents=True)
    (root / "META-INF" / "container.xml").write_text(CONTAINER, encoding="utf-8")
    text = root / "EPUB" / "text"
    text.mkdir(parents=True)
    (root / "EPUB" / "styles").mkdir()
    (root / "EPUB" / "content.opf").write_text(OPF, encoding="utf-8")
    (root / "EPUB" / "styles" / "stylesheet1.css").write_text("p {}", encoding="utf-8")
    (root / "EPUB" / "nav.xhtml").write_text(xhtml("<nav>toc</nav>"), encoding="utf-8")
    (text / "cover.xhtml").write_text(
        xhtml('<img src="../media/cover.jpg" alt="cover"/>', body_attrs=' id="cover"'),
        encoding="utf-8",
    )
    (text / "title_page.xhtml").write_text(
        xhtml(
            '<section epub:type="titlepage" class="titlepage">'
            '<h1 class="title">Das Buch</h1></section>',
            title="Das Buch",
        ),
        encoding="utf-8",
    )
    (text / "ch001.xhtml").write_text(
        xhtml(
            '<section id="vorwort" class="level1">\n<h1>Vorwort</h1>\n'
            '<p>See <a href="https://example.org/a?b=1&amp;c=2">the site</a> and '
            '<a href="https://example.org/x" class="uri">https://example.org/x</a>.</p>'
            '<p><a href="ch002.xhtml#kapitel-1">next</a></p>\n</section>'
        ),
        encoding="utf-8",
    )
    (text / "ch002.xhtml").write_text(
        xhtml(
            '<section id="kapitel-1" class="level1">\n<h1>Kapitel 1: <em>Start</em></h1>\n'
            '<table>\n<colgroup>\n<col style="width: 50%" />\n</colgroup>\n'
            "<tr><td>a</td></tr></table>\n</section>"
        ),
        encoding="utf-8",
    )
    return root


def test_read_spine_keeps_reading_order_and_drops_nav(tmp_path):
    documents, stylesheets = read_spine(make_epub(tmp_path))
    assert [d.name for d in documents] == [
        "cover.xhtml",
        "title_page.xhtml",
        "ch001.xhtml",
        "ch002.xhtml",
    ]
    assert [s.name for s in stylesheets] == ["stylesheet1.css"]


def test_read_spine_without_rootfile_is_an_error(tmp_path):
    (tmp_path / "META-INF").mkdir()
    (tmp_path / "META-INF" / "container.xml").write_text(
        '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"/>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="rootfile"):
        read_spine(tmp_path)


@pytest.mark.parametrize(
    "lang, expected",
    [
        ("de-DE", "Inhaltsverzeichnis"),
        ("de", "Inhaltsverzeichnis"),
        ("en-US", "Contents"),
        ("EL", "Περιεχόμενα"),
        ("fr", "Table des matières"),
        ("xx", "Contents"),
    ],
)
def test_toc_title_by_language(lang, expected):
    assert toc_title(lang) == expected


def test_plain_drops_tags_and_entities():
    assert plain(" Kapitel 1: <em>Start</em> &amp; mehr ") == "Kapitel 1: Start & mehr"


def test_external_link_gets_its_url_as_footnote(tmp_path):
    body, notes = rewrite_body(
        tmp_path / "ch.xhtml",
        '<a href="https://example.org/a?b=1&amp;c=2">the site</a>',
        {},
    )
    assert notes == 1
    assert body.endswith(
        '</a><span class="url-note">https://example.org/a?b=1&amp;c=2</span>'
    )


def test_link_whose_text_is_the_url_gets_no_footnote(tmp_path):
    anchor = '<a href="https://example.org/a?b=1&amp;c=2">https://example.org/a?b=1&amp;c=2</a>'
    body, notes = rewrite_body(tmp_path / "ch.xhtml", anchor, {})
    assert (body, notes) == (anchor, 0)


def test_links_between_documents_point_into_the_page(tmp_path):
    body, notes = rewrite_body(
        tmp_path / "ch.xhtml",
        '<a href="ch002.xhtml#kapitel-1">a</a> <a href="ch002.xhtml">b</a>'
        ' <a href="#local">c</a>',
        {"ch002.xhtml": "file-ch002"},
    )
    assert notes == 0
    assert body == (
        '<a href="#kapitel-1">a</a> <a href="#file-ch002">b</a> <a href="#local">c</a>'
    )


def test_relative_image_becomes_an_absolute_file_uri(tmp_path):
    document = tmp_path / "EPUB" / "text" / "ch.xhtml"
    body, _ = rewrite_body(
        document,
        '<img src="../media/fig.png" alt="x"/><img src="data:image/png;base64,AA"/>',
        {},
    )
    expected = (tmp_path / "EPUB" / "media" / "fig.png").resolve().as_uri()
    assert f'src="{expected}"' in body
    assert 'src="data:image/png;base64,AA"' in body


def test_only_a_table_with_column_widths_is_marked_fixed(tmp_path):
    body, _ = rewrite_body(
        tmp_path / "ch.xhtml",
        '<table>\n<colgroup><col style="width: 50%" /></colgroup></table>'
        "<table><tr><td>natural</td></tr></table>",
        {},
    )
    assert body.count('<table class="print-fixed">') == 1
    assert "<table><tr><td>natural" in body


def test_assemble_puts_the_toc_after_the_title_page_and_leaves_the_cover_out(
    tmp_path,
):
    assembled = assemble(make_epub(tmp_path))
    page = assembled.html
    assert 'lang="de-DE"' in page
    assert "<title>Das Buch</title>" in page
    assert 'id="cover"' not in page and "cover.jpg" not in page
    assert page.index('class="epub-file title-file"') < page.index("print-toc")
    assert page.index("print-toc") < page.index('id="file-ch001"')
    assert "<h1>Inhaltsverzeichnis</h1>" in page
    assert '<li><a href="#vorwort">Vorwort</a></li>' in page
    assert '<li><a href="#kapitel-1">Kapitel 1: Start</a></li>' in page
    assert '<a href="#kapitel-1">next</a>' in page
    assert '<table class="print-fixed">' in page
    assert "stylesheet1.css" in page
    assert (assembled.toc_entries, assembled.url_notes) == (2, 1)


def test_default_output_names_the_paperback_next_to_the_ebook():
    assert default_output(Path("out/book_ebook.epub")) == Path("out/book_paperback.pdf")
    assert default_output(Path("out/book.epub")) == Path("out/book.pdf")


def test_default_stylesheet_sets_the_kdp_page():
    css = default_stylesheet()
    assert "size: 6in 9in" in css
    assert "float: footnote" in css
    assert "target-counter" in css


def test_print_stylesheets_come_after_the_epub_stylesheet(tmp_path):
    page = assemble(make_epub(tmp_path / "book")).html
    book_css = tmp_path / "config" / "print.css"
    book_css.parent.mkdir()
    book_css.write_text("body { font-family: Gelasio; }", encoding="utf-8")

    printed = with_print_stylesheets(page, [book_css])

    head = printed[: printed.index("</head>")]
    epub_css = head.index("stylesheet1.css")
    own = head.index("<style>")
    book = head.index(f'<link rel="stylesheet" href="{book_css.resolve().as_uri()}" />')
    assert epub_css < own < book
    assert "size: 6in 9in" in head[own:book]
    assert printed.count("<style>") == 1


def test_print_stylesheets_stop_at_a_missing_stylesheet(tmp_path):
    with pytest.raises(SystemExit, match="no stylesheet at"):
        with_print_stylesheets("<head></head>", [tmp_path / "print.css"])


def test_print_stylesheets_stop_at_a_stylesheet_without_css_suffix(tmp_path):
    # WeasyPrint takes a linked file:// stylesheet only as text/css, which
    # urllib derives from the suffix; any other would be read as empty.
    sheet = tmp_path / "print.txt"
    sheet.write_text("p {}", encoding="utf-8")
    with pytest.raises(SystemExit, match=r"suffix \.css"):
        with_print_stylesheets("<head></head>", [sheet])


def test_render_without_weasyprint_names_the_extra(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    with pytest.raises(SystemExit, match=r"manuscripta\[print\]"):
        print_pdf.render("<html/>", tmp_path, [], tmp_path / "out.pdf")


def test_main_without_epub_stops(tmp_path):
    with pytest.raises(SystemExit, match="no EPUB"):
        print_pdf.main([str(tmp_path / "missing.epub")])


def test_main_passes_the_given_stylesheets_and_output(tmp_path, monkeypatch, capsys):
    epub = tmp_path / "book_ebook.epub"
    epub.write_bytes(b"")
    seen = {}

    def fake_build(path, output, stylesheets):
        seen.update(path=path, output=output, stylesheets=list(stylesheets))
        return "report"

    monkeypatch.setattr(print_pdf, "build", fake_build)
    css = tmp_path / "print.css"
    assert print_pdf.main([str(epub), "--css", str(css)]) == 0
    assert seen == {
        "path": epub,
        "output": tmp_path / "book_paperback.pdf",
        "stylesheets": [css],
    }
    assert capsys.readouterr().out == "report\n"
