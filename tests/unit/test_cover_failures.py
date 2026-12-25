"""How long a cover that could not be drawn is left before it is tried again."""

from pathlib import Path

import pytest

from tankobox.application import cover_job
from tankobox.application.comic_files import ComicRef
from tankobox.domain.comic import FileStatus

_FINGERPRINT = "v1:ab"


class Covers:
    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, fingerprint: str) -> Path:
        return self._root / "cover.webp"

    def save(self, fingerprint: str, webp: bytes) -> Path:
        raise AssertionError("nothing is drawn here")


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    at = [1000.0]
    monkeypatch.setattr(cover_job.time, "time", lambda: at[0])
    return at


def comic(size: int = 3) -> ComicRef:
    return ComicRef(1, 1, "a.cbz", _FINGERPRINT, 1, size, 4, FileStatus.PRESENT, False, None)  # type: ignore[arg-type]


def test_each_failure_in_a_row_is_left_twice_as_long_up_to_an_hour(
    tmp_path: Path, now: list[float]
) -> None:
    covers = Covers(tmp_path)

    for wait in [60, 120, 240, 480, 960, 1920, 3600, 3600]:
        cover_job._note_failure(covers, lambda: "d1", comic(), "cover_failed")
        now[0] += wait - 1
        assert cover_job.read_failure(covers, lambda: "d1", comic()) == "cover_failed"
        now[0] += 1
        assert cover_job.read_failure(covers, lambda: "d1", comic()) is None


def test_a_damaged_image_stays_so_until_the_file_or_the_decoder_is_another(
    tmp_path: Path, now: list[float]
) -> None:
    covers = Covers(tmp_path)
    cover_job._note_failure(covers, lambda: "d1", comic(), "comic_unreadable")
    now[0] += 10**9

    assert cover_job.read_failure(covers, lambda: "d1", comic()) == "comic_unreadable"
    assert cover_job.read_failure(covers, lambda: "d2", comic()) is None
    assert cover_job.read_failure(covers, lambda: "d1", comic(size=5)) is None
