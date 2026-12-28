"""Invented comics for the browser tests, made inside the image from ``tests/factories.py``.

Run as ``python make_comics.py <tests folder> <output folder> <set>``.
"""

import sys
from io import BytesIO
from pathlib import Path

tests, out, wanted = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(tests))

from PIL import Image, ImageDraw  # noqa: E402

from factories import make_cbz, page_image, page_name  # noqa: E402

SCALE_SERIES = 200
SCALE_ISSUES = 100


def comic(name: str, pages: int, first: int = 0) -> None:
    """A comic of ``pages`` pages. ``first`` makes its pages, and so its fingerprint, its own."""
    path = out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    files = [(page_name(n), page_image(first + n)) for n in range(pages)]
    make_cbz(path, files=files)


def titled(name: str, first: int, **fields: str) -> None:
    """A comic of four pages whose ``ComicInfo.xml`` says these of it."""
    inside = "".join(f"<{field}>{value}</{field}>" for field, value in fields.items())
    files = [(page_name(n), page_image(first + n)) for n in range(4)]
    files.append(("ComicInfo.xml", f"<ComicInfo>{inside}</ComicInfo>".encode()))
    make_cbz(out / name, files=files)


def scanned_page(number: int) -> bytes:
    """A page as large as a scanned one, grainy so that it takes time to decode."""
    image = Image.effect_noise((1600, 2400), 24).convert("RGB")
    ImageDraw.Draw(image).rectangle((100, 100, 500, 500), fill=(number * 30, 80, 160))
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()


if wanted == "first-run":
    comic("Invented Comic 001.cbz", pages=3)
elif wanted == "flat":
    for issue in range(12):
        comic(f"Invented Comic {issue + 1:03}.cbz", pages=1, first=issue)
elif wanted == "shelf":
    # Comics of several pages, so that one can be part of the way read.
    for issue in range(6):
        comic(f"Invented Comic {issue + 1:03}.cbz", pages=4, first=issue * 4)
elif wanted == "titled":
    # Some with titles of their own, which have the series beside them, and some without.
    long = "A very long invented name " * 5
    harbour = "Paper Harbour"
    titled("Invented Comic 001.cbz", 0, Title="The Lantern Road", Series=harbour, Number="4")
    titled("Invented Comic 002.cbz", 4, Title=long, Series=long, Volume="2", Number="1234")
    titled("Invented Comic 003.cbz", 8, Title="Night Ferry", Series=harbour, Number="5")
    for issue in range(3, 5):
        comic(f"Invented Comic {issue + 1:03}.cbz", pages=4, first=issue * 4)
    titled("Invented Comic 006.cbz", 20, Series=long, Volume="2", Number="7")
elif wanted == "numbers":
    # Volumes and numbers too long to fit, beside a long name and a very short one.
    fern = "The Extraordinary Voyages of Captain Fern"
    day = "Free Comic Book Day"
    titled("Invented Comic 001.cbz", 0, Series=fern, Volume="2019", Number=day)
    titled("Invented Comic 002.cbz", 4, Title="Lost", Series=fern, Volume="2019", Number=day)
    titled("Invented Comic 003.cbz", 8, Title="Found", Series=fern, Volume="2019", Number="1234")
    titled("Invented Comic 004.cbz", 12, Series="Io", Volume="2019", Number=day)
    titled(
        "Invented Comic 005.cbz",
        16,
        Series="رحلات القبطان العجيبة في البحار البعيدة جدا",
        Number="7",
    )
elif wanted == "manga":
    comic("Invented Manga v01.cbz", pages=6)
elif wanted == "move":
    comic("Series A/Invented 001.cbz", pages=5)
    comic("Series A/Invented 002.cbz", pages=3, first=100)
elif wanted == "scale":
    # 20,000 comics, one of which has large pages for the reader. It sorts first.
    # The last series has a Japanese name, for the search timing to look for.
    out.joinpath("Aardvark").mkdir(parents=True)
    make_cbz(
        out / "Aardvark/Aardvark 001.cbz",
        files=[(page_name(n), scanned_page(n)) for n in range(8)],
    )
    for number in range(SCALE_SERIES * SCALE_ISSUES - 1):
        series, issue = divmod(number, SCALE_ISSUES)
        name = "霧の灯台" if series == SCALE_SERIES - 1 else f"Series {series:03}"
        comic(f"{name}/{name} {issue + 1:03}.cbz", pages=1, first=number)
else:
    sys.exit(f"no such set of comics: {wanted}")
