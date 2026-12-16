"""
These hit real public DNS (via app.services.deliverability_service) against
well-known domains with stable, documented DNS records — no mocking,
because the whole point of this feature is that it does a real lookup.
Network access to DNS is required for this file to pass; CI runs it with
outbound DNS allowed.
"""
import pytest

from app.services.deliverability_service import check_dmarc, check_spf, dns_is_reachable, run_full_check

pytestmark = pytest.mark.skipif(
    not dns_is_reachable(),
    reason="Outbound DNS (UDP/TCP 53) is not reachable in this environment — "
           "skipping real-DNS tests rather than failing on an infra limitation.",
)


def test_check_spf_finds_google_workspace_record():
    # google.com has published an SPF record for a very long time.
    result = check_spf("google.com")
    assert result["found"] is True
    assert "v=spf1" in result["record"].lower()


def test_check_spf_missing_domain_returns_not_found():
    result = check_spf("this-domain-should-not-exist-abcxyz123456789.com")
    assert result["found"] is False


def test_check_dmarc_finds_google_record():
    result = check_dmarc("google.com")
    assert result["found"] is True
    assert result["policy"] in ("none", "quarantine", "reject")


def test_run_full_check_returns_bounded_score():
    result = run_full_check("google.com")
    assert 0 <= result["score"] <= 100
    assert result["domain"] == "google.com"
    assert "spf" in result and "dkim" in result and "dmarc" in result
