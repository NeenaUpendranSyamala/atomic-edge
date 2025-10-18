from typing import Union

from solders.keypair import Keypair
from solders.message import Message, MessageV0
from solders.transaction import VersionedTransaction

def load_keypair(path: str) -> Keypair:
    import json, base64
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read().strip()
        try:
            arr = json.loads(raw)  # solana-keygen json
            return Keypair.from_seed(bytes(arr[:32]))
        except Exception:
            # fallback: base64 secret
            return Keypair.from_bytes(base64.b64decode(raw))

TxLike = Union[VersionedTransaction, Message, MessageV0]

def sign_tx(tx: TxLike, kp: Keypair) -> VersionedTransaction:
    if isinstance(tx, VersionedTransaction):
        return VersionedTransaction(tx.message, [kp])
    return VersionedTransaction(tx, [kp])
