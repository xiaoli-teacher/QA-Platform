"""P7 单元测试接口：pytest 风格用例 CRUD + 同步执行 + 运行历史。

执行用同步路由 def（pytest_runner 内部是 subprocess 阻塞调用），
FastAPI 会把同步路由丢进线程池，不会阻塞事件循环。
结果落 unit_test_runs 表，便于回溯。
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.project import Project
from ...models.unit_test import UnitTestCase, UnitTestRun
from ...services.pytest_runner import run_pytest
from ..deps import get_admin_user, get_current_user

router = APIRouter(tags=["单元测试"])

DEFAULT_CODE = '''def test_example():
    """示例：断言 1+1=2。改成你自己的 pytest 用例。"""
    assert 1 + 1 == 2


def test_string():
    assert "hello".upper() == "HELLO"
'''


class CaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = ""
    description: str = ""


class RunIn(BaseModel):
    """试跑：可临时覆盖代码与超时，不改已保存用例。"""
    code: str | None = None
    timeout: int | None = Field(default=None, ge=1, le=120)


def _get_case_or_404(db: Session, case_id: int) -> UnitTestCase:
    c = db.get(UnitTestCase, case_id)
    if not c:
        raise BizError("单元测试用例不存在", code=404, http_status=404)
    return c


def _check_project(db: Session, project_id: int) -> None:
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)


def _save_run(db: Session, case_id: int, result: dict) -> dict:
    run = UnitTestRun(
        case_id=case_id,
        status=result["status"],
        passed=result["passed"], failed=result["failed"],
        errors=result["errors"], skipped=result["skipped"], total=result["total"],
        duration_ms=result["duration_ms"],
        output=result["output"],
    )
    # error 时把 message 也拼进 output，方便前端一处展示
    if result.get("message"):
        run.output = (result["message"] + "\n" + run.output).strip()
    db.add(run)
    db.commit()
    db.refresh(run)
    return run.to_dict(with_output=True)


# ---------- 用例 CRUD ----------
@router.get("/projects/{project_id}/unit-tests")
def list_cases(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _check_project(db, project_id)
    rows = (
        db.query(UnitTestCase)
        .filter(UnitTestCase.project_id == project_id)
        .order_by(UnitTestCase.id.desc())
        .all()
    )
    return ok([c.to_dict() for c in rows])


@router.post("/projects/{project_id}/unit-tests")
def create_case(project_id: int, payload: CaseIn, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    _check_project(db, project_id)
    c = UnitTestCase(
        project_id=project_id,
        name=payload.name.strip(),
        code=payload.code or DEFAULT_CODE,
        description=payload.description or "",
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return ok(c.to_dict(with_code=True), message="创建成功")


@router.get("/unit-tests/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return ok(_get_case_or_404(db, case_id).to_dict(with_code=True))


@router.put("/unit-tests/{case_id}")
def update_case(case_id: int, payload: CaseIn, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    c = _get_case_or_404(db, case_id)
    c.name = payload.name.strip()
    c.code = payload.code
    c.description = payload.description or ""
    db.commit()
    return ok(c.to_dict(with_code=True), message="保存成功")


@router.delete("/unit-tests/{case_id}")
def delete_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    c = _get_case_or_404(db, case_id)
    db.query(UnitTestRun).filter(UnitTestRun.case_id == case_id).delete()
    db.delete(c)
    db.commit()
    return ok(message="删除成功")


# ---------- 执行 ----------
@router.post("/unit-tests/{case_id}/run")
def run_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_admin_user)):
    """执行已保存的单元测试用例。"""
    c = _get_case_or_404(db, case_id)
    result = run_pytest(c.code)
    saved = _save_run(db, c.id, result)
    return ok({"result": result, "run": saved})


@router.post("/unit-tests/debug")
def debug_run(payload: RunIn, db: Session = Depends(get_db), _user=Depends(get_admin_user)):
    """试跑：直接执行传入代码，不建用例不落库。"""
    result = run_pytest(payload.code or "", timeout=payload.timeout or 30)
    return ok(result)


# ---------- 运行历史 ----------
@router.get("/unit-tests/{case_id}/runs")
def list_runs(case_id: int, limit: int = 20, db: Session = Depends(get_db),
              _user=Depends(get_current_user)):
    _get_case_or_404(db, case_id)
    rows = (
        db.query(UnitTestRun)
        .filter(UnitTestRun.case_id == case_id)
        .order_by(UnitTestRun.id.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return ok([r.to_dict() for r in rows])


@router.get("/unit-test-runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    run = db.get(UnitTestRun, run_id)
    if not run:
        raise BizError("运行记录不存在", code=404, http_status=404)
    return ok(run.to_dict(with_output=True))
