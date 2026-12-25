"""What is indexed, what a search asks for, and how names sort."""
# ruff: noqa: RUF001

import pytest

from tankobox.domain.comic import LibraryType
from tankobox.domain.search import (
    fold,
    parse_query,
    reading_direction,
    real_path,
    search_document,
    sort_keys,
)


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("Astérix", "asterix"),
        ("ＳＰＹ×ＦＡＭＩＬＹ", "spy×family"),
        ("ﾊﾝﾀｰ", "ハンター"),
        ("が", "が"),  # A voiced mark is part of the letter, not an accent.
        ("한글", "한글"),
        ("Straße", "strasse"),
    ],
)
def test_folding(text: str, folded: str) -> None:
    assert fold(text) == folded


def test_folding_is_the_same_for_either_unicode_form() -> None:
    assert fold("が é") == fold("か\u3099 e\u0301")


@pytest.mark.parametrize(
    ("query", "words", "unspaced"),
    [
        ("Spider-Man", ["spider", "man"], []),
        ('a AND "b"', ["a", "and", "b"], []),
        ("進撃の巨人 v03", ["v03"], ["進撃の巨人"]),
        ("saga saga", ["saga"], []),
        ('" * %_\\ ( ) ^ :', [], []),
        ("ab\0cd", ["ab", "cd"], []),
        ("巨%", [], ["巨"]),
        ("ハンター・ハンター", [], ["ハンター"]),
    ],
)
def test_query_terms(query: str, words: list[str], unspaced: list[str]) -> None:
    terms = parse_query(query)

    assert (list(terms.words), list(terms.unspaced)) == (words, unspaced)


def test_the_document_holds_every_searched_field() -> None:
    fields = {
        "Series": "Sérié",
        "Title": "進撃の巨人v01",
        "Number": "7",
        "Publisher": "Pub",
        "Imprint": "Imp",
        "Writer": "Writ",
        "Penciller": "Penc",
        "Inker": "Ink",
        "Colorist": "Colo",
        "Letterer": "Lett",
        "CoverArtist": "Cove",
        "Editor": "Edit",
        "Translator": "Tran",
        "Characters": "Char",
        "Teams": "Team",
        "MainCharacterOrTeam": "Main",
        "Tags": "Tagg",
        "Genre": "Genr",
        "Summary": "not searched",
    }

    columns, unspaced = search_document(fields, "/12/folder/The File.cbz")

    assert columns == {
        "series": "serie",
        "title": " 進撃の巨人 v01",
        "number": "7",
        "publisher": "pub imp",
        "creators": "writ penc ink colo lett cove edit tran",
        "characters": "char team main",
        "tags": "tagg genr",
        "filename": "the file",
    }
    assert "進撃の巨人v01" in unspaced
    assert "folder" not in unspaced
    assert "/12/" not in unspaced


def test_only_the_displaced_prefix_is_taken_off_a_path() -> None:
    assert real_path("/12/folder/a.cbz") == "folder/a.cbz"
    assert real_path("12/a.cbz") == "12/a.cbz"


def test_sort_keys() -> None:
    series, volume, number, title = sort_keys(
        {"Series": "Ängel", "Volume": "2", "Title": "Part 10"}, "x.cbz"
    )

    assert (series, volume, number) == ("angel", 2.0, float("inf"))
    assert title > sort_keys({"Title": "part 9"}, "x.cbz")[3]
    assert sort_keys({}, "/3/a/Name 2.cbz") == (None, float("inf"), float("inf"), "name 0000000002")


@pytest.mark.parametrize(
    ("manga", "library", "direction"),
    [
        ("YesAndRightToLeft", LibraryType.COMICS, "rtl"),
        ("Yes", LibraryType.COMICS, "rtl"),
        ("No", LibraryType.MANGA, "ltr"),
        ("Unknown", LibraryType.MANGA, "rtl"),
        (None, LibraryType.MANGA, "rtl"),
        (None, LibraryType.COMICS, "ltr"),
    ],
)
def test_reading_direction(manga: str | None, library: LibraryType, direction: str) -> None:
    assert reading_direction(manga, library) == direction
