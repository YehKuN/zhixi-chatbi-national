"""P1-2 企业化第二批：访问策略、指标授权、MCP、定时任务与新数据源类型。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import duckdb
import pytest
from application.schedule_service import next_run_after, validate_schedule_spec
from contracts.errors import AppError
from fastapi.testclient import TestClient
from openpyxl import Workbook

ADMIN_PASSWORD = "AdminPass123"
CSV_CONTENT = (
    "region,amount,order_date\n"
    "华东,100,2026-01-05\n"
    "华南,200,2026-01-06\n"
    "华东,300,2026-02-05\n"
    "华南,400,2026-02-06\n"
).encode()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_enterprise(client: TestClient, *, username: str):
    response = client.post(
        "/auth/enterprises/register",
        json={
            "company_name": f"{username} 科技有限公司",
            "industry": "企业服务",
            "company_size": "51-200 人",
            "contact_name": "测试联系人",
            "contact_phone": "13800000000",
            "contact_email": None,
            "username": username,
            "display_name": "治理管理员",
            "password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    return data["enterprise"]["code"], data["user"]["id"], _bearer(data["token"])


def _join_employee(client: TestClient, code: str, username: str):
    response = client.post(
        "/auth/employees/register",
        json={
            "enterprise_code": code,
            "username": username,
            "display_name": "分析师",
            "password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    return data["user"]["id"], _bearer(data["token"])


def _upload_csv(client: TestClient, headers: dict[str, str], content: bytes = CSV_CONTENT) -> str:
    response = client.post(
        "/datasources/upload",
        headers=headers,
        data={"type": "csv", "name": "策略测试数据"},
        files={"file": ("orders.csv", content, "text/csv")},
    )
    assert response.status_code == 202, response.text
    return str(response.json()["data"]["id"])


def _preview(client: TestClient, headers: dict[str, str], datasource_id: str):
    return client.get(
        f"/datasources/{datasource_id}/tables/dataset/preview",
        headers=headers,
        params={"limit": 50},
    )


def test_row_filter_and_mask_policy_apply_to_preview(client: TestClient) -> None:
    code, _, owner = _register_enterprise(client, username="policy_admin")
    _, analyst = _join_employee(client, code, "policy_analyst")
    datasource_id = _upload_csv(client, owner)

    baseline = _preview(client, analyst, datasource_id)
    assert baseline.status_code == 200, baseline.text
    assert baseline.json()["data"]["row_count"] == 4

    created = client.post(
        "/enterprise/access-policies",
        headers=owner,
        json={
            "role": "analyst",
            "datasource_id": datasource_id,
            "table_name": "dataset",
            "row_filter": "region = '华东'",
            "mask_columns": ["amount"],
        },
    )
    assert created.status_code == 201, created.text
    policy = created.json()["data"]
    assert policy["row_filter"] == "region = '华东'"

    scoped = _preview(client, analyst, datasource_id)
    assert scoped.status_code == 200, scoped.text
    data = scoped.json()["data"]
    assert data["row_count"] == 2
    assert {row[0] for row in data["rows"]} == {"华东"}
    assert {row[1] for row in data["rows"]} == {"***"}

    admin_view = _preview(client, owner, datasource_id)
    assert admin_view.status_code == 200
    assert admin_view.json()["data"]["row_count"] == 4
    assert "***" not in {str(row[1]) for row in admin_view.json()["data"]["rows"]}

    updated = client.patch(
        f"/enterprise/access-policies/{policy['id']}",
        headers=owner,
        json={"row_filter": "", "enabled": False},
    )
    assert updated.status_code == 200, updated.text
    restored = _preview(client, analyst, datasource_id)
    assert restored.json()["data"]["row_count"] == 4

    deleted = client.delete(
        f"/enterprise/access-policies/{policy['id']}", headers=owner
    )
    assert deleted.status_code == 200
    assert client.get("/enterprise/access-policies", headers=owner).json()["data"]["total"] == 0


def test_invalid_policy_is_rejected(client: TestClient) -> None:
    _, _, owner = _register_enterprise(client, username="policy_validator")
    datasource_id = _upload_csv(client, owner)

    unknown_column = client.post(
        "/enterprise/access-policies",
        headers=owner,
        json={
            "role": "viewer",
            "datasource_id": datasource_id,
            "table_name": "dataset",
            "row_filter": "missing_column = 1",
        },
    )
    assert unknown_column.status_code == 422
    assert unknown_column.json()["error"]["code"] == "POLICY_INVALID"

    injection = client.post(
        "/enterprise/access-policies",
        headers=owner,
        json={
            "role": "viewer",
            "datasource_id": datasource_id,
            "table_name": "dataset",
            "row_filter": "region = '华东' OR (SELECT 1) = 1",
        },
    )
    assert injection.status_code == 422

    unknown_table = client.post(
        "/enterprise/access-policies",
        headers=owner,
        json={
            "role": "viewer",
            "datasource_id": datasource_id,
            "table_name": "unknown",
            "row_filter": "region = '华东'",
        },
    )
    assert unknown_table.status_code == 422

    empty = client.post(
        "/enterprise/access-policies",
        headers=owner,
        json={"role": "viewer", "datasource_id": datasource_id, "table_name": "dataset"},
    )
    assert empty.status_code == 422


def test_metric_grants_are_scoped_by_role(client: TestClient) -> None:
    _, _, owner = _register_enterprise(client, username="grant_admin")
    datasource_id = _upload_csv(client, owner)

    replaced = client.put(
        "/enterprise/metric-grants",
        headers=owner,
        json={
            "datasource_id": datasource_id,
            "role": "analyst",
            "allowed_metrics": ["orders_amount", "orders_count"],
        },
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["data"]["allowed_metrics"] == ["orders_amount", "orders_count"]

    listed = client.get("/enterprise/metric-grants", headers=owner)
    assert listed.status_code == 200
    item = listed.json()["data"]["items"][0]
    assert item["role"] == "analyst"
    assert item["datasource_id"] == datasource_id

    cleared = client.put(
        "/enterprise/metric-grants",
        headers=owner,
        json={"datasource_id": datasource_id, "role": "analyst", "allowed_metrics": []},
    )
    assert cleared.status_code == 200
    assert client.get("/enterprise/metric-grants", headers=owner).json()["data"]["total"] == 0


def test_mcp_server_allowlist_and_credential_isolation(
    client: TestClient, monkeypatch
) -> None:
    _, _, owner = _register_enterprise(client, username="mcp_admin")
    monkeypatch.setenv("MCP_TEST_TOKEN", "secret-token-value")

    created = client.post(
        "/enterprise/mcp-servers",
        headers=owner,
        json={
            "name": "内部检索",
            "endpoint": "https://mcp.example.com/mcp",
            "allowed_tools": ["search"],
            "timeout_seconds": 5,
            "auth_env_key": "MCP_TEST_TOKEN",
        },
    )
    assert created.status_code == 201, created.text
    server = created.json()["data"]
    assert server["has_credential"] is True
    assert "secret-token-value" not in created.text
    assert server["auth_env_key"] == "MCP_TEST_TOKEN"

    listed = client.get("/enterprise/mcp-servers", headers=owner)
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 1

    rejected = client.post(
        f"/enterprise/mcp-servers/{server['id']}/tools/delete_everything",
        headers=owner,
        json={"arguments": {}},
    )
    assert rejected.status_code == 403
    assert rejected.json()["error"]["code"] == "MCP_TOOL_NOT_ALLOWED"

    updated = client.patch(
        f"/enterprise/mcp-servers/{server['id']}",
        headers=owner,
        json={"allowed_tools": ["search", "fetch"], "timeout_seconds": 8},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["allowed_tools"] == ["search", "fetch"]

    deleted = client.delete(f"/enterprise/mcp-servers/{server['id']}", headers=owner)
    assert deleted.status_code == 200


def test_schedule_spec_parsing_and_validation() -> None:
    base = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    assert validate_schedule_spec("every:15") == "every:15"
    assert validate_schedule_spec("daily:08:30") == "daily:08:30"
    assert validate_schedule_spec("weekly:1:09:00") == "weekly:1:09:00"
    with pytest.raises(AppError):
        validate_schedule_spec("every:1")
    with pytest.raises(AppError):
        validate_schedule_spec("* * * * *")

    local = next_run_after("daily:08:30", now=base).astimezone(ZoneInfo("Asia/Shanghai"))
    assert (local.hour, local.minute) == (8, 30)
    every = next_run_after("every:30", now=base)
    assert every == base + timedelta(minutes=30)
    weekly = next_run_after("weekly:1:09:00", now=base).astimezone(
        ZoneInfo("Asia/Shanghai")
    )
    assert weekly.isoweekday() == 1
    assert (weekly.hour, weekly.minute) == (9, 0)
    assert weekly > base


def test_weekly_report_job_records_run(client: TestClient) -> None:
    _, _, owner = _register_enterprise(client, username="schedule_admin")
    datasource_id = _upload_csv(client, owner)

    created = client.post(
        "/enterprise/schedules",
        headers=owner,
        json={
            "kind": "weekly_report",
            "datasource_id": datasource_id,
            "schedule_spec": "every:60",
            "config": {},
        },
    )
    assert created.status_code == 201, created.text
    job = created.json()["data"]
    assert job["next_run_at"] is not None

    executed = client.post(f"/enterprise/schedules/{job['id']}/run", headers=owner)
    assert executed.status_code == 200, executed.text
    run = executed.json()["data"]
    assert run["status"] in {"succeeded", "failed"}
    assert run["markdown"]
    assert "智析 ChatBI 周报" in run["markdown"]

    history = client.get(f"/enterprise/schedules/{job['id']}/runs", headers=owner)
    assert history.status_code == 200
    assert history.json()["data"]["total"] == 1

    paused = client.patch(
        f"/enterprise/schedules/{job['id']}", headers=owner, json={"enabled": False}
    )
    assert paused.status_code == 200
    assert paused.json()["data"]["next_run_at"] is None

    assert client.delete(f"/enterprise/schedules/{job['id']}", headers=owner).status_code == 200


def test_schedule_pushes_to_webhook_when_enabled(client: TestClient, monkeypatch) -> None:
    _, _, owner = _register_enterprise(client, username="schedule_push_owner")
    datasource_id = _upload_csv(client, owner)
    hook = client.post(
        "/enterprise/webhooks",
        headers=owner,
        json={"name": "运营群", "url": "https://example.com/hook"},
    )
    assert hook.status_code == 201, hook.text

    captured: list[dict[str, object]] = []

    class _FakeResponse:
        status_code = 200

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> bool:
            return False

        async def post(self, url, json=None):
            captured.append({"url": url, "json": json})
            return _FakeResponse()

    monkeypatch.setattr("application.webhook_service.httpx.AsyncClient", _FakeClient)

    created = client.post(
        "/enterprise/schedules",
        headers=owner,
        json={
            "kind": "anomaly_scan",
            "datasource_id": datasource_id,
            "schedule_spec": "every:60",
            "config": {"push_webhook": True},
        },
    )
    assert created.status_code == 201, created.text
    job = created.json()["data"]
    run = client.post(f"/enterprise/schedules/{job['id']}/run", headers=owner)
    assert run.status_code == 200, run.text
    assert captured, "开启推送的订阅任务执行后应推送 Webhook"
    payload = captured[-1]["json"]
    assert payload["event"].startswith("schedule.")
    assert payload["job"]["id"] == job["id"]
    assert payload["markdown"]

    before = len(captured)
    silent = client.post(
        "/enterprise/schedules",
        headers=owner,
        json={
            "kind": "anomaly_scan",
            "datasource_id": datasource_id,
            "schedule_spec": "every:60",
            "config": {},
        },
    ).json()["data"]
    client.post(f"/enterprise/schedules/{silent['id']}/run", headers=owner)
    assert len(captured) == before


def test_analyst_can_create_subscription(client: TestClient) -> None:
    code, _, _ = _register_enterprise(client, username="sub_owner")
    _, analyst = _join_employee(client, code, "sub_analyst")
    created = client.post(
        "/enterprise/schedules",
        headers=analyst,
        json={
            "kind": "weekly_report",
            "datasource_id": None,
            "schedule_spec": "every:60",
            "config": {"push_webhook": True},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["data"]["config"]["push_webhook"] is True


SALES_HEADER = (
    "order_date,region,channel,order_amount,gross_profit,"
    "customer_segment,payment_status\n"
)
SALES_CSV = (
    SALES_HEADER
    + "2026-01-05,华东,线上,100.00,40.00,企业客户,已回款\n"
    + "2026-01-06,华南,线下,200.00,70.00,个人客户,待回款\n"
    + "2026-02-05,华东,线上,300.00,120.00,企业客户,已回款\n"
    + "2026-02-06,华南,线下,400.00,150.00,个人客户,待回款\n"
).encode("utf-8")


def test_metric_grants_filter_semantic_catalog(client: TestClient) -> None:
    code, _, owner = _register_enterprise(client, username="metric_admin")
    _, analyst = _join_employee(client, code, "metric_analyst")
    response = client.post(
        "/datasources/upload",
        headers=owner,
        data={"type": "csv", "name": "销售语义数据"},
        files={"file": ("sales.csv", SALES_CSV, "text/csv")},
    )
    assert response.status_code == 202, response.text
    datasource_id = response.json()["data"]["id"]

    full = client.get(f"/datasources/{datasource_id}/semantic/catalog", headers=analyst)
    assert full.status_code == 200, full.text
    assert {item["id"] for item in full.json()["data"]["metrics"]} == {
        "sales_amount",
        "gross_profit",
        "order_count",
        "customer_count",
        "avg_order_value",
        "gross_margin",
    }

    granted = client.put(
        "/enterprise/metric-grants",
        headers=owner,
        json={
            "datasource_id": datasource_id,
            "role": "analyst",
            "allowed_metrics": ["sales_amount", "order_count"],
        },
    )
    assert granted.status_code == 200, granted.text

    scoped = client.get(f"/datasources/{datasource_id}/semantic/catalog", headers=analyst)
    assert scoped.status_code == 200
    assert {item["id"] for item in scoped.json()["data"]["metrics"]} == {
        "sales_amount",
        "order_count",
    }

    forbidden = client.post(
        f"/datasources/{datasource_id}/semantic/compile",
        headers=analyst,
        json={"mql": {"metrics": ["gross_margin"], "dimensions": []}},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "METRIC_FORBIDDEN"

    allowed = client.post(
        f"/datasources/{datasource_id}/semantic/compile",
        headers=analyst,
        json={"mql": {"metrics": ["sales_amount"], "dimensions": ["region"]}},
    )
    assert allowed.status_code == 200, allowed.text

    admin_view = client.get(f"/datasources/{datasource_id}/semantic/catalog", headers=owner)
    assert len(admin_view.json()["data"]["metrics"]) == 6


def test_duckdb_and_excel_sources_are_uploadable(client: TestClient, tmp_path) -> None:
    _, _, owner = _register_enterprise(client, username="newtype_admin")

    duckdb_path = tmp_path / "source.duckdb"
    connection = duckdb.connect(str(duckdb_path))
    connection.execute("CREATE TABLE orders (region VARCHAR, amount INTEGER)")
    connection.execute("INSERT INTO orders VALUES ('华东', 100), ('华南', 200)")
    connection.close()
    duck = client.post(
        "/datasources/upload",
        headers=owner,
        data={"type": "duckdb", "name": "DuckDB 文件"},
        files={"file": ("source.duckdb", duckdb_path.read_bytes(), "application/octet-stream")},
    )
    assert duck.status_code == 202, duck.text
    duck_id = duck.json()["data"]["id"]
    detail = client.get(f"/datasources/{duck_id}", headers=owner).json()["data"]
    assert detail["status"] == "schema_ready", detail
    assert detail["schema"]["tables"][0]["name"] == "orders"

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["region", "amount"])
    sheet.append(["华东", 100])
    sheet.append(["华南", 200])
    excel_path = tmp_path / "source.xlsx"
    workbook.save(excel_path)
    excel = client.post(
        "/datasources/upload",
        headers=owner,
        data={"type": "excel", "name": "Excel 文件"},
        files={"file": ("source.xlsx", excel_path.read_bytes(), "application/octet-stream")},
    )
    assert excel.status_code == 202, excel.text
    excel_id = excel.json()["data"]["id"]
    excel_detail = client.get(f"/datasources/{excel_id}", headers=owner).json()["data"]
    assert excel_detail["status"] == "schema_ready", excel_detail
    preview = client.get(
        f"/datasources/{excel_id}/tables/dataset/preview", headers=owner
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["data"]["row_count"] == 2
