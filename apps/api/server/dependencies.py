from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Annotated

from application.admin_service import AdminService
from application.agent_ports import DataLinkMcpPort
from application.anomaly_service import AnomalyService
from application.artifacts import ArtifactStore
from application.auth_service import AuthContext, AuthService
from application.datalink_client import DataLinkManagementPort
from application.datalink_preview import DataLinkPreviewService
from application.datalink_validation import DataLinkValidationService
from application.datalink_versions import DataLinkVersionsService
from application.dataset_overview import DatasetOverviewService
from application.datasource_factory import build_datasource_service
from application.datasources import DataSourceService
from application.diagnosis_intent import DiagnosisIntentService
from application.diagnosis_service import DiagnosisService
from application.enterprise_service import EnterpriseService
from application.governance_service import AccessPolicyService, MetricGrantService
from application.mcp_service import McpServerService
from application.metric_permissions import MetricPermissionResolver
from application.model_capability_probe import LangChainModelCapabilityProbe
from application.model_profiles import ModelProfileService
from application.personal_service import PersonalService
from application.reports import ReportService
from application.schedule_service import ScheduleService
from application.script_workspace import SessionWorkspaceManager
from application.secret_cipher import SecretCipher
from application.semantic_service import SemanticService
from application.sessions import SessionService
from application.webhook_service import WebhookService
from application.what_if_service import WhatIfService
from contracts.errors import AppError, ErrorCode
from fastapi import Depends, Request
from metadata.repositories import (
    ArtifactRepository,
    AuthRepository,
    DataLinkValidationRepository,
    DataSourceRepository,
    ModelProfileRepository,
    SecretRepository,
    SessionRepository,
)
from runtime.run_cancel_registry import RunCancellation
from runtime.run_context_resolver import RunContextResolver
from runtime.run_event_pipeline import RunEventPipeline
from runtime.run_event_stream import RunEventStream
from runtime.run_history_service import RunHistoryService
from runtime.run_service import RunService
from semantic.loader import SemanticCatalogRegistry, get_catalog_registry
from sqlalchemy.ext.asyncio import AsyncSession

from server.config import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_cipher(settings: Annotated[Settings, Depends(get_settings)]) -> SecretCipher:
    return SecretCipher(settings.secret_master_key)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """为单个 HTTP 请求提供事务；正常提交，异常时统一回滚。"""

    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthService:
    return AuthService(AuthRepository(db))


def get_admin_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AdminService:
    return AdminService(db, settings)


def get_admin_token(request: Request) -> str:
    """管理员令牌与入驻企业令牌使用同一 Authorization 头，但作用域不同。"""

    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先以平台管理员身份登录", status_code=401)
    return token.strip()


def get_bearer_token(request: Request) -> str:
    """解析 Authorization: Bearer；缺失或格式错误统一视为未登录。"""

    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return token.strip()


