"""Run read-only deployment checks from any working directory."""
import argparse
import json

from app.services.deployment_checks import check_deployment


def main():
    parser = argparse.ArgumentParser(description="检查数据库结构、迁移版本和任务链路")
    parser.add_argument("--skip-worker", action="store_true", help="跳过 Worker 在线检查")
    args = parser.parse_args()
    result = check_deployment(check_worker=not args.skip_worker)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
