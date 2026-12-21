import asyncio
import base64
import json
from pathlib import Path

import asyncssh

HOST = "172.20.0.1"
PORT = 22222
USERNAME = "openx-backpack"
KEY = Path("/backpack-keys/id_ed25519")
KNOWN_HOSTS = Path("/backpack-keys/known_hosts")
COMMAND = "/usr/local/bin/backpack node exec -"
ALLOWED_OPS = {"hello", "list", "status", "start", "stop", "restart", "logs", "settings", "linktest"}


class BackpackError(Exception):
    pass


async def call_node(op: str, body: dict | None = None):
    if op not in ALLOWED_OPS:
        raise BackpackError("عملیات BackPack مجاز نیست")
    if not KEY.is_file() or not KNOWN_HOSTS.is_file():
        raise BackpackError("کلید SSH یا اثرانگشت میزبان BackPack روی سرور پنل تنظیم نشده است")

    payload = {"op": op}
    if body:
        payload["body"] = body
    request = base64.b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode() + "\n"

    try:
        async with asyncssh.connect(
            HOST,
            port=PORT,
            username=USERNAME,
            client_keys=[str(KEY)],
            known_hosts=str(KNOWN_HOSTS),
            connect_timeout=8,
            login_timeout=8,
        ) as conn:
            result = await conn.run(
                COMMAND,
                input=request,
                check=False,
                timeout=20,
            )

        if result.exit_status != 0:
            raise BackpackError("اجرای درخواست BackPack ناموفق بود")

        # Ignore SSH login banners; protocol response is the final stdout line.
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            raise BackpackError("BackPack پاسخ خالی برگرداند")
        decoded = base64.b64decode(lines[-1], validate=True)
        response = json.loads(decoded)
        if not isinstance(response, dict) or not response.get("ok"):
            reason = response.get("err", "پاسخ BackPack ناموفق بود") if isinstance(response, dict) else "پاسخ نامعتبر"
            raise BackpackError(str(reason)[:300])
        return response.get("body", {})
    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError, ValueError, json.JSONDecodeError) as exc:
        raise BackpackError("ارتباط امن با نود BackPack برقرار نشد") from exc


def call_node_sync(op: str, body: dict | None = None):
    return asyncio.run(call_node(op, body))
