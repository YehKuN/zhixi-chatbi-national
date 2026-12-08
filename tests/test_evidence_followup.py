"""证据优先追问：选中证据进入 Run 上下文、Opening 投影与持久化。"""

from __future__ import annotations

import pytest
from agent_runtime.contracts import (
    ConversationContext,
    DatasourceIdentityProjection,
    SelectedEvidenceProjection,
)
from agent_runtime.conversation_context import opening_context_projection
from application.run_execution import RunExecutionContext
from application.secret_cipher import SecretCipher
from contracts.datasources import SchemaSummaryRead
from contracts.runs import RunCreate, SelectedEvidence
from metadata.database import create_session_factory, create_sqlite_engine
from metadata.models import RunModel
from pydantic import ValidationError
from runtime.run_context_resolver import RunContextResolver
from runtime.run_event_pipeline import RunEventPipeline
from runtime.run_service import RunService
from server.config import Settings

from tests.test_run_service import _seed_ready_run_dependencies


def test_opening_context_projection_carries_selected_evidence() -> None:
    """选中的证据摘要进入 Opening 投影，且不携带 SQL 或原始行数据。"""

    evidence = [
        SelectedEvidenceProjection(
            id="ev_1",
            label="华东营收下降",
            summary="华东区域营收环比减少 27,587 元，是整体下降的主要拖累。",
        )
    ]

    projection = opening_context_projection(
        context=ConversationContext(),
        question="沿着这条证据继续分析",
        identity=DatasourceIdentityProjection(
            name="Demo",
            source_type="csv",
            dialect="duckdb",
            schema_revision=1,
        ),
        schema=SchemaSummaryRead(
            datasource_id="datasource_1",
            dialect="duckdb",
            tables=[],
        ),
        selected_evidence=evidence,
    )

    assert projection.selected_evidence == evidence
    payload = projection.model_dump(mode="json")
    assert payload["selected_evidence"] == [
        {
            "id": "ev_1",
            "label": "华东营收下降",
            "summary": "华东区域营收环比减少 27,587 元，是整体下降的主要拖累。",
        }
    ]


def test_run_create_rejects_more_than_five_evidence_items() -> None:
    """证据数量上限由请求契约强制，避免追问携带无界上下文。"""

    with pytest.raises(ValidationError):
        RunCreate(
            question="继续分析",
            idempotency_key="evidence_limit",
            context_evidence=[
                SelectedEvidence(id=f"ev_{index}", label="证据", summary="摘要")
                for index in range(6)
            ],
        )


@pytest.mark.asyncio
async def test_create_run_persists_and_projects_selected_evidence(
    migrated_settings: Settings,
) -> None:
    """Run 创建时证据同时进入执行上下文与 runs 表，供 Opening 与审计使用。"""

    await _seed_ready_run_dependencies(migrated_settings)
    engine = create_sqlite_engine(migrated_settings.metadata_database_url)
    session_factory = create_session_factory(engine)
    scheduled: list[RunExecutionContext] = []
    try:
        async with session_factory() as db:
            service = RunService(
                db=db,
                resolver=RunContextResolver(
                    db,
                    migrated_settings,
                    SecretCipher(migrated_settings.secret_master_key),
                ),
                events=RunEventPipeline(db),
                schedule=scheduled.append,
            )
            accepted = await service.create(
                "session_1",
                RunCreate(
                    question="沿着选中的证据继续分析",
                    idempotency_key="evidence_1",
                    context_evidence=[
                        SelectedEvidence(
                            id="ev_1",
                            label="华东营收下降",
                            summary="华东区域营收环比减少 27,587 元。",
                        )
                    ],
                ),
            )

            assert len(scheduled) == 1
            assert [item.id for item in scheduled[0].run_context.context_evidence] == ["ev_1"]

            row = await db.get(RunModel, accepted.run_id)
            assert row is not None
            assert row.context_evidence_json == [
                {
                    "id": "ev_1",
                    "label": "华东营收下降",
                    "summary": "华东区域营收环比减少 27,587 元。",
                }
            ]
    finally:
        await engine.dispose()
