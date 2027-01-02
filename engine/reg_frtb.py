"""engine/reg_frtb.py — FRTB regulatory capital aggregation (SA & IMA).

Implements the FRTB Capital regulatory sub-domain at the reporting/aggregation
level:
  * FRTB SA Market Risk Capital — sum of sensitivities, default risk charge and
    residual risk add-on across the three correlation scenarios.
  * FRTB IMA Market Risk Capital — ES-based charge with the regulatory multiplier
    plus non-modellable SES and the default risk charge.
  * FRTB P&L Attribution Test — Spearman correlation + Kolmogorov-Smirnov zones.
  * FRTB Trading Desk Aggregation — desk-level SA/IMA charge consolidation.

Regulatory constants (CLAUDE.md §4): IMA ES at 97.5%; PLA test zones (MAR32.42)
red ``corr<0.70 OR KS>0.12``, green ``corr>0.80 AND KS<0.09``, else amber.
These thresholds are set by the Basel Committee and must not be parameterised.
Aggregation-level functions are pure typed NumPy/SciPy wrappers.

References: BCBS d457 "Minimum capital requirements for market risk" (Jan 2019).
"""

from __future__ import annotations

import numpy as np
from scipy import stats

__all__ = [
    "frtb_sa_market_risk_capital",
    "frtb_ima_market_risk_capital",
    "frtb_pl_attribution_test",
    "frtb_trading_desk_aggregation",
]

# ── FRTB regulatory constants (BCBS d457) ─────────────────────────────────────
IMA_ES_CONFIDENCE: float = 0.975  # 97.5% ES (§181)
IMA_MULTIPLIER_FLOOR: float = 1.5  # minimum mc multiplier (§189)
# P&L attribution test (MAR32.34 to MAR32.42, Table 2) — DO NOT parameterise.
PLA_WINDOW: int = 250  # MAR32.35: the most recent 250 trading days
PLA_GREEN_CORR: float = 0.80  # green needs a correlation ABOVE this
PLA_GREEN_KS: float = 0.09  # ... and a KS metric BELOW this
PLA_RED_CORR: float = 0.70  # red below this
PLA_RED_KS: float = 0.12  # ... or above this
PLA_DECIMALS: int = 12  # not a limit: how finely a correlation is compared with one


def _pla_test_metrics(
    risk_theoretical_pnl: np.ndarray,
    hypothetical_pnl: np.ndarray,
) -> dict:  # type: ignore[type-arg]
    """The two PLA test metrics and the zone: the one implementation behind both public functions.

    [REGULATORY] BCBS d457, MAR32.34 to MAR32.42. The limits are strict in the standard ("above 0.80", "below 0.09",
    "less than 0.7", "above 0.12"), so a metric that is exactly a limit is amber.

    Args:
        risk_theoretical_pnl: Daily RTPL, oldest first.
        hypothetical_pnl: Daily HPL for the same days.

    Returns:
        Dict with ``spearman_corr``, ``ks_statistic``, ``ratio``, ``zone``, ``n_observations`` and ``expected_window``.

    Raises:
        ValueError: If a series is not a flat list, or they differ in length or have < 2 points.
    """
    rtpl = np.asarray(risk_theoretical_pnl, dtype=np.float64)
    hpl = np.asarray(hypothetical_pnl, dtype=np.float64)
    if rtpl.ndim != 1 or hpl.ndim != 1:
        raise ValueError("RTPL and HPL must each be one flat list of daily values")
    if rtpl.size != hpl.size or rtpl.size < 2:
        raise ValueError("RTPL and HPL must be equal length with at least 2 observations")
    rtpl, hpl = rtpl[-PLA_WINDOW:], hpl[-PLA_WINDOW:]
    days = int(rtpl.size)

    corr = float(stats.spearmanr(rtpl, hpl).correlation)
    # MAR32.39 to 32.41: the largest gap between the two empirical distributions, looked for at every observed P&L. It is
    # counted in days and divided once, so 30 days of 250 is the same number as the limit 0.12.
    levels = np.concatenate((rtpl, hpl))
    rtpl_days = np.searchsorted(np.sort(rtpl), levels, side="right")
    hpl_days = np.searchsorted(np.sort(hpl), levels, side="right")
    ks_statistic = int(np.max(np.abs(rtpl_days - hpl_days))) / days

    # A correlation that IS a limit must not change zone by the last binary digit of its own calculation: 1 - 144/720 comes
    # out as 0.7999999999999999. Twelve decimals is far finer than two different correlations of a real series can be.
    corr_z = round(corr, PLA_DECIMALS)
    # Written as "not >=" so that an undefined correlation (a series that never moves) is red, never amber.
    if not corr_z >= PLA_RED_CORR or ks_statistic > PLA_RED_KS:
        zone = "red"
    elif corr_z > PLA_GREEN_CORR and ks_statistic < PLA_GREEN_KS:
        zone = "green"
    else:
        zone = "amber"

    hpl_std = float(np.std(hpl))
    ratio = float(np.std(rtpl) / hpl_std) if hpl_std > 0.0 else float("inf")
    return {
        "spearman_corr": round(corr, 6),
        "ks_statistic": round(ks_statistic, 6),
        "ratio": round(ratio, 6),
        "zone": zone,
        "n_observations": days,
        "expected_window": PLA_WINDOW,
    }


