"""Which Tankobox this is. Only for someone signed in, as a visitor need not know."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from tankobox.web.deps import errors, require_admin

router = APIRouter(prefix="/api/about", tags=["about"], dependencies=[Depends(require_admin)])


class About(BaseModel):
    version: str


@router.get("", response_model=About, responses=errors(401))
def get_about(request: Request) -> About:
    return About(version=request.app.version)
