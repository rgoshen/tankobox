"""Clearing away what nothing needs any more: old finished jobs."""

import logging

from tankobox.application.jobs import JobContext

log = logging.getLogger(__name__)


def tidy_after_scan(ctx: JobContext) -> None:
    """Tidies up once a scan has finished. A failure is logged, and the scan stands."""
    try:
        ctx.prune_jobs()
    except Exception:
        log.exception("the old jobs could not be removed")
