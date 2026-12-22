"""环境变量接口。

GET /env-vars?project_id=1 返回「全局 + 该项目私有」两部分的合并视图。
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.env_var import EnvVar
from ...models.project import Project
from ...schemas.env_var import EnvVarIn, EnvVarUpdate
from ..deps import get_current_user

router = APIRouter(prefix="/env-vars", tags=["环境变量"])


def _get_or_404(db: Session, var_id: int) -> EnvVar:
    v = db.get(EnvVar, var_id)
    if not v:
        raise BizError("变量不存在", code=404, http_status=404)
    return v


@router.get("")
def list_vars(project_id: int = 0, db: Session = Depends(get_db),
              _user=Depends(get_current_user)):
    if project_id and not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    rows = (
        db.query(EnvVar)
        .filter(EnvVar.project_id.in_((0, project_id)))
        .order_by(EnvVar.project_id, EnvVar.name)
        .all()
    )
    return ok([r.to_dict() for r in rows])


@router.post("")
def create_var(payload: EnvVarIn, db: Session = Depends(get_db),
               _user=Depends(get_current_user)):
    if payload.project_id and not db.get(Project, payload.project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    exists = db.query(EnvVar).filter(
        EnvVar.project_id == payload.project_id, EnvVar.name == payload.name
    ).first()
    if exists:
        raise BizError(f"该作用域下变量 {payload.name} 已存在")
    v = EnvVar(**payload.model_dump())
    db.add(v)
    db.commit()
    return ok(v.to_dict(), message="创建成功")


@router.put("/{var_id}")
def update_var(var_id: int, payload: EnvVarUpdate, db: Session = Depends(get_db),
               _user=Depends(get_current_user)):
    v = _get_or_404(db, var_id)
    data = payload.model_dump(exclude_unset=True)
    new_pid = data.get("project_id", v.project_id)
    new_name = data.get("name", v.name)
    if new_pid and not db.get(Project, new_pid):
        raise BizError("项目不存在", code=404, http_status=404)
    dup = db.query(EnvVar).filter(
        EnvVar.project_id == new_pid, EnvVar.name == new_name, EnvVar.id != var_id
    ).first()
    if dup:
        raise BizError(f"该作用域下变量 {new_name} 已存在")
    for k, val in data.items():
        setattr(v, k, val)
    db.commit()
    return ok(v.to_dict(), message="更新成功")


@router.delete("/{var_id}")
def delete_var(var_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    v = _get_or_404(db, var_id)
    db.delete(v)
    db.commit()
    return ok(message="删除成功")
