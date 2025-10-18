# src/ledger/transaction_report.py
import json
import os
import time
from threading import RLock
from typing import Tuple

LEDGER_PATH = os.getenv("DAILY_LEDGER_PATH", "daily_ledger.jsonl")

# Tail-state shared within each process; guarded by a lock for thread safety.
_LOCK = RLock()
_LAST_SZ = 0
_RUN_SOL = 0.0
_RUN_USD = 0.0
_INIT = False

def _bootstrap_locked():
    """Fast bootstrap: if file already populated, scan once under the lock."""
    global _INIT, _LAST_SZ, _RUN_SOL, _RUN_USD
    if _INIT:
        return
    _RUN_SOL = 0.0
    _RUN_USD = 0.0
    _LAST_SZ = 0
    if os.path.exists(LEDGER_PATH):
        # Initial full scan for accuracy
        with open(LEDGER_PATH, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    j = json.loads(line)
                    _RUN_SOL += float(j.get("profit_sol_net", 0.0))
                    _RUN_USD += float(j.get("profit_usd_net", 0.0))
                except Exception:
                    pass
            _LAST_SZ = f.tell()
    _INIT = True

def _refresh_locked() -> Tuple[float, float]:
    """
    Refresh cached totals using tail reads while holding the lock.
    Safe for concurrent callers (e.g. FastAPI thread pool).
    """
    global _LAST_SZ, _RUN_SOL, _RUN_USD
    _bootstrap_locked()
    if not os.path.exists(LEDGER_PATH):
        _LAST_SZ = 0
        _RUN_SOL = 0.0
        _RUN_USD = 0.0
        return _RUN_SOL, _RUN_USD

    cur_sz = os.path.getsize(LEDGER_PATH)
    # Rotation/truncation detected
    if cur_sz < _LAST_SZ:
        _LAST_SZ = 0
        _RUN_SOL = 0.0
        _RUN_USD = 0.0

    with open(LEDGER_PATH, "r", encoding="utf-8") as f:
        if _LAST_SZ:
            f.seek(_LAST_SZ)
        for line in f:
            try:
                j = json.loads(line)
                _RUN_SOL += float(j.get("profit_sol_net", 0.0))
                _RUN_USD += float(j.get("profit_usd_net", 0.0))
            except Exception:
                pass
        _LAST_SZ = f.tell()

    return _RUN_SOL, _RUN_USD

def record_transaction(entry: dict) -> Tuple[float, float]:
    """Append one executed trade to the ledger and return updated cumulative PnL."""
    entry["ts"] = int(time.time())
    with _LOCK:
        with open(LEDGER_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        return _refresh_locked()

def cum_pnl() -> Tuple[float, float]:
    """
    IPC-safe cumulative NET PnL:
      - On each call, read from last known offset to EOF and aggregate deltas.
      - If file truncated/rotated, rescan from start.
    """
    with _LOCK:
        return _refresh_locked()
