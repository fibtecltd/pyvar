"""tests/test_regulatory_accuracy_api.py — P&L attribution zones and the six IRRBB shocks, through the API.

Reasoning:
- The accuracy pass of the December 2026 stress run left these two out (docs/stress/closure-summary.md, risk 6), and the
  validation suite calls the engine, not the routes. Here every number goes in as JSON and comes back as JSON.
- Expected values never come from the engine. The shocks are checked against the worked examples printed in the standard
  itself (BCBS d578, July 2024, SRP31.92: 41.7 bp, +25.4 bp and -1.6 bp at 3.5 years) and against the published formulas
  evaluated with `decimal`. The attribution series are built so that their Spearman correlation is a known fraction,
  1 - 6*sum(d^2)/(n(n^2-1)), counted in integers.
- The zones are those of the published test (BCBS d457, MAR32.34 to MAR32.42): the signed Spearman correlation and the
  Kolmogorov-Smirnov (KS) metric. The KS series are built so that the metric is a known number of days out of the window.
- With 250 observations and no ties a correlation of exactly 0.80 or 0.70 cannot occur (the sum of squares would have to
  be odd, or a fraction), so the nearest possible series on each side is the sharpest test there is for a real desk.
- The limits are strict in the standard ("above 0.80", "below 0.09", "less than 0.7", "above 0.12"), so a value that is a
  limit is amber. Calculated in floating point a correlation of 0.80 or 0.70 can land on either side of itself; the tests
  of exact limits below hold that it does not.
"""

from __future__ import annotations

import math
import random
from collections.abc import AsyncIterator
from decimal import Decimal, getcontext
from fractions import Fraction
from typing import Any

import numpy as np
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from scipy import stats

from api.middleware.auth import create_access_token
from engine.pnl_attribution import pnl_attribution_test_frtb_pat
from engine.reg_frtb import frtb_pl_attribution_test
from main import create_app

pytestmark = pytest.mark.asyncio
getcontext().prec = 40

PAT_ROUTES = ("market-risk/pnl_attribution_test_frtb_pat", "regulatory/frtb_pl_attribution_test")
SHOCKS = "alm/irrbb_six_standard_rate_shocks"
FRAMEWORK = "alm/irrbb_standardised_framework"
SIX = ["parallel_up", "parallel_down", "steepener", "flattener", "short_up", "short_down"]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def http() -> AsyncIterator[AsyncClient]:
    headers = {"Authorization": f"Bearer {create_access_token('accuracy', 'internal')}"}
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test", headers=headers) as client:
        yield client


async def compute(http: AsyncClient, route: str, **body: Any) -> dict[str, Any]:
    response = await http.post(f"/api/v1/{route}", json=body)
    assert response.status_code == 200, response.text
    return dict(response.json())


# ── the P&L attribution zones ────────────────────────────────────────────────────────────────────────────────


def ranks_with(n: int, sum_d2: int) -> list[int]:
    """A reordering of 1..n whose squared rank differences from 1..n add up to exactly `sum_d2`.

    Swapping two entries k places apart adds 2k^2, so disjoint swaps are picked until the total is reached; the result
    is checked by counting, not trusted.
    """
    start, rnd = list(range(1, n + 1)), random.Random(0)
    while True:
        left, ranks, free, order = sum_d2 // 2, start[:], set(range(n)), list(range(n))
        rnd.shuffle(order)
        for low in order:
            if low not in free:
                continue
            for k in range(min(math.isqrt(left), n - 1 - low), 0, -1):
                if low + k in free:
                    free -= {low, low + k}
                    ranks[low], ranks[low + k] = ranks[low + k], ranks[low]
                    left -= k * k
                    break
        if left == 0:
            assert sum((a - b) ** 2 for a, b in zip(ranks, start, strict=True)) == sum_d2
            return ranks


@pytest.mark.parametrize("route", PAT_ROUTES)
@pytest.mark.parametrize(
    ("sum_d2", "zone"),
    [
        (520_824, "green"),  # 0.80000038, the first possible correlation above 0.80 with 250 days
        (520_826, "amber"),  # 0.79999962, the first below
        (781_236, "amber"),  # 0.70000058, the first above 0.70
        (781_238, "red"),  # 0.69999981, the first below
    ],
)
async def test_the_correlation_edges_with_250_days(http, route, sum_d2, zone) -> None:
    rtpl, hpl = ranks_with(250, sum_d2), list(range(1, 251))
    exact = 1 - Decimal(6 * sum_d2) / Decimal(250 * (250**2 - 1))
    result = await compute(http, route, risk_theoretical_pnl=rtpl, hypothetical_pnl=hpl)
    assert result["zone"] == zone
    assert result["spearman_corr"] == pytest.approx(
        float(exact), abs=5.1e-7
    )  # served to 6 decimals
    assert result["ks_statistic"] == 0.0  # the same values in another order: KS takes no part
    assert (result["n_observations"], result["expected_window"]) == (250, 250)


