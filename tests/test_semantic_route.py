from __future__ import annotations

from types import SimpleNamespace

from agent_runtime.contracts import RunContext
from application.run_execution import RunExecutionContext
from contracts.datasources import (
    SchemaColumnRead,
    SchemaSummaryRead,
    SchemaTableRead,
    SqlExecutionRead,
)
from contracts.run_events import RunEventType
from contracts.runs import ModelRuntimeSnapshot
from contracts.status import DataSourceStatus, RunStatus
from metadata.database import create_session_factory, create_sqlite_engine
from metadata.models import DataSourceModel, RunModel, SessionModel
from runtime.run_event_pipeline import RunEventPipeline
from runtime.semantic_route import try_semantic_route

_COLUMNS = [
    "order_id",
    "order_date",
    "region",
    "city",
    "customer_id",
    "customer_name",
    "product",
    "customer_segment",
    "channel",
    "order_time",
    "order_amount",
    "cost_amount",
    "gross_profit",
    "payment_status",
    "sales_rep",
]


def _schema() -> SchemaSummaryRead:
    return SchemaSummaryRead(
        datasource_id="ds_semantic",
        dialect="duckdb",
        tables=[
            SchemaTableRead(
                name="dataset",
                columns=[
                    SchemaColumnRead(name=item, type="TEXT", nullable=True)
                    for item in _COLUMNS
                ],
            )
        ],
    )


class _FakeDataSources:
    def __init__(self, schema: SchemaSummaryRead) -> None:
        self._schema = schema

    async def get(self, datasource_id: str):
        return SimpleNamespace(
            id=datasource_id,
            status=DataSourceStatus.READY,
            schema_revision=1,
            schema_summary=self._schema,
        )

    async def run_agent_sql(self, **kwargs):
        return SqlExecutionRead(
            columns=["sales_amount", "region"],
            rows=[["100.00", "华东"]],
            row_count=1,
            audit_log_id="audit_semantic",
            artifact_id="artifact_semantic",
            elapsed_ms=7,
        )


class _Deadline:
    def remaining_seconds(self) -> float:
        return 60


def _context() -> RunContext:
    return RunContext(
        run_id="run_semantic",
        session_id="session_semantic",
        datasource_id="ds_semantic",
        model_profile_id="profile_semantic",
        model_name="deepseek-flash",
        schema_revision=1,
        question="2026年10月各区域销售额排名",
    )


def _execution() -> RunExecutionContext:
    return RunExecutionContext(
        run_context=_context(),
        model=ModelRuntimeSnapshot(
            profile_id="profile_semantic",
            provider="openai-compatible",
            model_name="deepseek-flash",
            base_url="http://example.com/v1",
            temperature=0,
            run_timeout_seconds=60,
            final_output_mode="markdown",
            model_capability_fingerprint="a" * 64,
        ),
        api_key="test-key",
        sandbox_image="chatbi-analysis:0.1.0",
        input_snapshot_path=None,
    )


async def test_semantic_route_executes_and_selects_protocol(migrated_settings, monkeypatch) -> None:
    settings = migrated_settings.model_copy(
        update={"semantic_router_mode": "on", "semantic_router_min_confidence": 0.7}
    )
    schema = _schema()
    engine = create_sqlite_engine(settings.metadata_database_url)
    factory = create_session_factory(engine)
    fake_datasources = _FakeDataSources(schema)
    monkeypatch.setattr(
        "runtime.semantic_route.build_datasource_service",
        lambda *args, **kwargs: fake_datasources,
    )

    async with factory() as db:
        db.add(
            DataSourceModel(
                id="ds_semantic",
                name="语义验收数据",
                description=None,
                type="csv",
                source_ref="ds_semantic/source.csv",
                file_size=1,
                content_hash="hash",
                schema_cache_json=schema.model_dump(mode="json"),
                schema_revision=1,
                status=DataSourceStatus.READY.value,
            )
        )
        await db.flush()
        db.add(
            SessionModel(
                id="session_semantic",
                title="语义验收",
                selected_datasource_id="ds_semantic",
            )
        )
        await db.flush()
        db.add(
            RunModel(
                id="run_semantic",
                session_id="session_semantic",
                datasource_id="ds_semantic",
                question="2026年10月各区域销售额排名",
                idempotency_key="semantic-key",
                status=RunStatus.RUNNING.value,
                schema_revision=1,
                run_timeout_seconds=60,
            )
        )
        await db.commit()
        events = RunEventPipeline(db)

        outcome = await try_semantic_route(
            settings=settings,
            db=db,
            execution=_execution(),
            schema=schema,
            deadline=_Deadline(),
            events=events,
            cancel=SimpleNamespace(is_cancelled=lambda: False),
            datalink_client=None,
        )

        assert outcome is not None
        assert "销售额" in outcome.answer
        assert outcome.evidence_refs == ["audit_semantic"]
        run = await db.get(RunModel, "run_semantic")
        assert run is not None
        assert run.protocol_id == "data-analysis"
        stored = await events.list_after("run_semantic", after_seq=0)
        types = {item.type for item in stored}
        assert RunEventType.RUN_PROTOCOL_SELECTED in types
        assert RunEventType.TOOL_SUCCEEDED in types
        assert RunEventType.ARTIFACT_CREATED in types
