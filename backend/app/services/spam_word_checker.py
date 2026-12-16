"""
Scores generated email text against a list of phrases that spam filters
(and Gmail's own classifier) are well-documented to weight heavily —
ALL-CAPS shouting, excessive punctuation, and classic spam-trigger
phrases ("act now", "risk free", "click here", "$$$", etc.). This isn't
AI content moderation — it's the same static-phrase-list technique real
deliverability tools use, applied here so the *warm-up* engine's own
generated mail never accidentally trains a mailbox's reputation down by
sending itself spam-flavored text.

Used by template_engine.generate_email/generate_reply: if a rendered
candidate scores above the threshold, the engine re-rolls a different
combination rather than sending it.
"""
from __future__ import annotations

import re

SPAM_TRIGGER_PHRASES = [
    "act now", "risk free", "click here", "buy now", "order now",
    "limited time", "urgent", "congratulations you", "you have been selected",
    "cash bonus", "free gift", "no obligation", "cancel at any time",
    "not spam", "this is not spam", "guaranteed", "100% free",
    "double your", "earn money", "extra income", "work from home",
    "winner", "you've won", "credit card required", "no credit check",
    "viagra", "weight loss", "lowest price", "special promotion",
]

EXCESSIVE_PUNCTUATION_RE = re.compile(r"[!?]{2,}")
MONEY_SIGN_RE = re.compile(r"\${2,}|£{2,}|€{2,}")


def _caps_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    caps = [c for c in letters if c.isupper()]
    return len(caps) / len(letters)


def score_spam_risk(subject: str, body: str) -> dict:
    """Returns {'score': 0-100, 'flags': [...]} — higher score means
    riskier content. 0 flags / low score is the common case since these
    templates are written to avoid this language in the first place;
    this exists as a safety net against future template additions, not
    because the current corpus is expected to trip it often."""
    text = f"{subject}\n{body}"
    text_lower = text.lower()
    flags: list[str] = []
    score = 0

    for phrase in SPAM_TRIGGER_PHRASES:
        if phrase in text_lower:
            flags.append(f"trigger_phrase:{phrase}")
            score += 15

    caps_ratio = _caps_ratio(subject)
    if caps_ratio > 0.6 and len(subject) > 6:
        flags.append("subject_mostly_caps")
        score += 20

    if EXCESSIVE_PUNCTUATION_RE.search(text):
        flags.append("excessive_punctuation")
        score += 10

    if MONEY_SIGN_RE.search(text):
        flags.append("repeated_money_signs")
        score += 15

    return {"score": min(100, score), "flags": flags}


def is_safe_to_send(subject: str, body: str, threshold: int = 30) -> bool:
    return score_spam_risk(subject, body)["score"] < threshold
