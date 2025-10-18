# src/wallet/tip.py
import random
from typing import Tuple
from solders.pubkey import Pubkey
from solders.instruction import Instruction
from solders.message import MessageV0
from solders.system_program import transfer, TransferParams
from solana.rpc.api import Client

LAMPORTS_PER_SOL = 1_000_000_000

def pick_tip_account(pool: list[str]) -> str:
    return random.choice(pool)

def sol_to_lamports(sol: float) -> int:
    return max(0, int(sol * LAMPORTS_PER_SOL))

def build_tip_tx(rpc: Client, payer: str, tip_account: str, lamports: int) -> MessageV0:
    ix: Instruction = transfer(TransferParams(
        from_pubkey=Pubkey.from_string(payer),
        to_pubkey=Pubkey.from_string(tip_account),
        lamports=lamports
    ))
    msg = MessageV0.try_compile(
        payer=Pubkey.from_string(payer),
        instructions=[ix],
        address_lookup_table_accounts=[],
        recent_blockhash=rpc.get_latest_blockhash().value.blockhash
    )
    return msg
