"""
Handles the OAuth token lifecycle for a Mailbox:
- exchange auth code for tokens (initial connect)
- store the refresh token encrypted at rest
- refresh the access token on demand (auto, transparent to callers)
"""
from datetime import datetime, timedelta, timezone

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request as GoogleAuthRequest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret, encrypt_secret
from app.models.mailbox import Mailbox

logger = get_logger(__name__)

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
]


def build_oauth_flow(state: str | None = None) -> Flow:
    client_config = {
        "web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.GOOGLE_REDIRECT_URI],
        }
    }
    flow = Flow.from_client_config(client_config, scopes=GMAIL_SCOPES, state=state)
    flow.redirect_uri = settings.GOOGLE_REDIRECT_URI
    return flow


def credentials_from_mailbox(mailbox: Mailbox) -> Credentials:
    """Build a google-auth Credentials object, refreshing the access token
    transparently if it is expired or missing. Persists the refreshed
    access token back onto the mailbox row (caller must commit)."""
    refresh_token = decrypt_secret(mailbox.encrypted_refresh_token)

    creds = Credentials(
        token=mailbox.access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        scopes=GMAIL_SCOPES,
    )

    needs_refresh = True
    if mailbox.access_token_expires_at:
        try:
            expires_at = datetime.fromisoformat(mailbox.access_token_expires_at)
            needs_refresh = datetime.now(timezone.utc) >= expires_at - timedelta(minutes=2)
        except ValueError:
            needs_refresh = True

    if needs_refresh or not creds.valid:
        creds.refresh(GoogleAuthRequest())
        mailbox.access_token = creds.token
        if creds.expiry:
            mailbox.access_token_expires_at = creds.expiry.replace(tzinfo=timezone.utc).isoformat()
        logger.info("Refreshed Gmail access token for mailbox=%s", mailbox.email_address)

    return creds


def store_tokens_for_mailbox(mailbox: Mailbox, credentials: Credentials, db: Session) -> None:
    mailbox.encrypted_refresh_token = encrypt_secret(credentials.refresh_token)
    mailbox.access_token = credentials.token
    if credentials.expiry:
        mailbox.access_token_expires_at = credentials.expiry.replace(tzinfo=timezone.utc).isoformat()
    mailbox.scopes = " ".join(credentials.scopes or GMAIL_SCOPES)
    db.add(mailbox)
    db.commit()
