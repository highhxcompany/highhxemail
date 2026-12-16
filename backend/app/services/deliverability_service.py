"""
Real DNS TXT-record lookups for SPF, DKIM, and DMARC — no heuristics, no
guessing based on the ESP. This is the single biggest lever on actual
inbox placement, which is why it's implemented as a real check rather
than a stubbed credit counter.

DKIM is looked up by selector, and the selector isn't discoverable from
DNS alone (it's chosen by whoever configured the domain) — we try the
common defaults for the major providers and let the caller pass one
explicitly if they know it (e.g. from their ESP's setup instructions).
"""
from __future__ import annotations

import dns.resolver

from app.core.logging import get_logger

logger = get_logger(__name__)

COMMON_DKIM_SELECTORS = [
    "google", "selector1", "selector2",  # Google Workspace / Microsoft 365
    "k1", "k2",                           # Mailchimp / Sendgrid-style
    "s1", "s2",                           # generic
    "default", "dkim", "mail",
]

_resolver = dns.resolver.Resolver()
_resolver.timeout = 5
_resolver.lifetime = 5


def dns_is_reachable() -> bool:
    """Preflight check used by the test suite to skip DNS-dependent tests
    gracefully in network-restricted environments (e.g. sandboxes/CI
    runners that filter outbound DNS query types or block UDP/TCP 53
    outright) rather than failing them. Deliberately checks the same
    query type (TXT) the real checks use — some restrictive egress
    proxies allow plain A/AAAA resolution (needed for their own HTTP
    allowlisting) while still blocking or dropping other record types."""
    try:
        _resolver.resolve("google.com", "TXT")
        return True
    except Exception:  # noqa: BLE001
        try:
            _resolver.resolve("google.com", "TXT", tcp=True)
            return True
        except Exception:  # noqa: BLE001
            return False


def _txt_records(name: str) -> list[str]:
    try:
        answers = _resolver.resolve(name, "TXT")
        return ["".join(part.decode() if isinstance(part, bytes) else part for part in r.strings) for r in answers]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return []
    except dns.exception.Timeout:
        # Some networks block outbound UDP/53 but allow TCP/53 (or vice
        # versa) — retry once over TCP before giving up, since a single
        # blocked transport shouldn't be reported as "no record found"
        # (which would incorrectly read as a deliverability problem).
        try:
            answers = _resolver.resolve(name, "TXT", tcp=True)
            return ["".join(part.decode() if isinstance(part, bytes) else part for part in r.strings) for r in answers]
        except Exception:  # noqa: BLE001
            logger.warning("DNS TXT lookup timed out for %s (both UDP and TCP)", name)
            return []


def check_spf(domain: str) -> dict:
    records = [r for r in _txt_records(domain) if r.lower().startswith("v=spf1")]
    if not records:
        return {"found": False, "record": None, "valid": False}
    record = records[0]
    # A minimally-valid SPF record must end in an explicit mechanism
    # (-all hard fail, ~all soft fail, ?all neutral) — "+all" or missing
    # "all" entirely means "anyone can send as you", which defeats the point.
    valid = any(tok in record for tok in ("-all", "~all", "?all")) and "+all" not in record
    return {"found": True, "record": record, "valid": valid}


def check_dkim(domain: str, selector: str | None = None) -> dict:
    selectors_to_try = [selector] if selector else COMMON_DKIM_SELECTORS
    for sel in selectors_to_try:
        name = f"{sel}._domainkey.{domain}"
        records = [r for r in _txt_records(name) if "v=dkim1" in r.lower() or "p=" in r.lower()]
        if records:
            return {"found": True, "selector": sel, "record": records[0]}
    return {"found": False, "selector": None, "record": None}


