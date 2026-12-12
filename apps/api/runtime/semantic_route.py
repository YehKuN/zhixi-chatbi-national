"""运行时语义快路径：命中认证指标时绕过模型，直接编译并只读执行。"""

from __future__ import annotations

import json
import logging

from agent_runtime.contracts import (
    AgentFailure,
    AnalysisOutcome,
    SqlExecutionFailure,
    SqlExecutionRequest,
    SqlExecutionResult,
)
from agent_runtime.ports import CancellationSignal
from application.agent_ports import DataGatewayAgentPort
from application.datalink_client import DataLinkManagementPort
from application.datasource_factory import build_datasource_service
from application.model_runtime import RunDeadline
from application.run_execution import RunExecutionContext
from contracts.datasources import SchemaSummaryRead
from contracts.ids import make_id
from contracts.run_events import RunEventCreate, RunEventType
from contracts.semantic import SemanticQueryRead
from metadata.repositories import RunRepository
from semantic.compiler import compile_semantic_query
from semantic.context import build_context_pack
from semantic.errors import SemanticError
from semantic.formatter import format_semantic_answer
from semantic.loader import get_catalog_registry
from semantic.parser import parse_question
from server.config import Settings
from sqlalchemy.ext.asyncio import AsyncSession

from runtime.run_event_pipeline import RunEventPipeline

logger = logging.getLogger(__name__)
_TOOL_NAME = "query_semantic_metric"


