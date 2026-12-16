"""
Integration test fixtures. Requires a real Postgres + Redis reachable via
DATABASE_URL/SYNC_DATABASE_URL/REDIS_URL env vars (see
.github/workflows/ci.yml, which spins up service containers for exactly
this).

Schema setup deliberately runs the real Alembic migration chain
(`alembic upgrade head` / `downgrade base`) rather than
`Base.metadata.create_all/drop_all`. Two reasons:
  1. It's what actually gets exercised in production, so a broken
     migration fails the test suite instead of only being caught the
     first time someone deploys it.
  2. `Base.metadata.drop_all()` doesn't touch Alembic's own
     `alembic_version` tracking table (that table isn't part of
     `Base.metadata`), so a bare drop_all can leave `alembic_version`
     claiming "we're at head" against a database with none of the actual
     tables present — exactly the kind of drift this project is trying
     to eliminate everywhere else. Running `downgrade base` keeps
     Alembic's own bookkeeping consistent with reality.

Event loop handling: httpx.AsyncClient + SQLAlchemy's async engine +
asyncpg all bind to *one* asyncio event loop on first use. Every async
fixture AND every async test in this suite is pinned to the same
session-scoped loop via `loop_scope="session"` (pytest-asyncio >=0.23 API)
so the module-level engine/pool never gets handed a Future that belongs
to a different loop than the one currently running.
"""
import os
import uuid

# Force test-mode behavior (rate-limit bypass, see app/core/rate_limit.py)
# regardless of whatever ENVIRONMENT happens to be set to in .env at the
# moment pytest runs. The test suite must be self-contained and not
# depend on the developer remembering to flip an env var back before
# running it — that's exactly the kind of fragile coupling that causes
# "works on my machine" test flakiness.
os.environ["ENVIRONMENT"] = "test"

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.plan import Plan, PlanTier

# Applied to every test collected under this suite: run all async test
# items on one session-scoped loop (see module docstring for why).
pytestmark = pytest.mark.asyncio(loop_scope="session")

_ALEMBIC_INI_PATH = os.path.join(os.path.dirname(__file__), "..", "alembic.ini")


@pytest_asyncio.fixture(scope="session", autouse=True, loop_scope="session")
async def _create_schema():
    cfg = Config(_ALEMBIC_INI_PATH)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield
    command.downgrade(cfg, "base")


@pytest_asyncio.fixture(loop_scope="session")
async def db_session() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session


@pytest_asyncio.fixture(loop_scope="session")
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def seeded_plan(_create_schema) -> Plan:
    """Session-scoped: Plan.tier is uniquely constrained, matching
    production reality (plans are seeded once via seed_plans.py, not
    created per-request) — so this fixture creates the row once for the
    whole test session rather than colliding on every test that uses it."""
    async with AsyncSessionLocal() as session:
        plan = Plan(
            tier=PlanTier.GROWTH,
            name="Growth",
            tagline="test plan",
            monthly_price_usd=99,
            included_mailboxes=30,
            extra_mailbox_price_usd=3.25,
            deliverability_test_credits=10,
            ai_insight_credits=10,
        )
        session.add(plan)
        await session.commit()
        await session.refresh(plan)
        return plan


def unique_email() -> str:
    return f"test-{uuid.uuid4().hex[:10]}@example.com"
