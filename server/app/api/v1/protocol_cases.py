"""协议测试接口：用例 CRUD + 同步执行 + 运行历史。

执行是同步的（带超时保护），结果落 protocol_runs 表；
游戏 / 网络协议的方向：TCP、UDP、WebSocket、自定义二进制（hex 报文）。
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...core.exceptions import BizError
from ...core.config import settings
from ...core.response import ok
from ...db.base import get_db
from ...models.project import Project
from ...models.protocol import ProtocolCase, ProtocolRun
from ...services.protocol_runner import run_protocol
from ...services.target_policy import check_target
from ..deps import get_current_user

router = APIRouter(tags=["协议测试"])

PROTOCOLS = ("TCP", "UDP", "WS")
PAYLOAD_TYPES = ("text", "hex")
ASSERT_TYPES = ("contains", "equals", "regex", "hex_contains", "none")


class CaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    protocol: str = "TCP"
    host: str = "127.0.0.1"
    port: int = Field(default=0, ge=0, le=65535)
    path: str = ""
    payload: str = ""
    payload_type: str = "text"
    assert_type: str = "contains"
    expected: str = ""
    timeout: int = Field(default=5, ge=1, le=60)
    enabled: bool = True
    description: str = ""

    def normalized(self) -> dict:
        d = self.model_dump()
        d["name"] = d["name"].strip()
        d["protocol"] = d["protocol"].upper() if d["protocol"].upper() in PROTOCOLS else "TCP"
        d["payload_type"] = d["payload_type"] if d["payload_type"] in PAYLOAD_TYPES else "text"
        d["assert_type"] = d["assert_type"] if d["assert_type"] in ASSERT_TYPES else "contains"
        return d


class RunIn(BaseModel):
    """可临时覆盖参数试跑，不改已保存用例。"""
    payload: str | None = None
    expected: str | None = None
    timeout: int | None = Field(default=None, ge=1, le=60)


def _get_case_or_404(db: Session, case_id: int) -> ProtocolCase:
    c = db.get(ProtocolCase, case_id)
    if not c:
        raise BizError("协议用例不存在", code=404, http_status=404)
    return c


def _check_project(db: Session, project_id: int):
    if not db.get(Project, project_id):
        raise BizError("项目不存在", code=404, http_status=404)


def _apply(case: ProtocolCase, d: dict) -> None:
    for field in ("name", "protocol", "host", "port", "path", "payload", "payload_type",
                  "assert_type", "expected", "timeout", "enabled", "description"):
        setattr(case, field, d[field])


@router.get("/projects/{project_id}/protocol-cases")
def list_cases(project_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    _check_project(db, project_id)
    rows = (
        db.query(ProtocolCase)
        .filter(ProtocolCase.project_id == project_id)
        .order_by(ProtocolCase.updated_at.desc(), ProtocolCase.id.desc())
        .all()
    )
    return ok([c.to_dict() for c in rows])


@router.post("/projects/{project_id}/protocol-cases")
def create_case(project_id: int, payload: CaseIn, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    _check_project(db, project_id)
    c = ProtocolCase(project_id=project_id, **payload.normalized())
    db.add(c)
    db.commit()
    db.refresh(c)
    return ok(c.to_dict(with_payload=True), message="创建成功")


@router.get("/protocol-cases/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return ok(_get_case_or_404(db, case_id).to_dict(with_payload=True))


@router.put("/protocol-cases/{case_id}")
def update_case(case_id: int, payload: CaseIn, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    c = _get_case_or_404(db, case_id)
    _apply(c, payload.normalized())
    db.commit()
    return ok(c.to_dict(with_payload=True), message="保存成功")


@router.delete("/protocol-cases/{case_id}")
def delete_case(case_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    c = _get_case_or_404(db, case_id)
    db.query(ProtocolRun).filter(ProtocolRun.case_id == case_id).delete()
    db.delete(c)
    db.commit()
    return ok(None, message="已删除")


@router.post("/protocol-cases/{case_id}/run")
def run_case(case_id: int, payload: RunIn | None = None, db: Session = Depends(get_db),
             _user=Depends(get_current_user)):
    """同步执行协议用例（超时保护），结果落 protocol_runs 历史表。"""
    c = _get_case_or_404(db, case_id)
    cfg = c.to_dict(with_payload=True)
    if payload:
        if payload.payload is not None:
            cfg["payload"] = payload.payload
        if payload.expected is not None:
            cfg["expected"] = payload.expected
        if payload.timeout is not None:
            cfg["timeout"] = payload.timeout

    if settings.ENV == "prod":
        scheme = {"TCP": "tcp", "UDP": "udp", "WS": "ws"}[cfg["protocol"]]
        try:
            check_target(f"{scheme}://{cfg['host']}:{cfg['port']}", settings.ALLOWED_TEST_TARGETS)
        except ValueError as exc:
            raise BizError(str(exc), code=422, http_status=422) from exc
    result = run_protocol(cfg, timeout=cfg["timeout"])

    run = ProtocolRun(
        case_id=c.id,
        status=result["status"],
        sent=result["sent"][:20000],
        received=result["received"][:20000],
        assert_msg=result["assert_msg"][:2000],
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
    })


@router.get("/protocol-cases/{case_id}/runs")
def list_runs(case_id: int, limit: int = 20, db: Session = Depends(get_db),
              _user=Depends(get_current_user)):
    _get_case_or_404(db, case_id)
    rows = (
        db.query(ProtocolRun)
        .filter(ProtocolRun.case_id == case_id)
        .order_by(ProtocolRun.id.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return ok([r.to_dict() for r in rows])
