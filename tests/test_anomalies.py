"""主动异常扫描：显著变化、阈值过滤与字段缺失。"""

from __future__ import annotations

from tests.test_datasources_and_gateway import unwrap, upload_csv
from tests.test_diagnosis import _MONTHLY_ORDERS, _ready_datasource


def _scan(client, datasource_id: str, **overrides):
    payload = {"threshold_pct": 10.0}
    payload.update(overrides)
    return client.post(f"/datasources/{datasource_id}/anomaly/scan", json=payload)


def test_scan_reports_significant_change_with_driver(client) -> None:
    datasource_id = _ready_datasource(client, _MONTHLY_ORDERS)

    result = unwrap(_scan(client, datasource_id))

    assert result["datasource_id"] == datasource_id
    assert result["threshold_pct"] == 10.0
    assert result["scanned_combinations"] == 1
    assert result["skipped"] == []
    assert len(result["findings"]) == 1
    finding = result["findings"][0]
    assert finding["metric"] == "revenue"
    assert finding["dimension"] == "region"
    assert finding["current_total"] == 180.0
    assert finding["baseline_total"] == 150.0
    assert finding["delta_pct"] == 20.0
    assert finding["driver"] == "East"
    assert finding["driver_delta"] == 60.0
    assert finding["severity"] == "high"
    assert finding["verification_status"] == "valid"
    assert "主要拉动来自 East" in finding["narrative"]


def test_scan_returns_empty_when_change_below_threshold(client) -> None:
    datasource_id = _ready_datasource(client, _MONTHLY_ORDERS)

    result = unwrap(_scan(client, datasource_id, threshold_pct=50.0))

    assert result["scanned_combinations"] == 1
    assert result["findings"] == []


def test_scan_rejects_datasource_without_diagnosable_columns(client) -> None:
    uploaded = upload_csv(
        client,
        b"name,city\nA,Beijing\nB,Shanghai\n",
        name="Anomaly fixture",
    )
    datasource_id = str(uploaded["id"])
    unwrap(client.patch(f"/datasources/{datasource_id}/mask-fields", json={"mask_fields": []}))

    response = _scan(client, datasource_id)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
