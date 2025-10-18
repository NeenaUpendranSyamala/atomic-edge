# src/arb/build_atomic.py
import base64
import logging
from typing import Tuple

import requests
from solders.transaction import VersionedTransaction

logger = logging.getLogger(__name__)
SWAP_URL = "https://lite-api.jup.ag/swap/v1/swap"


def _leg_descriptor(quote_leg: dict) -> str:
    """
    Build a human readable label for logging purposes.
    """
    route_plan = quote_leg.get("routePlan") or []
    if route_plan:
        first_hop = route_plan[0] or {}
        swap_info = first_hop.get("swapInfo") if isinstance(first_hop, dict) else {}
        label = swap_info.get("label") or swap_info.get("ammKey")
        if label:
            return label
    in_mint = quote_leg.get("inputMint", "?")
    out_mint = quote_leg.get("outputMint", "?")
    return f"{in_mint}->{out_mint}"


def _request_jupiter_transaction(user_pubkey: str, quote_leg: dict) -> VersionedTransaction:
    """
    Request a Jupiter swap transaction and decode it into a VersionedTransaction.
    """
    payload = {
        "quoteResponse": quote_leg,
        "userPublicKey": user_pubkey,
        "wrapAndUnwrapSol": True,
        "asLegacyTransaction": False,
    }

    try:
        resp = requests.post(SWAP_URL, json=payload, timeout=5)
    except requests.RequestException as exc:
        logger.error("Jupiter swap request failed: %s", exc)
        raise

    try:
        resp.raise_for_status()
    except requests.HTTPError:
        preview = resp.text.strip().replace("\n", " ")[:200]
        route_plan = quote_leg.get("routePlan") or []
        swap_info = route_plan[0].get("swapInfo") if route_plan else {}
        label = swap_info.get("label", "?")
        amm_key = swap_info.get("ammKey", "?")
        err_code = None
        try:
            err_code = resp.json().get("errorCode")
        except ValueError:
            err_code = None
        logger.error(
            "Jupiter swap returned HTTP %s for %s (%s) [errorCode=%s]: %s",
            resp.status_code,
            label,
            amm_key,
            err_code or "unknown",
            preview or "<empty body>",
        )
        raise

    try:
        data = resp.json()
    except ValueError as exc:
        preview = resp.text.strip().replace("\n", " ")[:200]
        logger.error(
            "Jupiter swap JSON decode failed (status %s): %s",
            resp.status_code,
            preview or "<empty body>",
        )
        raise RuntimeError("Failed to decode Jupiter swap response") from exc

    swap_tx = data.get("swapTransaction")
    if not swap_tx:
        logger.error(
            "Jupiter swap response missing swapTransaction (status %s): keys=%s",
            resp.status_code,
            list(data.keys()),
        )
        raise RuntimeError("Jupiter swap response missing swapTransaction")

    try:
        raw_tx = base64.b64decode(swap_tx)
        tx = VersionedTransaction.from_bytes(raw_tx)
    except Exception as exc:
        logger.error("Failed to decode Jupiter transaction payload: %s", exc)
        raise RuntimeError("Failed to decode Jupiter swap transaction") from exc

    logger.debug(
        "Fetched Jupiter transaction: leg=%s, instructions=%s, lookup_tables=%s",
        _leg_descriptor(quote_leg),
        len(tx.message.instructions),
        len(tx.message.address_table_lookups),
    )
    return tx


def compile_atomic(
    user_pubkey: str,
    leg1: dict,
    leg2: dict,
) -> Tuple[VersionedTransaction, VersionedTransaction]:
    """
    Fetch two independent Jupiter swap transactions for the provided quote legs.
    Returns the unsigned VersionedTransaction objects for leg1 and leg2.
    """
    if not user_pubkey:
        raise ValueError("user_pubkey is required to fetch Jupiter transactions")

    leg1_tx = _request_jupiter_transaction(user_pubkey, leg1)
    leg2_tx = _request_jupiter_transaction(user_pubkey, leg2)

    logger.info(
        "Fetched Jupiter transactions: leg1_instructions=%s, leg2_instructions=%s",
        len(leg1_tx.message.instructions),
        len(leg2_tx.message.instructions),
    )

    return leg1_tx, leg2_tx
