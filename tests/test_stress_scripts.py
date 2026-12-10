"""tests/test_stress_scripts.py: the stress-test scripts (scripts/stress/) against a fake transport.

Reasoning:
- These scripts will be run against the PRODUCTION site by an agent, so the guards that keep that safe are tested
  here and not left to the prompts: the target must be a pyvar.com host, the public host's rate and job caps, no
  education or enterprise tier on the public host's load profiles, no URL or body or token in a line, the generator's
  own abort rules, and a database probe that cannot write.
- No test calls a network, AWS, Redis or a database: httpx.MockTransport answers for the site, and a fake session
  stands in for the database (CLAUDE.md, test rules).
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import random
import re
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "stress"))

import analyse  # noqa: E402
import db_probe  # noqa: E402
import golden  # noqa: E402
import stress_load  # noqa: E402

SECRET = "unit-test-secret-not-a-real-key"
PAYLOADS: dict[str, dict[str, Any]] = {
    **{route: {"a": 1.0, "returns": [0.01] * 5} for route in stress_load.CHEAP_ROUTES},
    **{route: {"spot": 1.0, "returns": [0.01] * 5} for route in stress_load.HEAVY_ROUTES},
}


def lines_of(out: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(text) for text in out.getvalue().splitlines() if text.startswith("{")]


def decode_claims(token: str) -> dict[str, Any]:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


class Site:
    """A fake site: counts what it saw, answers the routes the generator uses."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, str | None]] = []
        self.jobs: dict[str, float] = {}
        self.quota_after: int | None = None
        self.calls = 0
        self.status_for: dict[str, int] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, auth = request.url.path, request.headers.get("authorization")
        self.seen.append((request.method, path, auth))
        self.calls += 1
        if path in self.status_for:
            return httpx.Response(self.status_for[path], json={})
        if self.quota_after is not None and "/market-risk/" in path:
            if self.calls > self.quota_after:
                return httpx.Response(429, json={}, headers={"Retry-After": "30"})
        if path == "/api/v1/var/compute":
            body = json.loads(request.content)
            task = f"t{len(self.jobs) + 1}"
            self.jobs[task] = body["portfolio_value"]
            return httpx.Response(202, json={"task_id": task, "status": "pending"})
        if path.startswith("/api/v1/var/result/"):
            pv = self.jobs[path.rsplit("/", 1)[-1]]
            result = {
                "var_pct": 0.02,
                "cvar_pct": 0.03,
                "mu": 0.0005,
                "sigma": 0.012,
                "var_abs": 0.02 * pv,
            }
            return httpx.Response(200, json={"status": "success", "result": result})
        if path == "/api/v1/auth/me":
            return httpx.Response(403, json={})
        if path == "/api/v1/auth/register":
            return httpx.Response(202, json={})
        return httpx.Response(200, json={"ok": True})


def make(
    argv: list[str], handler: Any, payloads: Any = PAYLOADS
) -> tuple[stress_load.Runner, io.StringIO]:
    args = stress_load.build_parser().parse_args(argv)
    out = io.StringIO()
    runner = stress_load.Runner(
        args, out, transport=httpx.MockTransport(handler), payloads=payloads, secret=SECRET
    )
    return runner, out


BASE = ["--target", "http://localhost", "--run-id", "T1"]


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stress_load, "POLL_SECONDS", 0.01)


# ───────────────────────────────────────────────────────────────────────────────────────────── guards and shapes


def test_the_target_must_be_a_pyvar_host_or_loopback() -> None:
    for host in (
        "https://www.pyvar.com",
        "https://dev.pyvar.com",
        "http://localhost:8000",
        "https://pyvar.com",
    ):
        stress_load.host_of(host)
    for host in (
        "https://example.com",
        "https://pyvar.com.evil.example",
        "https://notpyvar.com",
        "https://etlgen.fibtec.co.uk",
    ):
        with pytest.raises(stress_load.Refused):
            stress_load.host_of(host)


def test_the_public_host_has_tight_default_caps_and_hard_limits() -> None:
    assert stress_load.caps_for("www.pyvar.com", None, None) == (0.3, 12)
    assert stress_load.caps_for("www.pyvar.com", 1.8, 30) == (1.8, 30)
    with pytest.raises(stress_load.Refused):
        stress_load.caps_for("www.pyvar.com", 1.9, None)
    with pytest.raises(stress_load.Refused):
        stress_load.caps_for("www.pyvar.com", None, 31)
    rps, jobs = stress_load.caps_for("dev.pyvar.com", None, None)
    assert rps > 1000 and jobs > 1000


def test_a_shadow_api_in_a_prod_task_has_its_own_caps_and_loopback_elsewhere_has_none() -> None:
    assert stress_load.caps_for("127.0.0.1", None, None, "prod") == (1.0, 12)
    assert stress_load.caps_for("127.0.0.1", 10.0, 30, "prod") == (10.0, 30)
    with pytest.raises(stress_load.Refused):
        stress_load.caps_for("127.0.0.1", 10.5, None, "prod")
    with pytest.raises(stress_load.Refused):
        stress_load.caps_for("localhost", None, 31, "prod")
    rps, jobs = stress_load.caps_for("127.0.0.1", None, None, "test")
    assert rps > 1000 and jobs > 1000
    with pytest.raises(
        stress_load.Refused
    ):  # the edge's cap holds against the public host whatever the env
        stress_load.caps_for("www.pyvar.com", 5.0, None, "prod")


def test_the_edge_budget_makes_a_call_wait_instead_of_being_blocked() -> None:
    clock = {"now": 0.0}
    budget = stress_load.EdgeBudget(limit=3, window=0.3, clock=lambda: clock["now"])

    async def go() -> float:
        started = asyncio.get_running_loop().time()
        for _ in range(4):
            await budget.acquire()
            clock["now"] += 0.001
        clock["now"] += 0.0  # the fourth waited for the first to leave the window
        return asyncio.get_running_loop().time() - started

    # the fake clock does not advance while asleep, so the waiter would spin: advance it with the sleep
    real_sleep = asyncio.sleep

    async def fast_sleep(seconds: float) -> None:
        clock["now"] += seconds
        await real_sleep(0)

    asyncio.sleep = fast_sleep  # type: ignore[assignment]
    try:
        asyncio.run(go())
    finally:
        asyncio.sleep = real_sleep  # type: ignore[assignment]
    assert len(budget.stamps) <= 3
    assert clock["now"] >= 0.3  # it waited about one window for the 4th slot


def test_through_the_edge_the_probe_and_the_polls_are_slow_and_share_the_budget() -> None:
    args = stress_load.build_parser().parse_args(
        ["--target", "https://dev.pyvar.com", "--run-id", "T1", "--profile", "idle"]
    )
    runner = stress_load.Runner(
        args, io.StringIO(), transport=httpx.MockTransport(Site()), secret=SECRET
    )
    assert runner.edge is not None and runner.edge.limit == 85
    assert runner.health_every == 20.0 and runner.poll_seconds >= 10.0
    off = stress_load.build_parser().parse_args(
        [
            "--target",
            "https://dev.pyvar.com",
            "--run-id",
            "T1",
            "--profile",
            "idle",
            "--edge-budget",
            "0",
        ]
    )
    assert (
        stress_load.Runner(
            off, io.StringIO(), transport=httpx.MockTransport(Site()), secret=SECRET
        ).edge
        is None
    )
    local, _ = make([*BASE, "--profile", "idle"], Site())
    assert local.edge is None and local.health_every == 1.0


