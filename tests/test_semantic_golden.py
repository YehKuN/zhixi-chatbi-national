from __future__ import annotations

from pathlib import Path

from scripts.eval_semantic_router import evaluate

ROOT = Path(__file__).resolve().parents[1]


def test_semantic_router_golden_gate() -> None:
    """P0-3 门禁：路由精确率 / 召回率 / 回退 / 槽位不得低于阈值。"""

    summary = evaluate(
        ROOT / "eval" / "semantic_golden.jsonl",
        ROOT / "semantic_catalogs",
    )

    assert summary["total"] >= 49
    assert summary["route_precision"] >= 0.98
    assert summary["route_recall"] >= 0.98
    assert summary["fallback_accuracy"] >= 0.95
    assert summary["slot_accuracy"] >= 0.95
    assert summary["compile_success_rate"] >= 0.99
    assert summary["false_positive"] <= 1
    assert summary["false_negative"] <= 1
