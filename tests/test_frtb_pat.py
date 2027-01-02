"""tests/test_frtb_pat.py — FRTB P&L Attribution Test (PAT) — P5b.

Regulatory basis: BCBS d457 "Minimum capital requirements for market risk", MAR32.34 to MAR32.42, as CLAUDE.md §4.4
states it. The limits are strict, with ZERO tolerance:

    Red:    spearman_corr < 0.70 OR  KS > 0.12 (IMA disqualification)
    Green:  spearman_corr > 0.80 AND KS < 0.09
    Amber:  everything else, a value exactly on a limit included.

Until January 2027 the engine used |spearman_corr| and a volatility ratio. The cases that the old rule judged differently
are marked below. The exact limits, through the API, are in tests/test_regulatory_accuracy_api.py.
"""

import numpy as np
import pytest

from engine import reg_frtb
from engine.pnl_attribution import pnl_attribution_test_frtb_pat


def _hpl(seed: int) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, 1.0, size=250)


def test_the_limits_are_the_published_ones():
    assert (reg_frtb.PLA_GREEN_CORR, reg_frtb.PLA_RED_CORR) == (0.80, 0.70)
    assert (reg_frtb.PLA_GREEN_KS, reg_frtb.PLA_RED_KS) == (0.09, 0.12)
    assert reg_frtb.PLA_WINDOW == 250


def test_pat_pass_green_zone():
    hpl = _hpl(7)
    result = pnl_attribution_test_frtb_pat(hpl.copy(), hpl)
    assert (result["spearman_corr"], result["ks_statistic"], result["zone"]) == (1.0, 0.0, "green")


def test_pat_pass_green_with_small_noise():
    hpl = _hpl(11)
    rtpl = hpl + np.random.default_rng(12).normal(0.0, 0.02, size=250)
    result = pnl_attribution_test_frtb_pat(rtpl, hpl)
    assert result["spearman_corr"] > 0.80 and result["ks_statistic"] < 0.09
    assert result["zone"] == "green"


def test_pat_fail_red_zone_uncorrelated():
    result = pnl_attribution_test_frtb_pat(_hpl(4), _hpl(3))
    assert result["spearman_corr"] < 0.70
    assert result["zone"] == "red"


def test_pat_fail_red_zone_when_the_model_moves_the_other_way():
    # The old rule took |corr| and called this desk green.
    hpl = _hpl(5)
    result = pnl_attribution_test_frtb_pat(-hpl, hpl)
    assert result["spearman_corr"] == -1.0
    assert result["zone"] == "red"


def test_pat_fail_red_zone_distribution_mismatch():
    # Perfectly rank-correlated, but RTPL is three times as volatile: the distributions are too far apart.
    hpl = _hpl(5)
    result = pnl_attribution_test_frtb_pat(3.0 * hpl, hpl)
    assert result["spearman_corr"] == 1.0 and result["ks_statistic"] > 0.12
    assert result["zone"] == "red"


def test_pat_sees_a_constant_bias():
    # A model that is off by the same amount every day: the old volatility ratio is 1 and could not see it.
    hpl = _hpl(6)
    result = pnl_attribution_test_frtb_pat(hpl + 0.6, hpl)
    assert result["spearman_corr"] == 1.0 and result["ratio"] == 1.0
    assert result["ks_statistic"] > 0.12 and result["zone"] == "red"


def test_pat_amber_zone():
    # Same order and a KS metric of 25 days in 250, between 0.09 and 0.12.
    hpl = np.arange(1.0, 251.0)
    result = pnl_attribution_test_frtb_pat(hpl + 25, hpl)
    assert (result["ks_statistic"], result["zone"]) == (0.1, "amber")


def test_pat_input_validation():
    with pytest.raises(ValueError):
        pnl_attribution_test_frtb_pat(np.zeros(10), np.zeros(9))
    with pytest.raises(ValueError):
        pnl_attribution_test_frtb_pat(np.zeros(1), np.zeros(1))
    with pytest.raises(ValueError):
        pnl_attribution_test_frtb_pat(np.zeros((1, 10)), np.zeros((1, 10)))