async def try_semantic_route(
    *,
    settings: Settings,
    db: AsyncSession,
    execution: RunExecutionContext,
    schema: SchemaSummaryRead,
    deadline: RunDeadline,
    events: RunEventPipeline,
    cancel: CancellationSignal,
    datalink_client: DataLinkManagementPort | None,
    enterprise_id: str | None = None,
    access_role: str | None = None,
) -> AnalysisOutcome | None:
    """命中高置信度认证指标时返回确定性结果；否则交回原 Agent 路径。"""

    if settings.semantic_router_mode == "off":
        return None
    context = execution.run_context
    registry = get_catalog_registry(str(settings.semantic_catalog_root.resolve()))
    try:
        catalog = registry.match(schema)
    except SemanticError as exc:
        logger.info(
            "Semantic route skipped run_id=%s code=%s reason=%s",
            context.run_id,
            exc.code,
            exc.message,
        )
        return None
    parsed = parse_question(context.question, catalog)
    if not parsed.matched or parsed.query is None:
        logger.info(
            "Semantic route skipped run_id=%s reason=%s",
            context.run_id,
            parsed.reason or "not_matched",
        )
        return None
    if parsed.confidence < settings.semantic_router_min_confidence:
        logger.info(
            "Semantic route skipped run_id=%s reason=low_confidence confidence=%.3f",
            context.run_id,
            parsed.confidence,
        )
        return None
    try:
        compiled = compile_semantic_query(
            catalog,
            parsed.query,
            dialect=schema.dialect,
            schema=schema,
        )
        context_pack = build_context_pack(
            context.question,
            catalog,
            parsed=parsed,
            schema=schema,
        )
        if not context_pack.coverage.ready:
            logger.info(
                "Semantic route blocked run_id=%s missing=%s tokens=%s",
                context.run_id,
                ",".join(context_pack.coverage.missing_slots),
                context_pack.budget.used_tokens,
            )
            return None
    except SemanticError as exc:
        logger.info(
            "Semantic route skipped run_id=%s code=%s reason=%s",
            context.run_id,
            exc.code,
            exc.message,
        )
        return None

    if settings.semantic_router_mode == "shadow":
        logger.info(
            "Semantic route candidate run_id=%s catalog=%s confidence=%.3f "
            "metrics=%s dimensions=%s context_items=%s context_tokens=%s context_ready=%s",
            context.run_id,
            catalog.id,
            parsed.confidence,
            ",".join(parsed.matched_metric_ids),
            ",".join(parsed.matched_dimension_ids),
            len(context_pack.items),
            context_pack.budget.used_tokens,
            context_pack.coverage.ready,
        )
        return None

    datasources = build_datasource_service(
        db,
        settings,
        datalink_client=datalink_client,
        enterprise_id=enterprise_id,
        access_role=access_role,
    )
    gateway = DataGatewayAgentPort(
        datasources=datasources,
        session_id=context.session_id,
        schema_revision=context.schema_revision,
        input_snapshot_path=execution.input_snapshot_path,
        deadline=deadline,
        source_snapshot=execution.source_snapshot,
        source_access=execution.source_access,
    )
    tool_call_id = make_id("tool")
    request = SqlExecutionRequest(
        datasource_id=context.datasource_id,
        run_id=context.run_id,
        tool_call_id=tool_call_id,
        sql=compiled.sql,
        max_rows=min(parsed.query.limit, 500),
    )
    result = await gateway.execute_readonly(request, cancel)
    if isinstance(result, (SqlExecutionFailure, AgentFailure)):
        logger.info(
            "Semantic route execution failed run_id=%s code=%s message=%s",
            context.run_id,
            result.code.value,
            result.message,
        )
        return None
    if not isinstance(result, SqlExecutionResult):
        logger.info("Semantic route returned unexpected result", extra={"run_id": context.run_id})
        return None

    if not await _select_semantic_protocol(db, events, context.run_id):
        return None

    semantic_result = SemanticQueryRead(
        catalog_id=compiled.catalog_id,
        catalog_version=compiled.catalog_version,
        dialect=compiled.dialect,
        sql=compiled.sql,
        columns=result.result.columns,
        rows=result.result.rows,
        row_count=result.result.row_count,
        audit_log_id=result.audit_log_id,
        artifact_id=result.artifact_id,
        elapsed_ms=result.elapsed_ms,
        explanation=compiled.explanation,
    )
    answer = format_semantic_answer(semantic_result)

    await events.append(
        RunEventCreate(
            run_id=context.run_id,
            type=RunEventType.TOOL_CALLED,
            payload={
                "tool_call_id": tool_call_id,
                "tool_name": _TOOL_NAME,
                "turn_no": 1,
            },
        )
    )
    await events.append(
        RunEventCreate(
            run_id=context.run_id,
            type=RunEventType.TOOL_SUCCEEDED,
            payload={
                "tool_call_id": tool_call_id,
                "tool_name": _TOOL_NAME,
                "turn_no": 1,
                "elapsed_ms": result.elapsed_ms,
                "evidence_count": 1,
                "output_summary_json": json.dumps(
                    {
                        "row_count": result.result.row_count,
                        "catalog_id": compiled.catalog_id,
                        "metrics": ",".join(parsed.matched_metric_ids),
                        "dimensions": ",".join(parsed.matched_dimension_ids),
                    },
                    ensure_ascii=False,
                ),
            },
        )
    )
    if result.artifact_id is not None:
        await events.append(
            RunEventCreate(
                run_id=context.run_id,
                type=RunEventType.ARTIFACT_CREATED,
                payload={"artifact_id": result.artifact_id, "artifact_type": "table"},
            )
        )

    return AnalysisOutcome(
        protocol_id="data-analysis",
        answer=answer,
        evidence_refs=[result.audit_log_id],
        completion_kind="completed",
    )


async def _select_semantic_protocol(
    db: AsyncSession,
    events: RunEventPipeline,
    run_id: str,
) -> bool:
    """语义快路径在收尾前写入 Run 协议；失败时回退 Agent。"""

    async with events.transaction(run_id):
        status = await RunRepository(db).select_protocol_if_unset(run_id, "data-analysis")
        if status in {"conflict", "missing"}:
            logger.info(
                "Semantic route cannot select protocol",
                extra={"run_id": run_id, "status": status},
            )
            return False
        if status == "selected":
            await events.append(
                RunEventCreate(
                    run_id=run_id,
                    type=RunEventType.RUN_PROTOCOL_SELECTED,
                    payload={
                        "protocol_id": "data-analysis",
                        "selection_mode": "semantic_router",
                        "planning_mode": "ready",
                    },
                )
            )
            await db.commit()
    await events.notify_committed(run_id)
    return True
