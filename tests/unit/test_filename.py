# Full-width characters in these names are the point of the tests.
# ruff: noqa: RUF001
import math
import time
import unicodedata

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tankobox.domain.comic import LibraryType
from tankobox.domain.filename import number_sort_key, parse_filename

COMICS = LibraryType.COMICS
MANGA = LibraryType.MANGA


@pytest.mark.parametrize(
    "path, kind, expected",
    [
        ("Saga 001 (2012).cbz", COMICS, {"Series": "Saga", "Number": "1", "Year": "2012"}),
        (
            "Batman #1.5 (2016) (Digital).cbr",
            COMICS,
            {"Series": "Batman", "Number": "1.5", "Year": "2016"},
        ),
        ("Amazing Spider-Man 10AU.cbz", COMICS, {"Series": "Amazing Spider-Man", "Number": "10AU"}),
        ("X-Men 2099 003.cbz", COMICS, {"Series": "X-Men 2099", "Number": "3"}),
        ("Saga (2012)/003.cbz", COMICS, {"Series": "Saga", "Number": "3", "Year": "2012"}),
        ("One Piece v03.cbz", MANGA, {"Series": "One Piece", "Volume": "3"}),
        ("One Piece v03 c021.cbz", MANGA, {"Series": "One Piece", "Volume": "3", "Number": "21"}),
        ("Berserk Chapter 364.cbz", MANGA, {"Series": "Berserk", "Number": "364"}),
        ("進撃の巨人 第01巻.cbz", MANGA, {"Series": "進撃の巨人", "Volume": "1"}),
        ("Watchmen.pdf", COMICS, {"Series": "Watchmen"}),
    ],
)
def test_parse_filename(path: str, kind: LibraryType, expected: dict[str, str]) -> None:
    assert parse_filename(path, kind) == expected


