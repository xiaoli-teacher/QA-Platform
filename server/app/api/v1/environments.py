"""维护项目级执行环境。"""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.environment import ProjectEnvironment, ScheduleEnvironment
from ...services.environments import get_environment
from ..deps import get_current_user
from .projects import _get_project_or_404

router = APIRouter(prefix="/projects/{project_id}/environments", tags=["执行环境"])


class EnvironmentIn(BaseModel):
    name: str = Field(max_length=80)
    base_url: str = Field(max_length=255)
    variables: dict[str, str] = Field(default_factory=dict, max_length=100)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        if not value.strip():
            raise ValueError("请输入环境名称")
        return value.strip()

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value):
        value = value.strip()
        url = urlsplit(value)
        if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
                or any(mark in value for mark in ("?", "#", "\\"))
                or any(c.isspace() or ord(c) < 32 for c in value)):
            raise ValueError("Base URL 必须为 HTTP(S) 地址，可包含路径")
        if url.port is not None and url.port < 1:
            raise ValueError("端口必须在 1 到 65535 之间")
        return value.rstrip("/")

    @field_validator("variables")
    @classmethod
    def validate_variables(cls, values):
        for key, value in values.items():
            if not key or key != key.strip() or len(key) > 64 or any(c in key for c in "{}"):
                raise ValueError("变量名须为 1 到 64 个字符，首尾不含空白且不含花括号")
            if len(value) > 10000:
                raise ValueError("单个变量值不能超过 10000 字符")
        return values


def save_environment(db, env):
    db.add(env)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError("项目内已存在同名环境", code=409, http_status=409)
    return ok(env.describe())


@router.get("")
def list_environments(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    rows = db.scalars(select(ProjectEnvironment).where(ProjectEnvironment.project_id == project_id)
                      .order_by(ProjectEnvironment.id))
    return ok([env.describe() for env in rows])


@router.get("/{environment_id}")
def environment_detail(project_id: int, environment_id: int, db: Session = Depends(get_db),
                       _user=Depends(get_current_user)):
    env = get_environment(db, project_id, environment_id)
    return ok({**env.describe(), "variables": env.variables})


@router.post("")
def create_environment(project_id: int, payload: EnvironmentIn, db: Session = Depends(get_db),
                       _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id, lock=True)
    return save_environment(db, ProjectEnvironment(project_id=project_id, **payload.model_dump()))


@router.put("/{environment_id}")
def update_environment(project_id: int, environment_id: int, payload: EnvironmentIn,
                       db: Session = Depends(get_db), _user=Depends(get_current_user)):
    env = get_environment(db, project_id, environment_id, lock=True)
    data = payload.model_dump()
    if any(getattr(env, key) != value for key, value in data.items()):
        for key, value in data.items():
            setattr(env, key, value)
        env.revision += 1
    return save_environment(db, env)


@router.delete("/{environment_id}")
def delete_environment(project_id: int, environment_id: int, db: Session = Depends(get_db),
                       _user=Depends(get_current_user)):
    env = get_environment(db, project_id, environment_id, lock=True)
    binding = db.scalar(select(ScheduleEnvironment.schedule_id)
                        .where(ScheduleEnvironment.environment_id == env.id).limit(1))
    if binding is not None:
        raise BizError("请先解除定时计划对该环境的引用", code=409, http_status=409)
    db.delete(env)
    db.commit()
    return ok()
