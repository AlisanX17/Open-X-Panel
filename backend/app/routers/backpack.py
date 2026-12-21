import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from .. import backpack_client
from ..db import audit, now_iso, tx
from ..security import client_ip, require_admin

router = APIRouter(prefix="/backpack", tags=["backpack"])
NODE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _call(node_id: int, op: str, body: dict | None = None):
    try:
        return backpack_client.call_node_sync(node_id, op, body)
    except backpack_client.BackpackError as exc:
        raise HTTPException(503, str(exc)) from exc


class NodeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    host: str = Field(min_length=1, max_length=253)
    ssh_port: int = Field(default=22, ge=1, le=65535)
    ssh_username: str = Field(default="root", min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    install_if_missing: bool = True

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        value = value.strip()
        if not NODE_NAME.fullmatch(value):
            raise ValueError("نام نود فقط می‌تواند شامل حروف انگلیسی، عدد، نقطه، خط تیره و زیرخط باشد")
        return value

    @field_validator("host", "ssh_username")
    @classmethod
    def strip_text(cls, value):
        return value.strip()


class TunnelName(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@router.get("/nodes")
def list_nodes(admin: dict = Depends(require_admin)):
    with tx(False) as db:
        rows = db.execute("SELECT * FROM backpack_nodes ORDER BY name COLLATE NOCASE").fetchall()
    return {"items": [backpack_client.public_node(row) for row in rows]}


@router.post("/nodes", status_code=201)
def add_node(data: NodeCreate, request: Request, admin: dict = Depends(require_admin)):
    now = now_iso()
    try:
        encrypted = backpack_client.encrypt_password(data.password)
    except backpack_client.BackpackError as exc:
        raise HTTPException(503, str(exc)) from exc
    with tx() as db:
        cur = db.execute(
            "INSERT INTO backpack_nodes(name,host,ssh_port,ssh_username,password_ciphertext,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (data.name, data.host, data.ssh_port, data.ssh_username, encrypted, now, now))
        node_id = cur.lastrowid
    installed = False
    try:
        try:
            info = _call(node_id, "hello")
        except HTTPException as exc:
            if not data.install_if_missing or "BackPack نصب نیست" not in str(exc.detail):
                raise
            try:
                backpack_client.install_node_sync(node_id)
            except backpack_client.BackpackError as install_exc:
                raise HTTPException(502, str(install_exc)) from install_exc
            installed = True
            info = _call(node_id, "hello")
    except HTTPException:
        with tx() as db:
            db.execute("DELETE FROM backpack_nodes WHERE id=?", (node_id,))
        raise
    with tx() as db:
        audit(db, admin["username"], "backpack_node_added", f"{data.name} ({data.host}:{data.ssh_port})", client_ip(request))
        row = db.execute("SELECT * FROM backpack_nodes WHERE id=?", (node_id,)).fetchone()
    return {"node": backpack_client.public_node(row), "info": info, "installed": installed}


@router.post("/nodes/{node_id}/check")
def check_node(node_id: int, admin: dict = Depends(require_admin)):
    return {"node": _call(node_id, "hello")}


@router.delete("/nodes/{node_id}")
def delete_node(node_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT name,host FROM backpack_nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "نود پیدا نشد")
        db.execute("DELETE FROM backpack_nodes WHERE id=?", (node_id,))
        audit(db, admin["username"], "backpack_node_removed", f"{row['name']} ({row['host']})", client_ip(request))
    return {"ok": True}


@router.post("/nodes/{node_id}/trust-reset")
def reset_trust(node_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT name FROM backpack_nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "نود پیدا نشد")
        db.execute("UPDATE backpack_nodes SET host_fingerprint='',updated_at=? WHERE id=?", (now_iso(), node_id))
        audit(db, admin["username"], "backpack_node_trust_reset", row["name"], client_ip(request))
    return {"ok": True, "note": "اثر انگشت بعد از اتصال بعدی دوباره ثبت می‌شود؛ پیش از تأیید، اثرانگشت را از مسیر مستقل بررسی کنید."}


@router.get("/nodes/{node_id}/tunnels")
def list_tunnels(node_id: int, admin: dict = Depends(require_admin)):
    result = _call(node_id, "list")
    return {"items": result if isinstance(result, list) else []}


@router.get("/nodes/{node_id}/status")
def node_status(node_id: int, admin: dict = Depends(require_admin)):
    return {"node": _call(node_id, "hello")}


@router.get("/nodes/{node_id}/tunnels/{name}")
def tunnel_status(node_id: int, name: str, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    return _call(node_id, "status", {"name": data.name})


@router.post("/nodes/{node_id}/tunnels/{name}/{action}")
def tunnel_action(node_id: int, name: str, action: str, request: Request, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    if action not in {"start", "stop", "restart"}:
        raise HTTPException(404, "عملیات پیدا نشد")
    result = _call(node_id, action, {"name": data.name})
    with tx() as db:
        audit(db, admin["username"], f"backpack_tunnel_{action}", f"node={node_id} tunnel={data.name}", client_ip(request))
    return {"ok": True, "result": result}


@router.get("/nodes/{node_id}/tunnels/{name}/logs")
def tunnel_logs(node_id: int, name: str, lines: int = 150, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    return _call(node_id, "logs", {"name": data.name, "lines": max(1, min(lines, 500))})
