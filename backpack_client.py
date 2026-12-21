import asyncio
import base64
import json

import asyncssh

HOST = "172.20.0.1"
PORT = 22222
USERNAME = "openx-backpack"
KEY = "/backpack-keys/id_ed25519"
KNOWN_HOSTS = "/backpack-keys/known_hosts"
COMMAND = "/usr/local/bin/backpack node exec -"


class BackpackError(Exception):
    pass


async def call_node(op: str):
    if op not in {"hello", "list", "status"}:
        raise BackpackError("عملیات مجاز نیست")

    request = base64.b64encode(
        json.dumps({"op": op}, separators=(",", ":")).encode()
    ).decode() + "\n"

    try:
        async with asyncssh.connect(
            HOST,
            port=PORT,
            username=USERNAME,
            client_keys=[KEY],
            known_hosts=KNOWN_HOSTS,
            connect_timeout=10,
            login_timeout=10,
        ) as conn:
            result = await conn.run(
                COMMAND,
                input=request,
                check=False,
                timeout=25,
            )

        if result.exit_status != 0:
            raise BackpackError("اجرای دستور BackPack ناموفق بود")

        raw = result.stdout.strip()
        decoded = base64.b64decode(raw, validate=True)
        response = json.loads(decoded)

        if not isinstance(response, dict) or not response.get("ok"):
            raise BackpackError("پاسخ BackPack معتبر یا موفق نیست")

        return response.get("body", {})

    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError, ValueError, json.JSONDecodeError):
        raise BackpackError("ارتباط امن با سرور BackPack برقرار نشد")
