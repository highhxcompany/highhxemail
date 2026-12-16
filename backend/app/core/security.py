"""
Password hashing, JWT issuance/verification, and symmetric encryption
for OAuth refresh tokens (Fernet / AES-128-CBC + HMAC, via `cryptography`).
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings
from app.core.secrets import get_secret_list

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login")


_PLACEHOLDER_FERNET_VALUES = {"REPLACE_WITH_GENERATED_FERNET_KEY", ""}


def _build_multi_fernet() -> MultiFernet:
    """Supports zero-downtime key rotation: FERNET_KEYS (comma-separated,
    newest first) takes priority over the single FERNET_KEY. New secrets
    are always encrypted with the first key; decryption is tried against
    every key in the list, so old refresh tokens keep working until a
    background re-encryption pass rewrites them with the new key."""
    rotation_keys = get_secret_list("FERNET_KEYS")
    keys = rotation_keys or [settings.FERNET_KEY]

    if any(k in _PLACEHOLDER_FERNET_VALUES for k in keys):
        raise RuntimeError(
            "FERNET_KEY in your .env is still the placeholder value. "
            "Generate a real one and put it in .env, then restart:\n\n"
            "  python3 -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\"\n\n"
            "Copy the output into FERNET_KEY=... in .env (not .env.example)."
        )

    try:
        return MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in keys])
    except ValueError as exc:
        raise RuntimeError(
            f"FERNET_KEY in your .env is not a valid Fernet key ({exc}). "
            "Generate a real one and put it in .env, then restart:\n\n"
            "  python3 -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        ) from exc


_fernet = _build_multi_fernet()


def reload_fernet_keys() -> None:
    """Call after rotating keys in the secrets backend (e.g. from an admin
    endpoint or a deploy hook) to pick up the new key set without a restart."""
    global _fernet
    from app.core.secrets import clear_secret_cache

    clear_secret_cache()
    _fernet = _build_multi_fernet()


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_token(subject: str, expires_delta: timedelta, token_type: str = "access", extra: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(user_id: str) -> str:
    return create_token(
        user_id,
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        token_type="access",
    )


def create_refresh_token(user_id: str) -> str:
    return create_token(
        user_id,
        timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        token_type="refresh",
    )


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def encrypt_secret(raw: str) -> str:
    """Encrypt a refresh token / client secret before storing at rest."""
    return _fernet.encrypt(raw.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet.decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError("Unable to decrypt stored secret; FERNET_KEY may have changed")
