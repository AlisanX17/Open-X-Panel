"""Wire format of BackPack's `node exec -` command (stdlib only).

Used by the panel over SSH (backpack_client) and by the installer locally.
"""
import base64
import json

NODE_EXEC = "backpack node exec -"


def encode_request(op: str, body: dict | None = None) -> str:
    payload = {"op": op}
    if body:
        payload["body"] = body
    return base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode() + "\n"


def decode_response(stdout: str):
    """Return the response body; raise ValueError with BackPack's reason on failure."""
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        raise ValueError("نود BackPack پاسخ خالی برگرداند")
    try:
        response = json.loads(base64.b64decode(lines[-1], validate=True))
    except ValueError as exc:
        raise ValueError("پاسخ نامعتبر") from exc
    if not isinstance(response, dict):
        raise ValueError("پاسخ نامعتبر")
    if not response.get("ok"):
        raise ValueError(str(response.get("err", "پاسخ BackPack ناموفق بود"))[:300])
    return response.get("body", {})
