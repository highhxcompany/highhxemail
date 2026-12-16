from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.secrets import get_secret


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENVIRONMENT: str = "development"
    SECRET_KEY: str = "insecure-dev-key"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    FERNET_KEY: str

    DATABASE_URL: str
    SYNC_DATABASE_URL: str

    REDIS_URL: str = "redis://redis:6379/0"
    CELERY_BROKER_URL: str = "redis://redis:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/2"

    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/gmail/oauth/callback"

    # Gmail push notifications: a GCP Pub/Sub topic that Gmail publishes
    # to on mailbox changes, and this backend's push subscription hits
    # /api/v1/gmail/webhook/push. See docs/gmail-push-notifications.md.
    GOOGLE_PUBSUB_TOPIC: str = ""  # e.g. "projects/my-project/topics/gmail-push"
    PUBSUB_WEBHOOK_TOKEN: str = ""  # shared secret appended as ?token= on the push subscription URL

    FRONTEND_URL: str = "http://localhost:3000"
    # Comma-separated list of additional origins allowed to call the API
    # (e.g. both the apex and www domain, or a staging URL) — FRONTEND_URL
    # is always included automatically, this is for anything beyond it.
    EXTRA_CORS_ORIGINS: str = ""

    RATE_LIMIT_DEFAULT: str = "100/minute"
    RATE_LIMIT_AUTH: str = "10/minute"

    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1

    # --- Lemon Squeezy (payment processor) ---
    # Test-mode keys work identically to live keys against LS's API; only
    # the data is sandboxed. Store/variant IDs come from the LS dashboard
    # (Store > each Plan's "Variant ID" in Products). Webhook signing
    # secret is set when creating the webhook in Settings > Webhooks.
    LEMONSQUEEZY_API_KEY: str = ""
    LEMONSQUEEZY_STORE_ID: str = ""
    LEMONSQUEEZY_WEBHOOK_SECRET: str = ""
    LEMONSQUEEZY_API_BASE_URL: str = "https://api.lemonsqueezy.com/v1"

    # Warm-up engine tunables
    WARMUP_MIN_CYCLE_MINUTES: int = 5
    WARMUP_MAX_CYCLE_MINUTES: int = 15
    WARMUP_OPEN_DELAY_MIN_MINUTES: int = 10
    WARMUP_OPEN_DELAY_MAX_MINUTES: int = 60
    WARMUP_REPLY_DELAY_MIN_MINUTES: int = 5
    WARMUP_REPLY_DELAY_MAX_MINUTES: int = 45
    WARMUP_MIN_REPLIES: int = 2
    WARMUP_MAX_REPLIES: int = 5
    WARMUP_WORKING_HOUR_START: int = 8
    WARMUP_WORKING_HOUR_END: int = 19
    WARMUP_WEEKEND_ACTIVITY_FACTOR: float = 0.35
    WARMUP_PER_MAILBOX_WINDOW_JITTER_HOURS: int = 2

    # Ramp-up: health-score gates on the daily-send-limit curve. At or
    # above FREEZE_THRESHOLD the ramp proceeds normally; between THROTTLE
    # and FREEZE it holds steady (no further increase, no rollback);
    # below THROTTLE it actively steps the limit back down.
    WARMUP_RAMP_CEILING: int = 50
    WARMUP_HEALTH_RAMP_FREEZE_THRESHOLD: int = 70
    WARMUP_HEALTH_THROTTLE_THRESHOLD: int = 50

    # Minimum hours before the same sender/receiver pair can start another
    # brand-new conversation, so a small mailbox pool doesn't produce an
    # obviously-repetitive "these two always talk" pattern.
    WARMUP_MIN_HOURS_BETWEEN_SAME_PAIR: int = 20

    # Gmail API quota (per RFC: 250 quota units/user/second; send=100 units,
    # read/modify=5 units — see https://developers.google.com/gmail/api/reference/quota)
    GMAIL_QUOTA_UNITS_PER_USER_PER_SECOND: int = 250
    GMAIL_SEND_QUOTA_COST: int = 100
    GMAIL_READ_QUOTA_COST: int = 5
    GMAIL_MODIFY_QUOTA_COST: int = 5

    def model_post_init(self, __context) -> None:
        """When a real secrets provider is configured, secret-bearing
        fields are re-resolved from it, overriding whatever pydantic
        picked up from the environment/.env file."""
        for field in ("SECRET_KEY", "FERNET_KEY", "GOOGLE_CLIENT_SECRET"):
            resolved = get_secret(field)
            if resolved:
                object.__setattr__(self, field, resolved)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
