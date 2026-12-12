"""P1-2 企业治理：三角色守卫、月度配额、审计导出、API Key 与 /v1 出口。"""

from __future__ import annotations

from fastapi.testclient import TestClient

ADMIN_PASSWORD = "AdminPass123"
PLATFORM_ADMIN = {"username": "admin", "password": "AdminConsolePass123"}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_enterprise(
    client: TestClient,
    *,
    company_name: str,
    username: str,
) -> tuple[str, str, dict[str, str]]:
    response = client.post(
        "/auth/enterprises/register",
        json={
            "company_name": company_name,
            "industry": "企业服务",
            "company_size": "51-200 人",
            "contact_name": "测试联系人",
            "contact_phone": "13800000000",
            "contact_email": None,
            "username": username,
            "display_name": "测试管理员",
            "password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    return data["enterprise"]["code"], data["user"]["id"], _bearer(data["token"])


def _join_employee(
    client: TestClient, enterprise_code: str, username: str
) -> tuple[str, dict[str, str]]:
    response = client.post(
        "/auth/employees/register",
        json={
            "enterprise_code": enterprise_code,
            "username": username,
            "display_name": "测试分析师",
            "password": ADMIN_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    return data["user"]["id"], _bearer(data["token"])


def _platform_admin_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/admin/login", json=PLATFORM_ADMIN)
    assert response.status_code == 200, response.text
    return _bearer(response.json()["data"]["token"])


def _set_role(client: TestClient, admin: dict[str, str], user_id: str, role: str):
    return client.patch(f"/admin/users/{user_id}/role", headers=admin, json={"role": role})


def _enterprise_id_by_code(client: TestClient, admin: dict[str, str], code: str) -> str:
    response = client.get("/admin/enterprises", headers=admin)
    assert response.status_code == 200, response.text
    for item in response.json()["data"]["items"]:
        if item["code"] == code:
            return str(item["id"])
    raise AssertionError(f"未找到企业 {code}")


def _create_session(client: TestClient, headers: dict[str, str], title: str) -> str:
    response = client.post("/sessions", headers=headers, json={"title": title})
    assert response.status_code == 201, response.text
    return str(response.json()["data"]["id"])


def test_viewer_reads_but_cannot_write(client: TestClient) -> None:
    code, _, owner = _register_enterprise(
        client, company_name="治理测试科技有限公司", username="gov_admin"
    )
    viewer_id, viewer = _join_employee(client, code, "gov_viewer")
    platform_admin = _platform_admin_headers(client)

    changed = _set_role(client, platform_admin, viewer_id, "viewer")
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["role"] == "viewer"

    assert client.get("/sessions", headers=viewer).status_code == 200
    assert client.get("/datasources", headers=viewer).status_code == 200

    blocked = client.post("/sessions", headers=viewer, json={"title": "查看者越权"})
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "ROLE_FORBIDDEN"
    assert client.post(
        "/datasources/upload",
        headers=viewer,
        data={"type": "csv", "name": "越权上传"},
        files={"file": ("a.csv", b"id,amount\n1,1\n", "text/csv")},
    ).status_code == 403
    assert client.get("/enterprise/usage", headers=viewer).status_code == 200
    assert client.get("/enterprise/audit/export", headers=viewer).status_code == 403

    analyst_id, analyst = _join_employee(client, code, "gov_analyst")
    assert analyst_id != viewer_id
    assert _create_session(client, analyst, "分析师新建会话")
    assert client.get("/enterprise/audit/export", headers=analyst).status_code == 200

    assert _create_session(client, owner, "管理员新建会话")


def test_last_admin_cannot_be_downgraded(client: TestClient) -> None:
    _, owner_id, _ = _register_enterprise(
        client, company_name="末位管理员科技有限公司", username="last_admin"
    )
    platform_admin = _platform_admin_headers(client)

    response = _set_role(client, platform_admin, owner_id, "analyst")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ADMIN_ACTION_REJECTED"


def test_api_key_scopes_and_revocation(client: TestClient) -> None:
    _, _, owner = _register_enterprise(
        client, company_name="接口密钥科技有限公司", username="key_admin"
    )
    code, _, _ = _register_enterprise(
        client, company_name="接口密钥二号科技有限公司", username="key_admin_2"
    )
    other = _join_employee(client, code, "key_other")[1]

    read_only = client.post(
        "/enterprise/api-keys", headers=owner, json={"name": "只读密钥", "scopes": ["read"]}
    )
    assert read_only.status_code == 201, read_only.text
    read_key = read_only.json()["data"]["key"]
    assert read_key.startswith("zx_")
    assert read_only.json()["data"]["prefix"] == read_key[:12]

    read_headers = {"X-API-Key": read_key}
    assert client.get("/sessions", headers=read_headers).status_code == 200
    read_write_blocked = client.post(
        "/sessions", headers=read_headers, json={"title": "只读密钥越权"}
    )
    assert read_write_blocked.status_code == 403

    read_write = client.post(
        "/enterprise/api-keys",
        headers=owner,
        json={"name": "读写密钥", "scopes": ["read", "write"]},
    )
    assert read_write.status_code == 201, read_write.text
    write_headers = {"X-API-Key": read_write.json()["data"]["key"]}
    assert _create_session(client, write_headers, "密钥新建会话")

    listed = client.get("/enterprise/api-keys", headers=owner)
    assert listed.status_code == 200
    assert {item["name"] for item in listed.json()["data"]["items"]} == {"只读密钥", "读写密钥"}
    assert all("key" not in item for item in listed.json()["data"]["items"])

    api_key_id = read_write.json()["data"]["id"]
    revoked = client.delete(f"/enterprise/api-keys/{api_key_id}", headers=owner)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["data"]["revoked"] is True
    assert client.get("/sessions", headers=write_headers).status_code == 401

    assert client.get("/enterprise/api-keys", headers=other).status_code == 403
    assert client.delete(f"/enterprise/api-keys/{api_key_id}", headers=other).status_code == 403


def test_api_key_is_scoped_to_its_enterprise(client: TestClient) -> None:
    _, _, owner_a = _register_enterprise(
        client, company_name="密钥甲方科技有限公司", username="key_scope_a"
    )
    _, _, owner_b = _register_enterprise(
        client, company_name="密钥乙方科技有限公司", username="key_scope_b"
    )
    created = client.post(
        "/enterprise/api-keys", headers=owner_a, json={"name": "甲方密钥"}
    )
    assert created.status_code == 201, created.text
    key_headers = {"X-API-Key": created.json()["data"]["key"]}
    session_a = _create_session(client, key_headers, "甲方密钥会话")

    assert client.get("/sessions", headers=owner_b).json()["data"]["items"] == []
    assert client.get(f"/sessions/{session_a}", headers=owner_b).status_code == 404


def test_monthly_run_quota_blocks_new_runs(client: TestClient) -> None:
    code, _, owner = _register_enterprise(
        client, company_name="配额测试科技有限公司", username="quota_admin"
    )
    platform_admin = _platform_admin_headers(client)
    enterprise_id = _enterprise_id_by_code(client, platform_admin, code)
    session_id = _create_session(client, owner, "配额会话")

    quota = client.patch(
        f"/admin/enterprises/{enterprise_id}/quota",
        headers=platform_admin,
        json={"monthly_run_quota": 0, "monthly_token_quota": None},
    )
    assert quota.status_code == 200, quota.text
    assert quota.json()["data"]["monthly_run_quota"] == 0

    usage = client.get("/enterprise/usage", headers=owner)
    assert usage.status_code == 200, usage.text
    assert usage.json()["data"]["runs_used"] == 0
    assert usage.json()["data"]["remaining_runs"] == 0

    blocked = client.post(
        f"/sessions/{session_id}/runs",
        headers=owner,
        json={"question": "配额耗尽后仍要分析", "idempotency_key": "quota-run-1"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "QUOTA_EXCEEDED"

    cleared = client.patch(
        f"/admin/enterprises/{enterprise_id}/quota",
        headers=platform_admin,
        json={"monthly_run_quota": None, "monthly_token_quota": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["monthly_run_quota"] is None

    allowed = client.post(
        f"/sessions/{session_id}/runs",
        headers=owner,
        json={"question": "取消配额后重新分析", "idempotency_key": "quota-run-2"},
    )
    assert allowed.status_code != 429


def test_audit_export_returns_enterprise_csv(client: TestClient) -> None:
    _, _, owner = _register_enterprise(
        client, company_name="审计导出科技有限公司", username="audit_admin"
    )
    _create_session(client, owner, "审计会话")

    response = client.get("/enterprise/audit/export", headers=owner)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    body = response.content.decode("utf-8")
    assert body.startswith("\ufeff")
    header = body.lstrip("\ufeff").splitlines()[0]
    assert header.startswith("run_id,session_id,session_title,question,status")
    assert "original_sql" not in header


def test_public_api_requires_auth_and_datasource(client: TestClient) -> None:
    assert client.post(
        "/v1/ask", json={"question": "未登录问数", "idempotency_key": "public-1"}
    ).status_code == 401

    _, _, owner = _register_enterprise(
        client, company_name="开放接口科技有限公司", username="public_admin"
    )
    read_only = client.post(
        "/enterprise/api-keys", headers=owner, json={"name": "只读", "scopes": ["read"]}
    )
    read_headers = {"X-API-Key": read_only.json()["data"]["key"]}
    assert client.post(
        "/v1/ask",
        headers=read_headers,
        json={"question": "只读密钥问数", "idempotency_key": "public-2"},
    ).status_code == 403

    write_only = client.post(
        "/enterprise/api-keys",
        headers=owner,
        json={"name": "读写", "scopes": ["read", "write"]},
    )
    write_headers = {"X-API-Key": write_only.json()["data"]["key"]}
    missing_datasource = client.post(
        "/v1/ask",
        headers=write_headers,
        json={"question": "缺少数据源", "idempotency_key": "public-3"},
    )
    assert missing_datasource.status_code == 422
    assert missing_datasource.json()["error"]["code"] == "VALIDATION_ERROR"

    assert client.get("/v1/runs/run_missing", headers=write_headers).status_code == 404
