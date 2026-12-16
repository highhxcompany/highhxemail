"""
Deterministic, LLM-free email generation.

Design
------
`EmailTemplate` rows are stored per *category* (subject / greeting / opener /
question / closing / signoff). At send time we:

  1. Randomly pick one active row from each category.
  2. Run its `body` text through `_apply_synonyms`, which replaces any
     `{{slot}}` placeholder with a random pick from a hard-coded synonym
     pool for that slot (name, greeting, question, closing, adjective,
     topic, timeframe...). This is where most of the *uniqueness* comes
     from — each of the ~1000 template rows can render many different
     concrete strings.
  3. Concatenate greeting + opener + question + closing + signoff into a
     body, and subject fragment (+ a random subject synonym pass) into
     the subject line.

This yields, conservatively, (subject rows) x (greeting rows) x (opener
rows) x (question rows) x (closing rows) x (signoff rows) x (synonym
substitutions per slot) unique emails — many orders of magnitude beyond
1000, from a corpus of ~1000+ materialized template rows.
"""
from __future__ import annotations

import random
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.template import EmailTemplate

PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")

# Synonym pools used to fill {{slot}} placeholders inside template bodies.
SYNONYM_POOLS: dict[str, list[str]] = {
    "name": [
        "there", "friend", "team", "folks", "everyone", "colleague",
    ],
    "greeting_word": ["Hi", "Hello", "Hey", "Good morning", "Good afternoon", "Greetings"],
    "adjective": [
        "great", "quick", "brief", "short", "important", "interesting",
        "useful", "timely", "relevant", "helpful",
    ],
    "topic": [
        "our recent conversation", "the project update", "this week's plan",
        "the proposal", "our last discussion", "the upcoming schedule",
        "the latest changes", "the roadmap", "next steps", "the report",
        "the onboarding process", "the release notes", "the feedback loop",
        "the quarterly review", "the client update", "the team sync",
    ],
    "timeframe": [
        "today", "this week", "this morning", "recently", "this afternoon",
        "earlier", "this month", "shortly", "soon",
    ],
    "question_topic": [
        "how things are going on your end",
        "if you had a chance to look at this",
        "what you think about the timeline",
        "whether this works for you",
        "if there's anything you need from me",
        "how the rest of your week is shaping up",
        "if we're still aligned on next steps",
        "what your thoughts are so far",
    ],
    "closing_word": [
        "Thanks", "Thank you", "Appreciate it", "Cheers", "Best", "Much appreciated",
    ],
    "signoff_name": [
        "Best regards", "Kind regards", "Talk soon", "Speak soon", "Best",
        "Warm regards", "Cheers", "All the best",
    ],
}


def _apply_synonyms(text: str, rng: random.Random) -> str:
    def _sub(match: re.Match) -> str:
        slot = match.group(1)
        pool = SYNONYM_POOLS.get(slot)
        if not pool:
            return match.group(0)
        return rng.choice(pool)

    return PLACEHOLDER_RE.sub(_sub, text)


def _pick_random(db: Session, category: str, rng: random.Random) -> EmailTemplate | None:
    rows = db.execute(
        select(EmailTemplate).where(EmailTemplate.category == category, EmailTemplate.is_active.is_(True))
    ).scalars().all()
    if not rows:
        return None
    return rng.choice(rows)


def generate_email(db: Session, seed: uuid.UUID | int | None = None, max_attempts: int = 5) -> tuple[str, str]:
    """Returns (subject, body) for a brand-new warm-up email. Re-rolls the
    combination (up to max_attempts) if the rendered result trips the
    spam-trigger-phrase checker — see app.services.spam_word_checker."""
    from app.services.spam_word_checker import is_safe_to_send

    rng = random.Random(seed)  # seed=None -> os.urandom-backed, fully random

    for _ in range(max_attempts):
        subject_tpl = _pick_random(db, "subject", rng)
        greeting_tpl = _pick_random(db, "greeting", rng)
        opener_tpl = _pick_random(db, "opener", rng)
        question_tpl = _pick_random(db, "question", rng)
        closing_tpl = _pick_random(db, "closing", rng)
        signoff_tpl = _pick_random(db, "signoff", rng)

        subject = _apply_synonyms(subject_tpl.body, rng) if subject_tpl else "Quick note"
        parts = [
            _apply_synonyms(greeting_tpl.body, rng) if greeting_tpl else "Hi,",
            "",
            _apply_synonyms(opener_tpl.body, rng) if opener_tpl else "Just checking in.",
            _apply_synonyms(question_tpl.body, rng) if question_tpl else "Let me know your thoughts.",
            "",
            _apply_synonyms(closing_tpl.body, rng) if closing_tpl else "Thanks,",
            _apply_synonyms(signoff_tpl.body, rng) if signoff_tpl else "Best",
        ]
        body = "\n".join(p for p in parts if p is not None)

        if is_safe_to_send(subject, body):
            return subject, body

    # Exhausted retries (shouldn't happen with this corpus) — return the
    # last candidate rather than failing the whole send outright; the
    # activity log / caller can still see it was a low-margin pick.
    return subject, body


def generate_reply(db: Session, original_subject: str, seed: uuid.UUID | int | None = None, max_attempts: int = 5) -> tuple[str, str]:
    from app.services.spam_word_checker import is_safe_to_send

    rng = random.Random(seed)
    subject = original_subject if original_subject.lower().startswith("re:") else f"Re: {original_subject}"

    reply_openers = [
        "Thanks for the note — {{topic}}.",
        "Appreciate the update on {{topic}}.",
        "Got it, thanks for flagging {{topic}}.",
        "Makes sense, thanks for sharing {{topic}}.",
        "Good to know, thanks for the context on {{topic}}.",
    ]

    for _ in range(max_attempts):
        greeting_tpl = _pick_random(db, "greeting", rng)
        opener_tpl = _pick_random(db, "opener", rng)
        closing_tpl = _pick_random(db, "closing", rng)
        signoff_tpl = _pick_random(db, "signoff", rng)

        body_lines = [
            _apply_synonyms(greeting_tpl.body, rng) if greeting_tpl else "Hi,",
            "",
            _apply_synonyms(rng.choice(reply_openers), rng),
            _apply_synonyms(opener_tpl.body, rng) if opener_tpl else "",
            "",
            _apply_synonyms(closing_tpl.body, rng) if closing_tpl else "Thanks,",
            _apply_synonyms(signoff_tpl.body, rng) if signoff_tpl else "Best",
        ]
        body = "\n".join(l for l in body_lines if l)

        if is_safe_to_send(subject, body):
            return subject, body

    return subject, body
