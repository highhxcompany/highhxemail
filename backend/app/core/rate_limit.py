from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings


def _rate_limit_key(request):
    # Rate limiting is meaningless (and actively harmful — self-throttling
    # a fast integration-test suite that hammers /auth/register from one
    # IP) in the test environment, so give every request its own bucket
    # there instead of disabling the middleware entirely; that keeps the
    # exact same code path under test as production without behavior
    # divergence in application logic, just in the rate-limit keying.
    if settings.ENVIRONMENT == "test":
        import uuid
        return str(uuid.uuid4())
    return get_remote_address(request)


limiter = Limiter(
    key_func=_rate_limit_key,
    storage_uri=settings.REDIS_URL,
    default_limits=[settings.RATE_LIMIT_DEFAULT],
)
