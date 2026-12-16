"""
Turns the numbers behind a ramp/throttle decision into one plain-English
sentence, stored on Mailbox.last_ramp_reason and surfaced directly in the
API/UI — "why did my volume change" shouldn't require reading logs.
"""
from __future__ import annotations


def explain_ramp_decision(
    *,
    previous_limit: int,
    new_limit: int,
    health_score: int,
    bounce_rate: float,
    reply_rate_trend: float,
    reason_code: str,
) -> str:
    delta = new_limit - previous_limit
    pct = round(100 * delta / previous_limit) if previous_limit else 0

    if reason_code == "bounce_throttle":
        return (
            f"Reduced tomorrow's volume by {abs(pct)}% "
            f"({previous_limit} → {new_limit}/day) because bounce rate rose to "
            f"{bounce_rate * 100:.1f}% — bounces are treated as a harder signal "
            f"than inbox placement alone."
        )
    if reason_code == "health_throttle":
        return (
            f"Reduced tomorrow's volume by {abs(pct)}% "
            f"({previous_limit} → {new_limit}/day) because the health score "
            f"({health_score}/100) fell below the throttle threshold."
        )
    if reason_code == "health_freeze":
        return (
            f"Held volume steady at {previous_limit}/day — health score "
            f"({health_score}/100) is below the ramp-freeze threshold, so no "
            f"further increase until it recovers."
        )
    if reason_code == "reply_boosted":
        return (
            f"Increased tomorrow's volume by {pct}% "
            f"({previous_limit} → {new_limit}/day) — reply rate has been "
            f"trending up ({reply_rate_trend * 100:+.1f} pts) alongside strong "
            f"health ({health_score}/100), so the ramp moved faster than the base curve."
        )
    if reason_code == "curve_step":
        if delta > 0:
            return (
                f"Increased tomorrow's volume by {pct}% "
                f"({previous_limit} → {new_limit}/day) following the standard "
                f"warm-up curve — health ({health_score}/100) supports it."
            )
        return f"Volume held at {previous_limit}/day — already at today's curve target."

    return f"Volume set to {new_limit}/day."