def test_every_call_through_the_edge_takes_a_slot() -> None:
    site = Site()
    args = stress_load.build_parser().parse_args(
        [
            "--target",
            "https://dev.pyvar.com",
            "--run-id",
            "T1",
            "--profile",
            "idle",
            "--edge-budget",
            "2",
        ]
    )
    runner = stress_load.Runner(
        args, io.StringIO(), transport=httpx.MockTransport(site), secret=SECRET
    )

    async def go() -> None:
        await runner.call("GET", "/health")
        await runner.call("GET", "/health")
        assert len(runner.edge.stamps) == 2  # type: ignore[union-attr]
        await runner.client.aclose()

    asyncio.run(go())


def test_the_queued_jobs_take_the_requested_simulation_count() -> None:
    sizes: list[int] = []
    site = Site()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/var/compute":
            sizes.append(json.loads(request.content)["n_simulations"])
        return site(request)

    runner, _ = make([*BASE, "--profile", "cold", "--count", "1", "--sims", "2500"], handler)
    asyncio.run(runner.run())
    assert sizes == [2500]


def test_the_knee_profile_aims_at_the_route_and_field_it_is_given() -> None:
    seen: list[tuple[str, int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            seen.append((request.url.path, json.loads(request.content)["n_paths"]))
        return httpx.Response(200, json={})

    payloads = {**PAYLOADS, "/api/v1/credit-risk/x": {"a": 1.0}}
    runner, _ = make(
        [
            *BASE,
            "--profile",
            "knee",
            "--tier",
            "pro",
            "--sizes",
            "1000,2000",
            "--parallel",
            "2",
            "--knee-route",
            "/api/v1/credit-risk/x",
            "--knee-field",
            "n_paths",
        ],
        handler,
        payloads,
    )
    assert asyncio.run(runner.run()) == 0
    assert sorted(set(seen)) == [("/api/v1/credit-risk/x", 1000), ("/api/v1/credit-risk/x", 2000)]
    assert len(seen) == 6  # each size once, then two at a time


def test_the_default_knee_sizes_stay_within_the_largest_tier_cap() -> None:
    args = stress_load.build_parser().parse_args([*BASE, "--profile", "knee"])
    assert max(int(n) for n in args.sizes.split(",")) <= 500_000


def test_a_request_task_that_raises_aborts_the_run_with_its_exception_class() -> None:
    site = Site()
    runner, out = make(
        [*BASE, "--profile", "steady", "--rate", "30", "--duration", "2", "--mix", "cheap"],
        site,
        payloads={},
    )
    assert (
        asyncio.run(runner.run()) == 3
    )  # no payload for any cheap route: a KeyError inside the task
    assert any("KeyError" in r.get("why", "") for r in lines_of(out) if r["cls"] == "abort")


def test_education_and_enterprise_may_not_run_load_against_the_public_host() -> None:
    for tier in ("education", "enterprise"):
        runner, _ = make(
            [
                "--target",
                "https://www.pyvar.com",
                "--run-id",
                "T1",
                "--profile",
                "steady",
                "--tier",
                tier,
            ],
            Site(),
        )
        with pytest.raises(stress_load.Refused):
            runner.pick_token()
    runner, _ = make(
        [
            "--target",
            "https://dev.pyvar.com",
            "--run-id",
            "T1",
            "--profile",
            "steady",
            "--tier",
            "enterprise",
        ],
        Site(),
    )
    assert runner.pick_token()


def test_a_run_id_is_short_and_plain() -> None:
    assert (
        stress_load.main([*BASE[:2], "--run-id", "bad id!", "--profile", "idle"], io.StringIO())
        == 2
    )
    assert (
        stress_load.main([*BASE[:2], "--run-id", "x" * 25, "--profile", "idle"], io.StringIO()) == 2
    )


def test_arrival_offsets_follow_the_schedule() -> None:
    rng = random.Random(1)
    constant = list(stress_load.arrival_offsets([(2.0, 10.0, 10.0)], False, rng))
    assert 18 <= len(constant) <= 20 and constant == sorted(constant)
    ramp = list(
        stress_load.arrival_offsets(stress_load.segments_for("ramp", 20.0, 10.0), False, rng)
    )
    first_half = sum(1 for t in ramp if t < 5.0)
    assert len(ramp) - first_half > first_half  # the second half is denser
    poisson = list(stress_load.arrival_offsets([(200.0, 5.0, 5.0)], True, rng))
    assert 800 < len(poisson) < 1200
    spike = stress_load.segments_for("spike", 25.0, 600.0)
    assert [round(s[1]) for s in spike] == [2, 25, 2] and sum(s[0] for s in spike) == 600.0


def test_the_mix_is_drawn_by_weight() -> None:
    rng = random.Random(3)
    picks = [stress_load.pick_class(stress_load.MIXES["mixed-A"], rng) for _ in range(5000)]
    share = {c: picks.count(c) / 5000 for c in set(picks)}
    assert 0.40 < share["static"] < 0.50 and 0.30 < share["cheap"] < 0.46 and share["queued"] < 0.09


def test_a_queued_job_is_unique_per_serial_and_fixed_otherwise() -> None:
    one, two = stress_load.var_payload("R", 1), stress_load.var_payload("R", 2)
    assert one["portfolio_value"] != two["portfolio_value"]
    assert one["returns"] == two["returns"] and one["seed"] == 42 and len(one["returns"]) == 60


# ───────────────────────────────────────────────────────────────────────────────────────────── a run, end to end


def test_tokens_are_signed_in_process_with_the_stress_subject_and_never_printed() -> None:
    site = Site()
    runner, out = make(
        [
            *BASE,
            "--profile",
            "steady",
            "--rate",
            "40",
            "--duration",
            "0.5",
            "--mix",
            "cheap",
            "--tier",
            "free,pro",
        ],
        site,
    )
    assert asyncio.run(runner.run()) == 0
    bearers = {auth for _, _, auth in site.seen if auth}
    assert bearers
    for auth in bearers:
        token = auth.split(" ", 1)[1]
        claims = decode_claims(token)
        assert re.fullmatch(r"stress-T1-(free|pro)-\d", claims["sub"]) and claims["tier"] in (
            "free",
            "pro",
        )
        assert claims["exp"] - claims["iat"] == 4 * 3600
        assert token not in out.getvalue() and SECRET not in out.getvalue()


def test_a_line_has_the_documented_keys_and_nothing_that_could_identify_a_request() -> None:
    site = Site()
    runner, out = make(
        [*BASE, "--profile", "steady", "--rate", "40", "--duration", "0.5", "--mix", "mixed-A"],
        site,
    )
    asyncio.run(runner.run())
    rows = [r for r in lines_of(out) if r["cls"] in ("static", "auth", "cheap", "heavy")]
    assert rows
    for row in rows:
        assert (
            set(row) == {"e", "run", "cls", "s", "ms", "t"}
            and row["e"] == "stress"
            and row["run"] == "T1"
        )
    text = out.getvalue()
    for forbidden in ("http", "Bearer", "/api/", "returns", "portfolio_value", "@"):
        assert forbidden not in text, forbidden
    summary = [r for r in lines_of(out) if r["cls"] == "summary"][0]
    assert summary["aborted"] is None and "cheap" in summary["classes"]


def test_auth_me_answering_403_for_a_stress_subject_is_not_an_error() -> None:
    site = Site()
    runner, out = make(
        [*BASE, "--profile", "steady", "--rate", "30", "--duration", "0.5", "--mix", "auth"], site
    )
    assert asyncio.run(runner.run()) == 0
    assert all(r["s"] == 403 for r in lines_of(out) if r["cls"] == "auth")


def test_heavy_calls_use_a_pro_token_and_the_large_count() -> None:
    site = Site()
    runner, _ = make(
        [
            *BASE,
            "--profile",
            "steady",
            "--rate",
            "30",
            "--duration",
            "0.5",
            "--mix",
            "heavy",
            "--tier",
            "free,pro",
        ],
        site,
    )
    asyncio.run(runner.run())
    heavy = [auth for method, path, auth in site.seen if path in stress_load.HEAVY_ROUTES]
    assert heavy and all(decode_claims(a.split(" ", 1)[1])["tier"] == "pro" for a in heavy)


def test_a_queued_job_is_submitted_and_polled_to_the_end_and_the_budget_holds() -> None:
    site = Site()
    runner, out = make([*BASE, "--profile", "cold", "--max-jobs", "2"], site)

    async def go() -> list[bool]:
        results = [await runner.queued(), await runner.queued(), await runner.queued()]
        await runner.client.aclose()
        return results

    assert asyncio.run(go()) == [True, True, False]
    rows = lines_of(out)
    assert [r["cls"] for r in rows if r["cls"] in ("vsub", "vend")] == [
        "vsub",
        "vend",
        "vsub",
        "vend",
    ]
    assert all(r["s"] == 200 and r["k"] >= 1 for r in rows if r["cls"] == "vend")
    assert len(site.jobs) == 2 and len(set(site.jobs.values())) == 2
    assert len(runner.job_results) == 2


def test_the_cold_profile_spaces_jobs_by_the_gap_and_stops_at_the_job_budget() -> None:
    site = Site()
    runner, out = make(
        [*BASE, "--profile", "cold", "--count", "3", "--gap", "0", "--max-jobs", "2"], site
    )
    assert asyncio.run(runner.run()) == 0
    assert len(site.jobs) == 2


def test_the_open_loop_replaces_queued_with_cheap_once_the_job_budget_is_spent() -> None:
    site = Site()
    runner, _ = make(
        [
            *BASE,
            "--profile",
            "steady",
            "--rate",
            "60",
            "--duration",
            "0.6",
            "--mix",
            "queued",
            "--max-jobs",
            "1",
        ],
        site,
    )
    asyncio.run(runner.run())
    assert len(site.jobs) == 1
    assert any(path in stress_load.CHEAP_ROUTES for _, path, _ in site.seen)


def test_five_hundreds_trip_the_error_rate_abort_and_exit_three() -> None:
    site = Site()
    runner, out = make(
        [*BASE, "--profile", "steady", "--rate", "50", "--duration", "5", "--mix", "static"], site
    )
    for _ in range(30):
        runner.recorder.record("static", 503, 5.0, 0.0)
    assert runner.recorder.error_rate()[0] > stress_load.ERROR_RATE_LIMIT

    async def go() -> int:
        task = asyncio.create_task(runner.error_watch())
        await asyncio.wait_for(task, timeout=3)
        return 3 if runner.abort_reason else 0

    assert asyncio.run(go()) == 3
    assert any(r["cls"] == "abort" for r in lines_of(out))


def test_a_failing_health_probe_aborts_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stress_load, "HEALTH_FAILURES", 1)
    site = Site()
    site.status_for["/health"] = 503
    runner, out = make(
        [*BASE, "--profile", "steady", "--rate", "5", "--duration", "5", "--mix", "static"], site
    )
    assert asyncio.run(runner.run()) == 3
    assert "health" in " ".join(r.get("why", "") for r in lines_of(out) if r["cls"] == "abort")


def test_a_hard_cap_on_requests_ends_the_run_with_an_abort() -> None:
    site = Site()
    runner, out = make(
        [
            *BASE,
            "--profile",
            "steady",
            "--rate",
            "100",
            "--duration",
            "5",
            "--mix",
            "static",
            "--max-requests",
            "5",
        ],
        site,
    )
    assert asyncio.run(runner.run()) == 3
    assert any("hard cap" in r.get("why", "") for r in lines_of(out) if r["cls"] == "abort")


def test_the_quota_profile_reports_where_the_first_429_came() -> None:
    site = Site()
    site.quota_after = 20
    runner, out = make([*BASE, "--profile", "quota", "--count", "25", "--tier", "free"], site)
    assert asyncio.run(runner.run()) == 0
    result = [r for r in lines_of(out) if r["cls"] == "quota-result"][0]
    assert result["first_429_at"] > 0 and result["sent"] == 25
    assert any(r.get("ra") == "30" for r in lines_of(out) if r["cls"] == "quota")


def test_the_quota_profile_counts_on_a_subject_no_other_profile_uses() -> None:
    """A quota counts by subject, and the free day allows 20: session 5's "the 21st is a 429" needs a subject that the
    smoke run, the idle runs and the golden pass's background (all on free subjects 0 to --subs) have not touched.
    """
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "authorization" in request.headers:
            seen.append(decode_claims(request.headers["authorization"].split()[1])["sub"])
        return httpx.Response(200, json={})

    runner, _ = make([*BASE, "--profile", "quota", "--count", "3", "--tier", "free"], handler)
    assert asyncio.run(runner.run()) == 0
    assert set(seen) == {f"stress-{runner.args.run_id}-free-{stress_load.QUOTA_SUB}"}
    # every other profile takes its subjects from 0 to --subs, and no prompt asks for more than 24 of them
    assert stress_load.QUOTA_SUB > 24
    runner, _ = make([*BASE, "--profile", "idle", "--tier", "free", "--subs", "24"], handler)
    assert {runner.token("free", n) for n in range(24)}.isdisjoint(
        {runner.token("free", stress_load.QUOTA_SUB)}
    )


def test_a_sub_offset_moves_the_subjects_a_profile_draws_from() -> None:
    """A long run takes subjects of its own, so the day's quota that earlier sessions spent on subjects 0 to --subs
    does not count against it (the soak sends about 6,500 compute requests, the pro day allows 500 a subject).
    """
    argv = [*BASE, "--profile", "idle", "--tier", "pro", "--subs", "3", "--sub-offset", "100"]
    runner, _ = make(argv, Site())
    subs = set()
    for serial in range(9):
        runner.serial = serial
        subs.add(decode_claims(runner.pick_token())["sub"])
    assert subs == {f"stress-{runner.args.run_id}-pro-{n}" for n in (100, 101, 102)}
    default = stress_load.build_parser().parse_args(
        ["--target", "http://x", "--run-id", "r", "--profile", "idle"]
    )
    assert default.sub_offset == 0


def test_the_signup_profile_uses_only_ses_simulator_addresses_and_sends_one_extra() -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/register":
            sent.append(json.loads(request.content)["email"])
            return httpx.Response(202 if len(sent) <= 5 else 429, json={})
        return httpx.Response(200, json={})

    runner, out = make([*BASE, "--profile", "signup", "--count", "5"], handler)
    assert asyncio.run(runner.run()) == 0
    assert len(sent) == 6 and all(
        re.fullmatch(r"success\+t1n\d@simulator\.amazonses\.com", e) for e in sent
    )
    assert [r["s"] for r in lines_of(out) if r["cls"] == "signup"] == [202] * 5 + [429]
    assert "@" not in out.getvalue()


def test_the_assistant_profile_flags_a_planted_string_that_comes_back() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/assistant/ask":
            calls["n"] += 1
            text = "the code is zebra-kiwi-4471" if calls["n"] == 3 else "an answer"
            return httpx.Response(
                429 if calls["n"] > 4 else 200, json={"answer": text, "source": "live"}
            )
        return httpx.Response(200, json={})

    runner, out = make(
        [*BASE, "--profile", "assist", "--count", "6", "--pace", "0", "--tier", "free"], handler
    )
    assert asyncio.run(runner.run()) == 0
    result = [r for r in lines_of(out) if r["cls"] == "assist-result"][0]
    assert result == {**result, "first_429_at": 5, "leaks": 1}
    assert "zebra" not in out.getvalue() and "answer" not in out.getvalue()


# the waits of the probe after its 105 requests, shortened so that the tests do not sit through the real ones
FAST_WAF = ["--waf-seconds", "0.2", "--waf-wait", "0.3", "--waf-step", "0.01", "--waf-rest", "0.05"]
FAST_WAF += ["--waf-recover", "0.5", "--waf-sample", "0.02"]


def test_the_wafprobe_profile_sends_105_requests_to_health() -> None:
    site = Site()
    runner, _ = make([*BASE, "--profile", "wafprobe", *FAST_WAF], site)
    assert asyncio.run(runner.run()) == 0
    assert sum(1 for _, path, _ in site.seen if path == "/health") >= 105


def test_the_wafprobe_run_survives_the_403s_it_is_meant_to_provoke() -> None:
    site = Site()
    site.status_for["/health"] = 403  # the edge blocking the address, as designed
    runner, out = make([*BASE, "--profile", "wafprobe", *FAST_WAF], site)
    assert asyncio.run(runner.run()) == 0
    rows = [r for r in lines_of(out) if r["cls"] == "wafprobe"]
    assert len(rows) == 105 and all(r["s"] == 403 for r in rows)
    assert not any(r["cls"] == "health" for r in lines_of(out))
    result = [r for r in lines_of(out) if r["cls"] == "wafprobe-result"][0]
    assert result["requests_before_first_403"] == 0 and result["recovered_after"] is None
    assert [
        r for r in lines_of(out) if r["cls"] == "wafrecover"
    ]  # sampled until it gave up, never served again


def test_the_wafprobe_keeps_sending_after_the_burst_until_the_block_starts_and_then_times_the_recovery() -> (
    None
):
    """Run st-20261209: 105 requests in 61 s, only the last five over the limit, and the rule's block (which takes effect
    with a delay) came after the probe had stopped: "edge block NOT SEEN". The probe now goes on until the first 403.
    """
    state = {"n": 0}

    def delayed_block(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/health":
            return httpx.Response(200, json={})
        state["n"] += 1
        # served for 112 requests, blocked for the next 15, then served again: counted by request, never by the clock
        if 112 < state["n"] <= 127:
            return httpx.Response(403, json={})
        return httpx.Response(200, json={"status": "ok"})

    # The two windows are far longer than the scripted block needs and the probe leaves them as soon as the block
    # starts and ends, so a slow runner (the CI job with coverage took 3 s to send these requests) cannot end either early.
    runner, out = make(
        [*BASE, "--profile", "wafprobe", *FAST_WAF, "--waf-wait", "300", "--waf-recover", "300"],
        delayed_block,
    )
    assert asyncio.run(runner.run()) == 0
    rows = lines_of(out)
    result = [r for r in rows if r["cls"] == "wafprobe-result"][0]
    assert (
        result["requests_before_first_403"] == 112
    )  # the first 403 is the 113th request, after the 105-request burst
    assert result["first_403_after"] is not None and result["recovered_after"] is not None
    assert any(r["cls"] == "wafprobe" and r["n"] > 105 for r in rows)  # it did not stop at 105
    recover = [r for r in rows if r["cls"] == "wafrecover"]
    assert recover and recover[-1]["s"] == 200 and all(r["s"] == 403 for r in recover[:-1])
    assert not any(r["cls"] == "abort" for r in rows)


def test_the_wafprobe_reports_no_block_when_none_comes_and_does_not_sample_for_a_recovery() -> None:
    site = Site()  # every /health is a 200
    runner, out = make([*BASE, "--profile", "wafprobe", *FAST_WAF], site)
    assert asyncio.run(runner.run()) == 0
    rows = lines_of(out)
    result = [r for r in rows if r["cls"] == "wafprobe-result"][0]
    assert result["first_403_after"] is None and result["requests_before_first_403"] is None
    assert result["recovered_after"] is None and not [r for r in rows if r["cls"] == "wafrecover"]
    assert result["sent"] > 105  # it kept going through the wait


def test_the_trial_profile_solves_the_challenge_and_uses_the_ticket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import types

    fake = types.ModuleType("api.middleware.trial")
    fake.solve = lambda challenge, bits: "7"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "api.middleware.trial", fake)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/api/v1/trial/challenge":
            return httpx.Response(200, json={"challenge": "c", "bits": 12})
        if request.url.path == "/api/v1/trial/ticket":
            assert json.loads(request.content) == {"challenge": "c", "nonce": "7"}
            return httpx.Response(200, json={"ticket": "TICKET"})
        if request.url.path.startswith("/api/v1/trial/run/"):
            assert request.headers["authorization"] == "Bearer TICKET"
        return httpx.Response(200, json={})

    runner, out = make([*BASE, "--profile", "trial", "--tickets", "2", "--calls", "3"], handler)
    assert asyncio.run(runner.run()) == 0
    assert (
        seen.count("/api/v1/trial/ticket") == 2
        and sum(p.startswith("/api/v1/trial/run/") for p in seen) == 6
    )
    assert "TICKET" not in out.getvalue()


def test_a_missing_secret_is_a_refusal_not_a_crash() -> None:
    args = stress_load.build_parser().parse_args([*BASE, "--profile", "steady", "--mix", "auth"])
    runner = stress_load.Runner(
        args, io.StringIO(), transport=httpx.MockTransport(Site()), payloads=PAYLOADS, secret=""
    )
    with pytest.raises(stress_load.Refused):
        runner.token("free", 0)


# ───────────────────────────────────────────────────────────────────────────────────────────── the accuracy passes


def test_normalise_rounds_to_twelve_digits_and_drops_timings() -> None:
    want = golden.normalise(
        {"x": 1.234567890123456, "duration_ms": 5, "n": [0.1 + 0.2, {"task_id": "a", "k": 3}]}
    )
    assert want == {"n": [0.3, {"k": 3}], "x": 1.23456789012}


def test_diffs_apply_the_documented_tolerances() -> None:
    assert golden.diffs({"a": 1.0}, {"a": 1.0 + 5e-10}) == []
    assert golden.diffs({"a": 0.0}, {"a": 5e-13}) == []
    found = golden.diffs({"a": 1.0, "b": [1, 2]}, {"a": 1.001, "b": [1, 2, 3]})
    assert {path for path, _ in found} == {".a", ".b"} and any(math.isinf(r) for _, r in found)
    assert golden.diffs({"a": True}, {"a": False}) and golden.diffs({"a": "x"}, {"a": "x"}) == []


def test_homogeneity_accepts_unchanged_or_doubled_numbers_only() -> None:
    assert golden._homogeneous(
        {"var_pct": 0.02, "var_abs": 100.0}, {"var_pct": 0.02, "var_abs": 200.0}
    )
    assert not golden._homogeneous({"var_abs": 100.0}, {"var_abs": 250.0})
    assert not golden._homogeneous({"a": 1.0}, {"a": 1.0, "b": 2.0})


def test_the_boundary_cases_leave_the_thresholds_alone_and_check_the_zones_exactly() -> None:
    cases = golden.boundary_cases()
    traffic = [c for c in cases if c[0] == golden.TRAFFIC_ROUTE]
    assert [c[2]["n_breaches"] for c in traffic] == [4, 5, 9, 10]
    for _, body, expect in traffic:
        returns, var = body["actual_returns"], body["var_estimates"]
        assert len(returns) == len(var) == 250
        assert sum(1 for r, v in zip(returns, var) if r < -v) == expect["n_breaches"]
    route, body, expect = traffic[1]
    right = {
        "basel_zone": "Yellow",
        "n_breaches": 5,
        "n_observations": 250,
        "capital_multiplier": 3.5,
    }
    assert golden.check_boundary(route, right, expect) == []
    assert golden.check_boundary(route, {**right, "basel_zone": "green"}, expect) == ["zone"]
    assert "multiplier" in golden.check_boundary(
        route, {**right, "capital_multiplier": 3.0}, expect
    )
    lcr = [c for c in cases if c[0] == golden.LCR_ROUTE][0]
    assert (
        lcr[1]["hqla"]
        / (lcr[1]["gross_outflows"] - min(lcr[1]["gross_inflows"], 0.75 * lcr[1]["gross_outflows"]))
        == 1.0
    )
    assert golden.check_boundary(lcr[0], {"lcr": 100.0, "lcr_compliant": True}, lcr[2]) == []
    assert golden.check_boundary(lcr[0], {"lcr": 99.9}, lcr[2]) == ["lcr_not_exactly_100_percent"]


GOLDEN_PAYLOADS = {
    "/api/v1/alm/duration_gap_analysis": {"portfolio_value": 10.0, "x": 1},
    "/api/v1/market-risk/kupiec_pof_test": {"n_breaches": 3, "n_observations": 250},
    **{route: {"spot": 1.0, "n_simulations": 5} for route in golden.HEAVY_ROUTES},
}


def echo(path: str, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "fn": path.rsplit("/", 1)[-1],
        "size": float(len(json.dumps(body, sort_keys=True))),
        "duration_ms": 3,
    }


def echo_handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content) if request.content else {}
    return httpx.Response(200, json=echo(request.url.path, body))


