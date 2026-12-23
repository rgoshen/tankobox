"""Covers, which are made from untrusted images."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from factories import make_cbz
from tankobox.application.images import cover_path, make_cover, save_cover
from tankobox.infrastructure.archives import Limits, UnreadableComic, open_comic


def encoded(image: Image.Image, kind: str = "PNG", **options: object) -> bytes:
    buffer = BytesIO()
    image.save(buffer, kind, **options)
    return buffer.getvalue()


def cover_of(tmp_path: Path, data: bytes, name: str = "p1.png", **limits: int) -> Image.Image:
    path = make_cbz(tmp_path / "x.cbz", files=[(name, data)])
    with open_comic(path, Limits(**limits)) as comic:
        cover = Image.open(BytesIO(make_cover(comic)))
        cover.load()
    return cover


@pytest.mark.parametrize(
    "size, expected",
    [((600, 600), (300, 300)), ((600, 1200), (225, 450)), ((100, 150), (100, 150))],
)
def test_a_cover_fits_the_box_without_cropping_or_enlarging(
    tmp_path: Path, size: tuple[int, int], expected: tuple[int, int]
) -> None:
    cover = cover_of(tmp_path, encoded(Image.new("RGB", size, "red")))

    assert (cover.format, cover.size) == ("WEBP", expected)


def near(cover: Image.Image, colour: tuple[int, int, int]) -> bool:
    pixel = cover.convert("RGB").getpixel((cover.width // 2, cover.height // 2))
    assert isinstance(pixel, tuple)
    return all(abs(a - b) < 12 for a, b in zip(pixel, colour, strict=True))


def palette_with_transparency() -> bytes:
    image = Image.new("P", (40, 60), 0)
    image.putpalette([0, 0, 0] * 256)
    return encoded(image, transparency=0)


@pytest.mark.parametrize(
    "data, colour",
    [
        (encoded(Image.new("RGBA", (40, 60), (0, 0, 0, 0))), (255, 255, 255)),
        (encoded(Image.new("LA", (40, 60), (0, 0))), (255, 255, 255)),
        (palette_with_transparency(), (255, 255, 255)),
        (encoded(Image.new("CMYK", (40, 60), (0, 255, 255, 0)), "JPEG"), (255, 0, 0)),
        (encoded(Image.new("I;16", (40, 60), 32768)), (128, 128, 128)),
        (encoded(Image.new("1", (40, 60), 1)), (255, 255, 255)),
    ],
    ids=["rgba", "grey with alpha", "palette", "cmyk", "16-bit", "bilevel"],
)
def test_every_kind_of_image_gives_a_true_cover(
    tmp_path: Path, data: bytes, colour: tuple[int, int, int]
) -> None:
    assert near(cover_of(tmp_path, data), colour)


def test_an_animation_gives_its_first_frame(tmp_path: Path) -> None:
    frames = [Image.new("RGB", (40, 60), colour) for colour in ("red", "blue")]
    data = encoded(frames[0], "GIF", save_all=True, append_images=frames[1:])

    assert near(cover_of(tmp_path, data, "p1.gif"), (255, 0, 0))


def test_a_cover_is_turned_as_the_camera_says(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: turn a quarter.
    data = encoded(Image.new("RGB", (800, 400), "red"), "JPEG", exif=exif)

    assert cover_of(tmp_path, data, "p1.jpg").size == (225, 450)


def test_an_image_with_too_many_pixels_is_not_decoded(tmp_path: Path) -> None:
    data = encoded(Image.new("RGB", (100, 100), "red"))

    with pytest.raises(UnreadableComic, match="too large"):
        cover_of(tmp_path, data, max_pixels=9_999)


def test_only_page_formats_are_opened(tmp_path: Path) -> None:
    # An EPS named as a page would otherwise start Ghostscript.
    data = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n"

    with pytest.raises(OSError):
        cover_of(tmp_path, data)


def test_a_cover_is_stored_by_fingerprint_and_leaves_nothing_behind(tmp_path: Path) -> None:
    fingerprint = "v1:" + "ab" * 32

    path = save_cover(tmp_path, fingerprint, b"webp")

    assert path == cover_path(tmp_path, fingerprint)
    assert path.relative_to(tmp_path).parts[:2] == ("thumbnails", "ab")
    assert path.read_bytes() == b"webp"
    assert list(path.parent.iterdir()) == [path]


def test_a_cover_that_cannot_be_written_leaves_no_part_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(source: object, target: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)

    with pytest.raises(OSError):
        save_cover(tmp_path, "v1:" + "cd" * 32, b"webp")

    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []
