"""Reading RAR comics."""

import os
import resource
import shutil
import subprocess
import threading
import tracemalloc
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import rarfile

from archive_support import (
    DATA,
    RAR_MAKERS,
    SMALL,
    CountingSource,
    fingerprint,
)
from factories import (
    Copy,
    RarFiles,
    comic_files,
    make_cb7,
    make_cbz,
    make_rar4,
    make_rar5,
    page_image,
    page_name,
)
from tankobox.application.ports.comics import MissingToolError, ToolError, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import open_comic, rar

RAR_KINDS = ["rar4.cbr", "rar5.cbr", "solid.cbr", "blake2.cbr"]


@pytest.mark.parametrize("name", RAR_KINDS)
def test_every_rar_kind_has_the_same_fingerprint_as_its_cbz(name: str, unar: None) -> None:
    with open_comic(DATA / name) as comic, open_comic(DATA / "same-pages.cbz") as cbz:
        assert comic.format is ComicFormat.CBR
        assert comic.fingerprint() == cbz.fingerprint()
        assert comic.read_page(2) == cbz.read_page(2)
        assert sorted(comic.read_pages()) == sorted(cbz.read_pages())


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_a_stored_rar_fingerprint_matches_the_zip(
    make: Callable[..., Path], tmp_path: Path
) -> None:
    cbr = make(tmp_path / "x.cbr", comicinfo="<ComicInfo/>")

    assert fingerprint(cbr) == fingerprint(make_cbz(tmp_path / "x.cbz"))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    """Every program the RAR reader starts."""
    processes: list[subprocess.Popen[bytes]] = []
    popen = subprocess.Popen

    def record(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        process: subprocess.Popen[bytes] = popen(*args, **kwargs)  # type: ignore[call-overload]
        processes.append(process)
        return process

    monkeypatch.setattr(rar.subprocess, "Popen", record)
    return processes


@pytest.mark.parametrize("name", RAR_KINDS)
def test_read_pages_unpacks_a_rar_once(
    name: str, unar: None, started: list[subprocess.Popen[bytes]]
) -> None:
    with open_comic(DATA / name) as comic:
        assert len(list(comic.read_pages())) == 6

    assert len(started) == 1
    assert started[0].poll() is not None


def test_a_blake2_fingerprint_unpacks_once(
    unar: None, started: list[subprocess.Popen[bytes]]
) -> None:
    fingerprint(DATA / "blake2.cbr")

    assert len(started) == 1


@pytest.mark.parametrize("name", RAR_KINDS)
def test_a_wrong_checksum_is_noticed(name: str, unar: None, tmp_path: Path) -> None:
    """Damage inside compressed data, which only unpacking finds."""
    data = bytearray((DATA / name).read_bytes())
    with rarfile.RarFile(DATA / name) as archive:
        third = archive.infolist()[2]
        offset = third.data_offset + third.compress_size // 2
    data[offset] ^= 0xFF
    path = tmp_path / name
    path.write_bytes(data)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

        assert sorted(pages) == list(range(6))
        assert pages[2] is None
        assert pages[0] == page_image_in_kit(0) and pages[1] == page_image_in_kit(1)
        with pytest.raises(UnreadableComic):
            comic.read_page(2)


def page_image_in_kit(number: int) -> bytes:
    with zipfile.ZipFile(DATA / "same-pages.cbz") as archive:
        return archive.read(f"page-0{number + 1}.png")


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_one_bad_page_does_not_stop_the_others_in_a_rar(
    make: Callable[..., Path], tmp_path: Path, unar: None
) -> None:
    path = make(tmp_path / "x.cbr", corrupt=(page_name(1),))

    with open_comic(path) as comic:
        assert dict(comic.read_pages()) == {0: page_image(0), 1: None, 2: page_image(2)}


def folder_rar(make: Callable[..., Path], path: Path) -> Path:
    """Pages inside a folder entry, and in RAR5 one that repeats an earlier page."""
    files: list[tuple[str, bytes | Copy]] = [("book/", b""), ("book/notes.txt", b"notes")]
    files += [(f"book/{name}", data) for name, data in comic_files(3)]
    if make is make_rar5:
        files.append(("book/p4.png", Copy("book/p1.png")))
    return make(path, files=files)


@pytest.mark.parametrize("stored", [True, False])
@pytest.mark.parametrize("make", RAR_MAKERS)
def test_reads_a_rar_with_folders_and_repeated_files(
    make: Callable[..., Path],
    stored: bool,
    tmp_path: Path,
    unar: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not stored:
        # Send every read through unar, as compressed files are, to check the numbering.
        monkeypatch.setattr(rar, "_is_stored", lambda info: False)
    expected = [page_image(0), page_image(1), page_image(2)]
    if make is make_rar5:
        expected.append(page_image(0))
    same = make_cbz(tmp_path / "x.cbz", files=[(f"p{n}.png", d) for n, d in enumerate(expected)])

    with open_comic(folder_rar(make, tmp_path / "x.cbr")) as comic:
        assert [comic.read_page(n) for n in range(len(comic.pages))] == expected
        assert [data for _, data in sorted(comic.read_pages())] == expected
        assert comic.fingerprint() == fingerprint(same)


def test_read_pages_unpacks_a_rar_with_repeated_files_once(
    tmp_path: Path, unar: None, started: list[subprocess.Popen[bytes]]
) -> None:
    with open_comic(folder_rar(make_rar5, tmp_path / "x.cbr")) as comic:
        assert all(data for _, data in comic.read_pages())

    assert len(started) == 1


def rar_blocks(path: Path) -> list[rarfile.RarInfo]:
    blocks: list[rarfile.RarInfo] = []
    rarfile.RarFile(path, info_callback=blocks.append)
    return blocks


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_cut_rar_is_unreadable(make: Callable[..., Path], tmp_path: Path) -> None:
    full = make(tmp_path / "x.cbr")
    main, first, second = rar_blocks(full)[:3]
    main_end = main.data_offset + main.add_size
    cuts = {
        "inside a file": second.data_offset + second.add_size // 2,
        "between files": first.data_offset + first.add_size,
        "before the first file": main_end,
        "inside the first header": main_end + 7,
        "further inside the first header": main_end + 20,
        "without only the end marker": rar_blocks(full)[-1].header_offset,
    }
    data = full.read_bytes()

    for where, length in cuts.items():
        path = tmp_path / "cut.cbr"
        path.write_bytes(data[:length])
        with pytest.raises(UnreadableComic), open_comic(path):
            pytest.fail(f"opened a RAR cut {where}")


def empty_rar4(folder: Path) -> Path:
    return make_rar4(folder / "x.cbr", files=[])


def empty_rar5(folder: Path) -> Path:
    return make_rar5(folder / "x.cbr", files=[])


def test_an_old_rar_needs_no_end_marker_but_must_not_be_cut_in_a_file(tmp_path: Path) -> None:
    # RAR 2.x never wrote the marker, so only data running past the end shows a cut.
    path = make_rar4(tmp_path / "x.cbr", version=20, end_marker=False)
    with open_comic(path) as comic:
        assert len(comic.pages) == 3

    path.write_bytes(path.read_bytes()[:-10])

    with pytest.raises(UnreadableComic) as error, open_comic(path):
        pass
    assert "cut off" in error.value.reason


@pytest.mark.parametrize("make", [empty_rar4, empty_rar5])
def test_a_rar_listing_no_files_is_unreadable(make: Callable[[Path], Path], tmp_path: Path) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(make(tmp_path)):
        pass

    assert error.value.reason == "it has no files"


@pytest.mark.parametrize("make", RAR_MAKERS)
@pytest.mark.parametrize("encrypted", ["data", "names"])
def test_encrypted_rar_is_unreadable(
    make: Callable[..., Path], encrypted: str, tmp_path: Path
) -> None:
    path = make(tmp_path / "x.cbr", encrypted=encrypted)
    with rarfile.RarFile(path) as archive:
        assert archive.needs_password()
        assert bool(archive.infolist()) == (encrypted == "data")

    with pytest.raises(UnreadableComic) as error, open_comic(path):
        pass

    assert "password" in error.value.reason


def volume_rar(folder: Path) -> Path:
    return make_rar4(folder / "x.cbr", main_flags=0x0001)


def crowded_rar(folder: Path) -> Path:
    files: list[tuple[str, bytes | Copy]] = [(f"{n}.txt", b"") for n in range(30)]
    return make_rar5(folder / "x.cbr", files=[*files, ("p1.png", page_image(0))])


def bomb_rar(folder: Path) -> Path:
    files: list[tuple[str, bytes | Copy]] = [("p1.png", bytes(900_000))]
    files += [(f"p{n}.png", Copy("p1.png")) for n in range(2, 6)]
    return make_rar5(folder / "x.cbr", files=files)


def garbage_after_rar_signature(folder: Path) -> Path:
    path = folder / "x.cbr"
    path.write_bytes(b"Rar!\x1a\x07\x01\x00" + bytes(range(256)) * 4)
    return path


RAR_BAD_FILES = [
    empty_rar4,
    empty_rar5,
    volume_rar,
    crowded_rar,
    bomb_rar,
    garbage_after_rar_signature,
]


@pytest.mark.parametrize("bad", RAR_BAD_FILES)
def test_bad_rar_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


def test_a_rar_without_a_local_copy_is_refused(tmp_path: Path) -> None:
    source = CountingSource(make_rar5(tmp_path / "x.cbr")).source

    with pytest.raises(UnreadableComic) as error, open_comic(source):
        pass

    assert "local" in error.value.reason


def test_a_rar_comment_starts_no_program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(command: list[str]) -> None:
        raise AssertionError(f"rarfile started {command}")

    path = make_rar4(tmp_path / "x.cbr", comment=True)
    monkeypatch.setattr(rarfile, "custom_popen", refuse)

    with open_comic(path) as comic:
        assert len(comic.pages) == 3


@pytest.mark.parametrize("name", ["-v.cbr", "a *?[1] 'b'.cbr", "@list.cbr"])
def test_a_rar_with_an_awkward_name_opens(name: str, unar: None, tmp_path: Path) -> None:
    path = tmp_path / name
    shutil.copy(DATA / "rar5.cbr", path)
    relative = Path(os.path.relpath(path))

    with open_comic(relative) as comic:
        assert comic.read_page(1) == page_image_in_kit(1)
        assert all(data for _, data in comic.read_pages())


def fake_unar(folder: Path, script: str, monkeypatch: pytest.MonkeyPatch) -> None:
    path = folder / "unar"
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)
    monkeypatch.setattr(rar, "UNAR", str(path))


def test_a_program_that_hangs_is_stopped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    fake_unar(tmp_path, "exec sleep 60", monkeypatch)
    monkeypatch.setattr(rar, "UNAR_TIMEOUT", 0.2)

    with open_comic(DATA / "rar5.cbr") as comic:
        assert list(comic.read_pages()) == [(n, None) for n in range(6)]
        with pytest.raises(UnreadableComic):
            comic.read_page(0)

    assert len(started) == 2
    assert all(process.poll() is not None for process in started)


def test_closing_early_stops_the_program(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    page = tmp_path / "page"
    page.write_bytes(page_image_in_kit(0))
    fake_unar(tmp_path, f'cat "{page}"; exec sleep 60', monkeypatch)

    with open_comic(DATA / "rar5.cbr") as comic:
        pages = comic.read_pages()
        assert next(pages) == (0, page_image_in_kit(0))
        pages.close()  # type: ignore[attr-defined]

    assert started[0].poll() is not None


def test_a_missing_unar_is_not_blamed_on_the_comic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rar, "UNAR", "no-such-unar")

    with open_comic(DATA / "rar5.cbr") as comic, pytest.raises(MissingToolError):
        list(comic.read_pages())


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_a_rar_that_goes_away_is_not_called_damaged(
    make: Callable[..., Path], tmp_path: Path, unar: None
) -> None:
    for read in (lambda c: c.read_page(0), lambda c: list(c.read_pages())):
        path = make(tmp_path / "x.cbr")
        with open_comic(path) as comic:
            path.unlink()
            with pytest.raises(FileNotFoundError):
                read(comic)


def test_a_compressed_rar_that_goes_away_is_not_called_damaged(unar: None, tmp_path: Path) -> None:
    for read in (lambda c: c.read_page(0), lambda c: list(c.read_pages())):
        path = tmp_path / "x.cbr"
        shutil.copy(DATA / "rar5.cbr", path)
        with open_comic(path) as comic:
            path.unlink()
            with pytest.raises(FileNotFoundError):
                read(comic)


def test_closing_the_reader_stops_an_unfinished_read_pages(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    page = tmp_path / "page"
    page.write_bytes(page_image_in_kit(0))
    fake_unar(tmp_path, f'cat "{page}"; exec sleep 60', monkeypatch)
    before = threading.active_count()

    with open_comic(DATA / "rar5.cbr") as comic:
        rar_pages = comic.read_pages()
        next(rar_pages)
    with open_comic(make_cb7(tmp_path / "x.cb7", pages=12)) as comic:
        seven_zip_pages = comic.read_pages()
        next(seven_zip_pages)

    assert started[0].poll() is not None
    assert threading.active_count() == before


def test_a_hang_while_reading_page_by_page_is_not_waited_out_for_every_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    # The whole-archive run gives nothing, then every single-file run hangs.
    fake_unar(tmp_path, 'case "$*" in *-indexes*) exec sleep 60;; esac', monkeypatch)
    monkeypatch.setattr(rar, "UNAR_TIMEOUT", 0.2)

    with open_comic(DATA / "rar5.cbr") as comic:
        assert list(comic.read_pages()) == [(n, None) for n in range(6)]

    assert len(started) == 2


def large_pages(count: int) -> list[tuple[str, bytes]]:
    """``count`` pages of about 2 MB each, in reading order."""
    return [(f"p{n:02d}.png", page_image(n, (800, 800), noise=True)) for n in range(count)]


def peak_of_reading(path: Path, expected: int) -> int:
    """The most memory held while every page is read once and let go."""
    tracemalloc.start()
    try:
        with open_comic(path) as comic:
            count = sum(data is not None for _, data in comic.read_pages())
        assert count == expected
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_a_repeated_page_is_let_go_after_its_last_repeat(unar: None, tmp_path: Path) -> None:
    files: RarFiles = []
    for name, data in large_pages(10):
        files += [(name, data), (f"again-{name}", Copy(name))]
    path = make_rar5(tmp_path / "x.cbr", files=files)

    assert peak_of_reading(path, 20) < 10 * 1024**2


def test_the_bytes_held_for_repeats_are_capped(
    unar: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = large_pages(10)
    files: RarFiles = list(pages)
    files += [(f"z-{name}", Copy(name)) for name, _ in pages]
    path = make_rar5(tmp_path / "x.cbr", files=files)
    monkeypatch.setattr(rar, "MAX_HELD_BYTES", 5 * 1024**2)

    assert peak_of_reading(path, 20) < 14 * 1024**2
    with open_comic(path) as comic:
        data = dict(comic.read_pages())
        assert [data[n] for n in range(20)] == [page for _, page in pages] * 2


@pytest.fixture
def storage_checks(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    checks: list[Path] = []
    check = rar.RarReader._check_storage

    def record(reader: rar.RarReader) -> None:
        checks.append(reader._path)
        check(reader)

    monkeypatch.setattr(rar.RarReader, "_check_storage", record)
    return checks


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_storage_is_checked_once_however_many_pages_are_bad(
    make: Callable[..., Path],
    unar: None,
    tmp_path: Path,
    storage_checks: list[Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # So that reading one page unpacks it with unar, as for a compressed archive.
    monkeypatch.setattr(rar, "_is_stored", lambda info: False)
    path = make(tmp_path / "x.cbr", pages=6, corrupt=("p2.png", "p3.png", "p5.png"))

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

    assert [index for index in range(6) if pages[index] is None] == [1, 2, 4]
    assert len(storage_checks) == 1


def test_a_solid_rar_gives_up_at_its_first_bad_page(
    unar: None, tmp_path: Path, started: list[subprocess.Popen[bytes]]
) -> None:
    # The pages are stored from last to first, so p3 is met after p5 and p4.
    path = make_rar4(tmp_path / "x.cbr", pages=5, corrupt=("p3.png",), main_flags=0x08)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

    assert [index for index in range(5) if pages[index] is not None] == [3, 4]
    # One run for the whole archive. Stored files are then read without unar.
    assert len(started) == 1


def test_a_solid_rar_starts_nothing_after_the_page_that_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[subprocess.Popen[bytes]]
) -> None:
    fake_unar(tmp_path, "exit 1", monkeypatch)

    with open_comic(DATA / "solid.cbr") as comic:
        assert all(data is None for _, data in comic.read_pages())

    assert len(started) == 2


def test_reading_page_by_page_has_a_total_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[subprocess.Popen[bytes]]
) -> None:
    fake_unar(tmp_path, "sleep 0.3", monkeypatch)
    monkeypatch.setattr(rar, "FALLBACK_TIMEOUT", 0.5)

    with open_comic(DATA / "rar5.cbr") as comic:
        assert all(data is None for _, data in comic.read_pages())

    # The whole-archive run, one page in full and one cut short.
    assert len(started) <= 3


@pytest.fixture
def many_open_files() -> Iterator[None]:
    """Enough open descriptors that the next one is numbered above 1024."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 2048), hard))
    held = [os.open(os.devnull, os.O_RDONLY) for _ in range(1100)]
    try:
        yield
    finally:
        for descriptor in held:
            os.close(descriptor)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_unpacking_works_with_more_than_1024_files_open(unar: None, many_open_files: None) -> None:
    with open_comic(DATA / "rar5.cbr") as comic:
        assert comic.read_page(0) == page_image_in_kit(0)


def test_a_fault_of_our_own_is_not_blamed_on_the_comic(
    unar: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> None:
        raise ValueError("filedescriptor out of range")

    with open_comic(DATA / "rar5.cbr") as comic:
        monkeypatch.setattr(rar.selectors, "DefaultSelector", broken)
        with pytest.raises(ToolError):
            comic.read_page(0)


def repeated_rar(path: Path, pages: int, repeats: int) -> Path:
    """``pages`` pages, then ``repeats`` entries that each repeat one of them."""
    originals = [(f"a{n}.png", page_image(n)) for n in range(pages)]
    copies = [(f"b{n:02d}.png", Copy(f"a{n % pages}.png")) for n in range(repeats)]
    return make_rar5(path, files=[*originals, *copies])


@pytest.fixture
def nothing_held(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every repeat is past the cap, and reading one page runs unar, as for a compressed one."""
    monkeypatch.setattr(rar, "MAX_HELD_BYTES", 0)
    monkeypatch.setattr(rar, "_is_stored", lambda info: False)


def test_repeats_past_the_cap_share_the_time_limit(
    unar: None,
    nothing_held: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    path = repeated_rar(tmp_path / "x.cbr", 2, 20)
    monkeypatch.setattr(rar, "FALLBACK_TIMEOUT", 0)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

    assert sorted(pages) == list(range(22))
    assert sorted(n for n in pages if pages[n] is None) == list(range(2, 22))
    assert len(started) == 1


@pytest.mark.parametrize("solid", [False, True])
def test_repeats_past_the_cap_unpack_each_file_once(
    solid: bool,
    unar: None,
    nothing_held: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    path = repeated_rar(tmp_path / "x.cbr", 2, 20)
    monkeypatch.setattr(rarfile.RarFile, "is_solid", lambda archive: solid)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

    assert [pages[n] for n in range(22)] == [page_image(n % 2) for n in range(22)]
    # The run over the whole archive, then one for each repeated file.
    assert len(started) == 3


def test_a_fingerprint_takes_a_repeats_size_and_crc_from_the_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[subprocess.Popen[bytes]]
) -> None:
    """Reading the repeats could use up the time limit and refuse a good comic."""
    monkeypatch.setattr(rar, "_is_stored", lambda info: False)
    repeats = repeated_rar(tmp_path / "repeats.cbr", 2, 4)
    # The same pages, each stored in full.
    plain = make_rar5(
        tmp_path / "plain.cbr",
        files=[(f"a{n}.png", page_image(n)) for n in range(2)]
        + [(f"b{n:02d}.png", page_image(n % 2)) for n in range(4)],
    )

    with open_comic(repeats) as one, open_comic(plain) as other:
        assert one.fingerprint() == other.fingerprint()

    assert started == []


def test_an_old_rar_cut_between_files_opens_as_a_shorter_comic(tmp_path: Path) -> None:
    # A known limit: with no end marker to miss, nothing tells it from a comic of fewer pages.
    path = make_rar4(tmp_path / "x.cbr", version=20, end_marker=False)
    second = rar_blocks(path)[2]
    path.write_bytes(path.read_bytes()[: second.data_offset + second.add_size])

    with open_comic(path) as comic:
        assert len(comic.pages) == 2
