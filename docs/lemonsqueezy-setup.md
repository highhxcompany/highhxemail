# Lemon Squeezy production setup

The integration is fully built and tested — this is the checklist to
flip it from "code works" to "actually taking payments." Everything here
is config, not code.

## 1. Get your Store ID

Lemon Squeezy dashboard → **Settings → General**. The Store ID is shown
near the top (a short number, e.g. `12345`).

```
LEMONSQUEEZY_STORE_ID=<your store id>
```

## 2. Create an API key

Settings → **API** (the page in your screenshot). Click the `+` next to
"API keys," name it something like `production-backend`, copy the value
**immediately** — Lemon Squeezy only shows it once.

```
LEMONSQUEEZY_API_KEY=<the key you just copied>
```

Use a **test-mode** key while developing (test mode is a toggle in the
dashboard) so checkouts don't touch real cards, then switch to a live key
before going live.

## 3. Create three Products (one per plan tier)

Store → **Products** → New Product, once each for Starter, Growth, Pro.
Name/description are just what customers see at checkout.

## 4. Create Variants for each billing interval you sell

Inside each Product, add a **Variant** per interval you want to offer
(Monthly / Quarterly / Yearly), each with its own price and a
subscription interval set on the variant itself. Each variant has its
own ID (visible in the variant's URL or via the API) — that's what goes
into the plan config below.

## 5. Wire the variant IDs to `seed_plans.py`

Nine env vars total (3 tiers × 3 intervals — leave any you're not
selling yet unset, that combination just won't be offered at checkout):

```
LS_STARTER_MONTHLY_VARIANT_ID=...
LS_STARTER_QUARTERLY_VARIANT_ID=...
LS_STARTER_YEARLY_VARIANT_ID=...
LS_GROWTH_MONTHLY_VARIANT_ID=...
LS_GROWTH_QUARTERLY_VARIANT_ID=...
LS_GROWTH_YEARLY_VARIANT_ID=...
LS_PRO_MONTHLY_VARIANT_ID=...
LS_PRO_QUARTERLY_VARIANT_ID=...
LS_PRO_YEARLY_VARIANT_ID=...
```

Then re-run the seed script — it's idempotent, safe to run again:

```bash
docker compose exec backend python -m app.templates_data.seed_plans
```

## 6. Create the webhook

Settings → **Webhooks** → New webhook.
- URL: `https://your-domain.com/api/v1/billing/webhooks/lemonsqueezy`
- Events: check every `subscription_*` event (created, updated,
  cancelled, resumed, expired, paused, unpaused, payment_success,
  payment_failed) — the handler reads `event_name` and only acts on
  ones starting with `subscription_`, so it's safe to select all of them.
- Copy the **Signing secret** shown after creation:

```
LEMONSQUEEZY_WEBHOOK_SECRET=<the signing secret>
```

## 7. Verify everything before announcing you take payments

```bash
curl -H "Authorization: Bearer <an admin user's access token>" \
  https://your-domain.com/api/v1/admin/billing/config-check
```

Expect:

```json
{
  "ready_for_production": true,
  "api_connection": {"configured": true, "store_name": "..."},
  "webhook_secret_configured": true,
  "missing_variant_ids": [],
  ...
}
```

If `ready_for_production` is `false`, the response tells you exactly
which of the three things (API auth, webhook secret, or specific
plan/interval variants) still needs attention — no guessing.

## 8. Do one real test-mode checkout end to end

With a **test-mode** API key configured, go to `/pricing`, subscribe to
a plan, complete checkout with Lemon Squeezy's test card
(`4242 4242 4242 4242`, any future expiry/CVC), and confirm:
- You land back on `/mailboxes?checkout=success` and see the toast.
- `GET /api/v1/billing/usage` shows the correct mailbox limit for the
  plan you bought.
- `GET /api/v1/billing/audit-log` shows a `subscribe` entry with
  `lemonsqueezy_event=subscription_created`.

Only switch `LEMONSQUEEZY_API_KEY` to a live key once that full loop
works end to end in test mode.
