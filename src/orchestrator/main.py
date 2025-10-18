# src/orchestrator/main.py
import os, time, random
from itertools import cycle
from src.utils.env import cfg, PUBLIC_KEY
from src.utils.rpc import rpc_client
from src.jupiter.api import quote
from src.arb.build_atomic import compile_atomic
from src.atomic.send_tx import simulate_versioned
from src.wallet.signer import load_keypair, sign_tx
from src.wallet.balance import get_sol_balance
from src.ledger.transaction_report import record_transaction
from src.atomic.jito_bundle import send_bundle
from src.wallet.tip import pick_tip_account, build_tip_tx, sol_to_lamports, LAMPORTS_PER_SOL
from src.utils.pnl import TipConfig, compute_tip_amount

C = cfg()
SOL, USDC = C["mints"]["SOL"], C["mints"]["USDC"]
RPC = rpc_client()

# Env safety
MAX_TRADE_SOL = float(os.getenv("MAX_TRADE_SOL", "0.1"))
MIN_EXPECTED_NET_USD = float(os.getenv("MIN_EXPECTED_NET_USD", "1.0"))
STOP_ON_LOSS = os.getenv("STOP_ON_LOSS", "1") in ("1","true","True")
STOP_AFTER_FAILED_TX = int(os.getenv("STOP_AFTER_FAILED_TX", "3"))
REFRESH_SEC = int(C["sizing"]["refresh_sec"])

# Jito cfg
JITO_CFG = C["jito"]
_BUNDLE_URLS_CFG = JITO_CFG.get("bundle_urls")
if isinstance(_BUNDLE_URLS_CFG, str):
    _BUNDLE_URLS_CFG = [_BUNDLE_URLS_CFG]
if not _BUNDLE_URLS_CFG:
    _single = JITO_CFG.get("bundle_url")
    if _single:
        _BUNDLE_URLS_CFG = [_single]
if not _BUNDLE_URLS_CFG:
    raise ValueError("Configure at least one Jito bundle_url or bundle_urls entry")
BUNDLE_URLS = [u for u in _BUNDLE_URLS_CFG if u]
_bundle_url_cycle = cycle(BUNDLE_URLS)

BUNDLE_JITTER_MIN_SEC = float(JITO_CFG.get("bundle_jitter_sec_min", 0.0))
BUNDLE_JITTER_MAX_SEC = float(JITO_CFG.get("bundle_jitter_sec_max", 0.25))
if BUNDLE_JITTER_MAX_SEC < BUNDLE_JITTER_MIN_SEC:
    BUNDLE_JITTER_MIN_SEC, BUNDLE_JITTER_MAX_SEC = BUNDLE_JITTER_MAX_SEC, BUNDLE_JITTER_MIN_SEC
RATE_LIMIT_BACKOFF_BASE_SEC = float(JITO_CFG.get("rate_limit_backoff_base_sec", 1.0))
RATE_LIMIT_BACKOFF_MAX_SEC = float(JITO_CFG.get("rate_limit_backoff_max_sec", 8.0))
RATE_LIMIT_BACKOFF_AFTER = int(JITO_CFG.get("rate_limit_backoff_after", 1))
if RATE_LIMIT_BACKOFF_AFTER < 1:
    RATE_LIMIT_BACKOFF_AFTER = 1
TIP_POOL = list(JITO_CFG["tip_accounts"])
TIP_BASE_LAMPORTS = int(JITO_CFG.get("tip_base_lamports", 0))
TIP_CFG = TipConfig(
    base_tip_lamports=TIP_BASE_LAMPORTS,
    tip_bps=float(JITO_CFG.get("tip_bps", 0.0)),             # supports size-scaled base via bps
)
MIN_NET_EDGE_BPS = float(C["risk"]["min_net_edge_bps"])
TARGET_USD = float(C["sizing"]["target_leg_usd"])

# Fixed SOL buffer: WSOL ATA rent (Token-2022 higher) + three tx fees
# Bump rent to ~0.006 SOL to avoid InitializeAccount failures.
WSOL_RENT_LAMPORTS = 2_039_280       # rent-exempt minimum for WSOL ATA
BUNDLE_TX_FEE_LAMPORTS = 15_000      # tip + two swaps @ ~5k lamports each
MIN_SOL_BUFFER = (WSOL_RENT_LAMPORTS + BUNDLE_TX_FEE_LAMPORTS) / LAMPORTS_PER_SOL

def sol_price_usd_snapshot() -> float:
    q = quote(SOL, USDC, int(0.01 * 1e9), 30)
    return (int(q["outAmount"])/1e6) / 0.01

