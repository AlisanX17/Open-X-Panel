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


class TunnelApply(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    role: str
    transport: str = "tcp"
    tunnel_port: str = Field(min_length=1, max_length=64)
    token: str = Field(min_length=16, max_length=256)
    server_addr: str = ""
    ports: str = ""
    preset: str = "balance"

    @field_validator("name")
    @classmethod
    def valid_tunnel_name(cls, value):
        value = value.strip()
        if not NODE_NAME.fullmatch(value) or len(value) > 40:
            raise ValueError("نام تونل معتبر نیست")
        return value

    @field_validator("role")
    @classmethod
    def valid_role(cls, value):
        if value not in {"server", "client"}:
            raise ValueError("نقش باید server یا client باشد")
        return value

    @field_validator("transport")
    @classmethod
    def valid_transport(cls, value):
        if value not in {"tcp", "tcpmux", "udp", "kcp", "ws", "wss", "wsmux", "wssmux", "quic", "pck", "xdi", "stealth"}:
            raise ValueError("نوع انتقال پشتیبانی نمی‌شود")
        return value

    @field_validator("preset")
    @classmethod
    def valid_preset(cls, value):
        if value not in {"balance", "turbo", "aggressive", "throughput"}:
            raise ValueError("پروفایل عملکرد معتبر نیست")
        return value

    @field_validator("token")
    @classmethod
    def strip_token(cls, value):
        return value.strip()


class SetupLinkApply(BaseModel):
    setup_link: str = Field(min_length=12, max_length=4096)

    @field_validator("setup_link")
    @classmethod
    def valid_setup_link(cls, value):
        value = "".join(value.split())
        if not value.startswith("backpack://") or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("لینک باید یک Setup Link معتبر backpack:// باشد")
        return value


class PairCreate(BaseModel):
    left_node_id: int = Field(gt=0)
    left_tunnel: str = Field(min_length=1, max_length=64)
    right_node_id: int = Field(gt=0)
    right_tunnel: str = Field(min_length=1, max_length=64)

    @field_validator("left_tunnel", "right_tunnel")
    @classmethod
    def valid_tunnel_name(cls, value):
        value = value.strip()
        if not NODE_NAME.fullmatch(value):
            raise ValueError("نام تونل معتبر نیست")
        return value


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
        linked = db.execute("SELECT id,name FROM vpn_servers WHERE remote_node_id=?", (node_id,)).fetchone()
        if linked:
            raise HTTPException(409, f"این نود میزبان سرور VPN «{linked['name']}» است؛ ابتدا سرور VPN را از پنل جدا کنید.")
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


@router.post("/nodes/{node_id}/setup-link")
def apply_node_setup_link(node_id: int, data: SetupLinkApply, request: Request, admin: dict = Depends(require_admin)):
    try:
        output = backpack_client.apply_setup_link_sync(node_id, data.setup_link)
    except backpack_client.BackpackError as exc:
        raise HTTPException(502, str(exc)) from exc
    with tx() as db:
        row = db.execute("SELECT name,host FROM backpack_nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "نود پیدا نشد")
        audit(db, admin["username"], "backpack_setup_link_applied",
              f"node={row['name']} ({row['host']}); setup link applied", client_ip(request))
    return {"ok": True, "output": output[-3000:]}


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


@router.get("/pairs")
def list_pairs(admin: dict = Depends(require_admin)):
    with tx(False) as db:
        rows = db.execute("""
            SELECT p.*, l.name AS left_node, r.name AS right_node
            FROM backpack_pairs p
            JOIN backpack_nodes l ON l.id=p.left_node_id
            JOIN backpack_nodes r ON r.id=p.right_node_id
            ORDER BY p.created_at DESC
        """).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.post("/pairs", status_code=201)
def link_pair(data: PairCreate, request: Request, admin: dict = Depends(require_admin)):
    if data.left_node_id == data.right_node_id:
        raise HTTPException(422, "برای جفت‌کردن باید دو نود متفاوت انتخاب کنید")
    left_items = _call(data.left_node_id, "list")
    right_items = _call(data.right_node_id, "list")
    def has_tunnel(items, name):
        return any(isinstance(item, dict) and item.get("name", "").casefold() == name.casefold() for item in (items or []))
    if not has_tunnel(left_items, data.left_tunnel):
        raise HTTPException(404, "تونل سمت اول روی نود انتخاب‌شده پیدا نشد")
    if not has_tunnel(right_items, data.right_tunnel):
        raise HTTPException(404, "تونل سمت دوم روی نود انتخاب‌شده پیدا نشد")
    left = _call(data.left_node_id, "status", {"name": data.left_tunnel})
    right = _call(data.right_node_id, "status", {"name": data.right_tunnel})
    if {left.get("role"), right.get("role")} != {"server", "client"}:
        raise HTTPException(422, "برای جفت‌کردن باید یک سمت server و یک سمت client باشد")
    if str(left.get("tunnelPort") or "") != str(right.get("tunnelPort") or ""):
        raise HTTPException(422, "پورت تونل در دو سمت یکسان نیست")
    with tx() as db:
        try:
            cur = db.execute(
                "INSERT INTO backpack_pairs(left_node_id,left_tunnel,right_node_id,right_tunnel,created_at) VALUES(?,?,?,?,?)",
                (data.left_node_id, data.left_tunnel, data.right_node_id, data.right_tunnel, now_iso()))
        except Exception as exc:
            if "UNIQUE" in str(exc):
                raise HTTPException(409, "یکی از این تونل‌ها قبلاً به تونل دیگری جفت شده است") from exc
            raise
        audit(db, admin["username"], "backpack_pair_linked",
              f"{data.left_node_id}:{data.left_tunnel} <-> {data.right_node_id}:{data.right_tunnel}", client_ip(request))
        pair_id = cur.lastrowid
    return {"ok": True, "id": pair_id}


@router.delete("/pairs/{pair_id}")
def unlink_pair(pair_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT * FROM backpack_pairs WHERE id=?", (pair_id,)).fetchone()
        if not row:
            raise HTTPException(404, "جفت تونل پیدا نشد")
        db.execute("DELETE FROM backpack_pairs WHERE id=?", (pair_id,))
        audit(db, admin["username"], "backpack_pair_unlinked",
              f"{row['left_node_id']}:{row['left_tunnel']} <-> {row['right_node_id']}:{row['right_tunnel']}", client_ip(request))
    return {"ok": True, "note": "فقط ارتباط مدیریتی حذف شد؛ تونل‌ها روی نودها باقی ماندند."}


@router.post("/pairs/{pair_id}/{action}")
def paired_action(pair_id: int, action: str, request: Request, admin: dict = Depends(require_admin)):
    if action not in {"start", "stop", "restart"}:
        raise HTTPException(404, "عملیات پیدا نشد")
    with tx(False) as db:
        pair = db.execute("SELECT * FROM backpack_pairs WHERE id=?", (pair_id,)).fetchone()
    if not pair:
        raise HTTPException(404, "جفت تونل پیدا نشد")
    results = []
    errors = []
    for node_id, tunnel in ((pair["left_node_id"], pair["left_tunnel"]), (pair["right_node_id"], pair["right_tunnel"])):
        try:
            results.append({"node_id": node_id, "tunnel": tunnel, "result": _call(node_id, action, {"name": tunnel})})
        except HTTPException as exc:
            errors.append({"node_id": node_id, "tunnel": tunnel, "error": str(exc.detail)})
    with tx() as db:
        audit(db, admin["username"], f"backpack_pair_{action}", f"pair={pair_id}; succeeded={len(results)}; failed={len(errors)}", client_ip(request))
    return {"ok": not errors, "partial": bool(errors and results), "results": results, "errors": errors}


@router.get("/pairs/{pair_id}/logs")
def paired_logs(pair_id: int, side: str = "left", lines: int = 150, admin: dict = Depends(require_admin)):
    with tx(False) as db:
        pair = db.execute("SELECT * FROM backpack_pairs WHERE id=?", (pair_id,)).fetchone()
    if not pair:
        raise HTTPException(404, "جفت تونل پیدا نشد")
    if side not in {"left", "right"}:
        raise HTTPException(422, "سمت باید left یا right باشد")
    node_id = pair[f"{side}_node_id"]
    name = pair[f"{side}_tunnel"]
    return _call(node_id, "logs", {"name": name, "lines": max(1, min(lines, 500))})


@router.post("/nodes/{node_id}/tunnels/{name}/linktest")
def tunnel_linktest(node_id: int, name: str, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    return _call(node_id, "linktest", {"name": data.name})


@router.get("/nodes/{node_id}/tunnels/{name}/settings")
def tunnel_settings(node_id: int, name: str, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    return _call(node_id, "settings", {"name": data.name})


@router.post("/nodes/{node_id}/tunnels")
def apply_tunnel(node_id: int, data: TunnelApply, request: Request, admin: dict = Depends(require_admin)):
    if data.role == "client" and not data.server_addr.strip():
        raise HTTPException(422, "برای سمت کلاینت، آدرس نود سرور الزامی است")
    if data.role == "server" and not data.ports.strip():
        raise HTTPException(422, "برای سمت سرور، پورت‌های مقصد الزامی است")
    if data.role == "client" and data.ports.strip():
        raise HTTPException(422, "پورت‌های فوروارد فقط برای سمت سرور وارد می‌شوند")
    body = {
        "kind": "reverse",
        "tunnel": {
            "role": data.role,
            "transport": data.transport,
            "name": data.name,
            "tunnelPort": data.tunnel_port.strip(),
            "serverAddr": data.server_addr.strip(),
            "token": data.token,
            "ports": data.ports.strip(),
            "preset": data.preset,
        },
    }
    result = _call(node_id, "apply", body)
    with tx() as db:
        audit(db, admin["username"], "backpack_tunnel_applied",
              f"node={node_id}; tunnel={data.name}; role={data.role}; created={bool(result.get('created'))}", client_ip(request))
    return {"ok": True, "result": result}
