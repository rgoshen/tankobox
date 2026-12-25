"""Covers, which are made from untrusted images."""

import threading
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageFile

from factories import make_cbz
from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.domain import image_rules
from tankobox.infrastructure import image_drawing
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.image_drawing import cover_path, make_cover, save_cover
from tankobox.infrastructure.jxl import Jxl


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


def test_the_limit_for_covers_is_far_below_the_one_for_pages() -> None:
    page_limit = Limits().max_pixels
    assert page_limit // 4 >= image_rules.COVER_MAX_PIXELS


def test_an_image_over_the_cover_limit_is_not_decoded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(image_rules, "COVER_MAX_PIXELS", 100 * 100)
    monkeypatch.setattr(ImageFile.ImageFile, "load", lambda self: pytest.fail("decoded"))

    with pytest.raises(UnreadableComic, match="too large"):
        cover_of(tmp_path, encoded(Image.new("RGBA", (101, 100))))


def test_a_large_jpeg_gets_a_cover_by_decoding_it_smaller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(image_rules, "COVER_MAX_PIXELS", 1000 * 1000)
    data = encoded(Image.new("RGB", (2400, 3600), "red"), "JPEG")

    cover = cover_of(tmp_path, data, "p1.jpg")

    assert cover.size == (300, 450)
    assert near(cover, (254, 0, 0))


def test_an_image_is_shrunk_before_it_is_converted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[int, int]] = []
    real = image_drawing._flatten

    def flatten(image: Image.Image) -> Image.Image:
        seen.append(image.size)
        return real(image)

    monkeypatch.setattr(image_drawing, "_flatten", flatten)

    cover_of(tmp_path, encoded(Image.new("RGBA", (900, 1800), "red")))

    assert seen == [(225, 450)]


def test_only_one_large_cover_is_decoded_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(image_rules, "LARGE_PIXELS", 10)
    data = encoded(Image.new("RGB", (40, 60), "red"))
    path = make_cbz(tmp_path / "x.cbz", files=[("p1.png", data)])
    lock = threading.Lock()
    inside: list[int] = []
    busy = 0
    real = image_drawing._flatten

    def slow(image: Image.Image) -> Image.Image:
        nonlocal busy
        with lock:
            busy += 1
            inside.append(busy)
        time.sleep(0.05)
        with lock:
            busy -= 1
        return real(image)

    monkeypatch.setattr(image_drawing, "_flatten", slow)

    def draw() -> None:
        with open_comic(path) as comic:
            make_cover(comic)

    threads = [threading.Thread(target=draw) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert inside == [1, 1, 1, 1]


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


def test_drawing_through_the_port_passes_on_the_way_to_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked: list[object] = []
    monkeypatch.setattr(
        image_drawing, "make_cover", lambda reader, stopped: asked.append(stopped) or b"x"
    )

    def stopped() -> bool:
        return True

    with open_comic(make_cbz(tmp_path / "x.cbz")) as comic:
        image_drawing.PillowDrawing(Jxl()).make_cover(comic, stopped)

    assert asked == [stopped]