def frtb_sa_market_risk_capital(
    sensitivities_charge: float,
    default_risk_charge: float,
    residual_risk_addon: float,
) -> dict:  # type: ignore[type-arg]
    """FRTB Standardised Approach total market-risk capital.

    The SA capital is the simple sum of the Sensitivities-Based Method charge
    (already aggregated across delta/vega/curvature and the three correlation
    scenarios), the Default Risk Charge (DRC) and the Residual Risk Add-On
    (RRAO) (BCBS d457 §2).

    Args:
        sensitivities_charge: Aggregate SBM charge (max over correlation
            scenarios), currency.
        default_risk_charge: Default Risk Charge, currency.
        residual_risk_addon: Residual Risk Add-On, currency.

    Returns:
        Dict with ``sa_capital`` and the three component charges.

    Raises:
        ValueError: If any component is negative.
    """
    if min(sensitivities_charge, default_risk_charge, residual_risk_addon) < 0.0:
        raise ValueError("SA capital components must be non-negative")
    total = sensitivities_charge + default_risk_charge + residual_risk_addon
    return {
        "sa_capital": round(total, 4),
        "sensitivities_charge": round(sensitivities_charge, 4),
        "default_risk_charge": round(default_risk_charge, 4),
        "residual_risk_addon": round(residual_risk_addon, 4),
    }


def frtb_ima_market_risk_capital(
    expected_shortfall: float,
    stressed_es_ratio: float,
    multiplier: float,
    non_modellable_ses: float = 0.0,
    default_risk_charge: float = 0.0,
) -> dict:  # type: ignore[type-arg]
    """FRTB Internal Models Approach total market-risk capital.

    The IMA charge combines the multiplier-scaled, stressed-scaled Expected
    Shortfall (the "IMCC" proxy) with the non-modellable risk factor capital
    (SES) and the Default Risk Charge (BCBS d457 §189). The multiplier is
    floored at 1.5.

    Args:
        expected_shortfall: Current-period 97.5% Expected Shortfall, currency.
        stressed_es_ratio: Ratio of stressed ES to current ES (>= 1 typically).
        multiplier: Supervisory multiplier mc (floored at 1.5).
        non_modellable_ses: Aggregate SES capital for NMRFs, currency.
        default_risk_charge: IMA Default Risk Charge, currency.

    Returns:
        Dict with ``ima_capital``, the scaled ``es_charge`` and the
        ``multiplier`` actually applied.

    Raises:
        ValueError: If ES is negative or the stressed ratio is non-positive.
    """
    if expected_shortfall < 0.0:
        raise ValueError("expected_shortfall must be non-negative")
    if stressed_es_ratio <= 0.0:
        raise ValueError("stressed_es_ratio must be positive")
    applied_mult = max(multiplier, IMA_MULTIPLIER_FLOOR)
    es_charge = applied_mult * expected_shortfall * stressed_es_ratio
    ima_capital = es_charge + non_modellable_ses + default_risk_charge
    return {
        "ima_capital": round(ima_capital, 4),
        "es_charge": round(es_charge, 4),
        "multiplier": round(applied_mult, 4),
        "es_confidence": IMA_ES_CONFIDENCE,
        "non_modellable_ses": round(non_modellable_ses, 4),
        "default_risk_charge": round(default_risk_charge, 4),
    }


