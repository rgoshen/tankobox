"""Small comics of every format, made from generated images.

Pages are numbered from 0 in reading order, and archives store them backwards, so a reader that
keeps the archive's order instead of page order fails.
"""

import random
import zipfile
from io import BytesIO
from pathlib import Path

import py7zr
from PIL import Image, ImageDraw

PAGE_SIZE = (300, 450)
Files = list[tuple[str, bytes]]


def page_image(number: int, size: tuple[int, int] = PAGE_SIZE, *, noise: bool = False) -> bytes:
    """A PNG that differs for every ``number``. ``noise`` makes it incompressible."""
    if noise:
        data = random.Random(number).randbytes(size[0] * size[1] * 3)
        image = Image.frombytes("RGB", size, data)
    else:
        image = Image.new("RGB", size, ((number * 67) % 256, (number * 131) % 256, 200))
        ImageDraw.Draw(image).text((10, 10), str(number), fill=(0, 0, 0))
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def page_name(number: int) -> str:
    # Unpadded, so that only natural order puts page 10 after page 9.
    return f"p{number + 1}.png"


def comic_files(
    pages: int,
    comicinfo: str | None = None,
    size: tuple[int, int] = PAGE_SIZE,
    *,
    noise: bool = False,
) -> Files:
    files = [(page_name(n), page_image(n, size, noise=noise)) for n in reversed(range(pages))]
    if comicinfo is not None:
        files.append(("ComicInfo.xml", comicinfo.encode()))
    return files


def make_cbz(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    files: Files | None = None,
    compression: int = zipfile.ZIP_STORED,
    size: tuple[int, int] = PAGE_SIZE,
    noise: bool = False,
) -> Path:
    if files is None:
        files = comic_files(pages, comicinfo, size, noise=noise)
    with zipfile.ZipFile(path, "w", compression) as archive:
        for name, data in files:
            archive.writestr(name, data)
    return path


def make_folder(path: Path, pages: int = 3, comicinfo: str | None = None) -> Path:
    path.mkdir()
    for name, data in comic_files(pages, comicinfo):
        (path / name).write_bytes(data)
    return path


def make_cb7(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    files: Files | None = None,
    filters: list[dict[str, int]] | None = None,
    password: str | None = None,
) -> Path:
    """Solid and compressed, as 7-Zip writes by default."""
    if files is None:
        files = comic_files(pages, comicinfo)
    with py7zr.SevenZipFile(path, "w", filters=filters, password=password) as archive:
        for name, data in files:
            archive.writestr(data, name)
    return path


def make_pdf(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    sizes: list[tuple[int, int]] | None = None,
) -> Path:
    """One image per page, sized to render at 200 dpi as it was drawn. PDFs hold no comicinfo."""
    images = [
        Image.open(BytesIO(page_image(n, size)))
        for n, size in enumerate(sizes or [PAGE_SIZE] * pages)
    ]
    images[0].save(path, "PDF", save_all=True, append_images=images[1:], resolution=200)
    return path