def shifted(days: int, gap: int) -> tuple[list[int], list[int]]:
    """RTPL 1+gap..days+gap against HPL 1..days: the order is the same, and the KS metric is exactly gap/days.

    At the P&L value `gap`, `gap` of the HPL days are at or below it and none of the RTPL days; no other value does worse.
    """
    return [day + gap for day in range(1, days + 1)], list(range(1, days + 1))


@pytest.mark.parametrize("route", PAT_ROUTES)
@pytest.mark.parametrize(
    ("days", "gap", "zone"),
    [
        (250, 22, "green"),  # 0.088, the last possible value below 0.09 with 250 days
        (250, 23, "amber"),  # 0.092, the first above
        (250, 30, "amber"),  # 0.12 exactly: red needs more than the limit
        (250, 31, "red"),  # 0.124, the first above 0.12
        (
            100,
            9,
            "amber",
        ),  # 0.09 exactly (not possible with 250 days): green needs less than the limit
        (100, 8, "green"),
        (50, 6, "amber"),  # 0.12 exactly
        (50, 7, "red"),
    ],
)
async def test_the_ks_edges(http, route, days, gap, zone) -> None:
    rtpl, hpl = shifted(days, gap)
    result = await compute(http, route, risk_theoretical_pnl=rtpl, hypothetical_pnl=hpl)
    assert (result["zone"], result["spearman_corr"]) == (zone, 1.0)
    assert result["ks_statistic"] == gap / days


@pytest.mark.parametrize("route", PAT_ROUTES)
@pytest.mark.parametrize(
    ("sum_d2", "gap", "zone"),
    [
        (520_824, 25, "amber"),  # a green correlation does not repair an amber KS
        (520_826, 0, "amber"),  # nor a green KS an amber correlation
        (520_826, 25, "amber"),
        (520_824, 31, "red"),
        (781_238, 0, "red"),
    ],
)
async def test_the_worse_of_the_two_metrics_decides(http, route, sum_d2, gap, zone) -> None:
    rtpl = [rank + gap for rank in ranks_with(250, sum_d2)]
    result = await compute(
        http, route, risk_theoretical_pnl=rtpl, hypothetical_pnl=list(range(1, 251))
    )
    assert result["zone"] == zone and result["ks_statistic"] == gap / 250


@pytest.mark.parametrize("route", PAT_ROUTES)
async def test_a_desk_that_moves_against_its_model_is_red(http, route) -> None:
    """The same values in the opposite order: no KS gap and a correlation of -1. It used to count as +1, green."""
    days = list(range(1, 251))
    result = await compute(http, route, risk_theoretical_pnl=days[::-1], hypothetical_pnl=days)
    assert (result["spearman_corr"], result["ks_statistic"]) == (-1.0, 0.0)
    assert result["zone"] == "red"


@pytest.mark.parametrize("route", PAT_ROUTES)
async def test_the_variance_ratio_is_information_and_decides_nothing(http, route) -> None:
    """One day of 1,000 times the size trebles the spread of RTPL and moves neither metric."""
    hpl = list(range(-125, 125))
    result = await compute(
        http, route, risk_theoretical_pnl=hpl[:-1] + [124_000], hypothetical_pnl=hpl
    )
    assert result["ratio"] > 3 and result["zone"] == "green"


@pytest.mark.parametrize("route", PAT_ROUTES)
async def test_only_the_most_recent_250_days_count(http, route) -> None:
    rtpl, hpl = shifted(250, 22)
    old = list(range(1, 101))
    result = await compute(  # a hundred older days on which the desk moved against its model
        http, route, risk_theoretical_pnl=old[::-1] + rtpl, hypothetical_pnl=old + hpl
    )
    assert (result["zone"], result["ks_statistic"], result["spearman_corr"]) == (
        "green",
        0.088,
        1.0,
    )
    assert result["n_observations"] == 250
    short = await compute(http, route, risk_theoretical_pnl=hpl[:60], hypothetical_pnl=hpl[:60])
    assert (short["n_observations"], short["expected_window"]) == (60, 250)


