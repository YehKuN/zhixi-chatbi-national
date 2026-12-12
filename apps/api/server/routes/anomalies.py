"""主动异常扫描 API。"""

from __future__ import annotations

from typing import Annotated

from application.anomaly_service import AnomalyService
from contracts.anomalies import AnomalyScanRead, AnomalyScanRequest
from contracts.api import ApiEnvelope
from fastapi import APIRouter, Depends, Request

from server.dependencies import get_anomaly_service, require_write_role
from server.responses import success_response

router = APIRouter(tags=["anomalies"], dependencies=[Depends(require_write_role)])
AnomalyServiceDep = Annotated[AnomalyService, Depends(get_anomaly_service)]


@router.post(
    "/datasources/{datasource_id}/anomaly/scan",
    response_model=ApiEnvelope[AnomalyScanRead],
)
async def scan_anomalies(
    request: Request,
    datasource_id: str,
    payload: AnomalyScanRequest,
    service: AnomalyServiceDep,
):
    """按指标 × 维度扫描显著变化，返回可复核的异常发现。"""

    return success_response(request, await service.scan(datasource_id, payload))


__all__ = ["router"]
