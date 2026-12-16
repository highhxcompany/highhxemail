"""
Lightweight tests that don't require a live Postgres/Redis — they exercise
pure-Python logic (security helpers, synonym substitution regex) directly.
Full integration tests (DB-backed) would use a docker-compose test profile;
kept out of scope here to keep this runnable without extra infra.
"""
import re

from app.core.security import (
    create_access_token,
    decode_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)
from app.services.template_engine import PLACEHOLDER_RE, SYNONYM_POOLS, _apply_synonyms
import random


def test_password_hash_roundtrip():
    hashed = hash_password("correct-horse-battery-staple")
    assert verify_password("correct-horse-battery-staple", hashed)
    assert not verify_password("wrong-password", hashed)


def test_jwt_roundtrip():
    token = create_access_token("11111111-1111-1111-1111-111111111111")
    payload = decode_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["type"] == "access"


def test_fernet_roundtrip():
    secret = "1//0some-fake-refresh-token"
    enc = encrypt_secret(secret)
    assert enc != secret
    assert decrypt_secret(enc) == secret


def test_placeholder_regex_matches_known_slots():
    text = "Hi {{name}}, quick note on {{topic}} — {{question_topic}}."
    matches = PLACEHOLDER_RE.findall(text)
    assert set(matches) == {"name", "topic", "question_topic"}


def test_apply_synonyms_replaces_all_placeholders():
    rng = random.Random(42)
    text = "{{greeting_word}} {{name}}, about {{topic}}."
    rendered = _apply_synonyms(text, rng)
    assert "{{" not in rendered
    assert "}}" not in rendered
