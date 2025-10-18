import base64, json, requests
from solders.transaction import VersionedTransaction

def tx_to_b64(tx: VersionedTransaction) -> str:
    return base64.b64encode(bytes(tx)).decode("ascii")

def send_bundle(bundle_url: str, txs: list[VersionedTransaction]) -> tuple[bool, str]:
    payload = {"transactions": [tx_to_b64(t) for t in txs]}
    r = requests.post(bundle_url, json=payload, timeout=5)
    if r.status_code != 200:
        return False, f"JITO_HTTP_{r.status_code}:{r.text}"
    try:
        j = r.json()
    except ValueError:
        return False, "JITO_BAD_JSON"
    err = j.get("error")
    if not err and "errors" in j:
        err = j["errors"]
    if err:
        err_payload = json.dumps(err) if isinstance(err, (dict, list)) else str(err)
        return False, f"JITO_ERROR:{err_payload}"
    bid = j.get("bundle_id") or j.get("id")
    if not bid:
        return False, "JITO_NO_BUNDLE_ID"
    return True, bid
