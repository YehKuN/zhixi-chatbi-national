from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """生成带 UTC 时区的当前时间，供所有 Metadata 时间列使用。"""

    return datetime.now(UTC)


class Base(DeclarativeBase):
    """所有 SQLAlchemy Metadata 模型的声明基类。"""

    pass


class TimestampMixin:
    """为需要审计创建与更新时间的模型提供统一时间列。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class DataSourceModel(TimestampMixin, Base):
    """数据源 Metadata：保存受控文件引用、检查快照和删除 tombstone。"""

    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint("schema_revision >= 0", name="ck_data_sources_schema_revision"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    enterprise_id: Mapped[str | None] = mapped_column(
        ForeignKey("enterprises.id", ondelete="RESTRICT"), index=True
    )
    source_ref: Mapped[str | None] = mapped_column(String(500), unique=True)
    source_kind: Mapped[str] = mapped_column(
        String(20), default="file", server_default="file", nullable=False
    )
    connection_config_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    credential_ref: Mapped[str | None] = mapped_column(
        ForeignKey("secrets.id", ondelete="RESTRICT")
    )
    connection_fingerprint: Mapped[str | None] = mapped_column(String(64))
    connection_revision: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    inspection_id: Mapped[str | None] = mapped_column(String(120))
    file_size: Mapped[int | None] = mapped_column(Integer)
    content_hash: Mapped[str | None] = mapped_column(String(128))
    schema_cache_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    schema_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mask_fields_json: Mapped[list[str] | None] = mapped_column(JSON)
    mask_fields_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="uploaded", nullable=False)
    datalink_build_id: Mapped[str | None] = mapped_column(String(120))
    datalink_graph_version: Mapped[str | None] = mapped_column(String(120))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    last_error_message: Mapped[str | None] = mapped_column(Text)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SecretModel(TimestampMixin, Base):
    __tablename__ = "secrets"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    encrypted_value: Mapped[str] = mapped_column(Text, nullable=False)


class ConnectionGrantModel(Base):
    """Hashed short-lived authorization bound to one rebuild and one consumer Build."""

    __tablename__ = "connection_grants"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE"), index=True
    )
    rebuild_key: Mapped[str] = mapped_column(String(120), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    schema_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    connection_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    build_id: Mapped[str | None] = mapped_column(String(120))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelProfileModel(TimestampMixin, Base):
    __tablename__ = "model_profiles"
    __table_args__ = (
        Index(
            "uq_model_profiles_enterprise_active",
            "enterprise_id",
            "is_active",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
        CheckConstraint(
            "final_output_mode IS NULL OR "
            "final_output_mode IN ('markdown', 'json_schema', 'json_object', 'submit_answer')",
            name="ck_model_profiles_final_output_mode",
        ),
        CheckConstraint(
            "reasoning_mode IN ('default', 'disabled', 'high', 'max')",
            name="ck_model_profiles_reasoning_mode",
        ),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    enterprise_id: Mapped[str | None] = mapped_column(
        ForeignKey("enterprises.id", ondelete="RESTRICT"), index=True
    )
    temperature: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    run_timeout_seconds: Mapped[int] = mapped_column(Integer, default=600, nullable=False)
    secret_ref: Mapped[str | None] = mapped_column(ForeignKey("secrets.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(40), default="created", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tool_calling_supported: Mapped[bool | None] = mapped_column(Boolean)
    final_output_mode: Mapped[str | None] = mapped_column(String(30))
    capability_contract_version: Mapped[str | None] = mapped_column(String(40))
    capability_fingerprint: Mapped[str | None] = mapped_column(String(128))
    capability_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    context_window_tokens: Mapped[int | None] = mapped_column(Integer)
    reasoning_mode: Mapped[str] = mapped_column(String(20), default="default", nullable=False)


class SessionModel(TimestampMixin, Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    enterprise_id: Mapped[str | None] = mapped_column(
        ForeignKey("enterprises.id", ondelete="RESTRICT"), index=True
    )
    selected_datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL")
    )
    parent_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("sessions.id", ondelete="SET NULL"), index=True
    )
    branched_from_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL")
    )
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SessionPreferencesModel(TimestampMixin, Base):
    """Session 级安全偏好；偏好不绑定 DataSource，也不依赖 Run 成功。"""

    __tablename__ = "session_preferences"

    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    through_message_position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    preferences_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DatasourceConversationStateModel(TimestampMixin, Base):
    """当前 Session + DataSource 的唯一 pending clarification。"""

    __tablename__ = "conversation_context_states"
    __table_args__ = (
        Index("ix_conversation_context_states_active", "session_id", "datasource_id", "revision"),
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True
    )
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pending_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    pending_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class HistoricalAnswerSummaryModel(TimestampMixin, Base):
    """按 Run 不可变追加的安全历史答案摘要。"""

    __tablename__ = "historical_answer_summaries"
    __table_args__ = (
        UniqueConstraint("source_run_id", name="uq_historical_answer_summaries_source_run"),
        Index(
            "ix_historical_answer_summaries_session_datasource_finished",
            "session_id",
            "datasource_id",
            "source_run_finished_at",
            "source_run_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    source_run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    source_run_finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    topic: Mapped[str] = mapped_column(String(300), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    provenance: Mapped[str] = mapped_column(
        String(40), nullable=False, default="historical_answer_summary"
    )
    data_freshness: Mapped[str] = mapped_column(String(40), nullable=False)


class MessageModel(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("session_id", "position", name="uq_messages_position"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    # 旧消息允许为空；空来源不能进入新的数据分析 Prompt。
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL")
    )
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_sections_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    answer_evidence_refs_json: Mapped[list[str] | None] = mapped_column(JSON)
    answer_evidence_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RunModel(TimestampMixin, Base):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("session_id", "idempotency_key", name="uq_runs_session_idempotency_key"),
        Index(
            "uq_runs_single_active_session",
            "session_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
        ),
        CheckConstraint(
            "run_timeout_seconds IS NULL OR "
            "(run_timeout_seconds >= 1 AND run_timeout_seconds <= 600)",
            name="ck_runs_run_timeout_seconds",
        ),
        CheckConstraint(
            "final_output_mode IS NULL OR "
            "final_output_mode IN ('markdown', 'json_schema', 'json_object', 'submit_answer')",
            name="ck_runs_final_output_mode",
        ),
        CheckConstraint(
            "protocol_id IS NULL OR protocol_id IN ('general-task', 'data-analysis')",
            name="ck_runs_protocol_id",
        ),
        CheckConstraint(
            "completion_kind IS NULL OR completion_kind IN "
            "('completed', 'partial', 'clarification')",
            name="ck_runs_completion_kind",
        ),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT")
    )
    user_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    assistant_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # 旧 Run 没有幂等键和固定超时，故迁移后两个字段仍允许为空。
    idempotency_key: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(40), default="queued", nullable=False)
    model_profile_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_profiles.id", ondelete="SET NULL")
    )
    model_secret_ref: Mapped[str | None] = mapped_column(
        ForeignKey("secrets.id", ondelete="SET NULL")
    )
    model_provider: Mapped[str | None] = mapped_column(String(80))
    model_name: Mapped[str | None] = mapped_column(String(120))
    schema_revision: Mapped[int | None] = mapped_column(Integer)
    connection_revision: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    datalink_graph_version: Mapped[str | None] = mapped_column(String(120))
    input_snapshot_ref: Mapped[str | None] = mapped_column(String(500))
    mask_fields_json: Mapped[list[str] | None] = mapped_column(JSON)
    actor_role: Mapped[str | None] = mapped_column(String(32))
    context_evidence_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    run_timeout_seconds: Mapped[int | None] = mapped_column(Integer)
    final_output_mode: Mapped[str | None] = mapped_column(String(30))
    protocol_id: Mapped[str | None] = mapped_column(String(40))
    model_capability_fingerprint: Mapped[str | None] = mapped_column(String(128))
    session_preferences_revision: Mapped[int | None] = mapped_column(Integer)
    datasource_context_revision: Mapped[int | None] = mapped_column(Integer)
    context_through_message_position: Mapped[int | None] = mapped_column(Integer)
    pending_id_snapshot: Mapped[str | None] = mapped_column(String(120))
    pending_revision_snapshot: Mapped[int | None] = mapped_column(Integer)
    context_projection_version: Mapped[str | None] = mapped_column(String(40))
    context_snapshot_hash: Mapped[str | None] = mapped_column(String(128))
    context_load_status: Mapped[str | None] = mapped_column(String(20))
    historical_summary_ids_json: Mapped[list[str] | None] = mapped_column(JSON)
    historical_summary_count: Mapped[int | None] = mapped_column(Integer)
    answer_data_freshness: Mapped[str | None] = mapped_column(String(40))
    historical_context_injected: Mapped[bool | None] = mapped_column(Boolean)
    historical_summary_projection_status: Mapped[str | None] = mapped_column(String(24))
    historical_summary_projection_attempts: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    historical_summary_projection_last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    context_window_tokens: Mapped[int | None] = mapped_column(Integer)
    context_window_source: Mapped[str | None] = mapped_column(String(24))
    input_budget_tokens: Mapped[int | None] = mapped_column(Integer)
    output_budget_tokens: Mapped[int | None] = mapped_column(Integer)
    system_budget_tokens: Mapped[int | None] = mapped_column(Integer)
    tool_schema_cost: Mapped[int | None] = mapped_column(Integer)
    safety_margin_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_kind: Mapped[str | None] = mapped_column(String(20))
    usage_input_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_output_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_total_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_model_calls: Mapped[int | None] = mapped_column(Integer)
    incomplete_reason: Mapped[str | None] = mapped_column(String(120))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(120))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunEventModel(Base):
    __tablename__ = "run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_run_events_seq"),
        Index("ix_run_events_run_seq", "run_id", "seq"),
        Index("ix_run_events_run_type", "run_id", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ToolCallModel(Base):
    __tablename__ = "tool_calls"
    __table_args__ = (Index("ix_tool_calls_run_tool_call_id", "run_id", "tool_call_id"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), nullable=False)
    # 模型返回的编号只在同一个 Run 内关联事件；id 是数据库内部主键。
    tool_call_id: Mapped[str] = mapped_column(String(120), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(120), nullable=False)
    input_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    output_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(40), default="running", nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SqlAuditLogModel(TimestampMixin, Base):
    """每次 SQL 尝试的一条审计记录，状态随实际执行过程更新。"""

    __tablename__ = "sql_audit_logs"
    __table_args__ = (
        UniqueConstraint("run_id", "tool_call_id", "attempt_no", name="uq_sql_audit_attempt"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    tool_call_id: Mapped[str | None] = mapped_column(String(120))
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT")
    )
    schema_revision: Mapped[int | None] = mapped_column(Integer)
    attempt_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    connection_revision: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    repaired_from_id: Mapped[str | None] = mapped_column(
        ForeignKey("sql_audit_logs.id", ondelete="SET NULL")
    )
    original_sql: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_sql: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="proposed", nullable=False)
    statement_type: Mapped[str | None] = mapped_column(String(40))
    referenced_tables_json: Mapped[list[str] | None] = mapped_column(JSON)
    blocked_reason_code: Mapped[str | None] = mapped_column(String(80))
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="SET NULL"))
    row_count: Mapped[int | None] = mapped_column(Integer)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)


class ArtifactModel(Base):
    """已脱敏结果的 Metadata；文件位置可为空，以支持预览降级。"""

    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    tool_call_id: Mapped[str | None] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    storage_ref: Mapped[str | None] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # 完整结果已落盘时没有预览；使用 SQL NULL，避免 SQLite 把 None 变成 JSON 文本 "null"。
    preview_json: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ArtifactCleanupTaskModel(TimestampMixin, Base):
    __tablename__ = "artifact_cleanup_tasks"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id", ondelete="SET NULL"))
    storage_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(80))


class DataLinkValidationModel(Base):
    """Durable relation validation task and its safe aggregate report."""

    __tablename__ = "datalink_validations"
    __table_args__ = (
        UniqueConstraint(
            "datasource_id", "idempotency_key", name="uq_datalink_validation_idempotency"
        ),
        Index("ix_datalink_validations_datasource_created", "datasource_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    relation_id: Mapped[str] = mapped_column(String(300), nullable=False)
    graph_version: Mapped[str] = mapped_column(String(120), nullable=False)
    schema_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    connection_revision: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="running", nullable=False)
    direction: Mapped[str] = mapped_column(String(40), nullable=False)
    endpoint_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    audit_log_ids_json: Mapped[list[str] | None] = mapped_column(JSON)
    artifact_ids_json: Mapped[list[str] | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(80))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EnterpriseModel(TimestampMixin, Base):
    """企业主体；code 是面向用户的公开企业 ID，id 仅内部使用。"""

    __tablename__ = "enterprises"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    industry: Mapped[str | None] = mapped_column(String(100))
    company_size: Mapped[str | None] = mapped_column(String(50))
    contact_name: Mapped[str] = mapped_column(String(80), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(40), nullable=False)
    contact_email: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active", nullable=False
    )
    monthly_run_quota: Mapped[int | None] = mapped_column(Integer)
    monthly_token_quota: Mapped[int | None] = mapped_column(Integer)


class UserModel(TimestampMixin, Base):
    """企业成员账号；用户名全局唯一，经服务层统一小写。"""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('enterprise_admin', 'analyst', 'viewer')", name="ck_users_role"
        ),
        Index("ix_users_enterprise_id", "enterprise_id"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="RESTRICT"), nullable=False
    )
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active", nullable=False
    )


class AuthSessionModel(Base):
    """登录会话；只保存 Bearer 令牌的 SHA-256 摘要。"""

    __tablename__ = "auth_sessions"
    __table_args__ = (Index("ix_auth_sessions_user_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ApiKeyModel(Base):
    """企业 API Key；只保存 SHA-256 摘要，明文仅在创建响应中出现一次。"""

    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
        Index("ix_api_keys_enterprise", "enterprise_id"),
        Index("ix_api_keys_prefix", "prefix"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scopes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DataAccessPolicyModel(TimestampMixin, Base):
    """企业数据访问策略：按角色定义行级过滤与列级遮蔽。

    datasource_id 为空表示对企业内所有数据源生效；table_name 为空表示该数据源所有表。
    """

    __tablename__ = "data_access_policies"
    __table_args__ = (
        CheckConstraint(
            "role IN ('enterprise_admin', 'analyst', 'viewer')",
            name="ck_data_access_policies_role",
        ),
        Index("ix_data_access_policies_scope", "enterprise_id", "role"),
        Index("ix_data_access_policies_datasource", "datasource_id"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    table_name: Mapped[str | None] = mapped_column(String(200))
    row_filter: Mapped[str | None] = mapped_column(Text)
    mask_columns_json: Mapped[list[str] | None] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MetricGrantModel(TimestampMixin, Base):
    """指标级权限：存在授权记录时，只有 allowed=true 的指标对角色可见。"""

    __tablename__ = "metric_grants"
    __table_args__ = (
        CheckConstraint(
            "role IN ('enterprise_admin', 'analyst', 'viewer')",
            name="ck_metric_grants_role",
        ),
        Index("ix_metric_grants_scope", "enterprise_id", "role", "datasource_id"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(120), nullable=False)
    allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class McpServerModel(TimestampMixin, Base):
    """通用 MCP 服务登记；凭据只保存环境变量名，不落库、不进日志。"""

    __tablename__ = "mcp_servers"
    __table_args__ = (
        CheckConstraint(
            "timeout_seconds >= 1 AND timeout_seconds <= 60",
            name="ck_mcp_servers_timeout",
        ),
        Index("ix_mcp_servers_enterprise", "enterprise_id"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str | None] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(500), nullable=False)
    allowed_tools_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    auth_env_key: Mapped[str | None] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ScheduledJobModel(TimestampMixin, Base):
    """企业定时任务：异常扫描或自动周报。"""

    __tablename__ = "scheduled_jobs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('anomaly_scan', 'weekly_report')",
            name="ck_scheduled_jobs_kind",
        ),
        Index("ix_scheduled_jobs_enterprise", "enterprise_id"),
        Index("ix_scheduled_jobs_next_run", "enabled", "next_run_at"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    schedule_spec: Mapped[str] = mapped_column(String(64), nullable=False)
    config_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class ScheduleRunModel(Base):
    """一次定时任务的执行记录：结论快照与可复制的 Markdown 周报。"""

    __tablename__ = "schedule_runs"
    __table_args__ = (Index("ix_schedule_runs_job", "job_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("scheduled_jobs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    markdown: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)


class RunDatalinkConsumptionModel(Base):
    """Safe DataLink consumption history for a single Run; never stores raw MCP JSON."""

    __tablename__ = "run_datalink_consumptions"
    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_run_datalink_consumption_seq"),
        Index("ix_run_datalink_consumptions_run_seq", "run_id", "seq"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), nullable=False)
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    focus: Mapped[str | None] = mapped_column(String(40))
    max_nodes: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    graph_version: Mapped[str | None] = mapped_column(String(120))
    mode: Mapped[str | None] = mapped_column(String(20))
    payload_status: Mapped[str] = mapped_column(String(40), nullable=False)
    returned_status: Mapped[str] = mapped_column(String(40), nullable=False)
    consumer_receipt_status: Mapped[str] = mapped_column(String(40), nullable=False)
    is_truncated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tool_call_id: Mapped[str | None] = mapped_column(String(120))
    payload_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ReportModel(Base):
    """已固化的报告快照；分享只依赖不可猜测的 share_token。"""

    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("share_token", name="uq_reports_share_token"),
        Index("ix_reports_enterprise_created", "enterprise_id", "created_at"),
        Index("ix_reports_session", "session_id"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str | None] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE")
    )
    session_id: Mapped[str | None] = mapped_column(
        ForeignKey("sessions.id", ondelete="SET NULL")
    )
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content_md: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    share_token: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class UserFavoriteModel(TimestampMixin, Base):
    """用户关注：预警、报告或会话的个人收藏；同一目标重复关注幂等。"""

    __tablename__ = "user_favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_key", name="uq_user_favorites_target"),
        CheckConstraint(
            "target_type IN ('alert', 'report', 'session')",
            name="ck_user_favorites_type",
        ),
        Index("ix_user_favorites_scope", "enterprise_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_key: Mapped[str] = mapped_column(String(400), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(300))
    meta_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class MonitorModel(TimestampMixin, Base):
    """预警监控项：按调度周期性重跑同一预警口径并记录变化。"""

    __tablename__ = "monitors"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "datasource_id",
            "alert_code",
            "alert_subject",
            name="uq_monitors_target",
        ),
        CheckConstraint("state IN ('active', 'paused')", name="ck_monitors_state"),
        CheckConstraint(
            "last_status IS NULL OR last_status IN ('ok', 'changed', 'resolved', 'failed')",
            name="ck_monitors_last_status",
        ),
        Index("ix_monitors_scope", "enterprise_id", "user_id"),
        Index("ix_monitors_state", "state", "last_checked_at"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("data_sources.id", ondelete="CASCADE"), nullable=False
    )
    alert_code: Mapped[str] = mapped_column(String(40), nullable=False)
    alert_subject: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    threshold_pct: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    schedule_spec: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_value: Mapped[float | None] = mapped_column(Float)
    last_detail: Mapped[str | None] = mapped_column(Text)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MonitorRunModel(Base):
    """一次监控检查的结果快照。"""

    __tablename__ = "monitor_runs"
    __table_args__ = (Index("ix_monitor_runs_monitor", "monitor_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    monitor_id: Mapped[str] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    value: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class WebhookEndpointModel(TimestampMixin, Base):
    """企业 Webhook：URL 加密存储，接口只回脱敏地址。"""

    __tablename__ = "webhook_endpoints"
    __table_args__ = (Index("ix_webhook_endpoints_enterprise", "enterprise_id"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enterprise_id: Mapped[str] = mapped_column(
        ForeignKey("enterprises.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    url_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_error: Mapped[str | None] = mapped_column(Text)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
