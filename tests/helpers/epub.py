"""An unpacked EPUB as Pandoc writes it, for tests that read one."""

from __future__ import annotations

from pathlib import Path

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
