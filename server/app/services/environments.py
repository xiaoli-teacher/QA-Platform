"""为接口用例解析执行地址和环境变量。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.exceptions import BizError
from ..models.env_var import EnvVar
from ..models.environment import BatchTarget, ProjectEnvironment, ScheduleEnvironment
from ..models.project import Project
from ..models.user import User


def get_environment(db: Session, project_id: int | None, environment_id: int, *, lock: bool = False):
    env = db.get(ProjectEnvironment, environment_id, with_for_update=lock)
    if env is None or env.project_id != project_id:
        raise BizError("当前项目中找不到该执行环境", code=404, http_status=404)
    return env


def load_variables(db: Session, project_id: int | None, env: ProjectEnvironment | None = None):
    project = db.get(Project, project_id) if project_id else None
    owner = db.get(User, project.owner_id) if project and project.owner_id else None
    scopes = [project_id] if project_id else []
    if (not project or not project.owner_id or (owner and owner.is_admin)) and not db.info.get("access_user"):
        scopes.insert(0, 0)
    rows = db.scalars(select(EnvVar).where(EnvVar.project_id.in_(scopes)).order_by(EnvVar.project_id))
    variables = {row.name: row.value or "" for row in rows}
    if env:
        variables.update(env.variables)
    return variables


def describe_target(project: Project | None, env: ProjectEnvironment | None = None):
    if env:
        return env.describe()
    return {"id": None, "name": "项目默认", "base_url": (project.base_url or "") if project else "", "revision": None}


def check_project_owner(db: Session, project: Project):
    if project.owner_id:
        owner = db.get(User, project.owner_id, populate_existing=True)
        if not owner or not owner.is_active or owner.approval_status != "approved":
            raise BizError("项目所有者账号当前不可用，已停止执行", code=403, http_status=403)


def resolve_batch_target(db: Session, project: Project, batch_id: int):
    check_project_owner(db, project)
    saved = db.get(BatchTarget, batch_id)
    if saved is None:
        return describe_target(project), None
    env = None
    if saved.environment_id is not None:
        env = get_environment(db, project.id, saved.environment_id)
        if env.revision != saved.revision:
            raise BizError("排队期间执行环境已修改，请按新配置重新提交批次")
    return saved.describe(), env


def schedule_environment_id(db: Session, schedule_id: int) -> int | None:
    binding = db.get(ScheduleEnvironment, schedule_id)
    return binding.environment_id if binding else None
