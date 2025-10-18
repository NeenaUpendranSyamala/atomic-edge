# src/utils/pnl.py
from dataclasses import dataclass

LAMPORTS_PER_SOL = 1_000_000_000


@dataclass
class TipConfig:
    # New lamport-based model
    base_tip_lamports: int = 0
    tip_bps: float = 0.0
    # Legacy percent/USD-based fields kept for backward compatibility
    tip_percent: float = 0.0
    base_tip_sol: float = 0.0
    base_tip_bps: float = 0.0
    max_tip_usd: float = 0.0


def _lamport_model_enabled(tip_cfg: TipConfig) -> bool:
    return (
        tip_cfg.base_tip_lamports > 0
        or tip_cfg.tip_bps > 0
    )


def _compute_lamport_tip(
    profit_sol_gross: float,
    sol_usd: float,
    tip_cfg: TipConfig,
):
    profit_lamports = max(0.0, profit_sol_gross * LAMPORTS_PER_SOL)
    base_lamports = max(0, int(tip_cfg.base_tip_lamports))
    variable_lamports = 0.0
    if profit_lamports > 0 and tip_cfg.tip_bps > 0:
        variable_lamports = profit_lamports * (tip_cfg.tip_bps / 1e4)

    tip_lamports = float(base_lamports) + float(variable_lamports)
    tip_sol = tip_lamports / LAMPORTS_PER_SOL
    tip_usd = tip_sol * sol_usd

    return {
        "tip_sol": tip_sol,
        "tip_usd": tip_usd,
        "base_requirement_sol": base_lamports / LAMPORTS_PER_SOL,
        "profit_component_sol": variable_lamports / LAMPORTS_PER_SOL,
        "cap_sol": None,
        "cap_satisfied": True,
        "tip_lamports": tip_lamports,
    }


def _compute_legacy_tip(
    profit_sol_gross: float,
    sol_usd: float,
    size_sol: float,
    tip_cfg: TipConfig,
):
    base_from_bps = 0.0
    if tip_cfg.base_tip_bps > 0 and size_sol > 0:
        base_from_bps = size_sol * (tip_cfg.base_tip_bps / 1e4)
    base_requirement = max(tip_cfg.base_tip_sol, base_from_bps)

    tip_from_profit = 0.0
    if tip_cfg.tip_percent > 0 and profit_sol_gross > 0:
        tip_from_profit = (tip_cfg.tip_percent * profit_sol_gross) / (1.0 + tip_cfg.tip_percent)

    tip_sol = base_requirement + tip_from_profit
    tip_usd = tip_sol * sol_usd

    return {
        "tip_sol": tip_sol,
        "tip_usd": tip_usd,
        "base_requirement_sol": base_requirement,
        "profit_component_sol": tip_from_profit,
        "cap_sol": None,
        "cap_satisfied": True,
        "tip_lamports": tip_sol * LAMPORTS_PER_SOL,
    }


def compute_tip_amount(
    profit_sol_gross: float,
    sol_usd: float,
    size_sol: float,
    tip_cfg: TipConfig,
):
    """
    Return details about the dynamic tip sizing.
    cap_satisfied == False indicates the configured cap is below the required base.
    """
    if _lamport_model_enabled(tip_cfg):
        return _compute_lamport_tip(profit_sol_gross, sol_usd, tip_cfg)
    return _compute_legacy_tip(profit_sol_gross, sol_usd, size_sol, tip_cfg)


def compute_net_profit(
    profit_sol_gross: float,
    sol_usd: float,
    size_sol: float,
    min_net_edge_bps: float,
    tip_cfg: TipConfig,
):
    """
    Returns information about profitability after applying the configured tip model.
    """
    profit_usd_gross = profit_sol_gross * sol_usd
    if profit_usd_gross <= 0 or size_sol <= 0:
        return {
            "ok": False,
            "tip_sol": 0.0,
            "tip_usd": 0.0,
            "profit_sol_net": profit_sol_gross,
            "profit_usd_net": profit_usd_gross,
            "net_edge_bps": -1e9,
        }
    tip_info = compute_tip_amount(profit_sol_gross, sol_usd, size_sol, tip_cfg)
    base_tip_sol = tip_info["base_requirement_sol"]
    dynamic_tip_sol = tip_info["profit_component_sol"]
    profit_sol_after_base = profit_sol_gross - base_tip_sol
    profit_usd_after_base = profit_sol_after_base * sol_usd
    net_edge_bps_quote = (profit_sol_after_base / size_sol) * 1e4 if size_sol > 0 else -1e9

    profit_sol_net = profit_sol_gross - tip_info["tip_sol"]
    profit_usd_net = profit_sol_net * sol_usd
    net_edge_bps_after_tip = (profit_sol_net / size_sol) * 1e4 if size_sol > 0 else -1e9

    ok = (
        tip_info["cap_satisfied"]
        and profit_sol_after_base > 0
        and net_edge_bps_quote >= min_net_edge_bps
    )
    return {
        "ok": ok,
        "tip_sol": tip_info["tip_sol"],
        "tip_usd": tip_info["tip_usd"],
        "tip_base_sol": base_tip_sol,
        "tip_base_usd": base_tip_sol * sol_usd,
        "tip_dynamic_sol": dynamic_tip_sol,
        "tip_dynamic_usd": dynamic_tip_sol * sol_usd,
        "profit_sol_net": profit_sol_net,
        "profit_usd_net": profit_usd_net,
        "profit_sol_after_base": profit_sol_after_base,
        "profit_usd_after_base": profit_usd_after_base,
        "net_edge_bps": net_edge_bps_quote,
        "net_edge_bps_after_tip": net_edge_bps_after_tip,
        "tip_cap_satisfied": tip_info["cap_satisfied"],
    }
