"""主动异常扫描脚本：供 cron、任务计划或手工触发。

用法：
    set CHATBI_TOKEN=<企业登录令牌>
    python scripts/anomaly_scan.py --datasource ds_xxx --datasource ds_yyy

默认调用 http://127.0.0.1:8280；可用 --base-url 或 CHATBI_BASE_URL 覆盖。
加 --fail-on-finding 时，一旦发现异常则以退出码 3 结束，便于 cron 告警。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def _post(base_url: str, datasource_id: str, token: str, payload: dict[str, object]) -> dict:
    url = f"{base_url.rstrip('/')}/datasources/{datasource_id}/anomaly/scan"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        body = json.load(response)
    if body.get("error"):
        raise RuntimeError(body["error"].get("message") or "扫描失败")
    return body["data"]


def _print_human(result: dict) -> None:
    print(
        f"[{result['datasource_name']}] 扫描 {result['scanned_combinations']} 个组合，"
        f"阈值 ±{result['threshold_pct']}%"
    )
    if result["skipped"]:
        for reason in result["skipped"]:
            print(f"  跳过 {reason}")
    if not result["findings"]:
        print("  未发现显著异常")
        return
    for finding in result["findings"]:
        mark = "HIGH" if finding["severity"] == "high" else "MEDIUM"
        print(f"  [{mark}] {finding['narrative']} ({finding['dimension_label']})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="主动扫描 ChatBI 数据源异常")
    parser.add_argument(
        "--base-url",
        default=os.getenv("CHATBI_BASE_URL", "http://127.0.0.1:8280"),
        help="API 地址，默认 http://127.0.0.1:8280",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("CHATBI_TOKEN"),
        help="企业登录令牌；默认读取 CHATBI_TOKEN",
    )
    parser.add_argument(
        "--datasource",
        action="append",
        required=True,
        help="要扫描的数据源 ID，可重复传入",
    )
    parser.add_argument("--threshold", type=float, default=10.0, help="变化阈值（百分比）")
    parser.add_argument("--max-combinations", type=int, default=4, help="最多扫描组合数")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument(
        "--fail-on-finding",
        action="store_true",
        help="发现异常时以退出码 3 结束，便于 cron 告警",
    )
    args = parser.parse_args(argv)

    if not args.token:
        print("缺少企业令牌：请设置 CHATBI_TOKEN 或传入 --token", file=sys.stderr)
        return 2

    payload = {
        "threshold_pct": args.threshold,
        "max_combinations": args.max_combinations,
    }
    exit_code = 0
    for datasource_id in args.datasource:
        try:
            result = _post(args.base_url, datasource_id, args.token, payload)
        except (urllib.error.URLError, RuntimeError) as error:
            print(f"[FAIL] {datasource_id}: {error}", file=sys.stderr)
            exit_code = 1
            continue
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _print_human(result)
        if args.fail_on_finding and result["findings"]:
            exit_code = 3
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
