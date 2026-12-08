"""对真实运行中的测试环境做 shadow 观测：只看语义路由日志，不干预答案。"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Case:
    key: str
    catalog_name: str
    question: str
    expect: str


CASES = [
    Case("bank_job_rate", "银行", "5月各职业订阅转化率", "route"),
    Case("bank_rate_mom", "银行", "5月订阅转化率环比", "route"),
    Case("bank_rate_why_down", "银行", "5月订阅转化率为什么下降", "fallback"),
    Case("bank_unknown_metric", "银行", "5月贷款违约率是多少", "fallback"),
    Case("online_traffic_rate", "在线", "6月各流量类型购买转化率", "route"),
    Case("online_weekend_rate", "在线", "6月按周末看购买转化率", "route"),
    Case("online_rate_why_down", "在线", "6月购买转化率为什么下降", "fallback"),
    Case("online_unknown_metric", "在线", "6月客单价是多少", "fallback"),
]


def _data(response: httpx.Response):
    response.raise_for_status()
    body = response.json()
    if body.get("error"):
        raise RuntimeError(body["error"])
    return body["data"]


def _find_datasources(client: httpx.Client) -> dict[str, str]:
    payload = _data(client.get("/datasources", params={"page": 1, "page_size": 100}))
    result: dict[str, str] = {}
    for item in payload["items"]:
        if item.get("status") != "ready":
            continue
        name = item.get("name", "")
        if "银行" in name and "银行" not in result:
            result["银行"] = item["id"]
        if ("在线" in name or "商店" in name) and "在线" not in result:
            result["在线"] = item["id"]
    return result


def _compact_log(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore").replace("\n", "").replace("\r", "")


def _semantic_excerpt(window: str) -> str:
    index = window.find("Semantic route")
    if index < 0:
        return ""
    return window[max(0, index - 40) : index + 220].strip()


def _observe(
    client: httpx.Client,
    datasource_id: str,
    case: Case,
    *,
    log_path: Path,
    timeout_seconds: float,
) -> dict:
    session = _data(
        client.post(
            "/sessions",
            json={"title": f"shadow-{case.key}", "selected_datasource_id": datasource_id},
        )
    )
    run = _data(
        client.post(
            f"/sessions/{session['id']}/runs",
            json={
                "question": case.question,
                "idempotency_key": f"shadow-{case.key}-{time.time_ns()}",
            },
        )
    )
    run_id = run["run_id"]
    deadline = time.time() + timeout_seconds
    verdict = "unknown"
    line = ""
    while time.time() < deadline:
        text = _compact_log(log_path)
        index = text.find(run_id)
        if index >= 0:
            window = text[max(0, index - 320) : index + 320]
            if "Semantic route candidate" in window:
                verdict = "route"
                line = _semantic_excerpt(window)
                break
            if (
                "Semantic route skipped" in window
                or "Semantic route blocked" in window
                or "Semantic route execution failed" in window
            ):
                verdict = "fallback"
                line = _semantic_excerpt(window)
                break
        time.sleep(0.25)
    try:
        client.post(f"/runs/{run_id}/cancel", json={"reason": "shadow_observation"})
    except httpx.HTTPError:
        pass
    return {
        "key": case.key,
        "question": case.question,
        "expected": case.expect,
        "observed": verdict,
        "log": line,
        "run_id": run_id,
    }


def _is(item: dict, expected: str, observed: str) -> bool:
    return item["expected"] == expected and item["observed"] == observed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8380")
    parser.add_argument("--log", type=Path, default=ROOT / "shadow_api.log")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--json", type=Path, default=ROOT / "eval" / "live_shadow_report.json")
    parser.add_argument("--md", type=Path, default=ROOT / "eval" / "live_shadow_report.md")
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, timeout=30) as client:
        datasources = _find_datasources(client)
        missing = {case.catalog_name for case in CASES} - set(datasources)
        if missing:
            raise RuntimeError(f"缺少可用数据源: {sorted(missing)}")
        results = [
            _observe(
                client,
                datasources[case.catalog_name],
                case,
                log_path=args.log,
                timeout_seconds=args.timeout,
            )
            for case in CASES
        ]

    tp = sum(1 for item in results if _is(item, "route", "route"))
    fp = sum(1 for item in results if _is(item, "fallback", "route"))
    fn = sum(1 for item in results if _is(item, "route", "fallback"))
    tn = sum(1 for item in results if _is(item, "fallback", "fallback"))
    unknown = sum(1 for item in results if item["observed"] == "unknown")
    routed = tp + fp
    summary = {
        "total": len(results),
        "true_positive": tp,
        "false_positive": fp,
        "false_negative": fn,
        "true_negative": tn,
        "unknown": unknown,
        "route_precision": round(tp / routed, 4) if routed else 0.0,
        "route_recall": round(tp / (tp + fn), 4) if tp + fn else 0.0,
        "fallback_accuracy": round(tn / (tn + fp), 4) if tn + fp else 0.0,
        "cases": results,
    }
    args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 真实运行 Shadow 观测报告",
        "",
        f"- 样本：{summary['total']}",
        f"- 路由精确率：{summary['route_precision']:.2%}",
        f"- 路由召回率：{summary['route_recall']:.2%}",
        f"- 回退准确率：{summary['fallback_accuracy']:.2%}",
        f"- 未观测到日志：{summary['unknown']}",
        "",
        "| 问题 | 期望 | 观测 | 日志 |",
        "| --- | --- | --- | --- |",
    ]
    for item in results:
        log = item["log"].replace("|", "\\|")
        lines.append(f"| {item['question']} | {item['expected']} | {item['observed']} | {log} |")
    args.md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    printable = {key: value for key, value in summary.items() if key != "cases"}
    print(json.dumps(printable, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
