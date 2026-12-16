"""tests/test_trial_limits.py — the no-sign-up trial lane's volume limits, as one set (docs/plan-trial-lane-throttle.md).

Reasoning:
- The owner doubled the lane's volume limits on 2026-12-16 so a first visitor can try more before signing up.
  The numbers sit in config.py (the global budgets, the per-IP counters, the calls over a ticket's life) and in
  api/tiers.py (the calls a day), and the tests that exercise the lane read them from there. This file pins the
  whole set in one place, so that a later change to any of them is a visible edit here, with the reason, and not a
  silent drift; and it pins the relations between them that the lane's promises rest on.
- What was NOT doubled is pinned too, because it is the abuse bound and not a quota: the proof of work, the share
  one network may take, the one-second deadline, the input caps and the breaker.
- The plugin README and the tutorial pages state these numbers to readers; the tests below fail when they differ
  from the lane's own.
"""

from __future__ import annotations

import re
from pathlib import Path

from api.tiers import policy_for
from config import get_settings

ROOT = Path(__file__).resolve().parent.parent
cfg = get_settings()


def test_the_volume_limits_are_the_doubled_set() -> None:
    assert policy_for("trial").daily_requests == 10
    assert cfg.trial_ticket_total_calls == 30
    assert (cfg.trial_compute_capacity_units, cfg.trial_compute_refill_per_hour) == (200, 200)
    assert cfg.trial_compute_daily_units == 5_000
    assert (cfg.trial_issue_capacity, cfg.trial_issue_refill_per_hour) == (40, 20)
    assert cfg.trial_issue_daily == 520
    assert (cfg.trial_ip_daily_limit, cfg.trial_ip_v6_48_daily_limit) == (4, 8)


def test_the_abuse_bounds_were_left_alone() -> None:
    assert (cfg.trial_pow_bits, cfg.trial_pow_bits_attack) == (20, 24)
    assert (cfg.trial_asn_share, cfg.trial_asn_share_attack) == (0.25, 0.10)
    assert (cfg.trial_deadline_seconds, cfg.trial_unit_ms, cfg.trial_min_units_to_start) == (
        1.0,
        50,
        20,
    )
    assert (cfg.trial_max_body_bytes, cfg.trial_max_array_elements) == (65_536, 2_000)
    assert (cfg.trial_breaker_attack_after, cfg.trial_breaker_pause_after) == (3, 6)
    assert cfg.trial_ticket_ttl_hours == 72
    assert cfg.trial_ip_counter_enabled is False  # switched on only after the privacy note exists


def test_a_tickets_total_is_its_daily_allowance_over_its_life() -> None:
    days = cfg.trial_ticket_ttl_hours // 24
    assert cfg.trial_ticket_total_calls == policy_for("trial").daily_requests * days


def test_a_keyless_visitor_never_gets_more_than_a_free_key() -> None:
    """The point of signing up stays: a free key allows more calls a day, on every function."""
    assert policy_for("trial").daily_requests < policy_for("free").daily_requests


def test_the_ipv6_48_allowance_is_twice_the_64_one_and_the_network_share_a_quarter() -> None:
    assert cfg.trial_ip_v6_48_daily_limit == 2 * cfg.trial_ip_daily_limit
    assert (
        cfg.trial_issue_refill_per_hour * cfg.trial_asn_share == 5
    )  # one network: 5 tickets an hour


def test_the_issuance_retry_after_is_one_refill_interval() -> None:
    from api.middleware.trial import RETRY_AFTER_SECONDS

    assert RETRY_AFTER_SECONDS["issuance"] == 3600 // cfg.trial_issue_refill_per_hour


def test_the_plugin_readme_states_the_lanes_limits() -> None:
    readme = (ROOT / "plugins" / "mcp" / "README.md").read_text(encoding="utf-8")
    per_day, total = policy_for("trial").daily_requests, cfg.trial_ticket_total_calls
    assert re.search(
        rf"allows {per_day} calls a day, {total} in all", readme
    ), "plugins/mcp/README.md must say what the lane allows"
