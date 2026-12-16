# Sending IP strategy — and why it mostly doesn't apply here

Traditional SMTP-based warm-up tools (sending mail directly via SMTP from
IPs you or your ESP control) care a lot about IP strategy: shared vs
dedicated IPs, IP reputation isolation between customers, IP warm-up
schedules independent of mailbox warm-up.

**This platform sends through the Gmail API, not raw SMTP.** Every
message is submitted via `users.messages.send`, which Google relays from
its own sending infrastructure. You never get, and can't configure, the
outbound IP — Google's reputation systems handle that entirely on their
side, shared across every Gmail/Workspace sender on the planet.

## What this means concretely

- There's no "dedicated IP" tier to sell, because there's no IP to
  dedicate. If a plan ever promises one, that promise is false for the
  Gmail-API sending path.
- Reputation isolation between your customers is a non-issue for IP
  reputation specifically — Google's infrastructure already isolates by
  authenticated sending identity (the mailbox), not by client IP.
- The levers that *do* apply and matter are the ones already implemented:
  gradual per-mailbox send-volume ramp-up (`daily_send_limit` /
  `ramp_up_day` on `Mailbox`), realistic reply/open timing, and — the
  single biggest lever — correct SPF/DKIM/DMARC on the sending domain
  (see `app/services/deliverability_service.py`).

## If you later add non-Gmail sending (raw SMTP / other ESPs)

At that point IP strategy becomes real again, and you'd want:
- A pool of dedicated warm IPs per customer tier (shared for
  Starter/Growth, dedicated for Pro), with its own independent
  warm-up ramp separate from the mailbox-level ramp.
- IP-to-mailbox affinity tracked in the schema (a new
  `SendingIP` table FK'd from `Mailbox`), so a flagged IP doesn't
  silently degrade every mailbox routed through it.
- Reverse DNS (PTR) configured per IP, checked as part of the
  deliverability check alongside SPF/DKIM/DMARC.

None of that exists in this codebase today because it isn't needed for
the Gmail-API-only sending path that's actually implemented.
