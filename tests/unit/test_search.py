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
    assert sort_keys({}, "/3/a/Name 2.cbz") == (
        None,
        float("inf"),
        float("inf"),
        "name 0000000002\x01name 0000000002.cbz",
    )


def title_key(path: str = "z.cbz", **fields: str) -> str:
    return sort_keys(fields, path)[3]


def test_a_comic_sorts_by_title_where_it_is_shown_by_its_series() -> None:
    # As shown: by its own title, or else its series and place, or else its file's name.
    in_order = [
        title_key(Title="Amber"),
        title_key("z396.cbz", Series="Amber", Volume="-1"),
        title_key("z9.cbz", Series="Amber", Volume="1", Number="1"),
        title_key("z8.cbz", Series="Amber", Volume="1", Number="1.25"),
        title_key("z7.cbz", Series="Amber", Volume="1", Number="1.5"),
        title_key("z6.cbz", Series="Amber", Volume="1", Number="2"),
        title_key("z5.cbz", Series="Amber", Volume="1", Number="10"),
        title_key("z4.cbz", Series="Amber", Volume="1"),
        title_key("z3.cbz", Series="Amber", Volume="2", Number="1"),
        title_key("z2.cbz", Series="Amber", Number="1"),
        title_key("a1.cbz", Series="Amber"),
        title_key("a2.cbz", Series="Amber"),
        title_key(Title="Amber Foundry"),
        title_key("Basalt.cbz"),
        title_key("z1.cbz", Series="Cobalt 2"),
        title_key("z0.cbz", Series="Cobalt 10"),
        title_key(Title="Dune"),
    ]

    assert in_order == sorted(in_order)
    assert len(set(in_order)) == len(in_order)


def test_numbers_that_are_not_plain_sort_by_their_text_before_the_file_name() -> None:
    # None of these can be told apart as a number, and the files' names are the other way round.
    in_order = [
        title_key("d.cbz", Series="Saga", Number="1A"),
        title_key("c.cbz", Series="Saga", Number="1B"),
        title_key("b.cbz", Series="Saga", Number="Annual 2"),
        title_key("a.cbz", Series="Saga", Number="Annual 10"),
    ]
    volumes = [
        title_key("b.cbz", Series="Saga", Volume="Book 1", Number="1"),
        title_key("a.cbz", Series="Saga", Volume="Book 2", Number="1"),
    ]

    # "1A" and "1B" read as 1, and so come before the annuals, which read as nothing.
    assert in_order == sorted(in_order)
    assert volumes == sorted(volumes)


def test_a_volume_that_is_no_number_sorts_before_the_number_within_it() -> None:
    in_order = [
        title_key("d.cbz", Series="Saga", Volume="Annual 1", Number="2"),
        title_key("c.cbz", Series="Saga", Volume="Annual 1", Number="Extra"),
        title_key("b.cbz", Series="Saga", Volume="Annual 2", Number="1"),
        title_key("a.cbz", Series="Saga", Volume="Annual 10", Number="1"),
    ]

    assert in_order == sorted(in_order)


def test_files_that_differ_only_by_extension_sort_by_it() -> None:
    in_order = [
        title_key("z/same.cbz"),
        title_key("a/same.pdf"),
        # By the name first: a dot sorts after a space.
        title_key("same 2.cbz"),
        title_key("same 10.cbz"),
    ]
    within = [title_key("z/a.cbz", Series="Saga"), title_key("a/a.pdf", Series="Saga")]

    assert in_order == sorted(in_order)
    assert len(set(in_order)) == len(in_order)
    assert within[0] < within[1]


def test_a_title_key_takes_no_notice_of_what_is_not_shown() -> None:
    # A title of its own is all that is shown, and a number without a series is not.
    assert title_key(Title="Dune", Series="Amber", Number="3") == title_key(Title="Dune")
    assert title_key("Name.cbz", Number="3") == title_key("Name.cbz")
    assert title_key(Series="ÄMBER", Number="00") == title_key(Series="amber", Number="0")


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
