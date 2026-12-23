"""Covers that are missing, made by the worker."""

import json
import logging
import time
from pathlib import Path
from typing import Any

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
    FileChangedError,
    ImageError,
    OutsideLibraryError,
    ToolMissingError,
)
from tankobox.application.jobs import JobContext, JobQueue
from tankobox.application.libraries import queue_scan
from tankobox.config import Settings
from tankobox.domain.comic import FileStatus
from tankobox.infrastructure.archives import MissingToolError, UnreadableComic, open_comic
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.safe_path import PathOutsideRoot

log = logging.getLogger(__name__)


def _failure_path(config_dir: Path, fingerprint: str) -> Path:
    return cover_path(config_dir, fingerprint).with_suffix(".failed")


def read_failure(config_dir: Path, ref: ComicRef) -> tuple[str, float] | None:
    """Why the cover could not be made from this very file, and when."""
    assert ref.fingerprint is not None
    try:
        note = json.loads(_failure_path(config_dir, ref.fingerprint).read_bytes())
        if (note["size"], note["mtime_ns"]) != ref.stamp:
            return None
        return str(note["code"]), float(note["at"])
    except OSError, ValueError, KeyError, TypeError:
        return None


def _note_failure(config_dir: Path, ref: ComicRef, code: str) -> None:
    assert ref.fingerprint is not None
    path = _failure_path(config_dir, ref.fingerprint)
    note = {"size": ref.size, "mtime_ns": ref.mtime_ns, "code": code, "at": time.time()}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(note))
    except OSError:
        log.warning("a failed cover could not be noted", exc_info=True)


def _changed(sessions: sessionmaker[Session], ref: ComicRef) -> ImageError:
    with write_transaction(sessions) as session:
        queue_scan(JobQueue(sessions), session, ref.library_id)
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
    try:
        try:
            with open_comic(ref.storage.source(ref.disk_path)) as comic:
                if comic.fingerprint() == fingerprint:
                    save_cover(settings.config_dir, fingerprint, make_cover(comic))
                    return
                failure = _changed(sessions, ref)
        except PageChangedError:
            failure = _changed(sessions, ref)
        except UnreadableComic:
            check_still_there(ref.storage, ref.disk_path)
            failure = ComicUnreadableError()
    except PathOutsideRoot:
        failure = OutsideLibraryError()
    except MissingToolError:
        failure = ToolMissingError()
    except OSError as error:
        # Pillow raises ``OSError`` with no error number for a damaged image.
        failure = ComicUnreadableError() if error.errno is None else storage_error(ref, error)
    except Exception:
        log.info("comic %d has no drawable cover", ref.id, exc_info=True)
        failure = ComicUnreadableError()
    _note_failure(settings.config_dir, ref, failure.code)
    ctx.item_failed(ref.disk_path, failure.detail)
