"""tests/test_regulatory_accuracy_api.py — P&L attribution zones and the six IRRBB shocks, through the API.

Reasoning:
- The accuracy pass of the December 2026 stress run left these two out (docs/stress/closure-summary.md, risk 6), and the
  validation suite calls the engine, not the routes. Here every number goes in as JSON and comes back as JSON.
- Expected values never come from the engine. The shocks are checked against the worked examples printed in the standard
  itself (BCBS d578, July 2024, SRP31.92: 41.7 bp, +25.4 bp and -1.6 bp at 3.5 years) and against the published formulas
  evaluated with `decimal`. The attribution series are built so that their Spearman correlation is a known fraction,
  1 - 6*sum(d^2)/(n(n^2-1)), counted in integers.
- The zones are those of CLAUDE.md 4.4 (correlation and variance ratio), the rule pyvar implements and documents. The
  published test (BCBS d457, MAR32.34 to MAR32.42) pairs the correlation with a Kolmogorov-Smirnov test instead; whether
  to follow it is the owner's decision, and nothing here says the two agree.
- With 250 observations and no ties a correlation of exactly 0.80 or 0.70 cannot occur (the sum of squares would have to
  be odd, or a fraction), so the nearest possible series on each side is the sharpest test there is for a real desk.
- A value that is a limit belongs to the better zone (CLAUDE.md 4.4). It used to fall on the wrong side by the last
  binary digit of its own calculation; the tests of exact limits below hold that it no longer does.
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
    assert result["ratio"] == 1.0  # the same values in another order: the ratio takes no part


def two_level(size: float, days: int = 250) -> list[float]:
    """A loss and a gain of `size` on alternate days: mean 0 and standard deviation exactly `size`."""
    return [size if day % 2 else -size for day in range(days)]


@pytest.mark.parametrize("route", PAT_ROUTES)
@pytest.mark.parametrize(
    ("ratio", "zone"),
    [
        (0.8, "green"),
        (1.2, "green"),
        (0.799999, "amber"),
        (1.200001, "amber"),
        (0.6, "amber"),
        (1.5, "amber"),
        (0.599999, "red"),
        (1.500001, "red"),
    ],
)
async def test_the_ratio_edges_belong_to_the_better_zone(http, route, ratio, zone) -> None:
    result = await compute(
        http, route, risk_theoretical_pnl=two_level(ratio), hypothetical_pnl=two_level(1.0)
    )
    assert (result["zone"], result["ratio"], result["spearman_corr"]) == (zone, ratio, 1.0)


@pytest.mark.parametrize("route", PAT_ROUTES)
@pytest.mark.parametrize(
    ("sum_d2", "ratio", "zone"),
    [
        (520_824, 1.3, "amber"),  # a green correlation does not repair an amber ratio
        (520_826, 1.0, "amber"),  # nor a green ratio an amber correlation
        (520_824, 1.6, "red"),
        (781_238, 1.0, "red"),
        (520_826, 0.7, "amber"),
    ],
)
async def test_the_worse_of_the_two_measures_decides(http, route, sum_d2, ratio, zone) -> None:
    rtpl = [rank * ratio for rank in ranks_with(250, sum_d2)]
    result = await compute(
        http, route, risk_theoretical_pnl=rtpl, hypothetical_pnl=list(range(1, 251))
    )
    assert result["zone"] == zone and result["ratio"] == pytest.approx(ratio, abs=1e-6)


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
async def test_a_value_reported_as_the_limit_is_inside_the_zone(http, route) -> None:
    """Calculated in floating point, this correlation of 0.80 comes out as 0.7999999999999999."""
    result = await compute(  # nine days, sum of squares 24: the correlation is 1 - 144/720 = 0.80 exactly
        http, route, risk_theoretical_pnl=ranks_with(9, 24), hypothetical_pnl=list(range(1, 10))
    )
    assert result["spearman_corr"] == 0.8 and result["ratio"] == 1.0
    assert result["zone"] == "green"


def exact_limits(limit: Fraction) -> list[tuple[int, int]]:
    """Every (days, sum of squares) up to 80 days whose correlation is exactly `limit`."""
    totals = [(n, (1 - limit) * n * (n * n - 1) / 6) for n in range(9, 81)]
    return [(n, int(t)) for n, t in totals if t.denominator == 1 and t.numerator % 2 == 0]


@pytest.mark.parametrize("engine", [pnl_attribution_test_frtb_pat, frtb_pl_attribution_test])
@pytest.mark.parametrize(
    ("limit", "at", "below"),
    [(Fraction(4, 5), "green", "amber"), (Fraction(7, 10), "amber", "red")],
)
async def test_every_series_exactly_on_a_correlation_limit(engine, limit, at, below) -> None:
    cases = exact_limits(limit)
    assert len(cases) > 5
    for days, sum_d2 in cases:
        base = np.arange(1.0, days + 1)
        assert engine(np.array(ranks_with(days, sum_d2), float), base)["zone"] == at, days
        assert engine(np.array(ranks_with(days, sum_d2 + 2), float), base)["zone"] == below, days


@pytest.mark.parametrize("engine", [pnl_attribution_test_frtb_pat, frtb_pl_attribution_test])
async def test_every_ratio_exactly_on_a_limit_whatever_the_size_of_the_book(engine) -> None:
    for tenths, at, outside in ((8, "green", 0.799999), (12, "green", 1.200001)) + (
        (6, "amber", 0.599999),
        (15, "amber", 1.500001),
    ):
        for size in (0.1, 0.3, 0.7, 1.1, 3.0, 7.0, 1e-6, 123_456.7, 1e9 / 3):
            hpl = np.array(two_level(size))
            assert engine(hpl * tenths / 10, hpl)["zone"] == at, (tenths, size)
            assert engine(hpl * outside, hpl)["zone"] != at, (outside, size)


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
