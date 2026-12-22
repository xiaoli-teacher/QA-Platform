"""测试报告导出：把一个批量任务的完整结果导出为独立 HTML 报告。

报告自包含（无外部 CSS/JS），可直接双击打开或邮件发送；
所有动态文本经 html.escape 处理，避免用例名/错误信息注入 HTML。
"""
from html import escape

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from ...core.exceptions import BizError
from ...core.response import ok
from ...db.base import get_db
from ...models.batch_run import BatchRun
from ...models.regression import BatchReplay
from ...services.batch_comparison import COMPARABLE_STATUSES, compare_batches
from ...services.batch_execution import batch_results, batch_summary, expire_stalled_runs
from ...services.redaction import redact
from ..deps import get_current_user

router = APIRouter(tags=["测试报告"])


def _tag(status: str, error_kind: str | None = None) -> str:
    color = {"success": "#2fa35c", "failed": "#d94f4f", "error": "#d9902f"}.get(status, "#888")
    label = {"success": "通过", "failed": "失败", "error": "异常"}.get(status, status)
    label = {
        "assertion": "断言失败", "missing_assertion": "无断言", "timeout": "请求超时",
        "configuration": "配置错误", "request": "请求异常",
    }.get(error_kind, label)
    return f'<span style="color:{color};font-weight:600">{escape(label)}</span>'


def _render_report(run: BatchRun, results: list[dict], summary: dict) -> str:
    results = redact(results)
    rows = []
    for i, r in enumerate(results, 1):
        assertions = "".join(
            f'<div style="font-size:12px;color:#555">'
            f'{"PASS" if a.get("passed") else "FAIL"} · {escape(str(a.get("desc") or ""))}'
            f' · {escape(str(a.get("message") or ""))}</div>'
            for a in (r.get("assertions") or [])
        )
        extracted = ", ".join(f"{escape(k)}={escape(str(v))}" for k, v in (r.get("extracted") or {}).items())
        rows.append(f"""
        <tr>
          <td>{i}</td>
          <td>{escape(str(r.get('case_name') or '-'))}</td>
          <td>{_tag(r.get('status', 'error'), r.get('error_kind'))}</td>
          <td>{r.get('status_code') if r.get('status_code') is not None else '-'}</td>
          <td>{r.get('duration_ms') or 0} ms</td>
          <td>{assertions or '<span style="color:#999">无断言</span>'}
              <div style="font-size:12px;color:#4f46e5">{extracted}</div></td>
          <td style="color:#d94f4f;font-size:12px">{escape(str(r.get('error_message') or ''))}</td>
        </tr>""")

    pass_rate = round((run.success or 0) / run.total * 100, 1) if run.total else 0.0
    status_label = {"success": "全部通过", "failed": "存在失败", "error": "任务异常"}.get(run.status, run.status)
    created = run.created_at.strftime("%Y-%m-%d %H:%M:%S") if run.created_at else "-"
    finished = run.finished_at.strftime("%Y-%m-%d %H:%M:%S") if run.finished_at else "-"
    target = ""
    environment = summary["environment"]
    if environment:
        target = f'<p>执行环境 {escape(environment["name"])} · {escape(environment["base_url"] or "未配置 Base URL")}</p>'
    trigger = {"manual": "手动", "scheduled": "定时", "replay": "复跑", "ci": "CI 回归"}.get(run.trigger, run.trigger)
    source = f' · 原批次 #{summary["source_batch_id"]}' if summary["source_batch_id"] is not None else ""
    definition = '<p>用例定义采用本批次提交时的快照</p>' if summary.get("has_case_snapshot") else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>测试报告 · {escape(run.name)}</title>
