import requests
from src.utils.env import cfg

# Load config (for endpoint references)
C = cfg()
JUP_URL = C["jupiter"]["quote_url"]
EXCLUDE_DEXES = list(C["jupiter"].get("exclude_dexes", []) or [])
ONLY_DIRECT_ROUTES = bool(C["jupiter"].get("only_direct_routes", False))

def quote(input_mint: str, output_mint: str, amount_atomic: int, slippage_bps: int = 30):
    """
    Jupiter quote (ExactIn)
    Returns JSON with outAmount and route info.
    """
    params: dict[str, object] = {
        "inputMint": input_mint,
        "outputMint": output_mint,
        "amount": str(amount_atomic),
        "swapMode": "ExactIn",
        "slippageBps": str(slippage_bps)
    }

    if EXCLUDE_DEXES:
        params["excludeDexes[]"] = EXCLUDE_DEXES
    if ONLY_DIRECT_ROUTES:
        params["onlyDirectRoutes"] = "true"

    r = requests.get(JUP_URL, params=params, timeout=10)
    r.raise_for_status()
    return r.json()