@pytest.mark.parametrize(
    "path, kind, expected",
    [
        # A number with nothing before it is a title, not an issue.
        ("003.cbz", COMICS, {"Series": "003"}),
        ("1984 (1990).cbz", COMICS, {"Series": "1984", "Year": "1990"}),
        ("One Piece/v03.cbz", MANGA, {"Series": "One Piece", "Volume": "3"}),
        (
            "One Piece/v03/c021.cbz",
            MANGA,
            {"Series": "One Piece", "Volume": "3", "Number": "21"},
        ),
        (
            "One Piece/Volume 03/001.cbz",
            MANGA,
            {"Series": "One Piece", "Volume": "3", "Number": "1"},
        ),
        ("One Piece v03/001.cbz", MANGA, {"Series": "One Piece", "Volume": "3", "Number": "1"}),
        ("Batman v2/Batman 001.cbz", COMICS, {"Series": "Batman", "Volume": "2", "Number": "1"}),
        ("One Piece/v03/One Piece v04.cbz", MANGA, {"Series": "One Piece", "Volume": "4"}),
        # "c2c" is a scan note (cover to cover), not a chapter or part of the number.
        ("Gantz 001 c2c.cbz", MANGA, {"Series": "Gantz", "Number": "1"}),
        ("Batman 050 (2018) c2c.cbz", COMICS, {"Series": "Batman", "Number": "50", "Year": "2018"}),
        # A range is not a title.
        ("One Piece v01-03.cbz", MANGA, {"Series": "One Piece", "Volume": "1"}),
        ("One Piece v01-v03.cbz", MANGA, {"Series": "One Piece", "Volume": "1"}),
        ("Berserk c001 - 008.cbz", MANGA, {"Series": "Berserk", "Number": "1"}),
        ("進撃の巨人(1).cbz", MANGA, {"Series": "進撃の巨人", "Volume": "1"}),
        ("進撃の巨人 (01).cbz", MANGA, {"Series": "進撃の巨人", "Volume": "1"}),
        ("進撃の巨人（０２） (Digital).cbz", MANGA, {"Series": "進撃の巨人", "Volume": "2"}),
        ("進撃の巨人 (2012).cbz", MANGA, {"Series": "進撃の巨人", "Year": "2012"}),
        # A repeated download's "(1)" is not a volume.
        ("Berserk c021 (1).cbz", MANGA, {"Series": "Berserk", "Number": "21"}),
        ("Saga (1).cbz", COMICS, {"Series": "Saga"}),
        # Japanese is often written with no space before the number.
        ("進撃の巨人01.cbz", MANGA, {"Series": "進撃の巨人", "Number": "1"}),
        ("ワンピース１２.cbz", MANGA, {"Series": "ワンピース", "Number": "12"}),
        ("Catch22.cbz", MANGA, {"Series": "Catch22"}),
        ("Spider-Man #-1.cbz", COMICS, {"Series": "Spider-Man", "Number": "-1"}),
        ("Spider-Man #-001.cbz", COMICS, {"Series": "Spider-Man", "Number": "-1"}),
        ("Avengers 24.NOW.cbz", COMICS, {"Series": "Avengers", "Number": "24.NOW"}),
        ("Saga #000.5.cbz", COMICS, {"Series": "Saga", "Number": "0.5"}),
        ("Saga/000.cbz", COMICS, {"Series": "Saga", "Number": "0"}),
        (
            "Saga 001 - Chapter 2.cbz",
            COMICS,
            {"Series": "Saga", "Number": "1", "Title": "Chapter 2"},
        ),
        ("Saga #7 - The Will.cbz", COMICS, {"Series": "Saga", "Number": "7", "Title": "The Will"}),
        ("Saga - 007.cbz", COMICS, {"Series": "Saga", "Number": "7"}),
        ("Spider-Man - Blue 002.cbz", COMICS, {"Series": "Spider-Man - Blue", "Number": "2"}),
        ("Saga_001_(2012).cbz", COMICS, {"Series": "Saga", "Number": "1", "Year": "2012"}),
        ("Batman v2 003.cbz", COMICS, {"Series": "Batman", "Volume": "2", "Number": "3"}),
        ("X-Men 2099 v01.cbz", COMICS, {"Series": "X-Men 2099", "Volume": "1"}),
        ("Spider-Man 3D.cbz", COMICS, {"Series": "Spider-Man 3D"}),
        ("Saga ½.cbz", COMICS, {"Series": "Saga", "Number": "½"}),
        ("[Group] Berserk v01 [Digital].cbz", MANGA, {"Series": "Berserk", "Volume": "1"}),
        ("Berserk v03c021.cbz", MANGA, {"Series": "Berserk", "Volume": "3", "Number": "21"}),
        ("Berserk c021v2.cbz", MANGA, {"Series": "Berserk", "Number": "21"}),
        (
            "Berserk Vol. 2 Ch. 10.5.cbz",
            MANGA,
            {"Series": "Berserk", "Volume": "2", "Number": "10.5"},
        ),
        ("Berserk 364.cbz", MANGA, {"Series": "Berserk", "Number": "364"}),
        (
            "ワンピース 第3巻 第21話.cbz",
            MANGA,
            {"Series": "ワンピース", "Volume": "3", "Number": "21"},
        ),
        ("ワンピース　第０３巻.cbz", MANGA, {"Series": "ワンピース", "Volume": "3"}),
        (
            "ワンピース（２０１２）１０５話.cbz",
            MANGA,
            {"Series": "ワンピース", "Number": "105", "Year": "2012"},
        ),
        ("２０世紀少年 ｖ０２.cbz", MANGA, {"Series": "２０世紀少年", "Volume": "2"}),
        # A folder comic has no extension to remove.
        ("Berserk/Berserk c10.5", MANGA, {"Series": "Berserk", "Number": "10.5"}),
        ("(2012).cbz", COMICS, {"Series": "(2012)", "Year": "2012"}),
    ],
)
def test_parse_other_names(path: str, kind: LibraryType, expected: dict[str, str]) -> None:
    assert parse_filename(path, kind) == expected