def frtb_pl_attribution_test(
    risk_theoretical_pnl: np.ndarray,
    hypothetical_pnl: np.ndarray,
) -> dict:  # type: ignore[type-arg]
    """FRTB P&L Attribution Test (PAT) — Spearman correlation + Kolmogorov-Smirnov test.

    Compares risk-theoretical P&L (RTPL) with hypothetical P&L (HPL) on two
    metrics: the Spearman rank correlation, with its sign, and the
    Kolmogorov-Smirnov (KS) metric, the largest gap between the two empirical
    distributions. The zone is the Basel one (BCBS d457, MAR32.42):
    red if the correlation is below 0.70 or KS is above 0.12; green if the
    correlation is above 0.80 and KS is below 0.09; otherwise amber. A value
    exactly on a limit is amber. Only red loses the internal model.

    The test uses the most recent 250 trading days: a longer series is cut to
    its last 250 values, and a shorter one is computed on the days given, which
    is not a complete Basel test (compare ``n_observations`` with
    ``expected_window``). ``ratio``, ``std(RTPL)/std(HPL)``, is information
    only and takes no part in the zone. The result is the zone of these days
    alone: the conditions for a desk to return to green (MAR32.43 and MAR32.44)
    are not applied.

    Args:
        risk_theoretical_pnl: RTPL series from the risk model, one value per day, oldest first.
        hypothetical_pnl: HPL series from full revaluation, for the same days.

    Returns:
        Dict with ``spearman_corr``, ``ks_statistic``, ``ratio``, ``zone``,
        ``n_observations``, ``expected_window`` and ``ima_eligible``.

    Raises:
        ValueError: If the series differ in length or are too short.
    """
    result = _pla_test_metrics(risk_theoretical_pnl, hypothetical_pnl)
    result["ima_eligible"] = bool(result["zone"] != "red")
    return result


def frtb_trading_desk_aggregation(
    desk_sa_charges: np.ndarray,
    desk_ima_charges: np.ndarray,
    desk_ima_eligible: np.ndarray,
) -> dict:  # type: ignore[type-arg]
    """FRTB trading-desk capital aggregation.

    Aggregates per-desk capital: IMA-eligible desks contribute their IMA charge,
    non-eligible (PAT-red / backtest-failed) desks fall back to the SA charge.
    The total firm-wide market-risk capital is the sum across desks (BCBS d457
    treats the firm charge as the sum of approved-desk IMA plus SA for the rest).

    Args:
        desk_sa_charges: SA charge per desk (currency).
        desk_ima_charges: IMA charge per desk (currency).
        desk_ima_eligible: Boolean/0-1 array — whether each desk may use IMA.

    Returns:
        Dict with ``total_capital``, ``ima_capital`` (eligible desks),
        ``sa_capital`` (fallback desks), ``n_ima_desks`` and ``n_sa_desks``.

    Raises:
        ValueError: If the arrays differ in length or are empty.
    """
    sa = np.asarray(desk_sa_charges, dtype=np.float64)
    ima = np.asarray(desk_ima_charges, dtype=np.float64)
    eligible = np.asarray(desk_ima_eligible).astype(bool)
    n = sa.size
    if n == 0 or not (ima.size == eligible.size == n):
        raise ValueError("desk arrays must be non-empty and equal length")

    ima_total = float(np.sum(ima[eligible]))
    sa_total = float(np.sum(sa[~eligible]))
    return {
        "total_capital": round(ima_total + sa_total, 4),
        "ima_capital": round(ima_total, 4),
        "sa_capital": round(sa_total, 4),
        "n_ima_desks": int(np.sum(eligible)),
        "n_sa_desks": int(np.sum(~eligible)),
    }
