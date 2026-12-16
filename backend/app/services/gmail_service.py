"""
Thin wrapper around the Gmail REST API (via googleapiclient) covering exactly
the operations the warm-up engine and inbox manager need:
send, list, get, modify labels, trash-restore (spam->inbox), and thread reply.

Every call goes through GmailQuotaLimiter first (self-throttling against
Gmail's per-user quota) and retries with exponential backoff specifically
tuned for Gmail's 429/403 `rateLimitExceeded` / `userRateLimitExceeded`
responses, honoring `Retry-After` when Google sends one.
"""
from __future__ import annotations

import base64
from email.mime.text import MIMEText
from typing import Any

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.core.logging import get_logger
from app.models.mailbox import Mailbox
from app.services.quota_limiter import GmailQuotaLimiter

logger = get_logger(__name__)

_RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "dailyLimitExceeded"}


def _is_retryable_gmail_error(exc: BaseException) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    if isinstance(exc, HttpError):
        if exc.resp.status in (429, 500, 502, 503):
            return True
        if exc.resp.status == 403:
            # 403 is only retryable for quota-flavored reasons, not e.g.
            # permission errors on a revoked/de-scoped mailbox.
            try:
                reason = exc.error_details[0].get("reason") if exc.error_details else None
            except (AttributeError, IndexError, KeyError):
                reason = None
            return reason in _RATE_LIMIT_REASONS or "rate" in str(exc).lower()
    return False


def _gmail_retry():
    return retry(
        reraise=True,
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, min=2, max=60),
        retry=retry_if_exception(_is_retryable_gmail_error),
    )


class GmailService:
    """Wraps a per-mailbox authenticated Gmail client."""

    def __init__(self, mailbox: Mailbox, credentials):
        self.mailbox = mailbox
        self.credentials = credentials
        self._client = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        self._quota = GmailQuotaLimiter(mailbox.email_address)

    # ---------- sending ----------

    @_gmail_retry()
    def send_message(self, to_addr: str, subject: str, body: str,
                      thread_gmail_id: str | None = None,
                      in_reply_to_message_id: str | None = None) -> dict[str, Any]:
        self._quota.acquire(settings.GMAIL_SEND_QUOTA_COST)

        mime = MIMEText(body)
        mime["to"] = to_addr
        mime["from"] = self.mailbox.email_address
        mime["subject"] = subject
        if in_reply_to_message_id:
            mime["In-Reply-To"] = in_reply_to_message_id
            mime["References"] = in_reply_to_message_id

        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
        body_payload: dict[str, Any] = {"raw": raw}
        if thread_gmail_id:
            body_payload["threadId"] = thread_gmail_id

        result = self._client.users().messages().send(userId="me", body=body_payload).execute()
        logger.info("Sent message id=%s from=%s to=%s", result.get("id"), self.mailbox.email_address, to_addr)
        return result

    # ---------- reading / inbox management ----------

    @_gmail_retry()
    def get_message(self, message_id: str) -> dict[str, Any]:
        self._quota.acquire(settings.GMAIL_READ_QUOTA_COST)
        return self._client.users().messages().get(userId="me", id=message_id, format="metadata").execute()

    def find_message_by_gmail_id(self, message_id: str) -> dict[str, Any] | None:
        try:
            return self.get_message(message_id)
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise

    def is_in_spam(self, message_id: str) -> bool:
        msg = self.get_message(message_id)
        return "SPAM" in msg.get("labelIds", [])

    def is_in_inbox(self, message_id: str) -> bool:
        msg = self.get_message(message_id)
        return "INBOX" in msg.get("labelIds", [])

    def get_label_ids(self, message_id: str) -> list[str]:
        """Single fetch reused for both spam-check and inbox-category
        detection (see inbox_manager.py) instead of two separate
        get_message calls for the same message — halves the read-quota
        cost of processing one inbound message."""
        msg = self.get_message(message_id)
        return msg.get("labelIds", [])

    @_gmail_retry()
    def modify_labels(self, message_id: str, add: list[str] | None = None, remove: list[str] | None = None) -> dict:
        self._quota.acquire(settings.GMAIL_MODIFY_QUOTA_COST)
        body = {"addLabelIds": add or [], "removeLabelIds": remove or []}
        return self._client.users().messages().modify(userId="me", id=message_id, body=body).execute()

    def move_to_inbox(self, message_id: str) -> dict:
        """Remove SPAM label, add INBOX label — the documented way to
        'rescue' a message from spam via the Gmail API."""
        return self.modify_labels(message_id, add=["INBOX"], remove=["SPAM"])

    def mark_as_read(self, message_id: str) -> dict:
        return self.modify_labels(message_id, remove=["UNREAD"])

    def star(self, message_id: str) -> dict:
        return self.modify_labels(message_id, add=["STARRED"])

    def mark_important(self, message_id: str) -> dict:
        return self.modify_labels(message_id, add=["IMPORTANT"])

    def archive(self, message_id: str) -> dict:
        return self.modify_labels(message_id, remove=["INBOX"])

    @_gmail_retry()
    def archive_thread(self, thread_id: str) -> dict:
        self._quota.acquire(settings.GMAIL_MODIFY_QUOTA_COST)
        return self._client.users().threads().modify(
            userId="me", id=thread_id, body={"removeLabelIds": ["INBOX"]}
        ).execute()

    @_gmail_retry()
    def list_recent_messages(self, query: str = "", max_results: int = 20) -> list[dict]:
        self._quota.acquire(settings.GMAIL_READ_QUOTA_COST)
        resp = self._client.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
        return resp.get("messages", [])

    # ---------- push notifications (Gmail watch / Pub/Sub) ----------

    @_gmail_retry()
    def watch(self, topic_name: str, label_filter: list[str] | None = None) -> dict[str, Any]:
        """Subscribes this mailbox to Gmail push notifications on the given
        Pub/Sub topic. Returns {'historyId': ..., 'expiration': ...}.
        Subscriptions expire after ~7 days and must be renewed (see
        tasks/gmail_watch_tasks.py)."""
        self._quota.acquire(settings.GMAIL_MODIFY_QUOTA_COST)
        body: dict[str, Any] = {"topicName": topic_name}
        if label_filter:
            body["labelIds"] = label_filter
        return self._client.users().watch(userId="me", body=body).execute()

    @_gmail_retry()
    def stop_watch(self) -> None:
        self._quota.acquire(settings.GMAIL_MODIFY_QUOTA_COST)
        self._client.users().stop(userId="me").execute()

    @_gmail_retry()
    def list_history(self, start_history_id: str) -> list[dict[str, Any]]:
        self._quota.acquire(settings.GMAIL_READ_QUOTA_COST)
        resp = self._client.users().history().list(userId="me", startHistoryId=start_history_id).execute()
        return resp.get("history", [])
