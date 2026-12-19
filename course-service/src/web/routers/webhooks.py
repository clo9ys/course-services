from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request

from src.domain.models import utcnow
from src.infrastructure.integrations.code_coordinator import SERVICE_NAME
from src.infrastructure.integrations.signing import verify
from src.web.deps import CheckReportServiceDep, SettingsDep
from src.web.errors import error_responses
from src.web.schemas.webhooks import CheckFinishedEvent, WebhookAck

router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks"])


async def verify_signature(
    request: Request,
    settings: SettingsDep,
    signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    timestamp: Annotated[str | None, Header(alias="X-Signature-Timestamp")] = None,
) -> None:
    verify(
        settings.webhook.secret.get_secret_value(),
        timestamp,
        signature,
        await request.body(),
        utcnow(),
        settings.webhook.tolerance_seconds,
    )


@router.post(
    "/code-coordinator",
    summary="Результат проверки от code-coordinator",
    dependencies=[Depends(verify_signature)],
    responses=error_responses(401, 404, 409, 422),
)
async def code_coordinator_webhook(
    event: CheckFinishedEvent, service: CheckReportServiceDep
) -> WebhookAck:
    applied = await service.apply(event.to_report(), SERVICE_NAME)
    return WebhookAck(status="processed" if applied else "duplicate")
