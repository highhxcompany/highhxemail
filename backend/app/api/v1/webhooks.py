import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.models.webhook import WebhookDelivery, WebhookEndpoint, WebhookEvent
from app.schemas.webhook import (
    WebhookDeliveryRead,
    WebhookEndpointCreate,
    WebhookEndpointRead,
    WebhookEndpointReadPublic,
)
from app.services.webhook_service import generate_signing_secret

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.get("/events")
async def list_available_events():
    """Reference list for building webhook integrations."""
    return [e.value for e in WebhookEvent]


@router.get("/endpoints", response_model=list[WebhookEndpointReadPublic])
async def list_endpoints(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.user_id == current_user.id))
    return result.scalars().all()


@router.post("/endpoints", response_model=WebhookEndpointRead, status_code=status.HTTP_201_CREATED)
async def create_endpoint(
    payload: WebhookEndpointCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The signing_secret in this response is shown once — store it now.
    It's used to verify X-Warmup-Signature on every delivery
    (HMAC-SHA256 over the raw body); it isn't returned by GET afterward."""
    valid_events = {e.value for e in WebhookEvent}
    for event in payload.events:
        if event != "*" and event not in valid_events:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown event: {event}")

    endpoint = WebhookEndpoint(
        user_id=current_user.id,
        url=str(payload.url),
        signing_secret=generate_signing_secret(),
        subscribed_events=",".join(payload.events),
    )
    db.add(endpoint)
    await db.commit()
    await db.refresh(endpoint)
    return endpoint


@router.delete("/endpoints/{endpoint_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_endpoint(endpoint_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    endpoint = (
        await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == endpoint_id, WebhookEndpoint.user_id == current_user.id))
    ).scalar_one_or_none()
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook endpoint not found")
    await db.delete(endpoint)
    await db.commit()


@router.get("/endpoints/{endpoint_id}/deliveries", response_model=list[WebhookDeliveryRead])
async def list_deliveries(
    endpoint_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    endpoint = (
        await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == endpoint_id, WebhookEndpoint.user_id == current_user.id))
    ).scalar_one_or_none()
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook endpoint not found")

    result = await db.execute(
        select(WebhookDelivery).where(WebhookDelivery.endpoint_id == endpoint_id).order_by(WebhookDelivery.created_at.desc()).limit(100)
    )
    return result.scalars().all()
