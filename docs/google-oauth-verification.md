# Google OAuth app verification

This app requests `gmail.modify` and `gmail.send` — both classified by
Google as **restricted/sensitive scopes**. This is a process, not a
config change, and it gates how many real users you can onboard.

## What happens without verification

- Up to 100 test users, added by email to the OAuth consent screen in
  Google Cloud Console, can authorize the app.
- Anyone outside that list sees an "unverified app" warning and generally
  can't get through it for sensitive scopes.
- Test-mode refresh tokens can expire after 7 days depending on
  configuration, which will silently break warm-up for those accounts.

## What verification requires

1. A **published privacy policy** and **terms of service**, publicly
   reachable at stable URLs. ✅ Already shipped at `/privacy` and
   `/terms` — replace the placeholder legal copy in
   `frontend/app/privacy/page.js` and `frontend/app/terms/page.js` with
   real legal text before submitting (a lawyer-reviewed policy, not the
   scaffolded placeholder currently there), then deploy so the URLs are
   live on your real domain.
2. A **scope justification**: a written explanation of exactly why the
   app needs `gmail.modify` (moving mail out of spam, marking
   read/starred/important) and `gmail.send` (sending warm-up mail),
   tied to a demo video showing the actual flow in the actual product.
3. A **demo video** (unlisted YouTube link is fine) walking through:
   connecting a mailbox via OAuth, and the app actually using the
   scopes it requested — send a message, then show a message being
   rescued from spam.
4. **Domain verification** in Google Search Console for the domain the
   OAuth consent screen and redirect URIs live on.
5. For `gmail.modify` specifically, Google generally requires a
   **third-party security assessment** (CASA — Cloud Application
   Security Assessment) once you're outside a narrow allowance. Budget
   real weeks and real cost for this, not days.

## Practical sequencing

1. Ship `/privacy` and `/terms`, deploy to a real domain, verify it in
   Search Console.
2. Submit for verification with the scope justification + demo video.
3. Expect a back-and-forth review cycle (Google asks follow-up
   questions; each round-trip can take days).
4. Once sensitive-scope verification clears, if usage triggers the
   CASA threshold, complete that assessment separately.

## Until verification clears

Keep the app in Testing mode with an explicit allowlist of test users,
and communicate that limitation to early customers rather than letting
them hit an opaque "unverified app" screen mid-onboarding.
