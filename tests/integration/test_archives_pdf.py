"""Reading PDF comics."""

import hashlib
import subprocess
import sys
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from archive_support import (
    SMALL,
    fingerprint,
)
from factories import (
    make_blank_pdf,
    make_pdf,
    page_image,
)
from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import open_comic


def broken_pdf(folder: Path) -> Path:
    path = folder / "x.pdf"
    path.write_bytes(b"%PDF-1.7\n" + bytes(range(256)) * 4)
    return path


def truncated_pdf(folder: Path) -> Path:
    path = make_pdf(folder / "x.pdf")
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    return path


def long_pdf(folder: Path) -> Path:
    return make_pdf(folder / "x.pdf", pages=21)


def test_a_pdf_fingerprint_is_of_the_file_itself(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "x.pdf")

    assert fingerprint(path) == f"v1:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def test_pdf_pages_render_in_order_as_jpeg(tmp_path: Path) -> None:
    with open_comic(make_pdf(tmp_path / "x.pdf", pages=12)) as comic:
        assert comic.format is ComicFormat.PDF
        for index, data in [(n, comic.read_page(n)) for n in range(12)]:
            image = Image.open(BytesIO(data))
            assert image.format == "JPEG"
            drawn = Image.open(BytesIO(page_image(index))).getpixel((150, 200))
            rendered = image.convert("RGB").getpixel((150, 200))
            assert isinstance(drawn, tuple) and isinstance(rendered, tuple)
            assert all(abs(a - b) < 8 for a, b in zip(drawn, rendered, strict=True))


def test_a_pdf_page_too_large_to_render_is_skipped(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "x.pdf", sizes=[(300, 450), (400, 400), (300, 450)])

    with open_comic(path, Limits(max_pixels=150_000)) as comic:
        pages = dict(comic.read_pages())

        assert pages[1] is None
        assert pages[0] is not None and pages[2] is not None


BAD_FILES = [
    broken_pdf,
    truncated_pdf,
    long_pdf,
]


@pytest.mark.parametrize("bad", BAD_FILES)
def test_bad_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


def drawn_size(path: Path) -> tuple[int, int]:
    with open_comic(path) as comic:
        return Image.open(BytesIO(comic.read_page(0))).size


# Sizes in points, of 1/72 inch: a 10 by 100 inch strip and a 22 by 17 inch spread.
@pytest.mark.parametrize(
    ("points", "pixels"),
    [((720, 7200), (2000, 20000)), ((1584, 1224), (4400, 3400))],
)
def test_a_tall_or_wide_page_is_drawn_at_200_dpi(
    points: tuple[int, int], pixels: tuple[int, int], tmp_path: Path
) -> None:
    assert drawn_size(make_blank_pdf(tmp_path / "x.pdf", *points)) == pixels


def test_a_huge_pdf_page_is_drawn_smaller(tmp_path: Path) -> None:
    # 13,889 by 6,945 pixels at 200 dpi, scaled to 50 megapixels.
    assert drawn_size(make_blank_pdf(tmp_path / "x.pdf", 5000, 2500)) == (10000, 5000)


def test_a_very_long_page_keeps_to_what_a_jpeg_can_hold(tmp_path: Path) -> None:
    width, height = drawn_size(make_blank_pdf(tmp_path / "x.pdf", 72, 72_000))

    assert 65_000 < height <= 65_500
    assert width == pytest.approx(height / 1000, abs=1)


def test_drawing_a_huge_page_holds_one_copy_of_it(tmp_path: Path) -> None:
    path = make_blank_pdf(tmp_path / "x.pdf", 3600, 3600)
    script = (
        "import resource, sys\n"
        "from pathlib import Path\n"
        "from tankobox.infrastructure.archives import open_comic\n"
        "with open_comic(Path(sys.argv[1])) as comic:\n"
        "    comic.read_page(0)\n"
        # Linux keeps ``ru_maxrss`` across exec, so it would count what the tests before used.
        "if sys.platform == 'linux':\n"
        "    status = Path('/proc/self/status').read_text()\n"
        "    print(int(status.split('VmHWM:')[1].split()[0]) * 1024)\n"
        "else:\n"
        "    print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)\n"
    )

    # Its own process, since the memory is PDFium's and Pillow's, not Python's.
    output = subprocess.check_output([sys.executable, "-c", script, str(path)], text=True)

    assert int(output) < 400 * 1024**2
