"""策划案/开发文档导入：上传解析 -> LLM 生成测试点 -> 勾选转用例草稿。

LLM 未配置时给出明确指引；生成结果存 doc_imports 表，人工确认后才转用例
（enabled=False 草稿，用户在「接口用例」页核对后启用）。
"""
import asyncio
import json

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...core.config import settings
from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.case import ApiCase
from ...models.doc_import import DocImport
from ...models.project import Project
from ...models.knowledge import DocGenerationContext
from ...services.qa_context import qa_context
from ...services.case_files import point_case
from pydantic import ValidationError
from ...services.doc_parser import MAX_CHARS, parse_upload
from ...services.llm import achat, extract_json, llm_configured, probe as llm_probe
from ..deps import get_current_user

router = APIRouter(tags=["策划案导入"])

MAX_POINTS = settings.LLM_MAX_POINTS

PROMPT_TEMPLATE = """你是资深测试工程师。阅读下面的需求/策划文档，设计测试点。

要求：
1. 只输出一个 JSON 对象，形如 {"points": [...]}，不要输出任何解释文字
2. 每个 point 的字段：
   - module: 所属模块（字符串）
   - title: 测试点标题（字符串，动词开头、一句话说清验证什么）
   - precondition: 前置条件（字符串）
   - steps: 操作步骤（字符串数组）
   - expected: 预期结果（字符串，具体可判定）
   - priority: 优先级，只能是 "P0" / "P1" / "P2"
   - api: 仅当这是接口类测试点且能从文档判断出接口信息时给出
     {"method": "GET/POST/...", "url": "相对路径", "headers": {}, "params": {},
      "body": JSON对象或null, "expected_status": 该次请求明确预期的HTTP整数状态码,
      "assertions": [{"type":"status_code","op":"eq","value":预期状态码}]}，否则省略 api
3. 覆盖正常流程、边界值、异常场景；总共不超过 {max_points} 条，按 P0 -> P2 排序
4. 文档里如果明确写了接口定义（路径/参数/返回），优先产出带 api 字段的接口测试点
5. api 必须保留文档明确要求的 CSRF/认证请求头；凭证、资源ID、版本用 {{变量名}}，不猜造真实值。
6. 负向场景按文档设置 401/403/409/422 等预期，不统一写 200；缺少依据时不猜状态码。
7. 一条 api 只描述一次请求。多次请求、等待过期、双会话验证应拆分或保留为人工测试点；边界请求必须实际提供边界数据，不能用“超长正文”等短字符串代替。

文档内容：
<<<
{content}
>>>
"""


class ConvertIn(BaseModel):
    indices: list[int] = Field(min_length=1)
    enable: bool = False  # 转换后直接启用（默认仍是草稿，人工核对再开）


class PointsIn(BaseModel):
    """人工编辑后的测试点列表（整体覆盖保存）：标题/备注/完成状态等。"""
    points: list[dict] = Field(max_length=max(40, MAX_POINTS))


class TextIn(BaseModel):
    text: str = Field(min_length=1)


@router.get("/doc-imports/llm-status")
def llm_status(_user=Depends(get_current_user)):
    """前端展示 LLM 是否已配置及当前关键参数。"""
    return ok({
        "configured": llm_configured(),
        "model": settings.LLM_MODEL or "",
        "timeout": settings.LLM_TIMEOUT,
        "max_chars": settings.LLM_MAX_CHARS,
        "max_points": settings.LLM_MAX_POINTS,
        "thinking_off": settings.LLM_THINKING_OFF,
    })


@router.post("/doc-imports/llm-probe")
async def llm_probe_api(_user=Depends(get_current_user)):
    """连通性自检：发一条极短请求，返回耗时与回复预览，用于排查配置是否正常。"""
    return ok(await asyncio.to_thread(llm_probe))


def _check_project(db: Session, project_id: int) -> Project:
    p = db.get(Project, project_id)
    if not p:
        raise BizError("项目不存在", code=404, http_status=404)
    return p


