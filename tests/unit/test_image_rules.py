import pytest

from tankobox.domain import image_rules
from tankobox.domain.image_rules import PageImage, showable


def page(format: str, width: int, height: int) -> PageImage:
    return PageImage(format, width, height, 1, False)


@pytest.mark.parametrize("format", ["JPEG", "PNG", "BMP", "JXL"])
def test_a_page_over_the_limit_for_pages_may_not_be_sent(format: str) -> None:
    assert showable(page(format, 10, 10), max_pixels=100)
    assert not showable(page(format, 10, 11), max_pixels=100)


@pytest.mark.parametrize(
    ("format", "sent"), [("JPEG", True), ("PNG", True), ("BMP", False), ("JXL", False)]
)
def test_only_a_page_that_must_be_converted_is_held_to_the_limit_for_that(
    monkeypatch: pytest.MonkeyPatch, format: str, sent: bool
) -> None:
    monkeypatch.setattr(image_rules, "MAX_CONVERT_PIXELS", 50)

    assert showable(page(format, 10, 10), max_pixels=100) is sent


def test_every_format_that_is_read_is_converted_or_has_a_media_type() -> None:
    assert set(image_rules.CONVERTED) == {"BMP", "JXL"}
    assert set(image_rules.MEDIA_TYPES) == {"JPEG", "MPO", "PNG", "WEBP", "GIF", "AVIF"}
