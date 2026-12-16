"""tests/test_count_limits.py: no request carries a count without an upper bound (D9).

Reasoning (schemas/limits.py, docs/stress/d9-uncapped-counts.md, docs/stress/d9-caps-measurement.md):
- Before this, 34 counts in 32 request models had no bound and one request could kill the API task (measured at its real
  limits). Every such count now has a limit in its model (`count_limits`), and the Monte Carlo models also cap the product of
  simulations and steps (`cell_limits`).
- This test fails on a NEW count-like integer with no bound, pins every limit so that a change is a visible, reviewed change,
  checks that every default fits (nothing a caller gets by omission is refused), and checks the 422 an over-limit request gets.
- The limits are enforced by a validator and are not in the OpenAPI schema on purpose (schemas/limits.py): putting them there
  changes portal/functions.json and with it the portal assistant's answer bank.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from api.middleware.auth import create_access_token
from main import create_app

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "stress"))

import count_scan  # noqa: E402

# (module, model without "Request") -> {field: limit}. A change here is a change of a published limit.
LIMITS = {
    ("derivatives", "AmericanOptionLsm"): {"n_steps": 10_000},
    ("derivatives", "AsianOptionPricer"): {"n_steps": 10_000},
    ("derivatives", "BermudanOptionPricer"): {"n_steps": 10_000},
    ("derivatives", "CoxIngersollRossModel"): {"n_steps": 10_000},
    ("derivatives", "HullWhiteShortRateModel"): {"n_steps": 10_000},
    ("derivatives", "LmmBgmRateModel"): {"n_steps": 10_000},
    ("derivatives", "LookbackOptionPricer"): {"n_steps": 10_000},
    ("derivatives", "RoughVolatilityRbergomiModel"): {"n_steps": 10_000},
    ("derivatives", "VasicekInterestRateModel"): {"n_steps": 10_000},
    ("derivatives", "BinomialTreeOptionPricer"): {"n_steps": 10_000},
    ("derivatives", "TrinomialTreeOptionPricer"): {"n_steps": 10_000},
    ("credit_risk", "PotentialFutureExposurePfe"): {"n_paths": 1_000_000},
    ("credit_risk", "RatingsMigrationMatrix"): {"n_states": 1_000},
    ("operational", "AdvancedMeasurementApproachAma"): {"n_years": 1_000_000},
    ("operational", "CompoundLossDistribution"): {"n_years": 100_000},
    ("operational", "LossDistributionApproachLda"): {"n_years": 1_000_000},
    ("operational", "MonteCarloOpriskCapital"): {"n_years": 1_000_000},
    ("operational", "ScenarioAnalysisOprisk"): {"n_years": 1_000_000},
    ("market_risk", "MacroScenarioGenerator"): {"n_scenarios": 100_000},
    ("market_risk", "Garch11VolatilityForecast"): {"horizon": 10_000},
    ("market_risk", "RiskFactorPcaDecomposition"): {"n_components": 1_000},
    ("market_risk", "Dv01Pv01Bucketed"): {"n_buckets": 1_000},
    ("market_risk", "VegaSurfaceBucketed"): {"n_expiry": 1_000, "n_strike": 1_000},
    ("portfolio", "ResampledEfficientFrontier"): {"n_resamples": 1_000, "n_obs": 100_000},
    ("portfolio", "MonteCarloPortfolioSimulation"): {"horizon": 252},
    ("portfolio", "RegimeDetectionHmm"): {"n_iter": 1_000},
    ("portfolio", "PrincipalComponentAnalysis"): {"n_components": 1_000},
    ("portfolio", "CorrelationClustering"): {"n_clusters": 1_000},
    ("portfolio", "EqualWeightPortfolio"): {"n_assets": 10_000},
    ("alm", "BalanceSheetProjectionModel"): {"n_years": 100},
    ("alm", "DynamicGapAnalysis"): {"n_periods": 1_000},
    ("alm", "RepricingMaturityProfile"): {"n_buckets": 1_000},
}


def model(module: str, name: str):
    return getattr(importlib.import_module(f"schemas.{module}"), f"{name}Request")


def test_no_count_like_integer_in_a_request_model_is_without_a_bound() -> None:
    unbounded = [(r["model"], r["field"]) for r in count_scan.scan() if not r["bounded"]]
    assert (
        unbounded == []
    ), f"a count with no upper bound (add it to count_limits in its model): {unbounded}"


@pytest.mark.parametrize(("module", "name"), sorted(LIMITS))
def test_each_model_carries_exactly_the_published_limits(module: str, name: str) -> None:
    cls = model(module, name)
    assert dict(cls.count_limits) == LIMITS[(module, name)]
    for field in cls.count_limits:
        assert field in cls.model_fields, (name, field)


CELLS = {  # (module, model) -> (first, second, limit)
    ("derivatives", "AsianOptionPricer"): ("n_simulations", "n_steps", 10_000_000),
    ("derivatives", "LookbackOptionPricer"): ("n_simulations", "n_steps", 10_000_000),
    ("derivatives", "AmericanOptionLsm"): ("n_simulations", "n_steps", 5_000_000),
    ("derivatives", "BermudanOptionPricer"): ("n_simulations", "n_steps", 5_000_000),
    ("derivatives", "CoxIngersollRossModel"): ("n_simulations", "n_steps", 5_000_000),
    ("derivatives", "HullWhiteShortRateModel"): ("n_simulations", "n_steps", 5_000_000),
    ("derivatives", "LmmBgmRateModel"): ("n_simulations", "n_steps", 2_000_000),
    ("derivatives", "VasicekInterestRateModel"): ("n_simulations", "n_steps", 5_000_000),
    ("derivatives", "RoughVolatilityRbergomiModel"): ("n_simulations", "n_steps", 2_500_000),
    ("portfolio", "MonteCarloPortfolioSimulation"): ("n_simulations", "horizon", 1_000_000),
    ("portfolio", "ResampledEfficientFrontier"): ("n_resamples", "n_obs", 2_500_000),
}


def test_the_cell_limits_are_the_published_ones_and_only_on_these_models() -> None:
    for key, expected in CELLS.items():
        assert model(*key).cell_limits == (expected,), key
    assert {key for key in LIMITS if model(*key).cell_limits} == set(CELLS)


def test_every_default_is_inside_its_limits() -> None:
    for (module, name), limits in LIMITS.items():
        cls = model(module, name)
        for field, limit in limits.items():
            default = cls.model_fields[field].default
            if isinstance(default, int):
                assert default <= limit, (name, field, default, limit)
        for first, second, limit in cls.cell_limits:
            a, b = cls.model_fields[first].default, cls.model_fields[second].default
            assert a * b <= limit, (name, a, b, limit)


def test_the_limits_are_not_in_the_openapi_schema_so_the_catalogue_and_the_bank_do_not_move() -> (
    None
):
    schema = create_app().openapi()["components"]["schemas"]
    for (module, name), limits in LIMITS.items():
        props = schema[f"{name}Request"]["properties"]
        for field in limits:
            assert "maximum" not in props[field], (name, field)


@pytest.fixture(scope="module")
def app():
    return create_app()


def headers(tier: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token('count-limits', tier)}"}


OPTION = {"spot": 100.0, "strike": 100.0, "rate": 0.02, "sigma": 0.2, "tau": 1.0}


async def post(app, path: str, body: dict, tier: str = "enterprise"):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        return await client.post(path, json=body, headers=headers(tier))


@pytest.mark.asyncio
async def test_an_over_limit_request_is_a_422_that_names_the_count_and_the_limit(app) -> None:
    pfe = {"initial_value": 0.0, "volatility": 0.2, "time_steps": [1.0], "n_paths": 1_000_001}
    r = await post(app, "/api/v1/credit-risk/potential_future_exposure_pfe", pfe)
    assert r.status_code == 422 and "n_paths is 1,000,001; at most 1,000,000" in r.text

    asian = {**OPTION, "n_simulations": 100_000, "n_steps": 101}
    r = await post(app, "/api/v1/derivatives/asian_option_pricer", asian)
    assert r.status_code == 422 and "n_simulations x n_steps is 10,100,000" in r.text

    tree = {**OPTION, "n_steps": 10_001}
    r = await post(app, "/api/v1/derivatives/binomial_tree_option_pricer", tree)
    assert r.status_code == 422 and "n_steps is 10,001; at most 10,000" in r.text

    mc = {
        "weights": [0.5, 0.5],
        "mean_returns": [0.0, 0.0],
        "cov_matrix": [[1e-4, 0], [0, 1e-4]],
        "horizon": 253,
    }
    r = await post(app, "/api/v1/portfolio/monte_carlo_portfolio_simulation", mc)
    assert r.status_code == 422 and "horizon is 253; at most 252" in r.text


@pytest.mark.asyncio
async def test_requests_at_the_limits_are_accepted_and_the_limit_comes_before_the_tier_check(
    app,
) -> None:
    # exactly at the product limit: accepted by the limits, then the tier check answers (free tier: 10,000 simulations)
    at_limit = {**OPTION, "n_simulations": 100_000, "n_steps": 100}
    r = await post(app, "/api/v1/derivatives/asian_option_pricer", at_limit, tier="free")
    assert r.status_code == 403 and "10,000 simulations" in r.text
    small = {**OPTION, "n_simulations": 1_000, "n_steps": 10_000}
    r = await post(app, "/api/v1/derivatives/asian_option_pricer", small, tier="free")
    assert r.status_code == 200
    tiny = {"initial_value": 0.0, "volatility": 0.2, "time_steps": [1.0], "n_paths": 1_000_000}
    assert (
        await post(app, "/api/v1/credit-risk/potential_future_exposure_pfe", tiny)
    ).status_code == 200
