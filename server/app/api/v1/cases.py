"""接口用例与执行接口。"""
from copy import deepcopy

from fastapi import APIRouter, Depends, Query
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.case import ApiCase
from ...models.project import Project
from ...models.run_record import RunRecord
from ...schemas.case import CaseEnabledBatch, CaseIn, CaseUpdate, DataDrivenIn, DataDrivenSelectionIn, DebugRunIn
from ...services.data_driven import build_data_cases, case_fingerprint, remaining_variables
from ...services.environments import describe_target, get_environment, load_variables
from ...services.executor import execute_case
from ..deps import get_current_user
from .projects import _get_project_or_404

router = APIRouter(tags=["接口用例"])


def _get_case_or_404(db: Session, case_id: int) -> ApiCase:
    c = db.get(ApiCase, case_id)
    if not c or c.archived:
        raise BizError("用例不存在", code=404, http_status=404)
    return c


# ---------- 用例 CRUD ----------
@router.get("/projects/{project_id}/cases")
def list_cases(project_id: int, keyword: str = "", db: Session = Depends(get_db),
               page: int | None = Query(None, ge=1), page_size: int = Query(30, ge=1, le=100),
               enabled: bool | None = None, summary: bool = False,
               _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    filters = [ApiCase.project_id == project_id, ApiCase.archived.is_(False)]
    keyword = keyword.strip()
    if keyword:
        filters.append(or_(ApiCase.name.contains(keyword, autoescape=True), ApiCase.url.contains(keyword, autoescape=True)))
    if enabled is not None:
        filters.append(ApiCase.enabled.is_(enabled))
    if page is None and not summary:
        cases = db.scalars(select(ApiCase).where(*filters).order_by(ApiCase.sort, ApiCase.id.desc())).all()
        return ok([c.to_dict() for c in cases])
    query = select(ApiCase.id, ApiCase.project_id, ApiCase.name, ApiCase.method,
                   ApiCase.url, ApiCase.enabled, ApiCase.sort).where(*filters).order_by(ApiCase.sort, ApiCase.id.desc())
    if page is None:
        return ok([dict(row) for row in db.execute(query).mappings()])
    total = db.scalar(select(func.count()).select_from(ApiCase).where(*filters))
    items = db.execute(query.offset((page - 1) * page_size).limit(page_size)).mappings()
    return ok({"total": total, "page": page, "page_size": page_size, "items": [dict(row) for row in items]})


@router.post("/projects/{project_id}/cases")
def create_case(project_id: int, payload: CaseIn, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    c = ApiCase(project_id=project_id, **payload.model_dump())
    db.add(c)
    db.commit()
    return ok(c.to_dict(), message="创建成功")


def _existing_data_cases(db: Session, project_id: int, names: list[str], *, lock=False) -> set[str]:
    query = select(ApiCase).where(ApiCase.project_id == project_id, ApiCase.archived.is_(False), ApiCase.name.in_(names))
    if lock:
        query = query.with_for_update()
    signatures = set()
    for case in db.scalars(query):
        try:
            signatures.add(case_fingerprint(CaseIn.model_validate(case.to_dict())))
        except (ValidationError, ValueError):
            # Historical cases with invalid request data can still be edited through the existing UI.
            continue
    return signatures


@router.post("/projects/{project_id}/case-imports/data-driven/preview")
def preview_data_cases(project_id: int, payload: DataDrivenIn, db: Session = Depends(get_db),
                       _user=Depends(get_current_user)):
    _get_project_or_404(db, project_id)
    drafts = build_data_cases(payload)
    existing = _existing_data_cases(db, project_id, [case.name for case in drafts])
    return ok({"cases": [
        {"index": index, "case": case.model_dump(), "exists": case_fingerprint(case) in existing,
         "remaining_variables": remaining_variables(case)}
        for index, case in enumerate(drafts)
    ]})


@router.post("/projects/{project_id}/case-imports/data-driven")
def import_data_cases(project_id: int, payload: DataDrivenSelectionIn, db: Session = Depends(get_db),
                      _user=Depends(get_current_user)):
    drafts = build_data_cases(payload)
    selected = set(payload.selected)
    if max(selected) >= len(drafts):
        raise BizError("所选数据行已变化，请重新预览", code=422, http_status=422)
    _get_project_or_404(db, project_id, lock=True)
    existing = _existing_data_cases(db, project_id, [case.name for case in drafts], lock=True)
    created = []
    for index in sorted(selected):
        case = drafts[index]
        signature = case_fingerprint(case)
        if signature not in existing:
            created.append(ApiCase(project_id=project_id, **case.model_dump()))
            existing.add(signature)
    db.add_all(created)
    db.commit()
    return ok({"created": len(created), "skipped_existing": len(selected) - len(created)})


def _set_cases_enabled(db: Session, project_id: int, enabled: bool,
                       case_ids: set[int] | None = None) -> int:
    _get_project_or_404(db, project_id)

    cases = db.query(ApiCase).filter(ApiCase.project_id == project_id, ApiCase.archived.is_(False))
    if case_ids is not None:
        cases = cases.filter(ApiCase.id.in_(case_ids))
        found = cases.with_entities(ApiCase.id).order_by(ApiCase.id).with_for_update().all()
        if len(found) != len(case_ids):
            raise BizError("有选中的用例已删除或不在当前项目，请刷新后重试", code=409, http_status=409)

    changed = cases.filter(ApiCase.enabled.is_(not enabled)).update(
        {ApiCase.enabled: enabled}, synchronize_session=False,
    )
    db.commit()
    return changed


@router.patch("/projects/{project_id}/cases/enabled")
def set_selected_cases_enabled(project_id: int, payload: CaseEnabledBatch,
                               db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """批量更新指定用例的启用状态。"""
    case_ids = set(payload.case_ids)
    changed = _set_cases_enabled(db, project_id, payload.enabled, case_ids)
    return ok({"changed": changed, "unchanged": len(case_ids) - changed})


@router.post("/projects/{project_id}/cases/bulk-enable")
def bulk_enable_cases(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """启用本项目全部停用用例。"""
    count = _set_cases_enabled(db, project_id, True)
    return ok({"enabled": count}, message=f"已启用 {count} 条草稿用例")


@router.post("/projects/{project_id}/cases/bulk-disable")
def bulk_disable_cases(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """停用本项目全部启用用例。"""
    count = _set_cases_enabled(db, project_id, False)
    return ok({"disabled": count}, message=f"已停用 {count} 条用例")


@router.get("/cases/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return ok(_get_case_or_404(db, case_id).to_dict())


@router.post("/cases/{case_id}/duplicate")
def duplicate_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    original = _get_case_or_404(db, case_id)
    _get_project_or_404(db, original.project_id)
    data = deepcopy({field: getattr(original, field) for field in CaseIn.model_fields})
    suffix = " · 副本"
    data["name"] = original.name[:128 - len(suffix)] + suffix
    data["enabled"] = False
    copied = ApiCase(project_id=original.project_id, **data)
    db.add(copied)
    db.commit()
    return ok(copied.to_dict(), message="已复制为停用草稿")


@router.put("/cases/{case_id}")
def update_case(case_id: int, payload: CaseUpdate, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    c = _get_case_or_404(db, case_id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    db.commit()
    return ok(c.to_dict(), message="保存成功")


@router.delete("/cases/{case_id}")
def delete_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    c = _get_case_or_404(db, case_id)
    c.archived = True
    c.enabled = False
    db.commit()
    return ok(message="删除成功")


# ---------- 执行 ----------
def _run_and_save(db: Session, case: ApiCase, target: dict,
                  variables: dict | None = None) -> dict:
    result = execute_case(
        case.to_dict(), base_url=target["base_url"], variables=variables, relative_only=target["id"] is not None,
    )
    # 提取的变量随记录落库，方便历史回放
    result["response"]["extracted"] = result.get("extracted") or {}
    result["response"]["environment"] = target
    record = RunRecord(
        case_id=case.id,
        project_id=case.project_id,
        case_name=case.name,
        status=result["status"],
        status_code=result["status_code"],
        duration_ms=result["duration_ms"],
        request_snapshot=result["request"],
        response_snapshot={**result["response"], "error_kind": result.get("error_kind")},
        assertion_results=result["assertions"],
        error_message=result["error_message"],
    )
    db.add(record)
    db.commit()
    result["record_id"] = record.id
    result["case_name"] = case.name
    return result


@router.post("/cases/{case_id}/run")
def run_case(case_id: int, environment_id: int | None = Query(None, ge=1),
             db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """执行单条用例并落执行记录（自动注入环境变量）。"""
    c = _get_case_or_404(db, case_id)
    project = db.get(Project, c.project_id)
    env = get_environment(db, c.project_id, environment_id) if environment_id is not None else None
    return ok(_run_and_save(db, c, describe_target(project, env), variables=load_variables(db, c.project_id, env)))


@router.post("/cases/debug")
def debug_run(payload: DebugRunIn, environment_id: int | None = Query(None, ge=1), db: Session = Depends(get_db),
              _user=Depends(get_current_user)):
    """直接试跑请求草稿，不保存用例或执行记录。"""
    project = db.get(Project, payload.project_id) if payload.project_id is not None else None
    if payload.project_id is not None and project is None:
        raise BizError("项目不存在", code=404, http_status=404)
    env = get_environment(db, payload.project_id, environment_id) if environment_id is not None else None
    target = describe_target(project, env)
    result = execute_case(
        payload.model_dump(), base_url=target["base_url"], variables=load_variables(db, payload.project_id, env),
        relative_only=env is not None,
    )
    result["response"]["environment"] = target
    return ok(result)


@router.post("/projects/{project_id}/cases/run-all")
def run_all(project_id: int, environment_id: int | None = Query(None, ge=1),
            db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """批量执行项目下所有启用用例：环境变量 + 前序用例提取的变量按序传递。"""
    project = _get_project_or_404(db, project_id)
    cases = (
        db.query(ApiCase)
        .filter(ApiCase.project_id == project_id, ApiCase.enabled.is_(True), ApiCase.archived.is_(False))
        .order_by(ApiCase.sort, ApiCase.id)
        .all()
    )
    if not cases:
        raise BizError("该项目没有启用中的用例")

    from ...services.executor import summarize

    env = get_environment(db, project_id, environment_id) if environment_id is not None else None
    target = describe_target(project, env)
    variables = load_variables(db, project_id, env)
    results = []
    for c in cases:
        result = _run_and_save(db, c, target, variables=variables)
        # 用例 sort/id 顺序即链路顺序：提取的变量供后续用例使用
        variables.update(result.get("extracted") or {})
        result["variables_after"] = dict(variables)  # 便于前端排查链路
        results.append(result)
    return ok({"summary": summarize(results), "results": results})


# ---------- 执行记录 ----------
@router.get("/projects/{project_id}/records")
def list_records(project_id: int, page: int = Query(1, ge=1), page_size: int = Query(15, ge=1),
                 status: str = "", case_id: int | None = Query(None, ge=1), db: Session = Depends(get_db),
                 _user=Depends(get_current_user)):
    q = db.query(RunRecord).filter(RunRecord.project_id == project_id)
    if case_id is not None:
        q = q.filter(RunRecord.case_id == case_id)
    if status.strip():
        q = q.filter(RunRecord.status == status.strip())
    limit = min(page_size, 100)
    total = q.count()
    items = (
        q.order_by(RunRecord.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return ok({"total": total, "items": [r.to_dict() for r in items]})


@router.get("/records/{record_id}")
def get_record(record_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    r = db.get(RunRecord, record_id)
    if not r:
        raise BizError("记录不存在", code=404, http_status=404)
    return ok(r.to_dict(with_snapshot=True))