@pytest.mark.parametrize("route", PAT_ROUTES)
async def test_a_series_that_never_moves_is_red_and_a_nested_one_is_refused(http, route) -> None:
    flat = await compute(
        http, route, risk_theoretical_pnl=[1.0] * 250, hypothetical_pnl=list(range(250))
    )
    assert flat["zone"] == "red" and flat["spearman_corr"] is None  # the correlation is undefined
    nested = {"risk_theoretical_pnl": [[1, 2, 3]], "hypothetical_pnl": [[1, 2, 3]]}
    assert (await http.post(f"/api/v1/{route}", json=nested)).status_code == 422


async def test_only_the_red_zone_loses_the_internal_model(http) -> None:
    for sum_d2, eligible in ((0, True), (520_826, True), (781_238, False)):
        result = await compute(
            http,
            PAT_ROUTES[1],
            risk_theoretical_pnl=ranks_with(250, sum_d2),
            hypothetical_pnl=list(range(1, 251)),
        )
        assert result["ima_eligible"] is eligible


@pytest.mark.parametrize("route", PAT_ROUTES)
async def test_a_correlation_reported_as_the_limit_is_amber(http, route) -> None:
    """Nine days, sum of squares 24: the correlation is 1 - 144/720 = 0.80 exactly, and green needs more."""
    result = await compute(
        http, route, risk_theoretical_pnl=ranks_with(9, 24), hypothetical_pnl=list(range(1, 10))
    )
    assert (result["spearman_corr"], result["ks_statistic"]) == (0.8, 0.0)
    assert result["zone"] == "amber"


def exact_limits(limit: Fraction) -> list[tuple[int, int]]:
    """Every (days, sum of squares) up to 80 days whose correlation is exactly `limit`."""
    totals = [(n, (1 - limit) * n * (n * n - 1) / 6) for n in range(9, 81)]
    return [(n, int(t)) for n, t in totals if t.denominator == 1 and t.numerator % 2 == 0]


@pytest.mark.parametrize("engine", [pnl_attribution_test_frtb_pat, frtb_pl_attribution_test])
@pytest.mark.parametrize(
    ("limit", "above", "below"),
    [(Fraction(4, 5), "green", "amber"), (Fraction(7, 10), "amber", "red")],
)
async def test_every_series_exactly_on_a_correlation_limit(engine, limit, above, below) -> None:
    cases = exact_limits(limit)
    assert len(cases) > 5
    for days, sum_d2 in cases:
        base = np.arange(1.0, days + 1)
        assert engine(np.array(ranks_with(days, sum_d2 - 2), float), base)["zone"] == above, days
        assert engine(np.array(ranks_with(days, sum_d2), float), base)["zone"] == "amber", days
        assert engine(np.array(ranks_with(days, sum_d2 + 2), float), base)["zone"] == below, days


async def test_both_metrics_are_those_of_an_independent_library_on_untidy_series() -> None:
    """Random desks, some with many equal days, against scipy's own two tests (the engine counts KS itself)."""
    rng = np.random.default_rng(20270102)
    for case in range(200):
        days = int(rng.integers(20, 251))
        hpl = rng.standard_t(4, days)
        rtpl = hpl * rng.uniform(0.6, 1.4) + rng.normal(rng.uniform(-0.3, 0.3), 0.5, days)
        if case % 2:
            hpl, rtpl = np.round(hpl), np.round(rtpl)
        corr, ks = stats.spearmanr(rtpl, hpl).statistic, stats.ks_2samp(rtpl, hpl).statistic
        result = frtb_pl_attribution_test(rtpl, hpl)
        assert result["spearman_corr"] == pytest.approx(corr, abs=5.1e-7)
        assert result["ks_statistic"] == pytest.approx(ks, abs=5.1e-7)
        own = pnl_attribution_test_frtb_pat(rtpl, hpl)
        assert own == {name: result[name] for name in own}  # the two functions are one rule


# ── the six interest-rate shocks ─────────────────────────────────────────────────────────────────────────────


def published(tenor: float, parallel: int, short: int, long: int) -> dict[str, Decimal]:
    """The six shocks at one tenor in basis points, from SRP31.91 (x = 4), without the engine or numpy."""
    decay = (-Decimal(str(tenor)) / 4).exp()
    short_c, long_c = short * decay, long * (1 - decay)
    return {
        "parallel_up": Decimal(parallel),
        "parallel_down": -Decimal(parallel),
        "steepener": Decimal("-0.65") * short_c + Decimal("0.9") * long_c,
        "flattener": Decimal("0.8") * short_c - Decimal("0.6") * long_c,
        "short_up": short_c,
        "short_down": -short_c,
    }


async def test_the_worked_examples_of_the_standard(http) -> None:
    """SRP31.92: at 3.5 years, with short and long shocks of 100 bp."""
    shocks = await compute(
        http, SHOCKS, tenors=[3.5], parallel_bps=100, short_bps=100, long_bps=100
    )
    bp = {name: values[0] * 1e4 for name, values in shocks.items() if values}
    assert round(bp["short_up"], 1) == 41.7
    assert round(bp["steepener"], 1) == 25.4
    assert round(bp["flattener"], 1) == -1.6