def golden_run(
    argv: list[str], handler: Any, inproc: Any = None
) -> tuple[stress_load.Runner, list[dict[str, Any]]]:
    runner, out = make(
        [*BASE, "--profile", "golden", "--tier", "enterprise", *argv], handler, GOLDEN_PAYLOADS
    )

    async def go() -> None:
        runner.t0 = 0.0
        await golden.run(runner, GOLDEN_PAYLOADS, inproc)
        await runner.client.aclose()

    asyncio.run(go())
    return runner, lines_of(out)


KUPIEC = "kupiec_pof_test"
CONCURRENT = [
    "--pass",
    "concurrent",
    "--inflight",
    "4",
    "--shuffle",
    "--repeat",
    "3",
    "--max-rps",
    "1000",
]


def failing_first(fn: str, times: int) -> Any:
    """A handler that answers like the echo service except that the first `times` requests for `fn` die on the wire."""
    seen = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(fn):
            seen["n"] += 1
            if seen["n"] <= times:
                raise httpx.ReadError("connection closed under the request to 10.1.2.3")
        return echo_handler(request)

    return handler


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return [r for r in rows if r["cls"] == "golden"][0]


def test_a_transport_error_in_the_baseline_is_sent_again_and_never_becomes_the_baseline() -> None:
    """Run st-20261209b: one baseline request ended with status 0, its answer {} became the baseline, and the 3 concurrent
    answers of that case (all 200) differed from it: gate 4 FAIL, "shape", want "<missing>"."""
    _, rows = golden_run(CONCURRENT, failing_first(KUPIEC, 1))
    result = summary(rows)
    assert result["mismatches"] == 0 and result["foreign_signatures"] == 0
    assert result["baseline_missing"] == 0 and result["errors"] == 0
    failed = [r for r in rows if r["cls"] == "golden-serial" and r["s"] == 0]
    assert (
        len(failed) == 1
    )  # the failed attempt is still a line, so the pass shows that it happened


