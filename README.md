# Email Warm-Up SaaS

Production-grade email warm-up platform (Lemwarm / Warmbox style).

## Stack
- **Backend**: FastAPI + SQLAlchemy 2.0 (async) + PostgreSQL
- **Queue**: Celery + Redis (beat + worker)
- **Auth**: JWT (access + refresh)
- **Email**: Gmail API via OAuth2
- **Frontend**: Next.js 14 (App Router) + TailwindCSS
- **Infra**: Docker Compose, Alembic migrations

## Architecture

```
backend/
  app/
    core/        -> config, security, rate limiting, logging
    db/          -> engine/session, declarative base
    models/      -> SQLAlchemy ORM models (8 tables)
    schemas/     -> Pydantic request/response schemas
    api/v1/      -> REST routers (auth, gmail, mailboxes, warmup, statistics, templates, admin)
    services/    -> business logic (gmail client, token encryption, template engine, warmup engine, inbox manager)
    tasks/       -> Celery tasks (warmup cycle, scheduled replies, token refresh, stats rollup)
    celery_app.py
    main.py
  alembic/       -> DB migrations
frontend/
  app/           -> Next.js pages (login, register, dashboard, mailboxes, templates)
```

## What's in the marketing/billing layer

- `/` — public landing page ("Email warm-up at scale" hero, feature grid).
- `/pricing` — public pricing page, 3 tiers (Starter/Growth/Pro) rendered
  live from `GET /api/v1/billing/plans` — not hard-coded, so changing a
  price in the DB updates the page immediately.
- Logged-in users clicking "Buy Now" call `POST /api/v1/billing/subscribe`
  directly (no redirect to registration); logged-out users are sent to
  `/register` first.
- The mailbox connect flow (`GET /api/v1/gmail/oauth/callback`) checks
  `included_mailboxes + extra_mailboxes_purchased` against mailboxes
  already connected and returns `402 Payment Required` if the plan's limit
  is hit — enforced server-side, not just hidden in the UI.
- `subscribe` immediately marks the subscription `ACTIVE`; there's no real
  payment processor wired in. See the docstring in `app/api/v1/billing.py`
  for exactly where to plug in Stripe (Checkout Session + webhook) instead.

## Production hardening implemented

- **Secrets management** (`app/core/secrets.py`) — pluggable provider (env / AWS Secrets Manager / GCP Secret Manager / Vault) via `SECRETS_PROVIDER`. `FERNET_KEYS` (comma-separated, newest first) supports zero-downtime key rotation via `MultiFernet`.
- **Gmail API quota handling** (`app/services/quota_limiter.py`) — Redis token-bucket, one per mailbox, enforced before every `GmailService` call; retry/backoff specifically tuned for Gmail's 429/403 `rateLimitExceeded` responses.
- **Idempotent Celery tasks** (`app/tasks/warmup_tasks.py`) — every row a task acts on is claimed with `SELECT ... FOR UPDATE SKIP LOCKED` first, so overlapping beat ticks or worker restarts can't double-send a reply or double-process a message.
- **Gmail push notifications** (`app/services/pubsub_service.py`, `app/tasks/gmail_watch_tasks.py`, `POST /gmail/webhook/push`) — optional, see `docs/gmail-push-notifications.md`. Polling remains as a documented fallback.
- **Sentry** — `SENTRY_DSN` wires up FastAPI + Celery + SQLAlchemy integrations with `send_default_pii=False` (refresh tokens/message bodies never leave the app).
- **Multi-queue Celery** — `sending` / `inbox` / `housekeeping` queues with routing in `celery_app.py`, separate worker services in `docker-compose.yml`, so a burst in one never starves the others.
- **Real deliverability checks** (`app/services/deliverability_service.py`) — actual SPF/DKIM/DMARC DNS TXT lookups (not a heuristic), consuming plan credits via `app/services/credits_service.py`. `POST /api/v1/deliverability/checks`.
- **GDPR** (`app/services/gdpr_service.py`) — `GET /api/v1/account/export` (full data export), `DELETE /api/v1/account/me` (soft-delete + Gmail watch teardown immediately, hard-delete after a 30-day grace period via a scheduled sweep).
- **Billing audit trail** — every subscribe/upgrade/downgrade/cancel is written to `BillingAuditLog`; `GET /api/v1/billing/audit-log`.
- **Real integration test suite** (`backend/tests/`) — hits the actual FastAPI app + a real Postgres/Redis, not mocks. `.github/workflows/ci.yml` runs migrations, seeds, the full pytest suite, a real API boot + `/health` check, and a real frontend `next build` on every push/PR.

