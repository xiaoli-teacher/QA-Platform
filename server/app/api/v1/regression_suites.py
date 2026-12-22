"""项目级回归套件。"""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.regression import RegressionSuite, ScheduleSuite
from ...services.batch_execution import batch_summary, dispatch_batch, get_suite, ordered_cases, stage_batch
from ..deps import get_current_user
from .projects import _get_project_or_404

router = APIRouter(prefix="/projects/{project_id}/regression-suites", tags=["回归套件"])


class SuiteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    case_ids: list[PositiveInt] = Field(min_length=1, max_length=200)

    @field_validator("case_ids")
    @classmethod
    def unique_cases(cls, ids):
        if len(set(ids)) != len(ids):
            raise ValueError("同一用例只能加入套件一次")
        return ids


def save_suite(db: Session, suite: RegressionSuite, payload: SuiteIn):
    ordered_cases(db, suite.project_id, payload.case_ids)
    suite.name = payload.name
    suite.case_ids = payload.case_ids
    db.add(suite)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError("同一项目内已存在同名套件", code=409, http_status=409)
    return ok(suite.to_dict())


@router.get("")
def list_suites(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    rows = db.scalars(select(RegressionSuite).where(RegressionSuite.project_id == project_id)
                      .order_by(RegressionSuite.id.desc()))
    return ok([suite.to_dict() for suite in rows])


@router.post("")
def create_suite(project_id: int, payload: SuiteIn, db: Session = Depends(get_db),
                 _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id, lock=True)
    return save_suite(db, RegressionSuite(project_id=project_id), payload)


@router.put("/{suite_id}")
def update_suite(project_id: int, suite_id: int, payload: SuiteIn, db: Session = Depends(get_db),
                 _user=Depends(get_current_user)):
    return save_suite(db, get_suite(db, project_id, suite_id, lock=True), payload)


@router.delete("/{suite_id}")
def delete_suite(project_id: int, suite_id: int, db: Session = Depends(get_db),
                 _user=Depends(get_current_user)):
    suite = get_suite(db, project_id, suite_id, lock=True)
    if db.scalar(select(ScheduleSuite.schedule_id).where(ScheduleSuite.suite_id == suite_id).limit(1)) is not None:
        raise BizError("定时计划正在使用此套件，请先调整计划的执行范围", code=409, http_status=409)
    db.delete(suite)
    db.commit()
    return ok()


@router.post("/{suite_id}/run")
def run_suite(project_id: int, suite_id: int, environment_id: int | None = Query(None, ge=1),
              trigger: Literal["manual", "ci"] = "manual",
              db: Session = Depends(get_db), _user=Depends(get_current_user)):
    suite = get_suite(db, project_id, suite_id, lock=True)
    run = stage_batch(db, project_id, suite.name, trigger=trigger, suite_id=suite.id, environment_id=environment_id)
    db.commit()
    dispatch_batch(db, run)
    return ok(batch_summary(db, run), message="回归套件已提交")
