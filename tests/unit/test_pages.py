import unicodedata

import pytest

from tankobox.domain.pages import page_entries

KINDS = ("jpg", "jpeg", "png", "webp", "gif", "avif", "jxl", "bmp")


def test_pages_are_natural_order_without_junk() -> None:
    names = [
        "p10.jpg",
        "p2.jpg",
        "__MACOSX/._p2.jpg",
        ".DS_Store",
        "ComicInfo.xml",
        "p1.PNG",
        "Thumbs.db",
    ]

    assert page_entries(names) == ["p1.PNG", "p2.jpg", "p10.jpg"]


def test_every_image_type_is_a_page() -> None:
    names = [f"{n}.{kind}" for n, kind in enumerate(KINDS)]

    assert page_entries([*names, "9.txt", "10.svg", "jpg", "folder.jpg/"]) == names


def test_hidden_and_mac_folders_are_skipped() -> None:
    names = [".thumbs/1.jpg", "__MACOSX/1.jpg", "a\\__MACOSX\\2.jpg", "a/._3.jpg", "a/4.jpg"]

    assert page_entries(names) == ["a/4.jpg"]


def test_folders_are_ordered_by_number_too() -> None:
    names = ["ch10/1.jpg", "ch2/2.jpg", "ch2/1.jpg", "Ch1/1.jpg"]

    assert page_entries(names) == ["Ch1/1.jpg", "ch2/1.jpg", "ch2/2.jpg", "ch10/1.jpg"]


def test_full_width_and_decomposed_names_keep_their_order_and_spelling() -> None:
    decomposed = unicodedata.normalize("NFD", "ガ2.jpg")
    names = ["ガ１０.jpg", decomposed, "ガ1.jpg"]

    assert page_entries(names) == ["ガ1.jpg", decomposed, "ガ１０.jpg"]


def test_very_long_digit_runs_are_ordered() -> None:
    longer, shorter = "1" + "0" * 5000 + ".jpg", "9" * 5000 + ".jpg"

    assert page_entries([longer, shorter]) == [shorter, longer]


def test_a_longer_name_follows_the_one_it_extends() -> None:
    names = ["p1.5.jpg", "Page 5 (2).jpg", "p1.jpg", "Page 5.jpg"]

    assert page_entries(names) == ["p1.jpg", "p1.5.jpg", "Page 5.jpg", "Page 5 (2).jpg"]


def test_folders_with_the_same_number_stay_together() -> None:
    names = ["ch1/2.jpg", "ch01/1.jpg", "ch1/1.jpg", "ch01/2.jpg"]

    assert page_entries(names) == ["ch01/1.jpg", "ch01/2.jpg", "ch1/1.jpg", "ch1/2.jpg"]


def test_order_does_not_depend_on_input_order() -> None:
    assert page_entries(["1.jpg", "01.jpg"]) == page_entries(["01.jpg", "1.jpg"])


@pytest.mark.parametrize("names", [["Ÿ.png", "ÿ.png"], ["Ÿ/1.png", "ÿ/1.png"]])
def test_order_is_the_same_however_the_accents_are_stored(names: list[str]) -> None:
    decomposed = [unicodedata.normalize("NFD", name) for name in names]

    ordered = [unicodedata.normalize("NFC", name) for name in page_entries(decomposed)]

    assert ordered == page_entries(names)