# parallel, short, long: three rows of d578's Table 2 (USD, EUR, GBP) and pyvar's defaults, all sent explicitly
SIZES = [(200, 300, 225), (225, 350, 200), (275, 425, 250), (200, 300, 150)]
TENORS = [0.0028, 0.0417, 0.375, 1.25, 3.5, 7.5, 12.5, 17.5, 25.0]


@pytest.mark.parametrize("sizes", SIZES)
async def test_all_six_shocks_at_every_tenor(http, sizes) -> None:
    parallel, short, long = sizes
    shocks = await compute(
        http, SHOCKS, tenors=TENORS, parallel_bps=parallel, short_bps=short, long_bps=long
    )
    assert [name for name in shocks if name in SIX] == SIX
    for position, tenor in enumerate(TENORS):
        for name, basis_points in published(tenor, *sizes).items():
            got = shocks[name][position]
            assert got == pytest.approx(float(basis_points / 10_000), rel=1e-12, abs=1e-15), (
                name,
                tenor,
            )


# A book per worst case. Each is one or two net cash flows, so the sign of the answer can be read off: an asset loses
# when its own tenor's rate goes up, a liability when it goes down.
BOOKS = [
    ("a ten-year asset", [1000.0], [10.0], [0.03], "parallel_up"),
    ("a ten-year liability", [-1000.0], [10.0], [0.03], "parallel_down"),
    ("a one-year asset: the short shock is the largest there", [1000.0], [1.0], [0.03], "short_up"),
    ("a one-year liability", [-1000.0], [1.0], [0.03], "short_down"),
    (
        "short liabilities against long assets",
        [-3000.0, 1000.0],
        [1.0, 10.0],
        [0.02, 0.03],
        "steepener",
    ),
    (
        "short assets against long liabilities",
        [3000.0, -1000.0],
        [1.0, 10.0],
        [0.02, 0.03],
        "flattener",
    ),
]


@pytest.mark.parametrize(("book", "flows", "times", "rates", "worst"), BOOKS)
async def test_the_change_in_value_and_the_worst_scenario(
    http, book, flows, times, rates, worst
) -> None:
    sizes = (200, 300, 225)
    result = await compute(
        http,
        FRAMEWORK,
        net_cashflows=flows,
        times=times,
        base_rates=rates,
        parallel_bps=sizes[0],
        short_bps=sizes[1],
        long_bps=sizes[2],
    )

    def value(scenario: str | None) -> Decimal:
        total = Decimal(0)
        for flow, time, rate in zip(flows, times, rates, strict=True):
            moved = Decimal(str(rate))
            if scenario:
                moved += published(time, *sizes)[scenario] / 10_000
            total += Decimal(str(flow)) * (-moved * Decimal(str(time))).exp()
        return total

    changes = {name: value(name) - value(None) for name in SIX}
    assert result["base_eve"] == pytest.approx(float(value(None)), abs=1e-6)
    for name in SIX:
        assert result["delta_eve"][name] == pytest.approx(float(changes[name]), abs=1e-6), name
    assert min(changes, key=lambda name: changes[name]) == worst, book  # the hand reasoning holds
    assert result["worst_scenario"] == worst
    assert result["worst_case"] == pytest.approx(float(changes[worst]), abs=1e-6)
    assert result["worst_case"] < 0


async def test_the_default_sizes_are_the_dollar_row_in_force(http) -> None:
    """Nothing is sent, so the route's own defaults answer: SRP31.90, Table 2 of BCBS d578, USD 200/300/225."""
    shocks = await compute(http, SHOCKS, tenors=TENORS)
    for position, tenor in enumerate(TENORS):
        for name, basis_points in published(tenor, 200, 300, 225).items():
            assert shocks[name][position] == pytest.approx(float(basis_points / 10_000), abs=1e-12)

    book = {"net_cashflows": [-3000.0, 1000.0], "times": [1.0, 10.0], "base_rates": [0.02, 0.03]}
    explicit = await compute(http, FRAMEWORK, **book, parallel_bps=200, short_bps=300, long_bps=225)
    for route in (FRAMEWORK, "alm/eve_sensitivity_analysis"):
        assert (await compute(http, route, **book))["delta_eve"] == explicit["delta_eve"], route
    stress = await compute(http, "alm/alm_stress_test", **book, tier1_capital=1000.0)
    assert stress["scenario_results"] == explicit["delta_eve"]
