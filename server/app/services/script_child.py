"""Private child-process entry point; never exposed as a web endpoint."""
import json
from pathlib import Path
import sys
import traceback

from .script_runner import PlatformAPI, safe_json


def main():
    payload = json.load(sys.stdin)
    result = {"status": "success", "result": None, "error": ""}
    namespace = {"__name__": "__main__", "__file__": "<user-script>", "RESULT": None,
                 "platform": PlatformAPI(payload["variables"], payload.get("allowed_targets"))}
    try:
        exec(compile(payload["code"], "<user-script>", "exec"), namespace)
        result["result"] = namespace.get("RESULT")
    except SystemExit as exc:
        if exc.code not in (0, None):
            result.update(status="failed", error=f"sys.exit({exc.code})")
        result["result"] = namespace.get("RESULT")
    except BaseException:
        result.update(status="failed", error=traceback.format_exc(limit=6))
    result["result"] = safe_json(result["result"])
    Path(sys.argv[1]).write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
