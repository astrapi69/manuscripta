import pytest

pytestmark = pytest.mark.unit

from pathlib import Path

from PIL import Image

from manuscripta.export import check_margins
from manuscripta.export.check_margins import DPI, check_page, inked, strips

WIDTH, HEIGHT = 6 * DPI, 9 * DPI  # a 6 x 9 inch page


def page(dots: list[tuple[int, int]] = (), mode: str = "L") -> Image.Image:
    image = Image.new(mode, (WIDTH, HEIGHT), "white")
    for x, y in dots:
        image.putpixel((x, y), 0 if mode == "L" else (0, 0, 0))
    return image


def test_strips_lie_along_the_four_edges():
    boxes = strips(WIDTH, HEIGHT, 0.5, 0.25)
    side, head = round(0.5 * DPI), round(0.25 * DPI)
    assert boxes == {
        "left": (0, 0, side, HEIGHT),
        "right": (WIDTH - side, 0, WIDTH, HEIGHT),
        "top": (0, 0, WIDTH, head),
        "bottom": (0, HEIGHT - head, WIDTH, HEIGHT),
    }


def test_inked_sees_a_dark_pixel_and_ignores_light_grey():
    image = page([(5, 5)])
    image.putpixel((40, 40), 220)  # antialiasing grey stays paper
    assert inked(image, (0, 0, 10, 10))
    assert not inked(image, (30, 30, 50, 50))


def test_inked_reads_colour_pages_too():
    assert inked(page([(5, 5)], mode="RGB"), (0, 0, 10, 10))
    assert not inked(page(mode="RGB"), (0, 0, 10, 10))


def test_check_page_names_every_strip_with_ink():
    middle = (WIDTH // 2, HEIGHT // 2)
    assert check_page(page([middle]), 0.5, 0.25) == []
    assert check_page(page([(WIDTH - 2, HEIGHT // 2)]), 0.5, 0.25) == ["right"]
    assert check_page(page([(1, 1)]), 0.5, 0.25) == ["left", "top"]
    assert check_page(page([(WIDTH // 2, HEIGHT - 2)]), 0.5, 0.25) == ["bottom"]


def write_pages(folder: Path, images: list[Image.Image]) -> list[Path]:
    paths = []
    for number, image in enumerate(images, start=1):
        path = folder / f"p-{number:03d}.pgm"
        image.save(path)
        paths.append(path)
    return paths


def test_check_reports_the_pages_with_ink_near_the_edge(tmp_path, monkeypatch):
    images = [page(), page([(WIDTH - 2, 100)]), page()]
    rendered = tmp_path / "pages"
    rendered.mkdir()
    monkeypatch.setattr(
        check_margins, "render_pages", lambda pdf, folder: write_pages(rendered, images)
    )
    assert check_margins.check(tmp_path / "book.pdf", 0.5, 0.25) == (
        3,
        ["page 2: right"],
    )


def test_main_exits_1_and_lists_the_pages(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(
        check_margins, "check", lambda path, side, head: (2, ["page 2: right"])
    )
    assert check_margins.main([str(pdf)]) == 1
    out = capsys.readouterr().out
    assert "2 pages checked" in out and "on 1 pages" in out
    assert "  page 2: right" in out


def test_main_exits_0_when_every_page_is_clear(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(check_margins, "check", lambda path, side, head: (5, []))
    assert check_margins.main([str(pdf), "--side", "0.4", "--head", "0.2"]) == 0
    assert "within 0.4 in of the sides or 0.2 in" in capsys.readouterr().out


def test_main_without_pdf_stops(tmp_path):
    with pytest.raises(SystemExit, match="no PDF"):
        check_margins.main([str(tmp_path / "missing.pdf")])