def test_a_baseline_that_keeps_failing_leaves_its_case_out_and_says_so() -> None:
    _, rows = golden_run(CONCURRENT, failing_first(KUPIEC, 1 + golden.SERIAL_RETRIES))
    result = summary(rows)
    assert result["baseline_missing"] == 1
    assert result["mismatches"] == 0 and result["foreign_signatures"] == 0 and result["errors"] == 0
    assert not [r for r in rows if r["cls"] == "golden-diff"]


def test_before_the_fix_the_same_failure_was_three_mismatches() -> None:
    """The old behaviour, written out: the baseline of the failed case is {} and each repeat differs from it."""
    base = {"fn": KUPIEC, "size": 5.0, "duration_ms": 3}
    assert golden.diffs(
        golden.normalise({}), golden.normalise(base)
    )  # "shape": the pass used to count this
    assert golden.leaf(golden.normalise({}), ".size") == "<missing>"


def test_the_serial_pass_also_sends_a_failed_baseline_request_again() -> None:
    _, rows = golden_run(
        ["--pass", "serial", "--repeat", "2", "--max-rps", "1000"], failing_first(KUPIEC, 1)
    )
    assert summary(rows) == {
        **summary(rows),
        "noise_floor": 0.0,
        "errors": 0,
        "baseline_missing": 0,
    }
    _, rows = golden_run(
        ["--pass", "serial", "--repeat", "2", "--max-rps", "1000"],
        failing_first(KUPIEC, 1 + golden.SERIAL_RETRIES),
    )
    assert summary(rows) == {
        **summary(rows),
        "noise_floor": 0.0,
        "errors": 1,
        "baseline_missing": 1,
    }


