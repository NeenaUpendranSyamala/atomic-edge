import os
import yaml
from dotenv import load_dotenv

# Load .env if exists
load_dotenv()

# Default config path
CONFIG_PATH = os.getenv("CONFIG_PATH", "config/default.yaml")

def cfg(path: str = CONFIG_PATH):
    """Load YAML config into a python dict"""
    with open(path, "r") as f:
        return yaml.safe_load(f)

# RPC resolution helpers
_DEFAULT_SOLANA_RPC = "https://api.mainnet-beta.solana.com"
_DEFAULT_HELIUS_TEMPLATE = "https://mainnet.helius-rpc.com/?api-key={api_key}"

def _resolve_helius_rpc_url():
    """Return a Helius RPC endpoint if configured via env variables."""
    explicit = os.getenv("HELIUS_RPC_URL")
    if explicit:
        return explicit
    api_key = os.getenv("HELIUS_API_KEY")
    if api_key:
        return _DEFAULT_HELIUS_TEMPLATE.format(api_key=api_key)
    return None

def _resolve_rpc_url():
    """Prefer Helius for general RPC, otherwise fall back to public Solana RPC."""
    direct = os.getenv("RPC_URL")
    if direct:
        return direct
    helius_url = _resolve_helius_rpc_url()
    if helius_url:
        return helius_url
    solana_fallback = os.getenv("SOLANA_RPC_URL")
    if solana_fallback:
        return solana_fallback
    return _DEFAULT_SOLANA_RPC

def _resolve_lookup_rpc_url():
    """Lookup tables should default to the canonical Solana RPC unless overridden."""
    lookup = os.getenv("LOOKUP_RPC_URL")
    if lookup:
        return lookup
    solana = os.getenv("SOLANA_RPC_URL")
    if solana:
        return solana
    return _DEFAULT_SOLANA_RPC

# Convenience values (used later in LIVE mode)
RPC_URL = _resolve_rpc_url()
LOOKUP_RPC_URL = _resolve_lookup_rpc_url()
PUBLIC_KEY = os.getenv("PUBLIC_KEY", "")  # in mock mode this may stay empty
PRIVATE_KEY_B58 = os.getenv("PRIVATE_KEY_B58", "")  # used only when LIVE mode is enabled
