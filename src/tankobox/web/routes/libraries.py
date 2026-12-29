"""Libraries, and the folder picker used to add them."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.responses import JSONResponse

from tankobox.application.folder_change import CheckOutdated, NothingFound
from tankobox.application.libraries import (
    LibraryError,
    LibraryNotFound,
    LibraryService,
    NothingToConfirm,
    OverlappingLibrary,
)
from tankobox.domain.comic import LibraryStatus, LibraryType
from tankobox.web.deps import errors, require_admin

router = APIRouter(prefix="/api", tags=["libraries"], dependencies=[Depends(require_admin)])

_MAX_PATH = 4096
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
LibraryId = Annotated[int, Path(ge=1, le=2**63 - 1)]


class FromAttributes(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Folder(FromAttributes):
    name: str
    path: str


class FolderList(FromAttributes):
    path: str
    folders: list[Folder]
    mounted: bool


class Library(FromAttributes):
    id: int
    name: str
    type: LibraryType
    path: str
    status: LibraryStatus
    writable: bool
    writable_reason: str | None
    comic_count: int
    pending_missing: int


class NewLibrary(BaseModel):
    name: Name
    type: LibraryType
    path: str = Field(max_length=_MAX_PATH)


class LibraryChanges(BaseModel):
    # A path, or anything else, is refused rather than quietly ignored.
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    type: LibraryType | None = None


class ScanStarted(BaseModel):
    job_id: int


# Stable codes for the web app to translate; the other refusals carry only a detail.
_CODES: dict[type[LibraryError], str] = {
    CheckOutdated: "check_outdated",
    NothingFound: "nothing_found",
}


def library_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, LibraryError)
    kind = type(error)
    status = {
        LibraryNotFound: 404,
        OverlappingLibrary: 409,
        NothingToConfirm: 409,
        CheckOutdated: 409,
        NothingFound: 409,
    }.get(kind, 422)
    body: dict[str, str] = {"detail": error.reason}
    if (code := _CODES.get(kind)) is not None:
        body["code"] = code
    return JSONResponse(body, status)


def get_libraries(request: Request) -> LibraryService:
    service: LibraryService = request.app.state.libraries
    return service


Libraries = Annotated[LibraryService, Depends(get_libraries)]


@router.get("/folders", response_model=FolderList, responses=errors(401, 422))
def list_folders(
    libraries: Libraries, path: Annotated[str, Query(max_length=_MAX_PATH)] = ""
) -> FolderList:
    return FolderList.model_validate(libraries.folders(path))


@router.get("/libraries", response_model=list[Library], responses=errors(401))
def list_libraries(libraries: Libraries) -> list[Library]:
    return [Library.model_validate(library) for library in libraries.libraries()]


@router.post(
    "/libraries",
    status_code=201,
    response_model=Library,
    responses=errors(401, 403, 409, 413, 422),
)
def add_library(body: NewLibrary, libraries: Libraries) -> Library:
    return Library.model_validate(libraries.add(body.name, body.type, body.path))


@router.patch(
    "/libraries/{library_id}",
    response_model=Library,
    responses=errors(401, 403, 404, 413, 422),
)
def update_library(library_id: LibraryId, body: LibraryChanges, libraries: Libraries) -> Library:
    return Library.model_validate(libraries.update(library_id, body.name, body.type))


@router.delete("/libraries/{library_id}", status_code=204, responses=errors(401, 403, 404, 422))
def delete_library(library_id: LibraryId, libraries: Libraries) -> None:
    libraries.delete(library_id)


@router.post(
    "/libraries/{library_id}/scan",
    status_code=202,
    response_model=ScanStarted,
    responses=errors(401, 403, 404, 422),
)
def scan_library(library_id: LibraryId, libraries: Libraries) -> ScanStarted:
    return ScanStarted(job_id=libraries.request_scan(library_id))


@router.post(
    "/libraries/{library_id}/confirm-missing",
    status_code=202,
    response_model=ScanStarted,
    responses=errors(401, 403, 404, 409, 422),
)
def confirm_missing(library_id: LibraryId, libraries: Libraries) -> ScanStarted:
    return ScanStarted(job_id=libraries.confirm_missing(library_id))
