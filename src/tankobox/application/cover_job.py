"""Covers that are missing, made by the worker."""

import json
import logging
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tankobox.application.comic_files import (
    ComicRef,
    check_still_there,
    find_comic,
    storage_error,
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
from tankobox.application.ports.comics import (
    DecoderStoppedError,
    MissingToolError,
    OpenComic,
    PageChangedError,
    UnpackTimeoutError,
    UnreadableComic,
)
from tankobox.application.ports.images import CoverStore, Drawing, ImageRepositories
from tankobox.application.ports.storage import PathOutsideRoot, Storages
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.comic import FileStatus

log = logging.getLogger(__name__)

# How often a decoder may be killed, or run out of room, over one file before it is given up.
MAX_DECODER_TRIES = 5
_FIRST_RETRY_SECONDS = 60.0
_LAST_RETRY_SECONDS = 3600.0


def _failure_path(covers: CoverStore, fingerprint: str) -> Path:
    return covers.path(fingerprint).with_suffix(".failed")


def _read_note(
    covers: CoverStore, decoder: Callable[[], str], ref: ComicRef
) -> dict[str, Any] | None:
    """What is noted of the last failure to draw a cover from this very file."""
    assert ref.fingerprint is not None
    try:
        note = json.loads(_failure_path(covers, ref.fingerprint).read_bytes())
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


def read_failure(covers: CoverStore, decoder: Callable[[], str], ref: ComicRef) -> str | None:
    """The error to give instead of queueing the cover again, if any.

    A damaged image stays so. Anything else is tried again, after twice as long each time.
    """
    note = _read_note(covers, decoder, ref)
    if note is None:
        return None
    if note["code"] != ComicUnreadableError.code:
        wait = min(_FIRST_RETRY_SECONDS * 2 ** min(note["tries"] - 1, 16), _LAST_RETRY_SECONDS)
        if time.time() - note["at"] >= wait:
            return None
    return str(note["code"])


def _note_failure(
    covers: CoverStore,
    decoder: Callable[[], str],
    ref: ComicRef,
    code: str,
    *,
    stopped: bool = False,
) -> None:
    assert ref.fingerprint is not None
    path = _failure_path(covers, ref.fingerprint)
    before = _read_note(covers, decoder, ref)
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
        # Replaced rather than written over, as a note of another user can't be written to.
        descriptor, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        part = Path(name)
        try:
            with os.fdopen(descriptor, "w") as file:
                file.write(json.dumps(note))
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
    except OSError:
        log.warning("a failed cover could not be noted", exc_info=True)


def _changed(uow: UnitOfWork[ImageRepositories], ref: ComicRef) -> ImageError:
    with uow.write() as repos:
        queue_scan(JobQueue(uow), repos, ref.library_id)
    return FileChangedError()


def make_missing_cover(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    uow: UnitOfWork[ImageRepositories],
    covers: CoverStore,
    drawing: Drawing,
    open_comic: OpenComic,
    storages: Storages,
) -> None:
    """The ``cover`` job. Does nothing if the comic is gone or is no longer that file."""
    ref = find_comic(uow, storages, payload["comic_id"])
    fingerprint = payload["fingerprint"]
    if ref is None or ref.fingerprint != fingerprint or ref.status is not FileStatus.PRESENT:
        return
    if covers.read(fingerprint) is not None:
        return
    failure: ImageError
    stopped = False
    try:
        try:
            with open_comic(ref.storage.source(ref.disk_path)) as comic:
                if comic.fingerprint() == fingerprint:
                    covers.save(fingerprint, drawing.make_cover(comic))
                    return
                failure = _changed(uow, ref)
        except PageChangedError:
            failure = _changed(uow, ref)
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
    _note_failure(covers, drawing.decoder, ref, failure.code, stopped=stopped)
    ctx.item_failed(ref.disk_path, failure.detail)
