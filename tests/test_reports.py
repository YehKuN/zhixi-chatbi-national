"""报告工作台：保存已完成 Run、列表、详情与匿名分享。"""

from __future__ import annotations

import asyncio

from contracts.status import DataSourceStatus, RunStatus
from metadata.models import DataSourceModel, MessageModel, RunModel, SessionModel

from tests.test_datasources_and_gateway import unwrap

EVIDENCE_SNAPSHOT = {
    "version": 1,
    "materials": [
        {
            "number": 1,
            "kind": "table",
            "title": "区域销售额",
            "content": "华东 100，华南 200",
            "sources": [{"kind": "audit", "ref_id": "audit_report", "label": "只读查询"}],
        }
    ],
    "cited_numbers": [1],
    "invalid_numbers": [],
}


def _seed_report_run(factory, *, status: str = RunStatus.SUCCEEDED.value) -> None:
    async def seed() -> None:
        async with factory() as db:
            db.add(
                DataSourceModel(
                    id="ds_report",
                    name="报告验收数据",
                    description=None,
                    type="csv",
                    source_ref="ds_report/source.csv",
                    file_size=1,
                    content_hash="hash",
                    schema_cache_json={"datasource_id": "ds_report", "tables": []},
                    schema_revision=1,
                    status=DataSourceStatus.READY.value,
                )
            )
            await db.flush()
            db.add(
                SessionModel(
                    id="session_report",
                    title="报告会话",
                    selected_datasource_id="ds_report",
                )
            )
            await db.flush()
            db.add(
                MessageModel(
                    id="msg_report_user",
                    session_id="session_report",
                    datasource_id="ds_report",
                    role="user",
                    content_text="2026年10月各区域销售额",
                    position=1,
                )
            )
            db.add(
                MessageModel(
                    id="msg_report_assistant",
                    session_id="session_report",
                    datasource_id="ds_report",
                    role="assistant",
                    content_text="10 月华东 100，华南 200。",
                    answer_evidence_snapshot_json=EVIDENCE_SNAPSHOT,
                    position=2,
                )
            )
            await db.flush()
            db.add(
                RunModel(
                    id="run_report",
                    session_id="session_report",
                    datasource_id="ds_report",
                    user_message_id="msg_report_user",
                    assistant_message_id=(
                        "msg_report_assistant"
                        if status == RunStatus.SUCCEEDED.value
                        else None
                    ),
                    question="2026年10月各区域销售额",
                    idempotency_key="report-source",
                    status=status,
                    schema_revision=1,
                    run_timeout_seconds=60,
                )
            )
            await db.commit()

    asyncio.run(seed())


def test_save_report_snapshots_answer_and_evidence(client) -> None:
    _seed_report_run(client.app.state.session_factory)

    response = client.post(
        "/sessions/session_report/reports",
        json={"run_id": "run_report"},
    )
    assert response.status_code == 201
    report = unwrap(response)
    assert report["title"] == "2026年10月各区域销售额"
    assert report["content_md"] == "10 月华东 100，华南 200。"
    assert report["evidence"]["materials"][0]["title"] == "区域销售额"
    assert report["run_id"] == "run_report"
    assert len(report["share_token"]) >= 24

    listed = unwrap(client.get("/reports"))
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == report["id"]

    detail = unwrap(client.get(f"/reports/{report['id']}"))
    assert detail["share_token"] == report["share_token"]


def test_shared_report_hides_internal_ids(client) -> None:
    _seed_report_run(client.app.state.session_factory)
    created = unwrap(
        client.post("/sessions/session_report/reports", json={"run_id": "run_report"})
    )

    response = client.get(f"/reports/shared/{created['share_token']}")
    assert response.status_code == 200
    shared = unwrap(response)
    assert shared["title"] == "2026年10月各区域销售额"
    assert shared["content_md"] == "10 月华东 100，华南 200。"
    assert "id" not in shared
    assert "session_id" not in shared
    assert "share_token" not in shared

    missing = client.get("/reports/shared/not-a-real-token")
    assert missing.status_code == 404


def test_save_report_requires_finished_run(client) -> None:
    _seed_report_run(client.app.state.session_factory, status=RunStatus.RUNNING.value)

    response = client.post(
        "/sessions/session_report/reports",
        json={"run_id": "run_report"},
    )
    assert response.status_code == 409

    unknown = client.post(
        "/sessions/session_report/reports",
        json={"run_id": "run_missing"},
    )
    assert unknown.status_code == 404
