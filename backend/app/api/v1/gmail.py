import base64
import json
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from googleapiclient.discovery import build
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import create_token, decode_token, encrypt_secret
from app.db.session import get_db
from app.models.mailbox import Mailbox
from app.models.plan import Plan, Subscription, SubscriptionStatus
from app.models.user import User
from app.services.token_service import build_oauth_flow

router = APIRouter(prefix="/gmail", tags=["Gmail OAuth"])


@router.get("/oauth/start")
@limiter.limit("10/minute")
async def oauth_start(request: Request, current_user: User = Depends(get_current_user)):
    """Returns the Google consent URL. The `state` param carries a signed,
    short-lived JWT binding this OAuth flow to the logged-in user, so the
    callback can attribute the connected mailbox to the right account
    without relying on cookies/session."""
    state_token = create_token(str(current_user.id), timedelta(minutes=10), token_type="oauth_state")
    flow = build_oauth_flow(state=state_token)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # force refresh_token issuance every time
    )
    return {"authorization_url": auth_url}


@router.get("/oauth/callback")
async def oauth_callback(request: Request, code: str, state: str, db: AsyncSession = Depends(get_db)):
    payload = decode_token(state)
    if payload.get("type") != "oauth_state":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OAuth state")
    user_id = uuid.UUID(payload["sub"])

    flow = build_oauth_flow(state=state)
    flow.fetch_token(code=code)
    credentials = flow.credentials

    oauth2_client = build("oauth2", "v2", credentials=credentials, cache_discovery=False)
    userinfo = oauth2_client.userinfo().get().execute()
    email_address = userinfo["email"]

    result = await db.execute(select(Mailbox).where(Mailbox.email_address == email_address))
    mailbox = result.scalar_one_or_none()

    if mailbox is None:
        # Enforce the plan's mailbox limit only when connecting a brand-new
        # mailbox (re-authorizing an already-connected one is always allowed).
        sub_result = await db.execute(
            select(Subscription).where(Subscription.user_id == user_id, Subscription.status == SubscriptionStatus.ACTIVE)
        )
        subscription = sub_result.scalar_one_or_none()
        if subscription is None:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="No active subscription. Choose a plan before connecting a mailbox.",
            )
        plan = (await db.execute(select(Plan).where(Plan.id == subscription.plan_id))).scalar_one()
        limit = plan.included_mailboxes + subscription.extra_mailboxes_purchased
        used = (await db.execute(select(func.count()).select_from(Mailbox).where(Mailbox.owner_id == user_id))).scalar_one()
        if used >= limit:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Mailbox limit reached ({used}/{limit}). Upgrade your plan or buy extra mailboxes.",
            )

        mailbox = Mailbox(
            owner_id=user_id,
            email_address=email_address,
            provider="gmail",
            encrypted_refresh_token=encrypt_secret(credentials.refresh_token or ""),
            access_token=credentials.token,
            scopes=" ".join(credentials.scopes or []),
        )
        db.add(mailbox)
    else:
        mailbox.owner_id = user_id
        if credentials.refresh_token:  # Google only returns this on first consent
            mailbox.encrypted_refresh_token = encrypt_secret(credentials.refresh_token)
        mailbox.access_token = credentials.token
        mailbox.scopes = " ".join(credentials.scopes or [])

    if credentials.expiry:
        mailbox.access_token_expires_at = credentials.expiry.isoformat()

    await db.commit()

    return RedirectResponse(url=f"{settings.FRONTEND_URL}/mailboxes?connected={email_address}")


@router.post("/webhook/push", include_in_schema=False)
async def pubsub_push(request: Request, token: str | None = None, db: AsyncSession = Depends(get_db)):
    """Receives Gmail push notifications relayed via a GCP Pub/Sub push
    subscription. Body shape (per Google's Pub/Sub push spec):

        {"message": {"data": "<base64 JSON {emailAddress, historyId}>",
                      "messageId": "...", "publishTime": "..."},
         "subscription": "projects/.../subscriptions/..."}

    Protected by a shared-secret query token (set PUBSUB_WEBHOOK_TOKEN and
    configure the push subscription URL as .../webhook/push?token=...)
    rather than OAuth, since Pub/Sub calls this anonymously — for stronger
    verification in production, additionally validate the OIDC token
    Pub/Sub attaches when the subscription is configured with a service
    account (see docs/gmail-push-notifications.md).
    """
    if settings.PUBSUB_WEBHOOK_TOKEN and token != settings.PUBSUB_WEBHOOK_TOKEN:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook token")

    envelope = await request.json()
    message = envelope.get("message", {})
    data_b64 = message.get("data")
    if not data_b64:
        return {"status": "ignored", "reason": "no data"}

    try:
        payload = json.loads(base64.b64decode(data_b64).decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed push payload")

    email_address = payload.get("emailAddress")
    history_id = payload.get("historyId")
    if not email_address or not history_id:
        return {"status": "ignored", "reason": "missing emailAddress/historyId"}

    # Reuses the sync engine's Session-based service so the exact same
    # logic path is exercised whether triggered by push or by the
    # polling fallback task.
    from app.db.session import get_sync_db
    from app.services.pubsub_service import handle_push_notification

    sync_db = get_sync_db()
    try:
        processed = handle_push_notification(sync_db, email_address, str(history_id))
    finally:
        sync_db.close()

    return {"status": "ok", "processed": processed}
