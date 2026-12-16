"""
Secrets resolution, abstracted behind one function so the rest of the app
never cares where a secret physically lives. Provider is chosen by
SECRETS_PROVIDER env var:

  - "env"    (default): read straight from process environment / .env
  - "aws"    : AWS Secrets Manager (boto3), secret name = SECRETS_AWS_PREFIX + key
  - "gcp"    : GCP Secret Manager (google-cloud-secret-manager), latest version
  - "vault"  : HashiCorp Vault KV v2 (hvac)

Only imports the provider-specific SDK when that provider is selected, so
`env` deployments don't need boto3/hvac/google-cloud installed at all.
Results are process-cached (secrets don't change mid-request) with an
explicit `clear_secret_cache()` for rotation.
"""
from __future__ import annotations

import functools
import os

_PROVIDER = os.environ.get("SECRETS_PROVIDER", "env").lower()


def clear_secret_cache() -> None:
    _resolve.cache_clear()


@functools.lru_cache(maxsize=64)
def _resolve(key: str) -> str | None:
    if _PROVIDER == "env":
        return os.environ.get(key)
    if _PROVIDER == "aws":
        return _resolve_aws(key)
    if _PROVIDER == "gcp":
        return _resolve_gcp(key)
    if _PROVIDER == "vault":
        return _resolve_vault(key)
    raise ValueError(f"Unknown SECRETS_PROVIDER: {_PROVIDER}")


def _resolve_aws(key: str) -> str | None:
    import boto3  # local import: optional dependency

    prefix = os.environ.get("SECRETS_AWS_PREFIX", "email-warmup/")
    client = boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    try:
        resp = client.get_secret_value(SecretId=f"{prefix}{key}")
        return resp.get("SecretString")
    except client.exceptions.ResourceNotFoundException:
        return os.environ.get(key)  # fall back so local/dev still works


def _resolve_gcp(key: str) -> str | None:
    from google.cloud import secretmanager  # local import: optional dependency

    project_id = os.environ["GCP_PROJECT_ID"]
    client = secretmanager.SecretManagerServiceClient()
    name = f"projects/{project_id}/secrets/{key}/versions/latest"
    try:
        resp = client.access_secret_version(name=name)
        return resp.payload.data.decode("utf-8")
    except Exception:  # noqa: BLE001 - SDK raises various google.api_core errors
        return os.environ.get(key)


def _resolve_vault(key: str) -> str | None:
    import hvac  # local import: optional dependency

    client = hvac.Client(url=os.environ["VAULT_ADDR"], token=os.environ["VAULT_TOKEN"])
    mount_point = os.environ.get("VAULT_MOUNT_POINT", "secret")
    path = os.environ.get("VAULT_SECRET_PATH", "email-warmup")
    try:
        resp = client.secrets.kv.v2.read_secret_version(path=path, mount_point=mount_point)
        return resp["data"]["data"].get(key)
    except Exception:  # noqa: BLE001
        return os.environ.get(key)


def get_secret(key: str, default: str | None = None) -> str | None:
    value = _resolve(key)
    return value if value is not None else default


def get_secret_list(key: str) -> list[str]:
    """Comma-separated secret, used for FERNET key rotation
    (FERNET_KEYS="new_key,old_key,older_key" — newest first)."""
    raw = get_secret(key, "")
    return [v.strip() for v in raw.split(",") if v.strip()]