def _normalize_points(data) -> list[dict]:
    """LLM 输出的容错整理：接受 {"points": [...]} 或裸数组，字段缺失给默认值。"""
    if isinstance(data, dict):
        points = data.get("points") or data.get("test_points") or []
    elif isinstance(data, list):
        points = data
    else:
        raise BizError("LLM 返回结构不符合预期，请重试", code=3, http_status=502)

    clean = []
    for p in points[:MAX_POINTS]:
        if not isinstance(p, dict) or not (p.get("title") or "").strip():
            continue
        api = p.get("api") if isinstance(p.get("api"), dict) else None
        clean.append({
            "module": str(p.get("module") or "未分组")[:64],
            "title": str(p.get("title")).strip()[:128],
            "precondition": str(p.get("precondition") or "-")[:500],
            "steps": [str(s) for s in (p.get("steps") or []) if str(s).strip()][:20],
            "expected": str(p.get("expected") or "-")[:500],
            "priority": p.get("priority") if p.get("priority") in ("P0", "P1", "P2") else "P1",
            "api": {key: api[key] for key in ("method", "url", "body", "body_type", "headers", "params",
                                               "assertions", "expected_status", "timeout_s") if key in api} if api else None,
        })
    if not clean:
        raise BizError("LLM 没有产出有效测试点，请重试或补充更详细的文档内容", code=3, http_status=502)
    return clean


async def _generate_and_save(db: Session, project_id: int, content: str, filename: str):
    """公共流程：调 LLM 生成测试点并落库（上传文件 / 粘贴文本共用）。

    注意：LLM 调用走异步 achat（线程池），绝不在此 async 路由里同步阻塞事件循环。
    """
    _check_project(db, project_id)
    if not llm_configured():
        raise BizError(
            "未配置 LLM：请在 server/.env 填写 LLM_API_BASE / LLM_API_KEY / LLM_MODEL 后重启后端",
            code=3, http_status=503,
        )

    context, references = qa_context(db, project_id, "generate", content)
    db.rollback()
    reply = await achat(
        [*references, {"role": "user", "content": PROMPT_TEMPLATE
          .replace("{max_points}", str(MAX_POINTS))
          .replace("{content}", content)}],
        temperature=0.2, json_mode=True,
    )
    points = _normalize_points(extract_json(reply))

    rec = DocImport(
        project_id=project_id,
        filename=(filename or "未命名")[:255],
        content=content,
        points=points,
        point_count=len(points),
    )
    _check_project(db, project_id)
    db.add(rec)
    db.flush()
    db.add(DocGenerationContext(import_id=rec.id, context=context))
    db.commit()
    return rec, len(points), context


