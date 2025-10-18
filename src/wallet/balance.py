# src/wallet/balance.py
from solana.rpc.api import Client
from solders.pubkey import Pubkey

LAMPORTS_PER_SOL = 1_000_000_000

def get_sol_balance(rpc: Client, pubkey_str: str) -> float:
    """Return SOL balance as float SOL."""
    pubkey = Pubkey.from_string(pubkey_str)
    bal = rpc.get_balance(pubkey).value
    return bal / LAMPORTS_PER_SOL
