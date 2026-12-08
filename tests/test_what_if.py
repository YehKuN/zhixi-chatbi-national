"""What-if 情景模拟：线性调整、分组校验与重复调整拒绝。"""

from __future__ import annotations

from tests.test_datasources_and_gateway import unwrap
from tests.test_diagnosis import _MONTHLY_ORDERS, _ready_datasource


def _simulate(client, datasource_id: str, **overrides):
    payload = {
        "metric": "revenue",
        "dimension": "region",
        "time_column": "order_date",
        "adjustments": [{"group": "East", "change_pct": 10}],
    }
    payload.update(overrides)
    return client.post(f"/datasources/{datasource_id}/what-if", json=payload)


def test_what_if_adjusts_group_and_recomputes_total(client) -> None:
    datasource_id = _ready_datasource(client, _MONTHLY_ORDERS)

    result = unwrap(_simulate(client, datasource_id))

    assert result["current_label"]
    assert result["original_total"] == 180.0
    assert result["adjusted_total"] == 196.0
    assert result["delta"] == 16.0
    assert result["delta_pct"] == 8.8889
    groups = {item["group"]: item for item in result["groups"]}
    assert groups["East"]["current_value"] == 160.0
    assert groups["East"]["adjusted_value"] == 176.0
    assert groups["East"]["delta"] == 16.0
    assert groups["South"]["change_pct"] == 0.0
    assert result["verification_status"] == "valid"
    assert "不构成预测" in result["note"]


def test_what_if_rejects_unknown_group(client) -> None:
    datasource_id = _ready_datasource(client, _MONTHLY_ORDERS)

    response = _simulate(
        client,
        datasource_id,
        adjustments=[{"group": "Mars", "change_pct": 10}],
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["details"]["unknown_groups"] == ["Mars"]
    assert "East" in error["details"]["available_groups"]


def test_what_if_rejects_duplicate_group(client) -> None:
    datasource_id = _ready_datasource(client, _MONTHLY_ORDERS)

    response = _simulate(
        client,
        datasource_id,
        adjustments=[
            {"group": "East", "change_pct": 10},
            {"group": "East", "change_pct": -5},
        ],
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
