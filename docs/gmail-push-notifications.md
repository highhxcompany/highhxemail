# Gmail push notifications (Pub/Sub) setup

Optional. Without this configured, inbox management falls back entirely
to polling (`process_inbox_management`, every 2 minutes) — correct but
slower and slightly more quota-hungry. With it configured, most inbox
changes are handled within seconds via push, and polling becomes a
safety net for missed/duplicate notifications (Pub/Sub push is
at-least-once, not exactly-once, and notifications can occasionally be
dropped).

## One-time GCP setup

1. In the same GCP project as your OAuth client, create a Pub/Sub topic:
   ```
   gcloud pubsub topics create gmail-push
   ```
2. Grant Gmail's push service account publish rights on it:
   ```
   gcloud pubsub topics add-iam-policy-binding gmail-push \
     --member="serviceAccount:[email protected]" \
     --role="roles/pubsub.publisher"
   ```
3. Create a push subscription pointing at this backend's webhook:
   ```
   gcloud pubsub subscriptions create gmail-push-sub \
     --topic=gmail-push \
     --push-endpoint="https://your-domain.com/api/v1/gmail/webhook/push?token=YOUR_PUBSUB_WEBHOOK_TOKEN"
   ```
4. Set in `.env`:
   ```
   GOOGLE_PUBSUB_TOPIC=projects/your-project/topics/gmail-push
   PUBSUB_WEBHOOK_TOKEN=a_long_random_shared_secret
   ```

## What the app does with this

- `tasks/gmail_watch_tasks.renew_expiring_watches` (daily beat task) calls
  `users.watch()` for every running mailbox whose subscription is missing
  or expiring within 24h. Watches expire after ~7 days by Gmail's design.
- Gmail publishes a `{emailAddress, historyId}` payload to the topic on
  any change to a watched mailbox; Pub/Sub pushes it to
  `POST /api/v1/gmail/webhook/push`.
- The webhook decodes it and calls `services/pubsub_service.py`, which
  diffs Gmail's History API from the mailbox's last known `historyId`
  against messages this app already tracks, and routes any changed ones
  through the same `inbox_manager.process_inbound_message` pipeline the
  polling task uses — so behavior is identical either way, just faster.

## Verifying the webhook is really Google

The current implementation checks a shared-secret `?token=` query param.
For stronger verification in production, configure the push subscription
with an OIDC token (a dedicated service account + audience), and validate
that token's signature in the webhook handler instead of / in addition to
the shared secret — see
https://cloud.google.com/pubsub/docs/push#authentication for the exact
subscription config and token validation steps.

## If you don't set this up

Nothing breaks. `renew_expiring_watches` no-ops
(`{"renewed": 0, "skipped_no_topic": true}`) and
`process_inbox_management` keeps polling every 2 minutes as it always
has.