Two items are intentionally left as documentation rather than code:
- **Google OAuth verification** (`docs/google-oauth-verification.md`) — a human review process with Google, not something a codebase can automate.
- **Sending IP strategy** (`docs/sending-ip-strategy.md`) — Gmail-API-based sending goes through Google's own infrastructure, so there's no IP to dedicate; the doc explains what *does* apply (per-mailbox ramp-up, SPF/DKIM/DMARC) and what would need to be built if raw-SMTP sending is ever added.

## Quick Start

```bash
cp .env.example .env
# fill in GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / SECRET_KEY / FERNET_KEY
docker compose up --build
```

- Backend API docs: http://localhost:8000/docs
- Frontend: http://localhost:3000
- Flower (Celery monitor, optional): http://localhost:5555

## Generate the 1000+ template corpus

Templates are generated combinatorially (subject fragments × greetings × body
openers × questions × closings × signoffs, all with synonym pools) — no LLM
calls, fully deterministic and offline.

```bash
docker compose exec backend python -m app.templates_data.generate_templates
```

This inserts 1000+ unique `EmailTemplate` rows into Postgres (see
`app/services/template_engine.py` for the combinatorics and rendering logic).

## Seed the pricing plans

```bash
docker compose exec backend python -m app.templates_data.seed_plans
```

Seeds three tiers — Starter / Growth / Pro — each with included mailboxes,
a per-extra-mailbox price, deliverability-test credits, AI-insight credits,
and priority-support/API-access flags. `GET /api/v1/billing/plans` is
public (no auth) and powers the `/pricing` marketing page. A user must
have an `ACTIVE` subscription (`POST /api/v1/billing/subscribe`) with
enough included+purchased mailbox slots before a new Gmail mailbox can be
connected — this is enforced server-side in the OAuth callback, not just
in the UI. `subscribe` itself is billing-provider-ready but does not talk
to a real payment processor (see the docstring in `app/api/v1/billing.py`
for how to wire in Stripe).

## Gmail OAuth setup

1. Create a project in Google Cloud Console.
2. Enable the **Gmail API**.
3. Create OAuth 2.0 credentials (Web application).
4. Authorized redirect URI: `http://localhost:8000/api/v1/gmail/oauth/callback`
5. Scopes requested: `gmail.modify`, `gmail.send`, `gmail.readonly`, `userinfo.email`
6. Put client id/secret in `.env`.

## Database migrations

```bash
docker compose exec backend alembic revision --autogenerate -m "init"
docker compose exec backend alembic upgrade head
```

## Running tests

Requires a real Postgres + Redis (not mocked) — see `.github/workflows/ci.yml`
for the exact service setup CI uses. Locally:

```bash
docker compose up -d postgres redis
cd backend
alembic upgrade head
pytest -v
```

DNS-dependent deliverability tests (`test_deliverability_service.py`) skip
themselves automatically if outbound DNS is unreachable in your environment,
rather than failing on an infra limitation.

## Security notes

- Refresh tokens are encrypted at rest with Fernet (`FERNET_KEY`, 32-byte urlsafe base64).
- All mutating endpoints require a valid JWT (`Authorization: Bearer <token>`) and are scoped to `current_user`.
- Rate limiting via `slowapi` (Redis-backed) on auth and OAuth endpoints.
- All Celery task executions and Gmail API calls are recorded in `ActivityLogs`.

## Known limitations / honest caveats

This is a complete, runnable reference implementation of the architecture
requested. A few things are intentionally simplified and should be hardened
before real production use with real Gmail accounts:

- Gmail API quotas: sending/reading at scale needs exponential backoff tuning
  and per-mailbox quota tracking (a stub `rate_limit.py` is provided).
- Google verifies OAuth apps for sensitive scopes (`gmail.modify`) before
  general availability — you'll need to go through Google's verification.
- Spam-folder detection uses Gmail's `SPAM` label via the `users.messages.list`
  API; there's no way to detect "landed in spam" for mail delivered to a
  provider you don't control other than checking your own authorized mailbox.
- The warm-up "health score" formula is a heuristic (documented in
  `analytics.py`), not an industry-standard formula (none is publicly
  standardized by Google/Gmail).
