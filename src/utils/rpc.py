from functools import lru_cache

from solana.rpc.api import Client

from src.utils.env import LOOKUP_RPC_URL, RPC_URL


@lru_cache(maxsize=1)
def rpc_client() -> Client:
    """Shared RPC client for general Solana interactions (Helius by default)."""
    return Client(RPC_URL)


@lru_cache(maxsize=1)
def lookup_rpc_client() -> Client:
    """RPC client dedicated to address lookup table fetches (Solana public node default)."""
    return Client(LOOKUP_RPC_URL)
