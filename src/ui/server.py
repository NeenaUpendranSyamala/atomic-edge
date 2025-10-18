# src/ui/server.py
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from src.ledger.transaction_report import cum_pnl
from src.utils.env import cfg

app = FastAPI(title="AtomicEdge - SIMULATION WITH TIP MODEL")
app.mount("/static", StaticFiles(directory="src/ui/static"), name="static")
C = cfg()

@app.get("/api/status")
def status():
    sol, usd = cum_pnl()  # O(1) cached
    return {
        "mode": "MOCK_WITH_JITO_TIP" if C.get("mock_mode", True) else "LIVE",
        "cum_pnl_sol": sol,
        "cum_pnl_usd": usd
    }