<style>
  body {{ font-family: -apple-system, "Microsoft YaHei", sans-serif; margin: 32px; color: #16192b; }}
  h1 {{ font-size: 22px; margin: 0 0 6px; }}
  .sub {{ color: #6f7689; font-size: 13px; margin-bottom: 24px; }}
  .cards {{ display: flex; gap: 12px; margin-bottom: 24px; flex-wrap: wrap; }}
  .card {{ border: 1px solid #e6e8ef; border-radius: 8px; padding: 14px 20px; min-width: 110px; }}
  .card .l {{ font-size: 12px; color: #6f7689; }}
  .card .v {{ font-size: 24px; font-weight: 650; margin-top: 4px; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  th, td {{ border: 1px solid #e6e8ef; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f7f8fa; }}
  .foot {{ margin-top: 20px; color: #9aa1b2; font-size: 12px; }}
</style></head><body>
<h1>测试报告 · {escape(run.name)}</h1>
{definition}
<div class="sub">任务 #{run.id} · {status_label} · 提交 {created}
  · 完成 {finished} · {escape(trigger)}{source} · 已完成 {run.done}/{run.total}</div>
{target}
<p>{escape(run.error_message or "")}</p>
<div class="cards">
  <div class="card"><div class="l">用例总数</div><div class="v">{run.total}</div></div>
  <div class="card"><div class="l">通过</div><div class="v" style="color:#2fa35c">{run.success or 0}</div></div>
  <div class="card"><div class="l">失败</div><div class="v" style="color:#d94f4f">{run.failed or 0}</div></div>
  <div class="card"><div class="l">异常</div><div class="v" style="color:#d9902f">{run.error or 0}</div></div>
  <div class="card"><div class="l">通过率</div><div class="v">{pass_rate}%</div></div>
</div>
<table><thead><tr><th>#</th><th>用例</th><th>状态</th><th>HTTP</th><th>耗时</th><th>断言 / 提取变量</th><th>错误</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<div class="foot">由 QA Platform 自动生成 · QA Platform Test Report</div>
</body></html>"""


@router.get("/batch-runs/{run_id}/report", response_class=HTMLResponse)
def export_report(run_id: int, download: bool = False, db: Session = Depends(get_db),
                  _user=Depends(get_current_user)):
    expire_stalled_runs(db, batch_id=run_id)
    run = db.get(BatchRun, run_id)
    if not run:
        raise BizError("任务不存在", code=404, http_status=404)
    html = _render_report(run, batch_results(db, run), batch_summary(db, run))
    headers = {}
    if download:
        # HTTP 头只能用 latin-1 字符，文件名保持 ASCII
        headers["Content-Disposition"] = f'attachment; filename="qa-report-{run_id}.html"'
    return HTMLResponse(content=html, headers=headers)


def _comparison_run(db: Session, run_id: int) -> BatchRun:
    run = db.get(BatchRun, run_id)
    if run is None:
        raise BizError("批次不存在", code=404, http_status=404)
    if run.status not in COMPARABLE_STATUSES or not run.done:
        raise BizError("批次结束并保存用例结果后才能对比", code=409, http_status=409)
    return run


@router.get("/batch-runs/{run_id}/comparison-baselines")
def list_comparison_baselines(run_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """筛选同项目较早提交、已结束且保存了用例结果的批次。"""
    expire_stalled_runs(db, batch_id=run_id)
    run = _comparison_run(db, run_id)
    query = select(BatchRun).options(defer(BatchRun.results)).where(
        BatchRun.project_id == run.project_id, BatchRun.id < run_id,
        BatchRun.status.in_(COMPARABLE_STATUSES), BatchRun.done > 0,
    )
    rows = list(db.scalars(query.order_by(BatchRun.id.desc()).limit(30)))
    replay = db.get(BatchReplay, run_id) if run.trigger == "replay" else None
    source_id = replay.source_batch_id if replay else None
    if source_id and all(row.id != source_id for row in rows):
        source = db.scalar(query.where(BatchRun.id == source_id))
        if source is not None:
            rows.insert(0, source)
    return ok({"items": [row.to_dict() for row in rows], "source_batch_id": source_id})


@router.get("/batch-runs/{run_id}/compare")
def compare_report(run_id: int, baseline_id: int = Query(ge=1), db: Session = Depends(get_db),
                   _user=Depends(get_current_user)):
    expire_stalled_runs(db, batch_id=run_id)
    run = _comparison_run(db, run_id)
    baseline = db.get(BatchRun, baseline_id)
    if baseline is None or baseline.project_id != run.project_id:
        raise BizError("当前项目中找不到基准批次", code=404, http_status=404)
    if baseline_id >= run_id:
        raise BizError("请选择较早提交的批次作为基准")
    if baseline.status not in COMPARABLE_STATUSES or not baseline.done:
        raise BizError("基准批次结束并保存用例结果后才能对比", code=409, http_status=409)
    return ok(compare_batches(db, baseline, run))
