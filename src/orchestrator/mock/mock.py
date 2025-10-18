# src/orchestrator/mock/mock.py
import time
from src.utils.env import cfg
from src.jupiter.api import quote
from src.ledger.transaction_report import record_transaction
from src.utils.pnl import compute_net_profit, TipConfig


C = cfg()
SOL, USDC = C["mints"]["SOL"], C["mints"]["USDC"]
JITO_CFG = C.get("jito", {})

TIP_CFG = TipConfig(
    base_tip_lamports=int(JITO_CFG.get("tip_base_lamports", 0)),
    tip_bps=float(JITO_CFG.get("tip_bps", 0.0)),
)
MIN_NET_EDGE_BPS = float(C["risk"]["min_net_edge_bps"])
TARGET_USD = float(C["sizing"]["target_leg_usd"])
REFRESH_SEC = int(C["sizing"]["refresh_sec"])

def sol_price_usd_snapshot() -> float:
    amt = int(0.01 * 1e9)  # 0.01 SOL
    q = quote(SOL, USDC, amt, 30)
    out_usdc = int(q["outAmount"]) / 1e6
    return out_usdc / 0.01

def find_size_sol_from_usd(target_usd: float) -> tuple[float, float]:
    px = sol_price_usd_snapshot()
    size_sol = round(target_usd / px, 4)
    return size_sol, px

def roundtrip_edge(sol_amount_atomic: int):
    leg1 = quote(SOL, USDC, sol_amount_atomic, 30)
    out1 = int(leg1["outAmount"])
    leg2 = quote(USDC, SOL, out1, 30)
    out2 = int(leg2["outAmount"])
    edge_frac = (out2 - sol_amount_atomic) / sol_amount_atomic
    return edge_frac, leg1, leg2, out2

def loop_mock():
    size_sol, sol_usd = find_size_sol_from_usd(TARGET_USD)
    in_atomic = int(size_sol * 1e9)

    edge_gross_frac, _, _, out2_atomic = roundtrip_edge(in_atomic)
    edge_gross_bps = edge_gross_frac * 1e4

    profit_sol_gross = (out2_atomic - in_atomic) / 1e9

    # Shared net-profit computation + gating
    res = compute_net_profit(
        profit_sol_gross=profit_sol_gross,
        sol_usd=sol_usd,
        size_sol=size_sol,
        min_net_edge_bps=MIN_NET_EDGE_BPS,
        tip_cfg=TIP_CFG,
    )

    if not res["ok"]:
        print(
            f"[MOCK] net_edge_base={res['net_edge_bps']:.1f}bps (gross={edge_gross_bps:.1f}) "
            f"size={size_sol} SOL -> below floor/neg gross -> skip"
        )
        return

    tip_total_sol = res["tip_sol"]
    tip_total_usd = res["tip_usd"]
    tip_base_sol = res["tip_base_sol"]
    tip_added_sol = res["tip_dynamic_sol"]
    net_after_base_sol = res["profit_sol_after_base"]
    net_after_base_usd = res["profit_usd_after_base"]
    net_after_tip_sol = res["profit_sol_net"]
    net_after_tip_usd = res["profit_usd_net"]

    total_sol, total_usd = record_transaction({
        "pair": "SOL/USDC",
        "mode": "MOCK_WITH_JITO_TIP",
        "size_sol": round(size_sol, 6),
        "sol_usd": round(sol_usd, 6),
        "gross_edge_bps": round(edge_gross_bps, 2),
        "net_edge_bps": round(res["net_edge_bps"], 2),
        "net_edge_bps_after_tip": round(res["net_edge_bps_after_tip"], 2),
        "profit_sol_gross": round(profit_sol_gross, 8),
        "profit_usd_gross": round(profit_sol_gross * sol_usd, 4),
        "tip_base_sol": round(tip_base_sol, 8),
        "tip_base_usd": round(tip_base_sol * sol_usd, 4),
        "tip_added_sol": round(tip_added_sol, 8),
        "tip_added_usd": round(tip_added_sol * sol_usd, 4),
        "estimated_tip_sol": round(tip_total_sol, 8),
        "estimated_tip_usd": round(tip_total_usd, 4),
        "expected_net_sol": round(net_after_base_sol, 8),
        "expected_net_usd": round(net_after_base_usd, 4),
        "expected_net_sol_after_tip": round(net_after_tip_sol, 8),
        "expected_net_usd_after_tip": round(net_after_tip_usd, 4),
        "profit_sol_net": round(net_after_tip_sol, 8),
        "profit_usd_net": round(net_after_tip_usd, 4),
    })

    print(
        f"[MOCK] +{profit_sol_gross:.6f} SOL -> tip base {tip_base_sol:.6f} + add {tip_added_sol:.6f} = "
        f"{tip_total_sol:.6f} SOL -> net_base +{net_after_base_sol:.6f} SOL "
        f"/ net_actual +{net_after_tip_sol:.6f} SOL (${net_after_tip_usd:.2f}) | "
        f"cum {total_sol:.6f} SOL (${total_usd:.2f})"
    )

if __name__ == "__main__":
    assert C.get("mock_mode", True), "Set mock_mode: true in config."
    while True:
        try:
            loop_mock()
        except Exception as e:
            print("ERR:", e)
        time.sleep(REFRESH_SEC)
