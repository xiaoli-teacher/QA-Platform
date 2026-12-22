"""Apply project ownership to every ORM query in an authenticated request."""
from sqlalchemy import event, select
from sqlalchemy.orm import with_loader_criteria

from .. import models as M
from ..core.exceptions import BizError
from ..db.base import Base


LINKS = {
    M.ScriptRun: (M.Script, "script_id"), M.ProtocolRun: (M.ProtocolCase, "case_id"),
    M.UnitTestRun: (M.UnitTestCase, "case_id"), M.DocGenerationContext: (M.DocImport, "import_id"),
    M.BatchExecution: (M.BatchRun, "batch_id"), M.BatchCaseSnapshot: (M.BatchRun, "batch_id"),
    M.BatchStep: (M.BatchRun, "batch_id"), M.BatchReplay: (M.BatchRun, "batch_id"),
    M.BatchTarget: (M.BatchRun, "batch_id"), M.ScheduleSuite: (M.TaskSchedule, "schedule_id"),
    M.ScheduleEnvironment: (M.TaskSchedule, "schedule_id"),
}


def restrict_session(db, user):
    if user.is_admin or db.info.get("access_user") == user.id:
        return
    db.info["access_user"] = user.id
    projects = select(M.Project.id).where(M.Project.owner_id == user.id)
    options = [with_loader_criteria(M.Project, M.Project.owner_id == user.id, include_aliases=True)]
    for mapper in Base.registry.mappers:
        model = mapper.class_
        if hasattr(model, "project_id"):
            options.append(with_loader_criteria(model, lambda cls: cls.project_id.in_(projects), include_aliases=True))
    for model, (parent, key) in LINKS.items():
        options.append(with_loader_criteria(model, getattr(model, key).in_(
            select(parent.id).where(parent.project_id.in_(projects))), include_aliases=True))

    @event.listens_for(db, "do_orm_execute")
    def scope(statement):
        if not statement.is_column_load and not statement.is_relationship_load:
            statement.statement = statement.statement.options(*options)

    @event.listens_for(db, "before_flush")
    def check_writes(session, *_):
        owned = set(session.scalars(projects))
        for item in session.new | session.dirty | session.deleted:
            if isinstance(item, M.Project):
                allowed = item.owner_id == user.id
            elif hasattr(item, "project_id"):
                allowed = item.project_id in owned
            elif type(item) in LINKS:
                parent, key = LINKS[type(item)]
                allowed = session.get(parent, getattr(item, key)) is not None
            else:
                continue
            if not allowed:
                raise BizError("无权访问其他用户的项目或全局配置", code=403, http_status=403)
