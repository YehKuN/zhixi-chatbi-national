"""个人关注、预警监控与企业 Webhook。"""

from __future__ import annotations

import time

from application.dataset_overview import DatasetOverviewService
from contracts.errors import AppError, ErrorCode
from fastapi.testclient import TestClient

ADMIN_PASSWORD = "AdminPass123"
CSV_CONTENT = (
    "region,amount,order_date\n"
    "华东,100,2026-01-05\n"
    "华南,200,2026-01-06\n"
    "华东,300,2026-02-05\n"
    "华南,400,2026-02-06\n"
).encode()
# 带一个空单元格，稳定触发 missing_cells 预警，用于覆盖监控的数值比较分支。
CSV_WITH_GAP = (
    "region,amount,order_date\n"
    "华东,100,2026-01-05\n"
    "华南,,2026-01-06\n"
    "华东,300,2026-02-05\n"
    "华南,400,2026-02-06\n"
).encode()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register(client: TestClient, username: str) -> tuple[str, dict[str, str]]:
    response = client.post(
        "/auth/enterprises/register",
        json={
            "company_name": f"{username} 科技",
            "industry": "企业服务",
            "company_size": "51-200 人",
            "contact_name": "联系人",
            "contact_phone": "13800000000",
            "contact_email": None,
            "username": username,
            "display_name": "关注管理员",
            "password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    return data["enterprise"]["code"], _bearer(data["token"])


def _join(client: TestClient, code: str, username: str) -> dict[str, str]:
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
    return _bearer(response.json()["data"]["token"])


def _upload(
    client: TestClient,
    headers: dict[str, str],
    content: bytes = CSV_CONTENT,
) -> str:
    response = client.post(
        "/datasources/upload",
        headers=headers,
        data={"type": "csv", "name": "关注测试数据"},
        files={"file": ("orders.csv", content, "text/csv")},
    )
    assert response.status_code == 202, response.text
    datasource_id = str(response.json()["data"]["id"])
    # 上传是异步检查，监控检查依赖 overview，必须等数据源进入可分析状态。
    for _ in range(100):
        detail = client.get(f"/datasources/{datasource_id}", headers=headers)
        if detail.status_code == 200 and detail.json()["data"]["status"] in {
            "schema_ready",
            "ready",
        }:
            client.patch(
                f"/datasources/{datasource_id}/mask-fields",
                headers=headers,
                json={"mask_fields": []},
            )
            return datasource_id
        time.sleep(0.1)
    raise AssertionError("数据源未在预期时间内就绪")


def _create_monitor(
    client: TestClient,
    headers: dict[str, str],
    datasource_id: str,
    *,
    code: str = "group_low",
    subject: str = "华东",
    threshold: float = 10,
):
    return client.post(
        "/me/monitors",
        headers=headers,
        json={
            "datasource_id": datasource_id,
            "alert_code": code,
            "alert_subject": subject,
            "title": f"「{subject}」预警",
            "threshold_pct": threshold,
            "schedule_spec": "daily:09:00",
        },
    )


def test_favorite_is_idempotent_and_deletable(client: TestClient) -> None:
    _, headers = _register(client, "fav_admin")
    payload = {
        "target_type": "alert",
        "target_key": "ds_1::「华东」转化率偏低",
        "title": "「华东」转化率偏低",
        "subtitle": "关注测试数据",
    }
    first = client.post("/me/favorites", headers=headers, json=payload)
    second = client.post("/me/favorites", headers=headers, json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["data"]["id"] == second.json()["data"]["id"]

    listed = client.get("/me/favorites", headers=headers).json()["data"]
    assert listed["total"] == 1

    deleted = client.delete(
        f"/me/favorites/{first.json()['data']['id']}", headers=headers
    )
    assert deleted.json()["data"]["deleted"] is True
    assert client.get("/me/favorites", headers=headers).json()["data"]["total"] == 0


def test_favorites_are_isolated_between_users(client: TestClient) -> None:
    code, admin = _register(client, "fav_owner")
    other = _join(client, code, "fav_other")
    created = client.post(
        "/me/favorites",
        headers=admin,
        json={"target_type": "report", "target_key": "rep_1", "title": "月度简报"},
    ).json()["data"]

    assert client.delete(f"/me/favorites/{created['id']}", headers=other).json()["data"][
        "deleted"
    ] is False
    assert client.get("/me/favorites", headers=other).json()["data"]["total"] == 0
    assert client.get("/me/favorites", headers=admin).json()["data"]["total"] == 1


def test_monitor_create_list_and_duplicate(client: TestClient) -> None:
    _, headers = _register(client, "mon_admin")
    datasource_id = _upload(client, headers)

    created = _create_monitor(client, headers, datasource_id)
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["state"] == "active"
    assert data["datasource_name"] == "关注测试数据"

    duplicated = _create_monitor(client, headers, datasource_id)
    assert duplicated.status_code == 409

    listed = client.get("/me/monitors", headers=headers).json()["data"]
    assert listed["total"] == 1


def test_monitor_check_reports_ok_then_changed(client: TestClient) -> None:
    _, headers = _register(client, "mon_check")
    datasource_id = _upload(client, headers, CSV_WITH_GAP)
    overview = client.get(
        f"/datasources/{datasource_id}/overview", headers=headers
    ).json()["data"]
    assert overview["alerts"], "缺失单元格应产生一条预警"
    alert = overview["alerts"][0]
    assert alert["code"] is not None, "预警应带结构化指纹"

    monitor_id = _create_monitor(
        client,
        headers,
        datasource_id,
        code=alert["code"],
        subject=alert["subject"] or "",
        threshold=0,
    ).json()["data"]["id"]

    first = client.post(f"/me/monitors/{monitor_id}/check", headers=headers).json()["data"]
    assert first["status"] == "ok", first["summary"]
    assert first["value"] is not None

    # 阈值设为 0 时，只要两次检查数值相同也会判定为变化，用于稳定覆盖 changed 分支。
    second = client.post(f"/me/monitors/{monitor_id}/check", headers=headers).json()["data"]
    assert second["status"] == "changed", second["summary"]

    runs = client.get(f"/me/monitors/{monitor_id}/runs", headers=headers).json()["data"]
    assert runs["total"] >= 2


def test_monitor_check_reports_resolved_for_missing_alert(client: TestClient) -> None:
    _, headers = _register(client, "mon_resolved")
    datasource_id = _upload(client, headers)
    monitor_id = _create_monitor(
        client, headers, datasource_id, code="group_low", subject="不存在的分组"
    ).json()["data"]["id"]

    result = client.post(f"/me/monitors/{monitor_id}/check", headers=headers).json()["data"]
    assert result["status"] == "resolved", result["summary"]


def test_monitor_check_reports_failed_when_overview_breaks(
    client: TestClient, monkeypatch
) -> None:
    _, headers = _register(client, "mon_failed")
    datasource_id = _upload(client, headers)
    monitor_id = _create_monitor(client, headers, datasource_id).json()["data"]["id"]

    async def _boom(self, datasource_id: str, *, refresh: bool = False):
        raise AppError(ErrorCode.DATASOURCE_NOT_READY, "数据源不可用", status_code=409)

    monkeypatch.setattr(DatasetOverviewService, "get", _boom)
    result = client.post(f"/me/monitors/{monitor_id}/check", headers=headers).json()["data"]
    assert result["status"] == "failed"
    assert "数据源不可用" in result["summary"]


def test_monitor_pause_and_delete(client: TestClient) -> None:
    _, headers = _register(client, "mon_state")
    datasource_id = _upload(client, headers)
    monitor_id = _create_monitor(client, headers, datasource_id).json()["data"]["id"]

    paused = client.patch(
        f"/me/monitors/{monitor_id}", headers=headers, json={"state": "paused"}
    ).json()["data"]
    assert paused["state"] == "paused"

    assert client.delete(f"/me/monitors/{monitor_id}", headers=headers).json()["data"][
        "deleted"
    ] is True
    assert client.get("/me/monitors", headers=headers).json()["data"]["total"] == 0


def test_summary_counts_favorites_and_monitors(client: TestClient) -> None:
    _, headers = _register(client, "me_summary")
    datasource_id = _upload(client, headers)
    _create_monitor(client, headers, datasource_id)
    client.post(
        "/me/favorites",
        headers=headers,
        json={"target_type": "session", "target_key": "sess_1", "title": "会话"},
    )

    summary = client.get("/me/summary", headers=headers).json()["data"]
    assert summary["favorites"]["session"] == 1
    assert summary["monitors_active"] == 1


def test_webhook_masks_url_and_rejects_private_hosts(client: TestClient) -> None:
    _, headers = _register(client, "hook_admin")
    created = client.post(
        "/enterprise/webhooks",
        headers=headers,
        json={"name": "钉钉群", "url": "https://oapi.example.com/robot/send?access_token=secret"},
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert "secret" not in data["url_masked"]
    assert data["url_masked"].endswith("access_token=****")

    loopback = client.post(
        "/enterprise/webhooks",
        headers=headers,
        json={"name": "本地", "url": "http://127.0.0.1:9000/hook"},
    )
    assert loopback.status_code == 422

    invalid_scheme = client.post(
        "/enterprise/webhooks",
        headers=headers,
        json={"name": "文件", "url": "ftp://example.com/hook"},
    )
    assert invalid_scheme.status_code == 422


def test_webhook_requires_enterprise_admin(client: TestClient) -> None:
    code, _ = _register(client, "hook_owner")
    analyst = _join(client, code, "hook_analyst")
    response = client.post(
        "/enterprise/webhooks",
        headers=analyst,
        json={"name": "越权", "url": "https://example.com/hook"},
    )
    assert response.status_code == 403


def test_webhook_not_found_on_test_push(client: TestClient) -> None:
    _, headers = _register(client, "hook_missing")
    response = client.post("/enterprise/webhooks/hook_missing/test", headers=headers)
    assert response.status_code == 404


def test_webhook_test_push_records_failure(client: TestClient, monkeypatch) -> None:
    _, headers = _register(client, "hook_send")
    created = client.post(
        "/enterprise/webhooks",
        headers=headers,
        json={"name": "不可达", "url": "https://example.com/hook"},
    ).json()["data"]

    class _FailingClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> bool:
            return False

        async def post(self, *args, **kwargs):
            raise RuntimeError("connection refused")

    monkeypatch.setattr(
        "application.webhook_service.httpx.AsyncClient", _FailingClient
    )
    result = client.post(
        f"/enterprise/webhooks/{created['id']}/test", headers=headers
    ).json()["data"]
    assert result["ok"] is False
    assert "connection refused" in (result["error"] or "")

    listed = client.get("/enterprise/webhooks", headers=headers).json()["data"]["items"][0]
    assert listed["last_status"] == "failed"