@pytest.mark.parametrize(
    "path, kind, expected",
    [
        # A folder naming a whole set says nothing about which volume a file is.
        ("進撃の巨人 全34巻/進撃の巨人(5).cbz", MANGA, {"Series": "進撃の巨人", "Volume": "5"}),
        ("進撃の巨人 第1-34巻/進撃の巨人(5).cbz", MANGA, {"Series": "進撃の巨人", "Volume": "5"}),
        ("One Piece v01-10/One Piece c050.cbz", MANGA, {"Series": "One Piece", "Number": "50"}),
        ("Saga v01-09 (2012)/Saga 050.cbz", COMICS, {"Series": "Saga", "Number": "50"}),
        ("Saga v01-09 (2012)/050.cbz", COMICS, {"Series": "Saga", "Number": "50", "Year": "2012"}),
        ("進撃の巨人 全34巻/001.cbz", MANGA, {"Series": "進撃の巨人", "Number": "1"}),
        ("進撃の巨人 全 34巻/c002.cbz", MANGA, {"Series": "進撃の巨人", "Number": "2"}),
        ("One Piece Vol. 1 - Vol. 10/c050.cbz", MANGA, {"Series": "One Piece", "Number": "50"}),
        ("進撃の巨人 第1巻-第34巻/c002.cbz", MANGA, {"Series": "進撃の巨人", "Number": "2"}),
        # A number in the title beside a single volume is not a range.
        (
            "Kaiju No. 8 - v03/c001.cbz",
            MANGA,
            {"Series": "Kaiju No. 8", "Volume": "3", "Number": "1"},
        ),
        # A spaced dash after a title's number separates it from the volume.
        (
            "Mob Psycho 100 - 3巻/Chapter 5.cbz",
            MANGA,
            {"Series": "Mob Psycho 100", "Volume": "3", "Number": "5"},
        ),
        (
            "Area 88 \u2013 3巻/c001.cbz",
            MANGA,
            {"Series": "Area 88", "Volume": "3", "Number": "1"},
        ),
        # A spaced dash between numbers that rise is a range.
        ("Naruto 11 - 20巻/11.cbz", MANGA, {"Series": "Naruto", "Number": "11"}),
        ("Naruto 21 \u2013 30巻/Naruto 21話.cbz", MANGA, {"Series": "Naruto", "Number": "21"}),
        # A range is also one counted from the first volume, written tight or with a wave dash.
        ("進撃の巨人 1 - 34巻/c002.cbz", MANGA, {"Series": "進撃の巨人", "Number": "2"}),
        ("進撃の巨人 01 - 34巻/c002.cbz", MANGA, {"Series": "進撃の巨人", "Number": "2"}),
        ("進撃の巨人 11-20巻/c002.cbz", MANGA, {"Series": "進撃の巨人", "Number": "2"}),
        ("進撃の巨人 11 ～ 20巻/c002.cbz", MANGA, {"Series": "進撃の巨人", "Number": "2"}),
        # A range away from the volume leaves it alone.
        (
            "Saga 1-3 Omnibus v05/c001.cbz",
            MANGA,
            {"Series": "Saga 1-3 Omnibus", "Volume": "5", "Number": "1"},
        ),
        # The file's own volume beats the folder's; a repeated download's "(1)" does not.
        ("Berserk v02/Berserk (5).cbz", MANGA, {"Series": "Berserk", "Volume": "5"}),
        (
            "Berserk v02/Berserk c021 (1).cbz",
            MANGA,
            {"Series": "Berserk", "Volume": "2", "Number": "21"},
        ),
        ("Naruto c001c002.cbz", MANGA, {"Series": "Naruto", "Number": "1"}),
    ],
)
def test_parse_sets_and_folder_volumes(
    path: str, kind: LibraryType, expected: dict[str, str]
) -> None:
    assert parse_filename(path, kind) == expected


@pytest.mark.parametrize(
    "folder, series, volume",
    [
        ("Kaiju No. 8 - 12巻", "Kaiju No. 8", "12"),
        ("Kaiju No. 8 \u2013 12 巻", "Kaiju No. 8", "12"),
        ("Kaiju No 8 - 12巻", "Kaiju No 8", "12"),
        ("Kaiju_No._8_-_12巻", "Kaiju No. 8", "12"),
        ("Kaiju No. 10 - 12巻", "Kaiju No. 10", "12"),
        ("怪獣No. 8 - 12巻", "怪獣No. 8", "12"),
        # A word that only ends like "vol" is not one for "volume".
        ("Robovol No. 8 - 12巻", "Robovol No. 8", "12"),
    ],
)
def test_a_number_the_title_calls_no_is_kept(folder: str, series: str, volume: str) -> None:
    assert parse_filename(f"{folder}/c001.cbz", MANGA) == {
        "Series": series,
        "Volume": volume,
        "Number": "1",
    }


@pytest.mark.parametrize(
    "folder, series",
    [
        ("Kaiju No. 8 - 9 - 12巻", "Kaiju No. 8"),
        ("Kaiju No. 8 - 9-12巻", "Kaiju No. 8"),
        ("Kaiju No. 8 - 9巻 - 12巻", "Kaiju No. 8"),
        ("Kaiju No. 8 - 第9-12巻", "Kaiju No. 8"),
        ("Kaiju No. 8 - v01-12", "Kaiju No. 8"),
        ("Kaiju No. 8 全12巻", "Kaiju No. 8"),
        # Without "No.", a title's number looks the same as the start of a range.
        ("Robot 8 - 12巻", "Robot"),
        ("Casino 8 - 12巻", "Casino"),
        # A word that ends in "no" after an accented letter is not the word "No".
        ("Robot Péno 8 - 12巻", "Robot Péno"),
        ("Robot Ti\u1ebfno 8 - 12巻", "Robot Ti\u1ebfno"),
        # A 1, or a "No." with no title straight before it, may begin a range.
        ("Robot No. 1 - 12巻", "Robot No."),
        ("Robot No. 8-12巻", "Robot No."),
        ("Robot - No. 8 - 12巻", "Robot - No."),
        ("No. 8 - 12巻", "No."),
        # "No." after a word for "volume" numbers the volumes.
        ("Robot Volume No. 8 - 12巻", "Robot Volume No."),
        ("Robot Volumes No. 8 - 12巻", "Robot Volumes No."),
        ("Robot Vol No. 8 - 12巻", "Robot Vol No."),
        ("Robot VOLS No 8 - 12巻", "Robot VOLS No"),
        ("Robot 第No. 8 - 12巻", "Robot 第No."),
        ("Robot 全 No. 8 - 12巻", "Robot 全 No."),
        ("Robot 巻No. 8 - 12巻", "Robot 巻No."),
    ],
)
def test_a_range_of_volumes_gives_no_volume(folder: str, series: str) -> None:
    assert parse_filename(f"{folder}/c001.cbz", MANGA) == {"Series": series, "Number": "1"}