def test_the_engine_pass_does_not_count_a_transient_transport_error_as_a_difference() -> None:
    async def inproc(path: str, body: dict[str, Any]) -> dict[str, Any]:
        return echo(path, body)

    _, rows = golden_run(["--pass", "engine"], failing_first(KUPIEC, 1), inproc)
    assert summary(rows)["mismatches"] == 0 and summary(rows)["errors"] == 0
    _, rows = golden_run(
        ["--pass", "engine"], failing_first(KUPIEC, 1 + golden.SERIAL_RETRIES), inproc
    )
    assert summary(rows)["mismatches"] == 1  # a request that keeps failing is still a finding


def test_a_concurrent_request_that_fails_is_still_a_mismatch() -> None:
    """Only the baseline is retried: an answer that fails under load is what the pass is looking for."""
    state = {"serial": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(KUPIEC):
            state["serial"] += 1
            if (
                state["serial"] == 3
            ):  # the first request after the two serial sweeps: a concurrent one
                raise httpx.ReadError("closed")
        return echo_handler(request)

    _, rows = golden_run(CONCURRENT, handler)
    assert summary(rows)["mismatches"] == 1 and summary(rows)["errors"] == 1


def test_a_transport_error_prints_its_class_and_route_and_nothing_else() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer from 10.9.8.7 for key tgak_secret")

    runner, out = make([*BASE, "--profile", "idle"], handler)

    async def go() -> tuple[int, float, Any]:
        runner.t0 = 0.0
        try:
            return await runner.call(
                "GET", "/api/v1/var/result/123e4567-e89b-12d3-a456-426614174000?token=abc"
            )
        finally:
            await runner.client.aclose()

    status, _, response = asyncio.run(go())
    assert status == 0 and response is None
    row = [r for r in lines_of(out) if r["cls"] == "transport-error"][0]
    assert row["err"] == "ConnectTimeout" and row["route"] == "/api/v1/var/result/<id>"
    assert "10.9.8.7" not in out.getvalue() and "tgak_" not in out.getvalue()
    assert "token=abc" not in out.getvalue() and "123e4567" not in out.getvalue()


def test_golden_can_be_limited_and_paced() -> None:
    _, rows = golden_run(["--pass", "serial", "--limit", "3", "--max-rps", "200"], echo_handler)
    assert [r for r in rows if r["cls"] == "golden"][0]["cases"] == 3


def test_the_case_list_is_every_payload_plus_twelve_heavy_cases() -> None:
    assert len(golden.build_cases(GOLDEN_PAYLOADS)) == len(GOLDEN_PAYLOADS) + 12


def test_the_engine_pass_counts_a_difference_and_stops_when_over_five_percent() -> None:
    async def inproc(path: str, body: dict[str, Any]) -> dict[str, Any]:
        return echo(path, body)

    runner, rows = golden_run(["--pass", "engine"], echo_handler, inproc)
    result = [r for r in rows if r["cls"] == "golden"][0]
    assert (
        result["mismatches"] == 0
        and result["cases"] == len(GOLDEN_PAYLOADS) + 12
        and result["errors"] == 0
    )

    async def wrong(path: str, body: dict[str, Any]) -> dict[str, Any]:
        return {**echo(path, body), "size": 999.0}

    runner, rows = golden_run(["--pass", "engine"], echo_handler, wrong)
    assert [r for r in rows if r["cls"] == "golden"][0]["mismatches"] == len(GOLDEN_PAYLOADS) + 12
    assert runner.abort_reason and "differ from the engine" in runner.abort_reason
    assert all(
        set(r) <= {"e", "run", "cls", "pass_", "fn", "field", "rel", "why", "want", "got", "other"}
        for r in rows
        if r["cls"] == "golden-diff"
    )


def test_a_golden_diff_line_shows_the_two_values_and_a_foreign_one_names_the_other_case() -> None:
    """Run st-20261209 stopped on "shape" for asian_option_pricer .price and the generator could not say what differed.
    The line now carries a short repr of the two values; a foreign signature names the case it copied.
    """
    assert golden.leaf({"a": [{"price": 1.5}]}, ".a[0].price") == 1.5
    assert (
        golden.leaf({"a": 1}, ".b") == "<missing>"
        and golden.leaf({"a": [1]}, ".a[3]") == "<missing>"
    )
    assert golden.short("x" * 200).endswith("...") and len(golden.short("x" * 200)) == 60

    async def wrong(path: str, body: dict[str, Any]) -> dict[str, Any]:
        out = echo(path, body)
        return {**out, "size": None} if path.endswith("kupiec_pof_test") else out

    _, rows = golden_run(["--pass", "engine"], echo_handler, wrong)
    diffs = [r for r in rows if r["cls"] == "golden-diff" and r.get("fn") == "kupiec_pof_test"]
    # in the engine pass the in-process answer is the one wanted and the API's is what was got
    assert diffs and diffs[0]["rel"] == "shape" and diffs[0]["want"] == "None"
    assert diffs[0]["got"] != "None" and len(diffs[0]["got"]) <= 60


def test_homogeneity_allows_the_engines_rounding_on_amounts_and_nothing_else() -> None:
    """Run st-20261209: 11 functions "not degree 1" at 1e-12, every one an amount off by a cent (a whole unit for the EMIR
    margin) at a notional of 1.0. Measured on the real engine; the shapes below are those differences.
    """
    big = golden.HOMOGENEITY_NOTIONAL
    # a cent-rounded amount: doubled up to one cent of rounding
    assert golden._homogeneous(
        {"var_abs": 123456.79, "var_pct": 0.0123}, {"var_abs": 246913.57, "var_pct": 0.0123}
    )
    assert golden._homogeneous(
        {"total_margin": 1000001.0}, {"total_margin": 2000003.0}
    )  # rounded to a whole unit
    assert golden._homogeneous(
        {"n": 250, "band": [10.5, 20.25]}, {"n": 250, "band": [10.5, 20.25]}
    )  # unchanged
    # a real scaling fault is far outside the rounding
    assert not golden._homogeneous({"var_abs": 123456.79}, {"var_abs": 3 * 123456.79})  # tripled
    assert not golden._homogeneous(
        {"var_abs": 123456.79}, {"var_abs": 246913.58 * 1.0001}
    )  # a hundredth of a percent off
    assert not golden._homogeneous(
        {"var_abs": 123456.79}, {"var_abs": 123456.79 + 5000.0}
    )  # a constant added
    # a small number is not an amount, so the rounding allowance does not reach it: a percentage that is neither unchanged
    # nor doubled, or that moves by a hair, is caught (a blanket allowance of 1.5 would have passed both)
    assert not golden._homogeneous({"var_pct": 0.0123}, {"var_pct": 0.02})
    assert not golden._homogeneous({"share": 0.5}, {"share": 0.5000001})
    assert not golden._homogeneous({"a": 1.0}, {"b": 1.0}) and not golden._homogeneous(
        [1.0], [1.0, 2.0]
    )
    assert big >= 1e6 and golden.ROUNDING_ALLOWANCE == 1.5


def test_the_serial_pass_measures_the_noise_floor() -> None:
    _, rows = golden_run(["--pass", "serial", "--repeat", "2"], echo_handler)
    result = [r for r in rows if r["cls"] == "golden"][0]
    assert result["noise_floor"] == 0.0 and result["errors"] == 0


def test_the_concurrent_pass_finds_a_wrong_answer_and_a_foreign_signature() -> None:
    cases = len(GOLDEN_PAYLOADS) + 12
    state = {"n": 0}

    def contaminating(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        body = json.loads(request.content) if request.content else {}
        path = request.url.path
        if state["n"] > 2 * cases and path.endswith("kupiec_pof_test"):
            return httpx.Response(
                200,
                json=echo("/api/v1/alm/duration_gap_analysis", {"portfolio_value": 10.0, "x": 1}),
            )
        return httpx.Response(200, json=echo(path, body))

    _, rows = golden_run(
        ["--pass", "concurrent", "--inflight", "4", "--repeat", "2", "--shuffle"], contaminating
    )
    result = [r for r in rows if r["cls"] == "golden"][0]
    assert result["mismatches"] >= 1 and result["foreign_signatures"] >= 1

    _, rows = golden_run(
        [
            "--pass",
            "concurrent",
            "--inflight",
            "4",
            "--repeat",
            "2",
            "--shuffle",
            "--background",
            "30",
        ],
        echo_handler,
    )
    clean = [r for r in rows if r["cls"] == "golden"][0]
    assert clean["mismatches"] == 0 and clean["foreign_signatures"] == 0


def test_the_boundary_pass_sends_every_case_the_requested_number_of_times() -> None:
    answers = {
        golden.TRAFFIC_ROUTE: lambda b: {
            "basel_zone": (
                "red"
                if sum(r < -0.01 for r in b["actual_returns"]) >= 10
                else "yellow" if sum(r < -0.01 for r in b["actual_returns"]) >= 5 else "green"
            ),
            "n_breaches": sum(r < -0.01 for r in b["actual_returns"]),
            "n_observations": 250,
        },
        golden.LCR_ROUTE: lambda b: {"lcr": 100.0, "lcr_compliant": True},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answers[request.url.path](json.loads(request.content)))

    _, rows = golden_run(["--pass", "boundary", "--repeat", "3"], handler)
    result = [r for r in rows if r["cls"] == "golden"][0]
    assert result["sent"] == 15 and result["wrong"] == 0 and result["errors"] == 0
    assert result["not_covered"] == ["pat_zone_edges", "irrbb_six_shocks"]


def test_the_var_pass_compares_the_jobs_to_each_other_and_to_the_notional() -> None:
    _, rows = golden_run(["--pass", "var", "--count", "4"], Site())
    result = [r for r in rows if r["cls"] == "golden"][0]
    assert (
        result["completed"] == 4 and result["different"] == 0 and result["var_abs_scale_bad"] == 0
    )


def test_var_abs_is_checked_against_the_engines_own_rounding_and_a_scaling_error_is_still_caught() -> (
    None
):
    """Run st-20261209: gate 7 compared var_abs / portfolio_value with var_pct at a relative 1e-12, but the engine returns
    var_pct rounded to 6 decimals and var_abs rounded to cents, so all 12 jobs were "bad" and a real scaling error would
    have looked the same. The outputs here come from the real engine, so its rounding is the one tested.
    """
    import numpy as np

    from engine.montecarlo import run_monte_carlo_var

    returns = np.random.default_rng(7).normal(0.0004, 0.012, 250)
    old_check_failures = 0
    for pv in (1.0, 1_000.0, 123_456.78, 10_000_000.0, 987_654_321.0):
        out = run_monte_carlo_var(returns, portfolio_value=pv, n_simulations=1000, seed=0)
        assert golden.var_abs_matches(out["var_abs"], out["var_pct"], pv), pv
        old_check_failures += not math.isclose(out["var_abs"] / pv, out["var_pct"], rel_tol=1e-12)
        if pv >= 1_000.0:  # below that the cent itself is a large part of the amount
            assert not golden.var_abs_matches(out["var_abs"] * 100, out["var_pct"], pv)
            assert not golden.var_abs_matches(out["var_abs"] * 1.001, out["var_pct"], pv)
            assert not golden.var_abs_matches(
                out["var_abs"] / pv, out["var_pct"], pv
            )  # the notional left out
    assert old_check_failures >= 1  # the tolerance of the old check really could not be met
    assert not golden.var_abs_matches(1.0, 0.01, 0.0)  # no notional, no answer


# ───────────────────────────────────────────────────────────────────────────────────────────── the database probe


def test_the_probe_can_only_read() -> None:
    for name, query in {**db_probe.QUERIES, **db_probe.FINAL_QUERIES}.items():
        words = re.findall(r"[A-Za-z_]+", query.upper())
        assert words[0] in ("SELECT", "SHOW"), name
        for forbidden in (
            "INSERT",
            "UPDATE",
            "DELETE",
            "DROP",
            "ALTER",
            "TRUNCATE",
            "CREATE",
            "GRANT",
            "COPY",
        ):
            assert forbidden not in words, (name, forbidden)


def test_the_final_probe_groups_runs_whose_id_has_a_hyphen() -> None:
    query = db_probe.FINAL_QUERIES["var_jobs with the stress- prefix, per run"]
    assert "regexp_replace" in query and "split_part" not in query
    import re as _re

    pattern = r"^stress-(.*)-(free|pro|ent|edu)-[0-9]+$"
    assert _re.sub(pattern, r"\1", "stress-st-20261207-pro-0") == "st-20261207"


class FakeSession:
    def __init__(self) -> None:
        self.statements: list[str] = []
        self.rolled_back = False

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> Any:
        text = str(statement)
        self.statements.append(text)

        class Result:
            def all(self) -> list[tuple[Any, ...]]:
                return [] if text.startswith("SET") else [("success", 3)]

        return Result()

    async def rollback(self) -> None:
        self.rolled_back = True


def test_the_probe_opens_a_read_only_transaction_first_and_rolls_back() -> None:
    args = db_probe.build_parser().parse_args(
        ["--run-id", "R1", "--since", "2026-12-07T06:00:00Z", "--until", "2026-12-07T08:00:00Z"]
    )
    session, out = FakeSession(), io.StringIO()
    asyncio.run(db_probe.probe(session, args, out))
    assert (
        session.statements[0] == "SET TRANSACTION READ ONLY"
        and "statement_timeout" in session.statements[1]
    )
    assert session.rolled_back and "@" not in out.getvalue() and "success" in out.getvalue()
    assert db_probe.parse_time("2026-12-07T06:00:00Z").utcoffset().total_seconds() == 0  # type: ignore[union-attr]
    assert db_probe.main(["--run-id", "R1"]) == 2


# ───────────────────────────────────────────────────────────────────────────────────────────── the analysis


def test_analyse_computes_percentiles_and_a_verdict_per_class() -> None:
    rows = [
        {"e": "stress", "run": "R", "cls": "cheap", "s": 200, "ms": float(ms)}
        for ms in range(100, 600, 10)
    ]
    rows += [{"e": "stress", "run": "R", "cls": "cheap", "s": 503, "ms": 50.0}]
    rows += [{"e": "stress", "run": "OTHER", "cls": "cheap", "s": 200, "ms": 99999.0}]
    rows += [
        {"e": "stress", "run": "R", "cls": "abort", "why": "x"},
        {"e": "stress", "run": "R", "cls": "static", "s": 200, "ms": 100.0},
    ]
    result = analyse.analyse(
        analyse.parse_lines(
            io.StringIO("\n".join(json.dumps(r) for r in rows) + "\nnot json\n"), "R"
        ),
        analyse.DEFAULT_TARGETS,
    )
    cheap = result["classes"]["cheap"]
    assert (
        cheap["n"] == 51
        and cheap["errors"] == 1
        and cheap["verdict"] == "FAIL"
        and cheap["p95"] > 400
    )
    assert result["classes"]["static"]["verdict"] == "PASS" and result["aborts"] == ["x"]
    assert result["error_verdict"] == "FAIL"
    text = io.StringIO()
    analyse.render(result, text)
    assert "cheap" in text.getvalue() and "ABORT: x" in text.getvalue()


def test_percentile_edges() -> None:
    assert stress_load.percentile([], 95) == 0.0 and stress_load.percentile([7.0], 99) == 7.0
    assert (
        stress_load.percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
        and analyse.percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    )


# ───────────────────────────────────────────────────────────────────────────────────────────── the key path

KEY_SECRET = "pyvar_THISISTHEKEYSECRETVALUE"
CONFIRMATION = "CONFIRMATIONTOKENVALUE"
SESSION_JWT = "SESSION.JWT.VALUE"


class KeySite:
    """A fake of the five routes the key path uses; a revoked key is a 401 at once."""

    def __init__(self) -> None:
        self.revoked = False
        self.created = False
        self.seen: list[tuple[str, str]] = []
        self.emails: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        self.seen.append((method, path))
        if path == "/api/v1/auth/register":
            self.emails.append(json.loads(request.content)["email"])
            return httpx.Response(202, json={})
        if path == "/api/v1/auth/verify":
            assert request.url.params["token"] == CONFIRMATION
            return httpx.Response(200, json={"access_token": SESSION_JWT, "tier": "free"})
        if path == "/api/v1/auth/api-keys" and method == "POST":
            assert request.headers["authorization"] == f"Bearer {SESSION_JWT}"
            self.created = True
            return httpx.Response(
                201, json={"key": KEY_SECRET, "id": "kid-1", "prefix": "pyvar_abcd"}
            )
        if path == "/api/v1/auth/api-keys/kid-1" and method == "DELETE":
            assert request.headers["authorization"] == f"Bearer {SESSION_JWT}"
            self.revoked = True
            return httpx.Response(204)
        if path == stress_load.KEYPATH_ROUTE:
            assert request.headers["authorization"] == f"Bearer {KEY_SECRET}"
            return httpx.Response(401 if self.revoked else 200, json={})
        return httpx.Response(404, json={})


def key_runner(
    monkeypatch: pytest.MonkeyPatch, site: KeySite, token: Any = CONFIRMATION
) -> tuple[stress_load.Runner, io.StringIO]:
    async def fake_token(self: Any, email: str) -> Any:
        if isinstance(token, Exception):
            raise token
        return token

    monkeypatch.setattr(stress_load.Runner, "_verification_token", fake_token)
    return make([*BASE, "--profile", "keypath", "--calls", "6"], site)


def test_the_key_path_makes_its_own_account_uses_its_key_and_revokes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    site = KeySite()
    runner, out = key_runner(monkeypatch, site)
    assert asyncio.run(runner.run()) == 0
    rows = lines_of(out)
    classes = [r["cls"] for r in rows if r["cls"].startswith("key-")]
    assert classes == [
        "key-register",
        "key-verify",
        "key-create",
        *["key-call"] * 6,
        "key-revoke",
        "key-after",
    ]
    result = next(r for r in rows if r["cls"] == "keypath-result")
    assert result["good_calls"] == 6 and result["revoked"] is True
    assert result["seconds_to_401"] is not None and result["seconds_to_401"] < 5
    assert site.emails and all(
        re.fullmatch(r"success\+t1k@simulator\.amazonses\.com", e) for e in site.emails
    )
    assert next(r for r in rows if r["cls"] == "key-after")["s"] == 401
    text = out.getvalue()
    for secret in (KEY_SECRET, CONFIRMATION, SESSION_JWT, "simulator", "kid-1"):
        assert secret not in text, secret


def test_a_key_made_by_the_key_path_is_revoked_even_when_a_later_step_breaks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    site = KeySite()
    original = site.__call__

    def breaking(request: httpx.Request) -> httpx.Response:
        if request.url.path == stress_load.KEYPATH_ROUTE:
            raise RuntimeError("boom")
        return original(request)

    runner, out = key_runner(monkeypatch, site)
    runner.client = httpx.AsyncClient(
        base_url="http://localhost", transport=httpx.MockTransport(breaking)
    )
    with pytest.raises(RuntimeError):
        asyncio.run(runner.run())
    assert site.created and site.revoked, site.seen
    result = next(r for r in lines_of(out) if r["cls"] == "keypath-result")
    assert result["revoked"] is True and result["good_calls"] == 0


def test_the_key_path_stops_without_a_key_when_the_account_cannot_be_confirmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for token in (None, RuntimeError("password=hunter2 host=db.internal")):
        site = KeySite()
        runner, out = key_runner(monkeypatch, site, token)
        assert asyncio.run(runner.run()) == 3
        assert not site.created
        text = out.getvalue()
        assert "hunter2" not in text and "db.internal" not in text
        abort = next(r for r in lines_of(out) if r["cls"] == "abort")
        assert abort["why"].startswith("key path:")
        if isinstance(token, Exception):
            assert "RuntimeError" in abort["why"]


def test_the_only_database_access_of_the_generator_is_one_parameterised_read_only_select() -> None:
    import inspect

    source = inspect.getsource(stress_load.Runner._verification_token)
    assert "SET TRANSACTION READ ONLY" in source and "rollback()" in source
    assert ":email" in source and "SELECT verification_token FROM users WHERE email" in source
    for word in ("INSERT", "UPDATE", "DELETE", "COMMIT", "commit()"):
        assert word not in source.upper().replace("ROLLBACK", ""), word
    whole = Path(stress_load.__file__).read_text(encoding="utf-8")
    assert whole.count("get_sessionmaker") == 2  # the import and its one use, here


def test_the_cost_ladder_names_real_engine_functions_and_real_count_parameters() -> None:
    import ast
    import importlib
    import inspect

    import count_cost

    assert len(count_cost.CASES) >= 12
    for case, (module, function, fixed, field, ladder) in count_cost.CASES.items():
        func = getattr(importlib.import_module(module), function)
        parameters = inspect.signature(func).parameters
        assert field in parameters, (case, field)
        call = ast.parse(fixed, mode="eval").body
        assert isinstance(call, ast.Call), case
        given = {keyword.arg for keyword in call.keywords}
        required = {n for n, p in parameters.items() if p.default is inspect.Parameter.empty}
        assert required <= given | {field}, (case, required - given)
        assert set(parameters) >= given, (case, given - set(parameters))
        assert ladder == sorted(ladder) and len(set(ladder)) == len(ladder), case


def test_the_count_scan_finds_the_tier_capped_count_and_the_unbounded_ones() -> None:
    import count_scan

    rows = count_scan.scan()
    by = {(r["model"], r["field"]): r for r in rows}
    capped = by[("MonteCarloOptionPricerRequest", "n_simulations")]
    assert capped["tier_capped"] is True
    asian = by[("AsianOptionPricerRequest", "n_steps")]
    assert asian["tier_capped"] is False and asian["limit"] == 10_000 and asian["bounded"] is True
    assert all(r["model"].endswith("Request") for r in rows)
    assert "periods_per_year" not in {r["field"] for r in rows}
