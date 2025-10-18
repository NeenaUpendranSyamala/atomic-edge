# tests/test_tip_model.py
import pytest
from src.utils.pnl import TipConfig, compute_net_profit

BASE_TIP_LAMPORTS = 50_000
TIP_BPS = 3.0

def _cfg() -> TipConfig:
    return TipConfig(
        base_tip_lamports=BASE_TIP_LAMPORTS,
        tip_bps=TIP_BPS,
    )

def test_negative_gross_no_tip_and_not_ok():
    res = compute_net_profit(
        profit_sol_gross=-0.01,
        sol_usd=200.0,
        size_sol=10.0,
        min_net_edge_bps=20.0,
        tip_cfg=_cfg(),
    )
    assert res["ok"] is False
    assert res["tip_sol"] == 0.0
    assert res["profit_sol_net"] == -0.01
    assert res["net_edge_bps"] < 0

def test_positive_gross_uses_base_floor():
    res = compute_net_profit(
        profit_sol_gross=0.002,
        sol_usd=200.0,
        size_sol=10.0,
        min_net_edge_bps=1.0,
        tip_cfg=_cfg(),
    )
    assert res["ok"] is True
    # Base tip = 0.00005, dynamic component based on profit
    expected_dynamic = 0.002 * (TIP_BPS / 1e4)
    assert res["tip_base_sol"] == pytest.approx(0.00005)
    assert res["tip_dynamic_sol"] == pytest.approx(expected_dynamic)
    assert res["tip_sol"] == pytest.approx(0.00005 + expected_dynamic)
    # Net edge gating uses base-only deduction
    assert res["net_edge_bps"] == pytest.approx(((0.002 - 0.00005) / 10.0) * 1e4)
    # Actual net after full tip is lower
    assert res["net_edge_bps_after_tip"] == pytest.approx(((0.002 - 0.00005 - expected_dynamic) / 10.0) * 1e4)
    assert res["profit_sol_net"] == pytest.approx(0.002 - 0.00005 - expected_dynamic)

def test_dynamic_tip_scales_with_profit():
    small = compute_net_profit(
        profit_sol_gross=0.002,
        sol_usd=200.0,
        size_sol=5.0,
        min_net_edge_bps=0.5,
        tip_cfg=_cfg(),
    )
    large = compute_net_profit(
        profit_sol_gross=0.02,
        sol_usd=200.0,
        size_sol=5.0,
        min_net_edge_bps=0.5,
        tip_cfg=_cfg(),
    )
    assert small["ok"] is True and large["ok"] is True
    assert large["tip_dynamic_sol"] > small["tip_dynamic_sol"]
    assert large["tip_sol"] - large["tip_base_sol"] == pytest.approx(0.02 * (TIP_BPS / 1e4))
