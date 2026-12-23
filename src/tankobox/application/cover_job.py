"""Covers that are missing, made by the worker."""

import json
import logging
import time
from pathlib import Path
from typing import Any

import PIL
from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.comic_files import (
    ComicRef,
    check_still_there,
    find_comic,
    storage_error,
)
from tankobox.application.image_drawing import (
    PageChangedError,
    cover_path,
    make_cover,
    save_cover,
)
from tankobox.application.image_errors import (
    ComicUnreadableError,
    CoverFailedError,
    FileChangedError,
    ImageError,
    OutsideLibraryError,
    ToolMissingError,
)
from tankobox.application.jobs import JobContext, JobQueue
from tankobox.application.libraries import queue_scan
from tankobox.config import Settings
from tankobox.domain.comic import FileStatus
from tankobox.infrastructure import jxl
from tankobox.infrastructure.archives import (
    DecoderStoppedError,
    MissingToolError,
    UnpackTimeoutError,
    UnreadableComic,
    open_comic,
)
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.safe_path import PathOutsideRoot
from tankobox.infrastructure.unit_of_work import SqliteRepositories, SqliteUnitOfWork

log = logging.getLogger(__name__)

# Raise the number when the drawing here improves.
_DRAWING = 3
# How often a decoder may be killed, or run out of room, over one file before it is given up.
MAX_DECODER_TRIES = 5
_FIRST_RETRY_SECONDS = 60.0
_LAST_RETRY_SECONDS = 3600.0


def decoder() -> str:
    """Noted with a cover that could not be drawn."""
    return f"pillow-{PIL.__version__}-{_DRAWING}+djxl-{jxl.version()}"


def _failure_path(config_dir: Path, fingerprint: str) -> Path:
    return cover_path(config_dir, fingerprint).with_suffix(".failed")


def _read_note(config_dir: Path, ref: ComicRef) -> dict[str, Any] | None:
    """What is noted of the last failure to draw a cover from this very file."""
    assert ref.fingerprint is not None
    try:
        note = json.loads(_failure_path(config_dir, ref.fingerprint).read_bytes())
        if (note["size"], note["mtime_ns"]) != ref.stamp:
            return None
        # A newer decoder may manage what an older one could not.
        if note["code"] == ComicUnreadableError.code and note["decoder"] != decoder():
            return None
        return {
            "code": str(note["code"]),
            "at": float(note["at"]),
            "tries": int(note["tries"]),
            "stopped": int(note.get("stopped", 0)),
        }
    except OSError, ValueError, KeyError, TypeError:
        return None


def read_failure(config_dir: Path, ref: ComicRef) -> str | None:
    """The error to give instead of queueing the cover again, if any.

    A damaged image stays so. Anything else is tried again, after twice as long each time.
    """
    note = _read_note(config_dir, ref)
    if note is None:
        return None
    if note["code"] != ComicUnreadableError.code:
        wait = min(_FIRST_RETRY_SECONDS * 2 ** min(note["tries"] - 1, 16), _LAST_RETRY_SECONDS)
        if time.time() - note["at"] >= wait:
            return None
    return str(note["code"])


def _note_failure(config_dir: Path, ref: ComicRef, code: str, *, stopped: bool = False) -> None:
    assert ref.fingerprint is not None
    path = _failure_path(config_dir, ref.fingerprint)
    before = _read_note(config_dir, ref)
    stops = (before["stopped"] if before else 0) + stopped
    if stops >= MAX_DECODER_TRIES:
        code = ComicUnreadableError.code
    note = {
        "size": ref.size,
        "mtime_ns": ref.mtime_ns,
        "code": code,
        "at": time.time(),
        "tries": before["tries"] + 1 if before else 1,
        "stopped": stops,
        "decoder": decoder(),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(note))
    except OSError:
        log.warning("a failed cover could not be noted", exc_info=True)


def _changed(sessions: sessionmaker[Session], ref: ComicRef) -> ImageError:
    with write_transaction(sessions) as session:
        queue = JobQueue(SqliteUnitOfWork(sessions))
        queue_scan(queue, SqliteRepositories(session), ref.library_id)
    return FileChangedError()


def make_missing_cover(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    sessions: sessionmaker[Session],
    settings: Settings,
) -> None:
    """The ``cover`` job. Does nothing if the comic is gone or is no longer that file."""
    ref = find_comic(sessions, settings.libraries_dir, payload["comic_id"])
    fingerprint = payload["fingerprint"]
    if ref is None or ref.fingerprint != fingerprint or ref.status is not FileStatus.PRESENT:
        return
    if cover_path(settings.config_dir, fingerprint).exists():
        return
    failure: ImageError
    stopped = False
    try:
        try:
            with open_comic(ref.storage.source(ref.disk_path)) as comic:
                if comic.fingerprint() == fingerprint:
                    save_cover(settings.config_dir, fingerprint, make_cover(comic))
                    return
                failure = _changed(sessions, ref)
        except PageChangedError:
            failure = _changed(sessions, ref)
        except UnpackTimeoutError:
            failure = CoverFailedError()
        except UnreadableComic:
            check_still_there(ref.storage, ref.disk_path)
            failure = ComicUnreadableError()
    except PathOutsideRoot:
        failure = OutsideLibraryError()
    except MissingToolError:
        failure = ToolMissingError()
    except DecoderStoppedError:
        log.warning("the cover of comic %d could not be made", ref.id, exc_info=True)
        failure, stopped = CoverFailedError(), True
    except OSError as error:
        # Pillow raises ``OSError`` with no error number for a damaged image.
        failure = ComicUnreadableError() if error.errno is None else storage_error(ref, error)
    except Exception:
        # Memory, the database, a program of ours: nothing that says the comic is damaged.
        log.warning("the cover of comic %d could not be made", ref.id, exc_info=True)
        failure = CoverFailedError()
    _note_failure(settings.config_dir, ref, failure.code, stopped=stopped)
    ctx.item_failed(ref.disk_path, failure.detail)
