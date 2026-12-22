import uuid
from pathlib import Path

from PasarGuardNodeBridge import (
    GrpcNode,
    create_proxy,
    create_user,
)
from . import config


async def sync_vless_user(username: str, user_uuid: str, inbound_tag: str = "OPENX-VLESS"):
    if not config.PASARGUARD_ENABLED:
        raise RuntimeError("PasarGuard integration is disabled")

    if not config.PASARGUARD_API_KEY:
        raise RuntimeError("PasarGuard API key is not configured")

    node = GrpcNode(
        address=config.PASARGUARD_ADDRESS,
        port=config.PASARGUARD_PORT,
        api_port=config.PASARGUARD_API_PORT,
        api_key=config.PASARGUARD_API_KEY,
        server_ca=Path(config.PASARGUARD_CA_FILE).read_text(),
    )

    proxy = create_proxy(vless_id=user_uuid)
    user = create_user(
        email=username,
        proxies=proxy,
        inbounds=[inbound_tag],
    )

    try:
        return await node.sync_users([user])
    finally:
        await node.disconnect()


def new_vless_uuid() -> str:
    return str(uuid.uuid4())
