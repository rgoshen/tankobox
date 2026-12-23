"""Covers and pages.

A URL that carries the comic's current fingerprint as ``v`` may be kept by the browser for good,
as other contents would have another URL. Placeholders and errors are never kept, so that a
repaired comic is not stuck showing them.
"""

from enum import IntEnum
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from tankobox.application.comic_files import ComicRef
from tankobox.application.image_drawing import Served
from tankobox.application.image_errors import ImageError
from tankobox.application.images import ImageService
from tankobox.web.deps import ErrorResponse, require_admin

router = APIRouter(prefix="/api/comics", tags=["images"], dependencies=[Depends(require_admin)])

ComicId = Annotated[int, Path(ge=1, le=2**63 - 1)]
PageIndex = Annotated[int, Path(ge=0, le=2**31 - 1)]
Version = Annotated[str | None, Query(max_length=100)]


class Width(IntEnum):
    """The widths a page may be asked for, one for each of ``PAGE_WIDTHS``."""

    PHONE = 800
    TABLET = 1200
    LAPTOP = 1600
    DESKTOP = 2400


_IMMUTABLE = "private, max-age=31536000, immutable"
_REVALIDATE = "private, no-cache"
_NEVER = "no-store"


class ImageErrorResponse(ErrorResponse):
    # Stable, for the web app to translate.
    code: str


class PageSize(BaseModel):
    index: int
    width: int
    height: int


_ERRORS: dict[int | str, dict[str, Any]] = {
    status: {"model": ImageErrorResponse} for status in (401, 404, 409, 422, 503, 507)
}
_IMAGE: dict[str, Any] = {"content": {"image/*": {}}}


def image_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ImageError)
    return JSONResponse({"detail": error.detail, "code": error.code}, error.status)


def get_images(request: Request) -> ImageService:
    service: ImageService = request.app.state.images
    return service


Images = Annotated[ImageService, Depends(get_images)]


def _cache_control(ref: ComicRef, v: str | None) -> str:
    return _IMMUTABLE if v is not None and v == ref.fingerprint else _REVALIDATE


def _unchanged(request: Request, etag: str, cache_control: str) -> Response | None:
    """A 304 if the browser already has what has this ``etag``."""
    held = request.headers.get("if-none-match", "")
    if etag not in (tag.strip().removeprefix("W/") for tag in held.split(",")):
        return None
    return Response(status_code=304, headers={"ETag": etag, "Cache-Control": cache_control})


def _image(served: Served, etag: str, cache_control: str) -> Response:
    if served.broken:
        headers = {"Cache-Control": _NEVER, "X-Page-Error": "1"}
    else:
        headers = {"Cache-Control": cache_control, "ETag": etag}
    return Response(served.data, media_type=served.media_type, headers=headers)


@router.get(
    "/{comic_id}/cover",
    response_class=Response,
    responses={200: _IMAGE, 202: {"description": "The cover is being made."}, **_ERRORS},
)
async def get_cover(
    request: Request, comic_id: ComicId, images: Images, v: Version = None
) -> Response:
    ref = await images.find(comic_id)
    etag = f'"{ref.fingerprint}-cover"'
    cache_control = _cache_control(ref, v)
    if ref.fingerprint is not None and (same := _unchanged(request, etag, cache_control)):
        return same
    served = await run_in_threadpool(images.cover, ref)
    if served is None:
        return Response(status_code=202, headers={"Cache-Control": _NEVER, "Retry-After": "1"})
    return _image(served, etag, cache_control)


@router.get(
    "/{comic_id}/pages",
    response_model=list[PageSize],
    responses=_ERRORS,
)
async def list_pages(
    request: Request, response: Response, comic_id: ComicId, images: Images, v: Version = None
) -> Any:
    ref = await images.find(comic_id)
    images.check_readable(ref)
    etag = f'"{ref.fingerprint}-pages"'
    cache_control = _cache_control(ref, v)
    if same := _unchanged(request, etag, cache_control):
        return same
    sizes, complete = await images.page_sizes(ref)
    if complete:
        response.headers["ETag"] = etag
    response.headers["Cache-Control"] = cache_control if complete else _NEVER
    return [PageSize(index=s.index, width=s.width, height=s.height) for s in sizes]


@router.get(
    "/{comic_id}/pages/{index}",
    response_class=Response,
    responses={200: _IMAGE, **_ERRORS},
)
async def get_page(
    request: Request,
    comic_id: ComicId,
    index: PageIndex,
    images: Images,
    width: Width | None = None,
    v: Version = None,
) -> Response:
    ref = await images.find(comic_id)
    images.check_readable(ref)
    etag = f'"{ref.fingerprint}-{index}-{"original" if width is None else int(width)}"'
    cache_control = _cache_control(ref, v)
    if index < ref.page_count and (same := _unchanged(request, etag, cache_control)):
        return same
    served = await images.page(ref, index, None if width is None else int(width))
    return _image(served, etag, cache_control)


# HEAD is left out of the schema, so that each operation keeps its one name.
router.add_api_route("/{comic_id}/cover", get_cover, methods=["HEAD"], include_in_schema=False)
router.add_api_route("/{comic_id}/pages", list_pages, methods=["HEAD"], include_in_schema=False)
router.add_api_route(
    "/{comic_id}/pages/{index}", get_page, methods=["HEAD"], include_in_schema=False
)
