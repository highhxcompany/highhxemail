"""
Gmail API enforces a per-user (i.e. per-mailbox) quota of 250 "quota
units" per second, and a separate per-project daily cap. Different calls
cost different units (send ≈ 100, most read/modify calls ≈ 5). If you
blow through it you get HTTP 429 / 403 `rateLimitExceeded` responses, and
sustained abuse risks the mailbox itself getting flagged.

This module implements a simple Redis-backed token bucket, one bucket per
mailbox, refilled continuously at GMAIL_QUOTA_UNITS_PER_USER_PER_SECOND.
`GmailService` calls `acquire()` before every API call and blocks
(briefly, with a hard cap) if the bucket doesn't have enough units yet,
so a burst of sends/reads from one mailbox self-throttles instead of
tripping Google's own rate limiter.
"""
from __future__ import annotations

import time

import redis

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_redis_client: redis.Redis | None = None

# Lua script: atomic token-bucket refill + consume. KEYS[1] = bucket key.
# ARGV: capacity, refill_rate_per_sec, cost, now_ms
_TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local now = tonumber(ARGV[4])

local bucket = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(bucket[1])
local ts = tonumber(bucket[2])

if tokens == nil then
  tokens = capacity
  ts = now
end

local elapsed = math.max(0, now - ts)
tokens = math.min(capacity, tokens + (elapsed / 1000.0) * refill_rate)

local allowed = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
end

redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, 60)

return {allowed, tokens}
"""


def _get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis_client


class GmailQuotaLimiter:
    """One instance per mailbox call-site; cheap to construct."""

    def __init__(self, mailbox_email: str):
        self.key = f"gmail_quota:{mailbox_email}"
        self.capacity = settings.GMAIL_QUOTA_UNITS_PER_USER_PER_SECOND
        self.refill_rate = settings.GMAIL_QUOTA_UNITS_PER_USER_PER_SECOND  # units/sec

    def acquire(self, cost: int, max_wait_seconds: float = 10.0) -> None:
        """Blocks (with jittered backoff) until `cost` units are available,
        or raises TimeoutError past max_wait_seconds — callers should treat
        that as a signal to retry the whole task on the next beat tick
        rather than spin-waiting inside a worker."""
        client = _get_redis()
        deadline = time.monotonic() + max_wait_seconds
        attempt = 0

        while True:
            now_ms = int(time.time() * 1000)
            allowed, remaining = client.eval(
                _TOKEN_BUCKET_LUA, 1, self.key, self.capacity, self.refill_rate, cost, now_ms
            )
            if int(allowed) == 1:
                return

            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Gmail quota bucket for {self.key} did not free up {cost} units within {max_wait_seconds}s"
                )

            attempt += 1
            backoff = min(0.5 * attempt, 2.0)
            logger.debug("Gmail quota throttling %s (cost=%s, remaining=%.1f)", self.key, cost, float(remaining))
            time.sleep(backoff)
