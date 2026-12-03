"""Report every page of a print PDF that has ink near the paper edge.

The pages are rendered with ``pdftoppm`` (poppler) and searched for dark
pixels in strips along the edges: ``side`` inches from the left and the
right edge, ``head`` inches from the top and the bottom. manuscripta's
print stylesheet keeps at least 0.6 inch on every side, so ink in these
strips means that something ran out of the text area. KDP asks for at
least 0.25 inch.

Usage::

    manuscripta-check-margins output/book_paperback.pdf
    manuscripta-check-margins output/book_paperback.pdf --side 0.5 --head 0.25

Exits with 1 when a page has ink in a strip.
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from PIL import Image

DPI = 50
DARK = 200  # 0 black ... 255 white; lighter pixels are paper or antialiasing

Box = tuple[int, int, int, int]


def strips(width: int, height: int, side: float, head: float) -> dict[str, Box]:
    """The four edge strips of a page of ``width`` x ``height`` pixels."""
    s, h = round(side * DPI), round(head * DPI)
    return {
        "left": (0, 0, s, height),
        "right": (width - s, 0, width, height),
        "top": (0, 0, width, h),
        "bottom": (0, height - h, width, height),
    }


def inked(image: Image.Image, box: Box) -> bool:
    """Whether the box holds a pixel darker than paper."""
    darkest = image.crop(box).getextrema()[0]
    if isinstance(darkest, tuple):  # several bands: the darkest of them
        darkest = min(darkest)
    return darkest < DARK


def check_page(image: Image.Image, side: float, head: float) -> list[str]:
    """The names of the strips of one page that hold ink."""
    width, height = image.size
    return [
        name
        for name, box in strips(width, height, side, head).items()
        if inked(image, box)
    ]


def render_pages(pdf: Path, folder: Path) -> list[Path]:
    """The pages of the PDF as grey images in ``folder``, in order."""
    subprocess.run(
        ["pdftoppm", "-r", str(DPI), "-gray", str(pdf), str(folder / "p")],
        check=True,
    )
    return sorted(folder.glob("p-*.pgm"))


def check(pdf: Path, side: float, head: float) -> tuple[int, list[str]]:
    """The number of pages and one line per page with ink near the edge."""
    with tempfile.TemporaryDirectory() as tmp:
        pages = render_pages(pdf, Path(tmp))
        bad = []
        for number, path in enumerate(pages, start=1):
            with Image.open(path) as image:
                hits = check_page(image, side, head)
            if hits:
                bad.append(f"page {number}: {', '.join(hits)}")
    return len(pages), bad


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="manuscripta-check-margins",
        description="Report the pages of a print PDF with ink near the edge.",
    )
    parser.add_argument("pdf", type=Path, help="the print PDF")
    parser.add_argument(
        "--side", type=float, default=0.5, help="inches from left and right"
    )
    parser.add_argument(
        "--head", type=float, default=0.25, help="inches from top and bottom"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.pdf.is_file():
        raise SystemExit(f"no PDF at {args.pdf}")
    count, bad = check(args.pdf, args.side, args.head)
    print(
        f"{args.pdf}: {count} pages checked, ink within {args.side} in of the "
        f"sides or {args.head} in of top and bottom on {len(bad)} pages"
    )
    for line in bad:
        print(f"  {line}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
