"""按历史用例 ID 对比两个批次的已保存结果。"""
from collections import Counter

from sqlalchemy.orm import Session

from ..models.batch_run import BatchRun
from ..models.regression import BatchExecution
from .batch_execution import batch_results, batch_summary

COMPARABLE_STATUSES = ("success", "failed", "error")
CASE_COUNTS = ("regression", "recovered", "still_failing", "still_passing", "one_sided")


def _index_results(rows: list[dict]) -> tuple[dict[int, dict], int]:
    eligible = [
        row for row in rows
        if isinstance(row, dict) and type(row.get("case_id")) is int
        and row["case_id"] > 0 and row.get("status") in COMPARABLE_STATUSES
    ]
    occurrences = Counter(row["case_id"] for row in eligible)
    by_id = {row["case_id"]: row for row in eligible if occurrences[row["case_id"]] == 1}
    return by_id, len(rows) - len(by_id)


def _plan_ids(db: Session, batch_id: int) -> set[int] | None:
    plan = db.get(BatchExecution, batch_id)
    return set(plan.case_ids) if plan and plan.case_ids else None


def _case_state(result: dict | None, plan: set[int] | None, case_id: int) -> dict:
    if result is not None:
        return {
            "status": result["status"],
            "status_code": result.get("status_code"),
            "error_kind": result.get("error_kind"),
        }
    return {"status": "not_in_scope" if plan is not None and case_id not in plan else "no_result"}


def _classify(before: dict | None, after: dict | None) -> str:
    if before is None or after is None:
        return "one_sided"
    if before["status"] == "success":
        return "still_passing" if after["status"] == "success" else "regression"
    return "recovered" if after["status"] == "success" else "still_failing"


def _environment_relation(before: dict | None, after: dict | None) -> str:
    if before is None or after is None:
        return "unknown"
    keys = ("id", "base_url", "revision")
    return "same" if all(before[key] == after[key] for key in keys) else "different"


def compare_batches(db: Session, baseline: BatchRun, current: BatchRun) -> dict:
    before, before_ignored = _index_results(batch_results(db, baseline))
    after, after_ignored = _index_results(batch_results(db, current))
    baseline_plan, current_plan = _plan_ids(db, baseline.id), _plan_ids(db, current.id)
    counts = dict.fromkeys(CASE_COUNTS, 0)
    changes = []
    for case_id in dict.fromkeys([*after, *before]):
        old_row, new_row = before.get(case_id), after.get(case_id)
        change = _classify(old_row, new_row)
        counts[change] += 1
        changes.append({
            "case_id": case_id,
            "case_name": (new_row or {}).get("case_name") or (old_row or {}).get("case_name") or f"用例 #{case_id}",
            "change": change,
            "baseline": _case_state(old_row, baseline_plan, case_id),
            "current": _case_state(new_row, current_plan, case_id),
        })

    baseline_summary = batch_summary(db, baseline)
    current_summary = batch_summary(db, current)
    return {
        "baseline": baseline_summary,
        "current": current_summary,
        "environment_relation": _environment_relation(baseline_summary["environment"], current_summary["environment"]),
        "unmatched_results": {"baseline": before_ignored, "current": after_ignored},
        "counts": counts,
        "cases": changes,
    }