@router.post("/projects/{project_id}/doc-imports")
async def create_doc_import(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    """上传文档 -> 解析 -> LLM 生成测试点。

    file 设为必填：Swagger UI 才会渲染成「选择文件」而不是文本框，
    避免单独调试时把 file 当字符串提交触发 422。
    纯文本请走 /projects/{project_id}/doc-imports/text（JSON）。
    """
    if not (file.filename or "").strip():
        raise BizError("请选择文件", code=1, http_status=400)
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise BizError("文件超过 10MB，请拆分后上传", code=1, http_status=400)
    content = parse_upload(file.filename, data)
    rec, n, context = await _generate_and_save(db, project_id, content, file.filename)
    return ok({**rec.to_dict(), "context": context}, message=f"已生成 {n} 个测试点")


@router.post("/projects/{project_id}/doc-imports/text")
async def create_doc_import_text(
    project_id: int,
    payload: TextIn,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    """粘贴文本 -> LLM 生成测试点（纯 JSON body，单独调试最简单、无 422 坑）。"""
    content = (payload.text or "").strip()[:MAX_CHARS]
    if not content:
        raise BizError("文本内容不能为空", code=1, http_status=400)
    rec, n, context = await _generate_and_save(db, project_id, content, "粘贴文本")
    return ok({**rec.to_dict(), "context": context}, message=f"已生成 {n} 个测试点")


@router.get("/projects/{project_id}/doc-imports")
def list_doc_imports(project_id: int, limit: int = 20, db: Session = Depends(get_db),
                     _user=Depends(get_current_user)):
    _check_project(db, project_id)
    rows = (
        db.query(DocImport)
        .filter(DocImport.project_id == project_id)
        .order_by(DocImport.id.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return ok([r.to_dict() for r in rows])


@router.get("/doc-imports/{import_id}")
def get_doc_import(import_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    rec = db.get(DocImport, import_id)
    if not rec:
        raise BizError("导入记录不存在", code=404, http_status=404)
    context = db.get(DocGenerationContext, import_id)
    return ok({**rec.to_dict(with_content=True), "context": context.context if context else None})


@router.delete("/doc-imports/{import_id}")
def delete_doc_import(import_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    rec = db.get(DocImport, import_id)
    if not rec:
        raise BizError("导入记录不存在", code=404, http_status=404)
    context = db.get(DocGenerationContext, import_id)
    if context is not None:
        db.delete(context)
    db.delete(rec)
    db.commit()
    return ok(None, message="已删除")


@router.post("/doc-imports/{import_id}/convert")
def convert_to_cases(import_id: int, payload: ConvertIn, db: Session = Depends(get_db),
                     _user=Depends(get_current_user)):
    """把勾选的测试点转为接口用例草稿（enabled=False，去「接口用例」页核对后启用）。

    没带 api 字段的测试点转不了接口用例，会在返回的 skipped 里说明。
    """
    rec = db.get(DocImport, import_id)
    if not rec:
        raise BizError("导入记录不存在", code=404, http_status=404)
    points = rec.points or []

    created, skipped, warnings = [], [], []
    for idx in dict.fromkeys(payload.indices):
        if not isinstance(idx, int) or idx < 0 or idx >= len(points):
            continue
        p = points[idx]
        api = p.get("api")
        if not api:
            skipped.append({"index": idx, "title": p.get("title"), "reason": "该测试点缺少接口信息（method/url）"})
            continue
        try:
            draft, issues = point_case(p)
        except (ValidationError, ValueError, TypeError):
            skipped.append({"index": idx, "title": p.get("title"), "reason": "接口字段格式无效，请编辑后重试"})
            continue
        values = draft.model_dump()
        values["enabled"] = payload.enable and not issues
        case = ApiCase(project_id=rec.project_id, **values)
        if issues:
            warnings.append({"index": idx, "title": p.get("title"), "issues": issues})
        db.add(case)
        db.flush()
        created.append(case.id)

    rec.case_ids = list(created) + list(rec.case_ids or [])
    db.commit()
    return ok(
        {"created": len(created), "case_ids": created, "skipped": skipped, "warnings": warnings},
        message=(f"已创建 {len(created)} 条{'启用' if payload.enable else '草稿'}用例"
                 if created else "没有可转换的接口测试点"),
    )


@router.put("/doc-imports/{import_id}/points")
def save_points(import_id: int, payload: PointsIn, db: Session = Depends(get_db),
                _user=Depends(get_current_user)):
    """保存人工编辑：标记完成 / 备注 / 修改文字，整体覆盖 points。"""
    rec = db.get(DocImport, import_id)
    if not rec:
        raise BizError("导入记录不存在", code=404, http_status=404)
    clean = []
    for p in payload.points[:MAX_POINTS]:
        if not isinstance(p, dict):
            continue
        clean.append({
            "module": str(p.get("module") or "未分组")[:64],
            "title": str(p.get("title") or "").strip()[:128],
            "precondition": str(p.get("precondition") or "-")[:500],
            "steps": [str(s) for s in (p.get("steps") or []) if str(s).strip()][:20],
            "expected": str(p.get("expected") or "-")[:500],
            "priority": p.get("priority") if p.get("priority") in ("P0", "P1", "P2") else "P1",
            "api": p.get("api") if isinstance(p.get("api"), dict) else None,
            "done": bool(p.get("done")),
            "note": str(p.get("note") or "")[:500],
        })
    rec.points = clean
    rec.point_count = len(clean)
    db.commit()
    return ok({"point_count": len(clean)}, message="已保存")
