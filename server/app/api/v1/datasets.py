"""Manage project-specific reusable templates and data with revision checks."""
import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.dataset import CaseDataset
from ...schemas.case import DatasetIn, DatasetUpdate
from ...services.data_driven import build_data_cases
from ..deps import get_current_user
from .projects import _get_project_or_404

router = APIRouter(prefix="/projects/{project_id}/case-datasets", tags=["测试数据集"])


def _get_dataset(db, project_id, dataset_id):
    dataset = db.scalar(select(CaseDataset).where(CaseDataset.project_id == project_id, CaseDataset.id == dataset_id))
    if dataset is None:
        raise BizError("数据集不存在", code=404, http_status=404)
    return dataset


def _values(payload):
    build_data_cases(payload)
    return {"name": payload.name, "template": payload.template.model_dump(), "row_count": len(payload.rows),
            "rows_json": json.dumps([row.model_dump() for row in payload.rows], ensure_ascii=False, allow_nan=False)}


def _commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise BizError("当前项目已有同名数据集，请修改名称", code=409, http_status=409) from exc


@router.get("")
def list_datasets(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    rows = db.scalars(select(CaseDataset).where(CaseDataset.project_id == project_id).order_by(CaseDataset.id.desc()))
    return ok([row.to_dict() for row in rows])


@router.get("/{dataset_id}")
def get_dataset(project_id: int, dataset_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return ok(_get_dataset(db, project_id, dataset_id).to_dict(detail=True))


@router.post("")
def create_dataset(project_id: int, payload: DatasetIn, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    values = _values(payload)
    _get_project_or_404(db, project_id, lock=True)
    dataset = CaseDataset(project_id=project_id, **values)
    db.add(dataset)
    _commit(db)
    return ok(dataset.to_dict(detail=True))


@router.put("/{dataset_id}")
def update_dataset(project_id: int, dataset_id: int, payload: DatasetUpdate,
                   db: Session = Depends(get_db), _user=Depends(get_current_user)):
    values = _values(payload)
    _get_project_or_404(db, project_id, lock=True)
    _get_dataset(db, project_id, dataset_id)
    result = db.execute(update(CaseDataset).where(
        CaseDataset.id == dataset_id, CaseDataset.project_id == project_id, CaseDataset.revision == payload.revision,
    ).values(**values, revision=CaseDataset.revision + 1))
    if not result.rowcount:
        raise BizError("数据集已被更新，请重新载入后保存", code=409, http_status=409)
    _commit(db)
    return ok(_get_dataset(db, project_id, dataset_id).to_dict(detail=True))


@router.delete("/{dataset_id}")
def delete_dataset(project_id: int, dataset_id: int, revision: int = Query(ge=1),
                   db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id, lock=True)
    _get_dataset(db, project_id, dataset_id)
    result = db.execute(delete(CaseDataset).where(
        CaseDataset.id == dataset_id, CaseDataset.project_id == project_id, CaseDataset.revision == revision,
    ))
    if not result.rowcount:
        raise BizError("数据集已被更新，请重新载入后删除", code=409, http_status=409)
    db.commit()
    return ok()
