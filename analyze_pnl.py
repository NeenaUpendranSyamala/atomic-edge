# analyze_pnl.py
import json
import os
from datetime import datetime

LEDGER_PATH = "daily_ledger.jsonl"

def load_trades():
    if not os.path.exists(LEDGER_PATH):
        print("No ledger file found:", LEDGER_PATH)
        return []
    trades = []
    with open(LEDGER_PATH) as f:
        for line in f:
            try:
                trades.append(json.loads(line))
            except:
                pass
    return trades

def analyze(trades):
    if not trades:
        print("No trades to analyze.")
        return

    # Use NET values
    total_sol = sum(t.get("profit_sol_net", 0) for t in trades)
    total_usd = sum(t.get("profit_usd_net", 0) for t in trades)
    count = len(trades)
    avg_sol = total_sol / count if count > 0 else 0
    avg_usd = total_usd / count if count > 0 else 0

    # Time distribution by hour
    hourly_counts = {}
    for t in trades:
        ts = t.get("ts")
        if not ts: continue
        hour = datetime.utcfromtimestamp(ts).strftime("%H:00")
        hourly_counts[hour] = hourly_counts.get(hour, 0) + 1

    best_hour = max(hourly_counts, key=lambda k: hourly_counts[k]) if hourly_counts else None

    print("\nAtomicEdge Daily PnL Report (NET after Jito Tip Simulation)")
    print("-----------------------------------------------------------")
    print(f"Total trades: {count}")
    print(f"Total NET PnL: +{total_sol:.6f} SOL (${total_usd:.2f})")
    print(f"Average NET Profit per trade: {avg_sol:.6f} SOL (${avg_usd:.2f})")

    if best_hour:
        print(f"Most active arbitrage window: {best_hour} UTC")

    # Projected daily based on timespan of data
    times = [t.get("ts") for t in trades if "ts" in t]
    if times:
        duration_sec = max(times) - min(times)
        hours = duration_sec / 3600 if duration_sec > 0 else 1
        hourly_profit_net = total_sol / hours
        projected_daily_sol = hourly_profit_net * 24
        # Use last observed SOL price
        last_px = trades[-1].get("sol_usd", 0)
        projected_daily_usd = projected_daily_sol * last_px

        print(f"\nRun Duration: {hours:.2f} hours")
        print(f"Projected NET Daily Profit: ~{projected_daily_sol:.4f} SOL (~${projected_daily_usd:.2f})")

    print("-----------------------------------------------------------\n")

if __name__ == "__main__":
    trades = load_trades()
    analyze(trades)
