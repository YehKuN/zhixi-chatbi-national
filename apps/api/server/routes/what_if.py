"""What-if 情景模拟 API。"""

from __future__ import annotations

from typing import Annotated

from application.what_if_service import WhatIfService
from contracts.api import ApiEnvelope
from contracts.what_if import WhatIfRead, WhatIfRequest
from fastapi import APIRouter, Depends, Request

from server.dependencies import get_what_if_service, require_write_role
from server.responses import success_response

router = APIRouter(tags=["what-if"], dependencies=[Depends(require_write_role)])
WhatIfServiceDep = Annotated[WhatIfService, Depends(get_what_if_service)]


@router.post(
    "/datasources/{datasource_id}/what-if",
    response_model=ApiEnvelope[WhatIfRead],
)
async def simulate_what_if(
    request: Request,
    datasource_id: str,
    payload: WhatIfRequest,
    service: WhatIfServiceDep,
):
    """在当前期分组值上按百分比调整，返回情景总额与分组明细。"""

    return success_response(request, await service.simulate(datasource_id, payload))


__all__ = ["router"]
