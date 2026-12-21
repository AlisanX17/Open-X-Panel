from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import backpack_client
from ..db import audit, tx
from ..security import client_ip, require_admin

router = APIRouter(prefix="/backpack", tags=["backpack"])


def _call(op: str, body: dict | None = None):
    try:
        return backpack_client.call_node_sync(op, body)
    except backpack_client.BackpackError as exc:
        raise HTTPException(503, str(exc)) from exc


class TunnelName(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@router.get("/status")
def node_status(admin: dict = Depends(require_admin)):
    return {"node": _call("hello")}


@router.get("/tunnels")
def list_tunnels(admin: dict = Depends(require_admin)):
    result = _call("list")
    return {"items": result if isinstance(result, list) else []}


@router.get("/tunnels/{name}")
def tunnel_status(name: str, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    return _call("status", {"name": data.name})


@router.post("/tunnels/{name}/{action}")
def tunnel_action(name: str, action: str, request: Request, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    if action not in {"start", "stop", "restart"}:
        raise HTTPException(404, "عملیات پیدا نشد")
    result = _call(action, {"name": data.name})
    with tx() as db:
        audit(db, admin["username"], f"backpack_tunnel_{action}", data.name, client_ip(request))
    return {"ok": True, "result": result}
