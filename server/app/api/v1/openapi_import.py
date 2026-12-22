"""Preview selected API definitions and create disabled case drafts."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.case import ApiCase
from ...services.openapi_import import MAX_DOCUMENT_BYTES, MAX_OPERATIONS, operation_key, parse_openapi
from ..deps import get_current_user
from .projects import _get_project_or_404

router = APIRouter(prefix="/projects/{project_id}/case-imports/openapi", tags=["接口用例导入"])


class OpenApiIn(BaseModel):
    document: str = Field(min_length=1, max_length=MAX_DOCUMENT_BYTES)


class OpenApiSelection(OpenApiIn):
    selected: list[Annotated[str, Field(min_length=1, max_length=510)]] = Field(
        min_length=1, max_length=MAX_OPERATIONS,
    )


def _existing_keys(db: Session, project_id: int, *, lock: bool = False) -> set[str]:
    query = select(ApiCase.method, ApiCase.url).where(ApiCase.project_id == project_id, ApiCase.archived.is_(False))
    if lock:
        query = query.with_for_update()
    return {operation_key(method, url) for method, url in db.execute(query)}


@router.post("/preview")
def preview_openapi(project_id: int, payload: OpenApiIn, db: Session = Depends(get_db),
                    _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    drafts, notices = parse_openapi(payload.document)
    existing = _existing_keys(db, project_id)
    return ok({"operations": [draft.preview(draft.key in existing) for draft in drafts], "notices": notices})


@router.post("")
def import_openapi(project_id: int, payload: OpenApiSelection, db: Session = Depends(get_db),
                   _user=Depends(get_current_user)):
    drafts, _ = parse_openapi(payload.document)
    selected = set(payload.selected)
    chosen = [draft for draft in drafts if draft.key in selected]
    if len(chosen) != len(selected):
        raise BizError("所选接口不在这份文档中，请重新预览", code=422, http_status=422)

    # Serialize imports for the project, and recheck with a current read after acquiring the lock.
    _get_project_or_404(db, project_id, lock=True)
    existing = _existing_keys(db, project_id, lock=True)
    new_cases = [ApiCase(project_id=project_id, **draft.case.model_dump())
                 for draft in chosen if draft.key not in existing]
    db.add_all(new_cases)
    db.commit()
    return ok({"created": len(new_cases), "skipped_existing": len(chosen) - len(new_cases)})