@pytest.mark.parametrize("dash", ["-", "\u2013", "\u2014", "\u301c", "\uff5e", "~"])
@pytest.mark.parametrize(
    "folder", ["進撃の巨人 第1{}34巻", "進撃の巨人 v01{}34", "進撃の巨人 1巻 {} 34巻"]
)
def test_any_dash_makes_a_range(folder: str, dash: str) -> None:
    path = f"{folder.format(dash)}/c050.cbz"

    assert parse_filename(path, MANGA) == {"Series": "進撃の巨人", "Number": "50"}


def test_decomposed_japanese_name_parses_like_composed() -> None:
    name = "ワンピース ガイド 第1巻.cbz"
    decomposed = unicodedata.normalize("NFD", name)
    assert decomposed != name

    assert parse_filename(decomposed, MANGA) == {"Series": "ワンピース ガイド", "Volume": "1"}


@pytest.mark.parametrize(
    "name",
    [
        "(" * 100_000,
        "[(" * 50_000,
        "1" * 100_000,
        "1." * 50_000,
        "v" * 100_000,
        "vol" + " " * 100_000,
        "第" + " " * 100_000,
        "a " + "0" * 100_000 + " - b",
        "- " * 50_000,
        "#" * 100_000,
        "#-" * 50_000,
        "c1c " * 25_000,
        "進" + "1" * 100_000 + "x",
        "進1." * 30_000,
        "(1) " * 25_000,
        "a/" * 50_000 + "001",
        "1 - " * 25_000,
        "v1" + " " * 100_000 + "x/v1",
        "全" + " " * 100_000 + "v1/v1",
        "1巻" + " " * 100_000 + "/x",
        "a no. 2 - 3 " * 25_000 + "巻/x",
        "a no" + " " * 100_000 + "1巻/x",
    ],
)
def test_hostile_names_are_parsed_quickly(name: str) -> None:
    started = time.perf_counter()

    for kind in LibraryType:
        parse_filename(f"{name}.cbz", kind)

    # Linear parsing takes milliseconds; backtracking would take minutes.
    assert time.perf_counter() - started < 5


stems = st.one_of(
    st.text(st.characters(exclude_characters="/"), min_size=1),
    st.lists(
        st.sampled_from(
            [
                *("v", "c", "ch", "vol.", "#", "第", "巻", "話", "0", "1", "½"),
                *("(", ")", "[", "]", " ", "-", "_", ".", "A", "２", "\u3000", "\udcff"),
            ]
        ),
        min_size=1,
    ).map("".join),
)


@settings(derandomize=True, database=None, deadline=None, max_examples=500)
@given(stem=stems, kind=st.sampled_from(list(LibraryType)))
def test_any_name_gives_a_series(stem: str, kind: LibraryType) -> None:
    assert parse_filename(f"{stem}.cbz", kind)["Series"]


def test_half_issue_sorts_between_whole_ones() -> None:
    assert number_sort_key("0") < number_sort_key("½") < number_sort_key("1")
    assert number_sort_key("1") < number_sort_key("1.5")


def test_numbers_sort_by_value() -> None:
    ordered = ["-1", "0", "2", "10AU", "10.5", "11"]

    assert sorted(reversed(ordered), key=number_sort_key) == ordered
    assert number_sort_key("1½") == number_sort_key("1.5")
    assert number_sort_key("１２") == number_sort_key("12")


def test_negative_fractions_sort_before_zero() -> None:
    assert number_sort_key("-½") == -0.5
    assert number_sort_key("-1½") == -1.5


numbers = st.one_of(
    st.text(),
    st.text(st.sampled_from("-.0123456789½¼¾ １２－٣²"), max_size=20),
    st.sampled_from(["9" * 100_000, "-" + "9" * 100_000, "-½", "-", "."]),
)


@settings(derandomize=True, database=None, deadline=None, max_examples=500)
@given(number=numbers)
def test_any_text_has_a_sort_key(number: str) -> None:
    assert not math.isnan(number_sort_key(number))


@pytest.mark.parametrize("missing", [None, "", "extra"])
def test_missing_number_sorts_last(missing: str | None) -> None:
    assert number_sort_key("999999") < number_sort_key(missing)
