"""测试脚本接口：CRUD + 执行 + 历史记录。

执行是同步的（脚本一般几秒内完成），带超时保护；
需要更重的执行场景后续接 Celery（P7 分布式执行节点）。
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.config import settings
from ...core.response import ok
from ...db.base import get_db
from ...models.project import Project
from ...models.script import Script, ScriptRun
from ...services.script_runner import PlatformAPI, run_script, safe_json
from ...services.environments import load_variables
from ..deps import get_admin_user, get_current_user

router = APIRouter(tags=["测试脚本"])

DEFAULT_TEMPLATE = '''# 平台能力（platform 对象）：
#   platform.http(url, method="GET", headers={}, params={}, json={})  -> {status_code, json, text}
#   platform.var("变量名")          读取全局/项目环境变量（等价于用例里的 {{变量名}}）
#   platform.log(...)               打印（自动带 [platform] 前缀）
#   RESULT = ...                    把要展示的结果赋给 RESULT（任意可序列化对象）
#
# 脚本自己的 print 也会进输出面板；抛异常 = 执行失败。

resp = platform.http(
    "http://127.0.0.1:8901/login",
    method="POST",
    json={"username": "tester", "password": "pass123"},
)
platform.log("登录状态码:", resp["status_code"])
assert resp["status_code"] == 200, "登录失败"

# 登录 token 存入 RESULT，供人工查看或后续步骤参考
RESULT = {"token": resp["json"]["token"], "user": resp["json"]["user"]}
'''


class ScriptIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    code: str = ""


class RunIn(BaseModel):
    code: str = ""  # 传了就用这个跑（先存后跑），否则跑已保存的
    timeout: int = Field(default=30, ge=1, le=120)


def _get_script_or_404(db: Session, script_id: int) -> Script:
    s = db.get(Script, script_id)
    if not s:
        raise BizError("脚本不存在", code=404, http_status=404)
    return s


def _load_vars(db: Session, project_id: int) -> dict:
    """全局 + 项目级变量合并，项目级覆盖全局（与用例执行同一套体系）。"""
    return load_variables(db, project_id)


@router.get("/projects/{project_id}/scripts")
def list_scripts(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    rows = (
        db.query(Script)
        .filter(Script.project_id == project_id)
        .order_by(Script.updated_at.desc(), Script.id.desc())
        .all()
    )
    return ok([s.to_dict() for s in rows])


@router.post("/projects/{project_id}/scripts")
def create_script(project_id: int, payload: ScriptIn, db: Session = Depends(get_db),
                  _user=Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)
    s = Script(
        project_id=project_id,
        name=payload.name.strip(),
        description=payload.description,
        code=payload.code or DEFAULT_TEMPLATE,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return ok(s.to_dict(with_code=True), message="创建成功")


@router.get("/scripts/{script_id}")
def get_script(script_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return ok(_get_script_or_404(db, script_id).to_dict(with_code=True))


@router.put("/scripts/{script_id}")
def update_script(script_id: int, payload: ScriptIn, db: Session = Depends(get_db),
                  _user=Depends(get_current_user)):
    s = _get_script_or_404(db, script_id)
    s.name = payload.name.strip()
    s.description = payload.description
    s.code = payload.code
    db.commit()
    return ok(s.to_dict(with_code=True), message="保存成功")


@router.delete("/scripts/{script_id}")
def delete_script(script_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    s = _get_script_or_404(db, script_id)
    db.query(ScriptRun).filter(ScriptRun.script_id == script_id).delete()
    db.delete(s)
    db.commit()
    return ok(None, message="已删除")


@router.post("/scripts/{script_id}/run")
def run_script_api(script_id: int, payload: RunIn | None = None, db: Session = Depends(get_db),
                   _user=Depends(get_admin_user)):
    """同步执行脚本（超时保护），结果落 script_runs 历史表。"""
    s = _get_script_or_404(db, script_id)
    code = (payload.code if payload and payload.code.strip() else s.code) or ""
    timeout = payload.timeout if payload else 30

    platform = PlatformAPI(_load_vars(db, s.project_id),
                           settings.ALLOWED_TEST_TARGETS if settings.ENV == "prod" else None)
    result = run_script(code, platform, timeout=timeout)

    run = ScriptRun(
        script_id=s.id,
        status=result["status"],
        output=result["output"][:50000],
        result=safe_json(result["result"]),
        error=result["error"][:5000],
        duration_ms=result["duration_ms"],
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return ok({
        "run_id": run.id,
        "created_at": run.to_dict()["created_at"],
        **result,
        "result": run.result,
    })


@router.get("/scripts/{script_id}/runs")
def list_script_runs(script_id: int, limit: int = 20, db: Session = Depends(get_db),
                     _user=Depends(get_current_user)):
    _get_script_or_404(db, script_id)
    rows = (
        db.query(ScriptRun)
        .filter(ScriptRun.script_id == script_id)
        .order_by(ScriptRun.id.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return ok([r.to_dict() for r in rows])