def check_dmarc(domain: str) -> dict:
    records = _txt_records(f"_dmarc.{domain}")
    dmarc_records = [r for r in records if r.lower().startswith("v=dmarc1")]
    if not dmarc_records:
        return {"found": False, "record": None, "policy": None}
    record = dmarc_records[0]
    policy = None
    for part in record.split(";"):
        part = part.strip()
        if part.lower().startswith("p="):
            policy = part.split("=", 1)[1].strip().lower()
            break
    return {"found": True, "record": record, "policy": policy}


# Well-known public DNSBLs (DNS-based blackhole lists). A listing on any
# of these is a strong, concrete signal of deliverability trouble — these
# are what receiving mail servers actually query against incoming IPs.
DNSBL_ZONES = [
    "zen.spamhaus.org",
    "bl.spamcop.net",
    "b.barracudacentral.org",
    "dnsbl.sorbs.net",
]


def _reverse_ip(ip: str) -> str | None:
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return None
    return ".".join(reversed(parts))


def check_blacklists(ip: str) -> dict:
    """Queries each DNSBL zone for the given IP via the standard DNSBL
    lookup pattern (reversed IP + '.' + zone, checking for an A record).
    Gmail-API sending doesn't expose a client IP (see
    docs/sending-ip-strategy.md), so this is primarily useful for a
    domain's MX/sending infrastructure if you ever add non-Gmail sending,
    or for checking a domain's mail server IP directly when known."""
    reversed_ip = _reverse_ip(ip)
    if reversed_ip is None:
        return {"ip": ip, "valid_ip": False, "listed_on": [], "checked": []}

    listed_on = []
    for zone in DNSBL_ZONES:
        query = f"{reversed_ip}.{zone}"
        try:
            _resolver.resolve(query, "A")
            listed_on.append(zone)  # any A record response means "listed"
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            pass  # not listed on this zone
        except dns.exception.Timeout:
            logger.warning("DNSBL lookup timed out for %s on %s", ip, zone)

    return {"ip": ip, "valid_ip": True, "listed_on": listed_on, "checked": DNSBL_ZONES}


def resolve_mx_ips(domain: str) -> list[str]:
    """Resolves the domain's MX hosts, then their A records, so blacklist
    checks can run against the IPs that actually send/receive this
    domain's mail (relevant for domains with their own mail
    infrastructure — for Gmail/Workspace domains this typically points
    at Google's own MX, whose reputation isn't yours to manage)."""
    ips: list[str] = []
    try:
        mx_records = _resolver.resolve(domain, "MX")
    except Exception:  # noqa: BLE001
        return ips

    for mx in mx_records:
        host = str(mx.exchange).rstrip(".")
        try:
            a_records = _resolver.resolve(host, "A")
            ips.extend(str(a) for a in a_records)
        except Exception:  # noqa: BLE001
            continue
    return ips


def run_full_check(domain: str, dkim_selector: str | None = None, check_ip_blacklists: bool = True) -> dict:
    spf = check_spf(domain)
    dkim = check_dkim(domain, dkim_selector)
    dmarc = check_dmarc(domain)

    blacklist_results = []
    if check_ip_blacklists:
        for ip in resolve_mx_ips(domain)[:3]:  # cap lookups per check
            blacklist_results.append(check_blacklists(ip))

    # Simple, documented weighting — not an official Google/Gmail metric,
    # just: SPF present+valid, DKIM present, DMARC present with an
    # enforcing policy are each worth roughly a third, with a hard
    # penalty for any confirmed blacklist listing.
    score = 0
    if spf["found"] and spf["valid"]:
        score += 34
    elif spf["found"]:
        score += 15
    if dkim["found"]:
        score += 33
    if dmarc["found"]:
        score += 15
        if dmarc["policy"] in ("quarantine", "reject"):
            score += 18

    any_blacklisted = any(b["listed_on"] for b in blacklist_results)
    if any_blacklisted:
        score = max(0, score - 40)

    return {
        "domain": domain,
        "spf": spf,
        "dkim": dkim,
        "dmarc": dmarc,
        "blacklists": blacklist_results,
        "any_blacklisted": any_blacklisted,
        "score": min(100, score),
    }
