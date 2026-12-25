"""Clearing away what nothing needs any more: covers no comic has, and old finished jobs.

Both run in the worker's scan lane. Only a scan adds a comic's record, and it saves the cover
before the record, so no tidy-up may run beside one.
"""

import logging
from collections.abc import Callable
from typing import Any

from tankobox.application.jobs import JobContext, JobStopped
from tankobox.application.ports.images import CoverStore
from tankobox.application.ports.scanning import ScanRepositories
from tankobox.application.ports.unit_of_work import UnitOfWork

log = logging.getLogger(__name__)


def remove_unused_covers(
    uow: UnitOfWork[ScanRepositories], covers: CoverStore, stopping: Callable[[], bool]
) -> bool:
    """Removes the covers that no comic record has. One removed too soon is drawn again.

    Returns False if ``stopping`` ended it first. What has been removed stays removed, so a later
    run has that much less to do.
    """
    # Listed before the records are read, so that a cover drawn meanwhile is not on the list.
    listed = covers.stored()
    with uow.read() as repos:
        used = repos.scans.fingerprints()
    for fingerprint in listed:
        if fingerprint in used:
            continue
        if stopping():
            return False
        try:
            covers.remove(fingerprint)
        except OSError as error:
            log.warning("an unused cover could not be removed: %s", error)
    return True


def tidy_covers(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    uow: UnitOfWork[ScanRepositories],
    covers: CoverStore,
) -> None:
    """The ``tidy_covers`` job, queued when a library is removed. Raises ``JobStopped``, so that
    it is run again, if the worker stops before it is done.
    """
    if not remove_unused_covers(uow, covers, lambda: ctx.stopping):
        raise JobStopped


def tidy_after_scan(ctx: JobContext, uow: UnitOfWork[ScanRepositories], covers: CoverStore) -> None:
    """Tidies up once a scan has finished. A failure is logged, and the scan stands."""
    try:
        remove_unused_covers(uow, covers, lambda: ctx.stopping)
    except Exception:
        log.exception("the unused covers could not be removed")
    try:
        ctx.prune_jobs()
    except Exception:
        log.exception("the old jobs could not be removed")
