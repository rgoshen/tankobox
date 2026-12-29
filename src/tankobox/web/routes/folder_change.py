"""Checking a library's new folder, and the switch that moves the library to it."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from tankobox.application.folder_change import FolderChange
from tankobox.web.deps import maybe_coded_errors, require_admin
from tankobox.web.routes.libraries import _MAX_PATH, FromAttributes, LibraryId, ScanStarted

router = APIRouter(prefix="/api", tags=["libraries"], dependencies=[Depends(require_admin)])


class FolderCheck(FromAttributes):
    id: int
    path: str
    # Comics that are not missing, those the check found, and those it could not.
    total: int
    found: int
    missing: int
    # Files that are no known comic.
    new_files: int
    usable: bool


class NewCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(max_length=_MAX_PATH)


class UseCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_id: int


def get_folder_change(request: Request) -> FolderChange:
    change: FolderChange = request.app.state.folder_change
    return change


FolderChanges = Annotated[FolderChange, Depends(get_folder_change)]


@router.post(
    "/libraries/{library_id}/folder-check",
    status_code=201,
    response_model=FolderCheck,
    responses=maybe_coded_errors(401, 403, 404, 409, 413, 422),
)
def check_folder(library_id: LibraryId, body: NewCheck, change: FolderChanges) -> FolderCheck:
    return FolderCheck.model_validate(change.check(library_id, body.path))


@router.get(
    "/libraries/{library_id}/folder-check",
    response_model=FolderCheck | None,
    responses=maybe_coded_errors(401, 404, 422),
)
def current_check(library_id: LibraryId, change: FolderChanges) -> FolderCheck | None:
    stored = change.current(library_id)
    return None if stored is None else FolderCheck.model_validate(stored)


@router.put(
    "/libraries/{library_id}/folder",
    response_model=ScanStarted,
    responses=maybe_coded_errors(401, 403, 404, 409, 413, 422),
)
def use_folder(library_id: LibraryId, body: UseCheck, change: FolderChanges) -> ScanStarted:
    return ScanStarted(job_id=change.use(library_id, body.check_id))
