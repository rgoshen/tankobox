"""Browsing and searching comics, reading progress, and removing missing ones."""

from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from tankobox.application.catalog import CatalogError, CatalogService
from tankobox.domain.browsing import Filters, Order, Sort, Status
from tankobox.domain.comic import ComicFormat, FileStatus
from tankobox.domain.search import ReadingDirection
from tankobox.web.deps import coded_errors, require_admin
from tankobox.web.routes.images import ComicId

router = APIRouter(prefix="/api", tags=["comics"], dependencies=[Depends(require_admin)])

Library = Annotated[int | None, Query(ge=1, le=2**63 - 1)]
Search = Annotated[str | None, Query(max_length=200)]
# Long enough for any series a file can name.
Series = Annotated[str | None, Query(max_length=1000)]
Offset = Annotated[int, Query(ge=0, le=2**31 - 1)]
Limit = Annotated[int, Query(ge=1, le=200)]


def _once_each(sorts: list[Sort]) -> list[Sort]:
    if len(set(sorts)) < len(sorts):
        raise ValueError("a sort is given twice")
    return sorts


Sorts = Annotated[list[Sort] | None, Query(), AfterValidator(_once_each)]
Orders = Annotated[list[Order] | None, Query()]
# Minutes ahead of UTC: no clock is further than 14 hours from it.
UtcOffset = Annotated[int, Query(ge=-14 * 60, le=14 * 60)]


class FromAttributes(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Progress(FromAttributes):
    # Counted from 0.
    page: int
    finished: bool
    last_read_at: datetime
    # When it last went between unread, in progress and read. Null if it never has.
    status_changed_at: datetime | None
    status: Status


class ComicItem(FromAttributes):
    id: int
    library_id: int
    title: str | None
    series: str | None
    volume: str | None
    number: str | None
    file_name: str
    page_count: int | None
    file_status: FileStatus
    # The ``v`` of its image URLs.
    fingerprint: str | None
    reading_direction: ReadingDirection
    progress: Progress | None
    added_at: datetime
    read_count: int


class ComicList(BaseModel):
    total: int
    items: list[ComicItem]


class SeriesGroup(FromAttributes):
    # None for the comics with no series. Ask for those with ``series=``.
    series: str | None
    count: int
    unread: int
    cover_comic_id: int | None
    cover_fingerprint: str | None


class SeriesList(BaseModel):
    total: int
    items: list[SeriesGroup]


class Value(FromAttributes):
    value: str
    source: str
    locked: bool


class ComicDetail(FromAttributes):
    id: int
    library_id: int
    relative_path: str
    format: ComicFormat
    size: int
    # None for a folder of images.
    modified_at: datetime | None
    added_at: datetime
    page_count: int | None
    fingerprint: str | None
    file_status: FileStatus
    status_reason: str | None
    reading_direction: ReadingDirection
    progress: Progress | None
    fields: dict[str, Value]
    # When it was finished, each time, newest first.
    reads: list[datetime]


class NewProgress(BaseModel):
    page: int = Field(ge=0, le=2**31 - 1)
    # Left out, reaching the last page finishes the comic.
    finished: bool | None = None
    # A name the reader makes up when it opens, and a count it raises with each report, so that
    # a report overtaken by a later one is ignored.
    reader: str | None = Field(None, max_length=64)
    sequence: int | None = Field(None, ge=0, le=2**53)
    # The fingerprint of the file the page is in. Given, and not the comic's, nothing is stored.
    v: str | None = Field(None, max_length=100)
    # A name for one stretch of reading, from opening the reader to closing it, so that reading
    # a finished comic again can be told from looking back in it.
    reading: str | None = Field(None, max_length=64)
    # A place the reader has since left, sent only for the history.
    past: bool = False
    # How long ago, in milliseconds, the place was reached. Given, a reading stored since then by
    # anyone else is newer, and this one moves nothing.
    age: int | None = Field(None, ge=0, le=10**12)
    # The ``sequence`` of this reader's last report that had been answered when it was.
    heard: int = Field(0, ge=0, le=2**53)


def catalog_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, CatalogError)
    return JSONResponse({"detail": error.detail, "code": error.code}, error.status)


def get_catalog(request: Request) -> CatalogService:
    service: CatalogService = request.app.state.catalog
    return service


Catalog = Annotated[CatalogService, Depends(get_catalog)]


@router.get("/comics", response_model=ComicList, responses=coded_errors(401, 422))
def list_comics(
    catalog: Catalog,
    library: Library = None,
    q: Search = None,
    series: Series = None,
    status: Status | None = None,
    sort: Sorts = None,
    order: Orders = None,
    utc_offset: UtcOffset = 0,
    offset: Offset = 0,
    limit: Limit = 50,
) -> ComicList:
    """``sort`` may be given several times, the main sort first, each only once; with none, it is
    by series. The n-th ``order`` goes with the n-th ``sort``. With one sort it may be left out,
    and is then ``asc`` for series and title, ``desc`` for the times: added, last_read and
    status_changed. With several, give as many orders as sorts.

    A sort that another follows ties the comics of one series, or of one day by a clock
    ``utc_offset`` minutes ahead of UTC.
    """
    sorts, orders = sort or [], order or []
    # With several, a missing order would put a list the wrong way round without a word.
    wrong = len(orders) != len(sorts) if len(sorts) > 1 else len(orders) > 1
    if wrong:
        problem = {"loc": ("query", "order"), "msg": "give one order for each sort"}
        raise RequestValidationError([problem])
    filters = Filters(library, q, series, status)
    total, items = catalog.comics(filters, sorts, orders, offset, limit, utc_offset)
    return ComicList(total=total, items=[ComicItem.model_validate(item) for item in items])


@router.get("/series", response_model=SeriesList, responses=coded_errors(401, 422))
def list_series(
    catalog: Catalog,
    library: Library = None,
    q: Search = None,
    offset: Offset = 0,
    limit: Limit = 50,
) -> SeriesList:
    total, items = catalog.series(library, q, offset, limit)
    return SeriesList(total=total, items=[SeriesGroup.model_validate(item) for item in items])


@router.get("/comics/{comic_id}", response_model=ComicDetail, responses=coded_errors(401, 404, 422))
def get_comic(comic_id: ComicId, catalog: Catalog) -> ComicDetail:
    return ComicDetail.model_validate(asdict(catalog.comic(comic_id)))


@router.put(
    "/comics/{comic_id}/progress",
    response_model=Progress,
    responses=coded_errors(401, 403, 404, 409, 413, 422),
)
def set_progress(comic_id: ComicId, body: NewProgress, catalog: Catalog) -> Progress:
    """Answers with what is now stored, which a report that came late or was overtaken leaves
    unchanged."""
    stored = catalog.set_progress(
        comic_id,
        body.page,
        body.finished,
        body.reader,
        body.sequence,
        body.v,
        body.reading,
        body.past,
        None if body.age is None else timedelta(milliseconds=body.age),
        body.heard,
    )
    return Progress.model_validate(stored)


@router.delete(
    "/comics/{comic_id}", status_code=204, responses=coded_errors(401, 403, 404, 409, 422)
)
def remove_comic(comic_id: ComicId, catalog: Catalog) -> None:
    """Removes the record of a comic whose file is missing. Never a file."""
    catalog.remove_missing(comic_id)
