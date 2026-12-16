"""企业 Webhook：URL 加密存储、脱敏回显、外发安全校验与测试推送。"""

from __future__ import annotations

import ipaddress
import time
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlparse

import httpx
from contracts.errors import AppError, ErrorCode
from contracts.webhooks import (
    WebhookCreate,
    WebhookListRead,
    WebhookRead,
    WebhookTestRead,
    WebhookUpdate,
)
from metadata.models import WebhookEndpointModel
from metadata.personal_repository import WebhookRepository
from sqlalchemy.ext.asyncio import AsyncSession

from application.secret_cipher import SecretCipher

_PRIVATE_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
)

_TEST_PAYLOAD = {
    "event": "webhook.test",
    "title": "智析 ChatBI 测试消息",
    "detail": "如果你看到这条消息，说明 Webhook 配置可用。",
}


class WebhookService:
    """企业级配置；调用方负责管理员鉴权。"""

    def __init__(
        self,
        db: AsyncSession,
        *,
        enterprise_id: str,
        cipher: SecretCipher,
        allow_private_hosts: bool,
    ) -> None:
        self._db = db
        self._enterprise_id = enterprise_id
        self._cipher = cipher
        self._allow_private_hosts = allow_private_hosts
        self._repo = WebhookRepository(db)

    async def list(self) -> WebhookListRead:
        rows = await self._repo.list(self._enterprise_id)
        items = [self._read(row) for row in rows]
        return WebhookListRead(items=items, total=len(items))

    async def create(self, payload: WebhookCreate) -> WebhookRead:
        url = self._validate_url(payload.url)
        row = await self._repo.create(
            enterprise_id=self._enterprise_id,
            name=payload.name,
            url_ciphertext=self._cipher.encrypt(url),
            enabled=payload.enabled,
        )
        return self._read(row)

    async def update(self, webhook_id: str, payload: WebhookUpdate) -> WebhookRead:
        row = await self._require(webhook_id)
        if payload.name is not None:
            row.name = payload.name
        if payload.url is not None:
            row.url_ciphertext = self._cipher.encrypt(self._validate_url(payload.url))
        if payload.enabled is not None:
            row.enabled = payload.enabled
        await self._db.flush()
        return self._read(row)

    async def delete(self, webhook_id: str) -> bool:
        row = await self._repo.get(webhook_id, self._enterprise_id)
        if row is None:
            return False
        await self._repo.delete(row)
        return True

    async def test(self, webhook_id: str) -> WebhookTestRead:
        row = await self._require(webhook_id)
        return await self._send(row, _TEST_PAYLOAD)

    async def notify(self, payload: dict) -> int:
        """向企业所有启用的 Webhook 推送一条消息，返回成功条数。"""

        sent = 0
        for row in await self._repo.enabled(self._enterprise_id):
            result = await self._send(row, payload)
            if result.ok:
                sent += 1
        return sent

    # ---------- 内部 ----------

    async def _send(self, row: WebhookEndpointModel, payload: dict) -> WebhookTestRead:
        started = time.perf_counter()
        status_code: int | None = None
        error: str | None = None
        try:
            url = self._cipher.decrypt(row.url_ciphertext)
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(url, json=payload)
            status_code = response.status_code
            if response.status_code >= 400:
                error = f"HTTP {response.status_code}"
        except Exception as caught:  # noqa: BLE001 - 外发失败只记录，不影响主流程
            error = str(caught)[:300]
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        row.last_status = "ok" if error is None else "failed"
        row.last_error = error
        row.last_sent_at = datetime.now(UTC)
        await self._db.flush()
        return WebhookTestRead(
            ok=error is None,
            status_code=status_code,
            elapsed_ms=elapsed_ms,
            error=error,
        )

    async def _require(self, webhook_id: str) -> WebhookEndpointModel:
        row = await self._repo.get(webhook_id, self._enterprise_id)
        if row is None:
            raise AppError(ErrorCode.WEBHOOK_NOT_FOUND, "Webhook 不存在", status_code=404)
        return row

    def _validate_url(self, raw: str) -> str:
        parsed = urlparse(raw.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise AppError(
                ErrorCode.WEBHOOK_URL_INVALID,
                "Webhook 地址必须是 http 或 https 链接",
                status_code=422,
            )
        if not self._allow_private_hosts:
            host = parsed.hostname.lower()
            if host in ("localhost", "127.0.0.1", "::1"):
                raise AppError(
                    ErrorCode.WEBHOOK_URL_INVALID,
                    "生产环境不允许把 Webhook 指向本机地址",
                    status_code=422,
                )
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            if address is not None and any(address in net for net in _PRIVATE_NETWORKS):
                raise AppError(
                    ErrorCode.WEBHOOK_URL_INVALID,
                    "生产环境不允许把 Webhook 指向内网地址",
                    status_code=422,
                )
        return raw.strip()

    def _read(self, row: WebhookEndpointModel) -> WebhookRead:
        return WebhookRead(
            id=row.id,
            name=row.name,
            url_masked=self._mask(self._cipher.decrypt(row.url_ciphertext)),
            enabled=row.enabled,
            last_status=row.last_status,
            last_error=row.last_error,
            last_sent_at=row.last_sent_at,
            created_at=row.created_at,
        )

    @staticmethod
    def _mask(url: str) -> str:
        parsed = urlparse(url)
        keys = [key for key, _ in parse_qsl(parsed.query, keep_blank_values=True)]
        base = f"{parsed.scheme}://{parsed.netloc}{parsed.path or ''}"
        if not keys:
            return f"{base}?****"
        return base + "?" + "&".join(f"{key}=****" for key in keys)