def size_sol_cap() -> tuple[float,float]:
    px = sol_price_usd_snapshot()
    desired = round(TARGET_USD / px, 4)
    return min(desired, MAX_TRADE_SOL), px

def roundtrip(sol_in_atomic: int):
    leg1 = quote(SOL, USDC, sol_in_atomic, 30)
    out1 = int(leg1["outAmount"])
    leg2 = quote(USDC, SOL, out1, 30)
    out2 = int(leg2["outAmount"])
    gross_sol = (out2 - sol_in_atomic) / 1e9
    return gross_sol, leg1, leg2, out2

def main():
    assert PUBLIC_KEY, "Set PUBLIC_KEY in .env"
    keypath = os.getenv("KEYPAIR_PATH")
    assert keypath and os.path.exists(keypath), "Set KEYPAIR_PATH to keypair.json"
    kp = load_keypair(keypath)

    fails = 0
    rate_limit_backoff = RATE_LIMIT_BACKOFF_BASE_SEC
    rate_limit_hits = 0
    while True:
        try:
            size_sol, px = size_sol_cap()
            sol_in_atomic = int(size_sol * 1e9)

            gross_sol, leg1, leg2, _ = roundtrip(sol_in_atomic)

            # Dynamic tip sizing (base + edge-derived add-on, no hard cap)
            tip_eval = compute_tip_amount(gross_sol, px, size_sol, TIP_CFG)
            base_tip_sol = tip_eval["base_requirement_sol"]
            added_tip_sol = tip_eval["profit_component_sol"]
            total_tip_sol = tip_eval["tip_sol"]
            base_tip_usd = base_tip_sol * px
            added_tip_usd = added_tip_sol * px
            total_tip_usd = tip_eval["tip_usd"]

            expected_net_sol = gross_sol - base_tip_sol
            expected_net_usd = expected_net_sol * px
            net_edge_bps_dyn = (expected_net_sol / size_sol) * 1e4 if size_sol > 0 else -1e9

            expected_net_sol_after_tip = gross_sol - total_tip_sol
            expected_net_usd_after_tip = expected_net_sol_after_tip * px
            net_edge_bps_after_tip = (expected_net_sol_after_tip / size_sol) * 1e4 if size_sol > 0 else -1e9

            # Guard: minimum edge, minimum USD, positive expected net (evaluated with base tip)
            if expected_net_usd < MIN_EXPECTED_NET_USD or expected_net_sol <= 0 or net_edge_bps_dyn < MIN_NET_EDGE_BPS:
                print(f"[DRY/JITO] exp_net=${expected_net_usd:.2f}, net_edge={net_edge_bps_dyn:.1f}bps -> skip")
                time.sleep(REFRESH_SEC)
                continue

            # Guard: ensure overall tip does not erase expected profit
            if expected_net_sol_after_tip <= 0:
                print(f"[DRY/GUARD] tip total {total_tip_sol:.6f} SOL >= gross {gross_sol:.6f} SOL -> skip")
                time.sleep(REFRESH_SEC)
                continue

            current_balance = get_sol_balance(RPC, PUBLIC_KEY)
            required_balance = size_sol + total_tip_sol + MIN_SOL_BUFFER
            if current_balance < required_balance:
                print(f"[DRY/GUARD] Low balance ({current_balance:.4f} < {required_balance:.4f}) -> skip")
                time.sleep(REFRESH_SEC)
                continue

            bal_before = current_balance

            leg1_unsigned, leg2_unsigned = compile_atomic(PUBLIC_KEY, leg1, leg2)
            leg1_signed = sign_tx(leg1_unsigned, kp)
            leg2_signed = sign_tx(leg2_unsigned, kp)

            tip_acc = pick_tip_account(TIP_POOL)
            tip_tx = build_tip_tx(RPC, PUBLIC_KEY, tip_acc, sol_to_lamports(total_tip_sol))
            tip_tx_signed = sign_tx(tip_tx, kp)

            leg1_ok, leg1_err = simulate_versioned(leg1_signed)
            if not leg1_ok:
                err_note = (leg1_err or "unknown")[:220]
                print(f"[DRY/JITO] simulation failed ({err_note}) -> skip")
                time.sleep(REFRESH_SEC)
                continue

            bundle_url = next(_bundle_url_cycle)
            if BUNDLE_JITTER_MAX_SEC > 0:
                jitter_delay = random.uniform(BUNDLE_JITTER_MIN_SEC, BUNDLE_JITTER_MAX_SEC)
                if jitter_delay > 0:
                    time.sleep(jitter_delay)
            ok, bid = send_bundle(bundle_url, [tip_tx_signed, leg1_signed, leg2_signed])
            if not ok:
                err_text = bid or "unknown"
                normalized = err_text.lower()
                rate_limit_hit = (
                    "429" in normalized
                    or "rate limit" in normalized
                    or "too many requests" in normalized
                )
                if rate_limit_hit:
                    rate_limit_hits += 1
                    if rate_limit_hits >= RATE_LIMIT_BACKOFF_AFTER:
                        sleep_for = rate_limit_backoff + random.uniform(0.0, min(rate_limit_backoff * 0.25, 0.5))
                        print(f"[DRY/JITO] rate limited ({err_text}); backing off {sleep_for:.2f}s")
                        time.sleep(sleep_for)
                        rate_limit_backoff = min(rate_limit_backoff * 2, RATE_LIMIT_BACKOFF_MAX_SEC)
                    else:
                        guard_sleep = REFRESH_SEC + random.uniform(0.0, 0.5)
                        print(f"[DRY/JITO] rate limited ({err_text}); guard sleep {guard_sleep:.2f}s (attempt {rate_limit_hits})")
                        time.sleep(guard_sleep)
                    continue

                rate_limit_backoff = RATE_LIMIT_BACKOFF_BASE_SEC
                rate_limit_hits = 0
                print(f"[DRY/JITO] bundle send failed: {err_text}")
                fails += 1
                if STOP_ON_LOSS and fails >= STOP_AFTER_FAILED_TX:
                    print("[DRY] too many failures -> stopping.")
                    break
                time.sleep(REFRESH_SEC)
                continue
            else:
                rate_limit_backoff = RATE_LIMIT_BACKOFF_BASE_SEC
                rate_limit_hits = 0

            slot = None
            if isinstance(bid, dict) and "slot" in bid:
                slot = bid["slot"]

            # Wait and compute realized PnL from balance delta
            # Wait and compute realized PnL from balance delta
            time.sleep(2.0)
            bal_after = get_sol_balance(RPC, PUBLIC_KEY)
            actual_net_sol = bal_after - bal_before
            status = "BUNDLE_SENT"

            entry = {
                "mode": "DRY_RUN",
                "pair": "SOL/USDC",
                "size_sol": round(size_sol, 6),
                "sol_usd": round(px, 6),
                "gross_edge_bps": round((gross_sol/size_sol)*1e4, 2) if size_sol>0 else 0.0,
                "net_edge_bps": round(net_edge_bps_dyn, 2),
                "net_edge_bps_after_tip": round(net_edge_bps_after_tip, 2),
                "profit_sol_gross": round(gross_sol, 8),
                "profit_usd_gross": round(gross_sol*px, 4),

                "tip_account": tip_acc,
                "tip_base_sol": round(base_tip_sol, 8),
                "tip_base_usd": round(base_tip_usd, 4),
                "tip_added_sol": round(added_tip_sol, 8),
                "tip_added_usd": round(added_tip_usd, 4),
                "expected_tip_sol": round(total_tip_sol, 8),
                "expected_tip_usd": round(total_tip_usd, 4),

                "expected_net_sol": round(expected_net_sol, 8),
                "expected_net_usd": round(expected_net_usd, 4),
                "expected_net_sol_after_tip": round(expected_net_sol_after_tip, 8),
                "expected_net_usd_after_tip": round(expected_net_usd_after_tip, 4),

                "profit_sol_net": round(actual_net_sol, 8),
                "profit_usd_net": round(actual_net_sol*px, 4),

                "tx_sig": bid if isinstance(bid, str) else str(bid),
                "status": status,
            }
            if slot is not None:
                entry["bundle_slot"] = slot

            total_sol, total_usd = record_transaction(entry)

            print(
                f"[DRY/JITO] bid={str(bid)[:8]} -> "
                f"exp_base {expected_net_sol:.6f} SOL (${expected_net_usd:.2f}) | "
                f"tip base {base_tip_sol:.6f} + add {added_tip_sol:.6f} = {total_tip_sol:.6f} SOL (${total_tip_usd:.2f}) -> "
                f"act {actual_net_sol:.6f} SOL (${actual_net_sol*px:.2f}) | "
                f"cum {total_sol:.6f} SOL (${total_usd:.2f})"
            )

            if STOP_ON_LOSS and actual_net_sol <= 0:
                print("[DRY] actual net <= 0 -> stopping.")
                break

        except Exception as e:
            print("ERR:", e)

        # Sleep jitter to avoid patterned timing
        jitter = random.uniform(-0.2, 0.2)
        time.sleep(max(0.2, REFRESH_SEC + jitter))

if __name__ == "__main__":
    main()








