from __future__ import annotations

import asyncio

from contracts.status import DataSourceStatus, RunStatus
from metadata.models import DataSourceModel, MessageModel, RunModel, SessionModel

from tests.test_datasources_and_gateway import unwrap


def _seed_branch_source(factory) -> None:
    async def seed() -> None:
        async with factory() as db:
            db.add(
                DataSourceModel(
                    id="ds_branch",
                    name="分支验收数据",
                    description=None,
                    type="csv",
                    source_ref="ds_branch/source.csv",
                    file_size=1,
                    content_hash="hash",
                    schema_cache_json={"datasource_id": "ds_branch", "tables": []},
                    schema_revision=1,
                    status=DataSourceStatus.READY.value,
                )
            )
            await db.flush()
            db.add(
                SessionModel(
                    id="session_source",
                    title="源会话",
                    selected_datasource_id="ds_branch",
                )
            )
            await db.flush()
            db.add(
                MessageModel(
                    id="msg_user",
                    session_id="session_source",
                    datasource_id="ds_branch",
                    role="user",
                    content_text="2026年10月各区域销售额",
                    position=1,
                )
            )
            db.add(
                MessageModel(
                    id="msg_assistant",
                    session_id="session_source",
                    datasource_id="ds_branch",
                    role="assistant",
                    content_text="华东 100，华南 200。",
                    answer_evidence_refs_json=["audit_branch"],
                    position=2,
                )
            )
            await db.flush()
            db.add(
                RunModel(
                    id="run_source",
                    session_id="session_source",
                    datasource_id="ds_branch",
                    user_message_id="msg_user",
                    assistant_message_id="msg_assistant",
                    question="2026年10月各区域销售额",
                    idempotency_key="branch-source",
                    status=RunStatus.SUCCEEDED.value,
                    schema_revision=1,
                    run_timeout_seconds=60,
                )
            )
            await db.commit()

    asyncio.run(seed())


def test_branch_session_copies_context(client) -> None:
    _seed_branch_source(client.app.state.session_factory)

    response = client.post(
        "/sessions/session_source/branch",
        json={"from_run_id": "run_source"},
    )
    assert response.status_code == 201
    branch = unwrap(response)
    assert branch["parent_session_id"] == "session_source"
    assert branch["branched_from_run_id"] == "run_source"
    assert branch["title"] == "源会话 · 分支"
    assert branch["selected_datasource_id"] == "ds_branch"

    messages = unwrap(client.get(f"/sessions/{branch['id']}/messages"))
    assert [item["role"] for item in messages["items"]] == ["user", "assistant"]
    assert messages["items"][1]["answer_evidence_refs"] == ["audit_branch"]


def test_branch_rejects_unknown_source_run(client) -> None:
    _seed_branch_source(client.app.state.session_factory)

    response = client.post(
        "/sessions/session_source/branch",
        json={"from_run_id": "run_missing"},
    )
    assert response.status_code == 404