async def get_auth_context(
    token: Annotated[str, Depends(get_bearer_token)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthContext:
    return await service.authenticate(token)


async def get_auth_scope(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthContext | None:
    """业务接口的企业作用域；未登录时按配置拒绝或在测试环境降级为无作用域。"""

    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        return await AuthService(AuthRepository(db)).authenticate(api_key)
    header = request.headers.get("authorization", "")
    if header:
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
        return await AuthService(AuthRepository(db)).authenticate(token.strip())
    if settings.auth_required:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return None


def normalize_role(role: str) -> str:
    return "analyst" if role == "employee" else role


def effective_role(auth: AuthContext) -> str:
    """API Key 最多按分析师执行；缺少 write scope 时降级为查看者。"""

    role = normalize_role(auth.user.role)
    if auth.api_key_id is not None:
        if "write" not in auth.api_key_scopes:
            return "viewer"
        return "analyst"
    return role


def require_roles(*allowed: str):
    async def guard(
        auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
    ) -> AuthContext | None:
        if auth is None:
            return None
        if effective_role(auth) not in allowed:
            raise AppError(
                ErrorCode.ROLE_FORBIDDEN,
                "当前角色无权执行该操作",
                status_code=403,
                details={"required": list(allowed), "actual": effective_role(auth)},
            )
        return auth

    return guard


async def require_write_role(
    request: Request,
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> None:
    """只拦截写方法；查看者仍可读取全部业务对象。"""

    if request.method.upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    if request.url.path.startswith("/internal/"):
        # 内部服务端点用服务令牌自校验，不参与企业用户角色判定
        return
    if auth is None:
        return
    if effective_role(auth) not in {"enterprise_admin", "analyst"}:
        raise AppError(
            ErrorCode.ROLE_FORBIDDEN,
            "查看者仅可浏览，不能执行该操作",
            status_code=403,
        )


async def require_admin_write(
    request: Request,
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> None:
    """企业配置类写操作仅管理员可执行；API Key 一律不可管理配置。"""

    if request.method.upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    if auth is None:
        return
    if auth.api_key_id is not None or effective_role(auth) != "enterprise_admin":
        raise AppError(
            ErrorCode.ROLE_FORBIDDEN,
            "仅企业管理员可执行该操作",
            status_code=403,
        )


def get_enterprise_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> EnterpriseService:
    return EnterpriseService(db, auth.enterprise.id if auth is not None else None)


def get_access_policy_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> AccessPolicyService:
    return AccessPolicyService(db, auth.enterprise.id if auth is not None else None)


def get_metric_grant_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> MetricGrantService:
    return MetricGrantService(db, auth.enterprise.id if auth is not None else None)


def get_mcp_server_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> McpServerService:
    return McpServerService(db, enterprise_id=auth.enterprise.id if auth is not None else None)


def get_schedule_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> ScheduleService:
    return ScheduleService(
        db,
        settings,
        enterprise_id=auth.enterprise.id if auth is not None else None,
        created_by_user_id=auth.user.id if auth is not None else None,
    )


def get_session_service(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> SessionService:
    return SessionService(
        SessionRepository(db),
        DataSourceRepository(db),
        artifact_store=ArtifactStore(
            ArtifactRepository(db), request.app.state.settings.artifact_root
        ),
        session_workspace=SessionWorkspaceManager(
            request.app.state.settings.session_workspace_root
        ),
        run_lifecycle=request.app.state.run_lifecycle,
        enterprise_id=auth.enterprise.id if auth is not None else None,
    )


def get_run_service(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    cipher: Annotated[SecretCipher, Depends(get_cipher)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> RunService:
    """装配请求阶段的 Run 创建链，后台执行器只接收已提交后的内存上下文。"""

    return RunService(
        db=db,
        resolver=RunContextResolver(db, settings, cipher),
        events=RunEventPipeline(db, notify=request.app.state.run_event_notifier.notify),
        schedule=request.app.state.run_executor.schedule,
        request_cancel=request.app.state.run_executor.cancel,
        enterprise_id=auth.enterprise.id if auth is not None else None,
        actor_role=effective_role(auth) if auth is not None else None,
    )


def get_report_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> ReportService:
    """企业内的报告保存、列表与详情。"""

    return ReportService(
        db,
        enterprise_id=auth.enterprise.id if auth is not None else None,
    )


def get_shared_report_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReportService:
    """匿名分享端点只按 token 读取，不依赖登录作用域。"""

    return ReportService(db)


def get_run_event_stream(
    request: Request,
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> RunEventStream:
    """SSE 使用短生命周期数据库会话，不能借用 HTTP 请求事务。"""

    return RunEventStream(
        session_factory=request.app.state.session_factory,
        notifier=request.app.state.run_event_notifier,
        enterprise_id=auth.enterprise.id if auth is not None else None,
    )


def get_run_history_service(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> RunHistoryService:
    """装配仅使用当前请求 Metadata 会话的历史读取服务。"""

    return RunHistoryService(
        db,
        artifact_store=ArtifactStore(
            ArtifactRepository(db), request.app.state.settings.artifact_root
        ),
        enterprise_id=auth.enterprise.id if auth is not None else None,
    )


def get_model_profile_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    cipher: Annotated[SecretCipher, Depends(get_cipher)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> ModelProfileService:
    return ModelProfileService(
        ModelProfileRepository(db),
        SecretRepository(db),
        cipher,
        LangChainModelCapabilityProbe(),
        enterprise_id=auth.enterprise.id if auth is not None else None,
    )


def get_datasource_service(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> DataSourceService:
    """通过 FastAPI 依赖注入，为路由提供完整的数据源服务链。"""

    return build_datasource_service(
        db,
        settings,
        datalink_client=request.app.state.datalink_client,
        run_lifecycle=request.app.state.run_lifecycle,
        enterprise_id=auth.enterprise.id if auth is not None else None,
        access_role=effective_role(auth) if auth is not None else None,
    )


def get_internal_datasource_service(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DataSourceService:
    """内部 DataLink 授权消费使用服务令牌，不经过企业用户会话。"""

    return build_datasource_service(
        db,
        settings,
        datalink_client=request.app.state.datalink_client,
        run_lifecycle=request.app.state.run_lifecycle,
    )


def get_dataset_overview_service(
    request: Request,
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DatasetOverviewService:
    return DatasetOverviewService(
        datasources,
        request.app.state.overview_cache,
        query_timeout_seconds=settings.query_timeout_seconds,
    )


def get_personal_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    overviews: Annotated[DatasetOverviewService, Depends(get_dataset_overview_service)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> PersonalService:
    """个人关注与监控：必须登录，按企业 + 用户双重隔离。"""

    if auth is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return PersonalService(
        db,
        enterprise_id=auth.enterprise.id,
        user_id=auth.user.id,
        overviews=overviews,
    )


def get_webhook_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    cipher: Annotated[SecretCipher, Depends(get_cipher)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> WebhookService:
    """企业 Webhook 配置；仅开发环境允许指向本机，便于本地回调验收。"""

    if auth is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return WebhookService(
        db,
        enterprise_id=auth.enterprise.id,
        cipher=cipher,
        allow_private_hosts=settings.app_env == "development",
    )


def get_diagnosis_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DiagnosisService:
    """诊断引擎复用数据源只读网关与企业作用域，不直接读取上传文件。"""

    return DiagnosisService(
        datasources,
        query_timeout_seconds=settings.query_timeout_seconds,
    )


def get_diagnosis_intent_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
    cipher: Annotated[SecretCipher, Depends(get_cipher)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> DiagnosisIntentService:
    """自然语言入口按企业读取激活模型；没有模型时由规则解析兜底。"""

    return DiagnosisIntentService(
        datasources,
        ModelProfileRepository(db),
        SecretRepository(db),
        cipher,
        enterprise_id=auth.enterprise.id if auth is not None else None,
    )


def get_anomaly_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnomalyService:
    """主动异常扫描复用只读网关与企业作用域。"""

    return AnomalyService(
        datasources,
        query_timeout_seconds=settings.query_timeout_seconds,
    )


def get_what_if_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WhatIfService:
    """What-if 复用诊断的当前期分组值，不引入新的 SQL 路径。"""

    return WhatIfService(
        datasources,
        query_timeout_seconds=settings.query_timeout_seconds,
    )


def get_semantic_registry(
    settings: Annotated[Settings, Depends(get_settings)],
) -> SemanticCatalogRegistry:
    return get_catalog_registry(str(settings.semantic_catalog_root.resolve()))


def get_semantic_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext | None, Depends(get_auth_scope)],
) -> SemanticService:
    """语义服务复用数据源只读网关、企业作用域、角色策略与查询超时。"""

    return SemanticService(
        datasources,
        get_semantic_registry(settings),
        query_timeout_seconds=settings.query_timeout_seconds,
        metric_grants=MetricPermissionResolver(
            db,
            enterprise_id=auth.enterprise.id if auth is not None else None,
            role=effective_role(auth) if auth is not None else None,
        ),
    )


def get_datalink_versions_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
) -> DataLinkVersionsService:
    return DataLinkVersionsService(datasources, datasources.datalink_client)


def get_datalink_validation_service(
    request: Request,
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DataLinkValidationService:
    return DataLinkValidationService(
        datasources,
        DataLinkValidationRepository(db),
        db=db,
        cancels=request.app.state.validation_cancels,
        query_timeout_seconds=settings.query_timeout_seconds,
    )


def get_datalink_preview_service(
    datasources: Annotated[DataSourceService, Depends(get_datasource_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DataLinkPreviewService:
    return DataLinkPreviewService(
        datasources,
        DataLinkMcpPort(
            endpoint=settings.datalink_mcp_url,
            timeout_seconds=settings.datalink_timeout_seconds,
        ),
    )


async def get_request_cancellation(request: Request) -> AsyncIterator[RunCancellation]:
    """Cancel external preview work when its HTTP consumer disconnects."""

    cancellation = RunCancellation()

    async def watch_disconnect() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.1)
        cancellation.cancel()

    watcher = asyncio.create_task(watch_disconnect())
    try:
        yield cancellation
    finally:
        cancellation.cancel()
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher


async def inspect_datasource_in_background(
    session_factory,
    settings: Settings,
    datasource_id: str,
    datalink_client: DataLinkManagementPort,
) -> None:
    """后台检查使用独立事务，避免借用已返回 HTTP 请求的数据库会话。"""

    async with session_factory() as db:
        service = build_datasource_service(db, settings, datalink_client=datalink_client)
        await service.inspect(datasource_id)
        await db.commit()
