import logging
from typing import Tuple

from solders.signature import Signature
from solders.transaction import VersionedTransaction

from src.utils.rpc import lookup_rpc_client, rpc_client

logger = logging.getLogger(__name__)


def _join_logs(logs: list[str] | None, limit: int = 300) -> str:
    if not logs:
        return ""
    joined = "; ".join(logs)
    if len(joined) > limit:
        return f"{joined[:limit]}..."
    return joined


def simulate_versioned(
    tx: VersionedTransaction,
    *,
    allow_fallback: bool = True,
    include_logs: bool = True,
) -> Tuple[bool, str | None]:
    """
    Simulate a versioned transaction on the primary (Helius) RPC.
    Falls back to the lookup RPC if requested and if it differs from the primary.
    Returns (ok, err_message).
    """
    primary = rpc_client()
    primary_err = None
    try:
        result = primary.simulate_transaction(tx, sig_verify=False)
        err = result.value.err
        if err is None:
            return True, None
        logs = _join_logs(result.value.logs, limit=2000) if include_logs else ""
        primary_err = f"{err}" if not logs else f"{err} | logs: {logs}"
    except Exception as exc:
        primary_err = f"rpc:{exc}"
        logger.warning("Simulation failed on primary RPC: %s", primary_err)

    if not allow_fallback:
        if primary_err:
            logger.warning("Simulation failed on primary RPC: %s", primary_err)
        return False, primary_err

    secondary = lookup_rpc_client()
    if secondary is primary:
        if primary_err:
            logger.warning("Simulation failed (no secondary RPC available): %s", primary_err)
        return False, primary_err

    try:
        result = secondary.simulate_transaction(tx, sig_verify=False)
        err = result.value.err
        if err is None:
            logger.info("Simulation succeeded on fallback lookup RPC after primary failure.")
            return True, None
        logs = _join_logs(result.value.logs, limit=2000) if include_logs else ""
        fallback_err = f"{err}" if not logs else f"{err} | logs: {logs}"
    except Exception as exc:
        fallback_err = f"lookup_rpc:{exc}"
        logger.warning("Simulation failed on fallback RPC: %s", fallback_err)

    combined_err = primary_err or ""
    if fallback_err:
        combined_err = f"{combined_err}; fallback={fallback_err}" if combined_err else f"fallback={fallback_err}"
    logger.warning("Simulation failed on both RPCs: %s", combined_err)
    return False, combined_err


def send_versioned(tx: VersionedTransaction) -> Tuple[bool, str | None]:
    """Send a versioned transaction via the primary RPC."""
    rpc = rpc_client()
    try:
        sig = rpc.send_transaction(tx).value
        if isinstance(sig, Signature):
            return True, str(sig)
        return True, str(Signature.from_string(str(sig)))
    except Exception as exc:
        err = f"send:{exc}"
        logger.error("send_versioned failure: %s", err)
        return False, err


def confirm(sig_str: str, max_slots: int = 120) -> bool:
    """Poll signature status until confirmed/finalized or slots exceeded."""
    rpc = rpc_client()
    sig = Signature.from_string(sig_str)
    for _ in range(max_slots):
        st = rpc.get_signature_statuses([sig]).value.value[0]
        if st and (st.confirmation_status in ("confirmed", "finalized")) and st.err is None:
            return True
    return False
