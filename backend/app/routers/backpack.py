import ipaddress
import re
import shlex

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from .. import backpack_client, backpack_deploy
from ..db import audit, now_iso, tx
from ..security import client_ip, require_admin

router = APIRouter(prefix="/backpack", tags=["backpack"])
NODE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
HOSTNAME = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}))*$")


def clean_host(value: str) -> str:
    """A bare IP or domain: no scheme, path or port."""
    value = value.strip().strip("[]")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        if not HOSTNAME.fullmatch(value):
            raise ValueError("آدرس باید فقط IP یا دامنه باشد (بدون http و پورت)")
        return value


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

    @field_validator("host")
    @classmethod
    def valid_host(cls, value):
        return clean_host(value)

    @field_validator("ssh_username")
    @classmethod
    def strip_text(cls, value):
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}", value):
            raise ValueError("نام کاربری SSH معتبر نیست")
        return value


class TunnelName(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class TunnelApply(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    role: str
    transport: str = "tcp"
    tunnel_port: str = Field(min_length=1, max_length=64)
    token: str = Field(default="", max_length=256)  # empty on edit = keep the current one
    carry_udp: bool | None = None  # None = keep the current setting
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
        if value not in backpack_deploy.TRANSPORTS:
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
        value = value.strip()
        if value and (len(value) < 16 or not re.fullmatch(r"[\x21-\x7e]+", value)):
            raise ValueError("توکن باید حداقل ۱۶ نویسه انگلیسی و بدون فاصله باشد")
        return value


class TunnelDeploy(BaseModel):
    name: str = Field(min_length=1, max_length=36)
    iran_node_id: int = Field(gt=0)
    kharej_node_id: int = Field(gt=0)
    transport: str = "tcpmux"
    tunnel_port: int = Field(default=3080, ge=1, le=65535)
    ports: str = Field(default="", max_length=512)
    carry_udp: bool = False
    preset: str = "balance"
    iran_address: str = ""  # default: the Iran node's own host
    vpn_server_id: int = Field(default=0, ge=0)  # publish this VPN server through the tunnel
    public_port: int = Field(default=0, ge=0, le=65535)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        value = value.strip()
        if not NODE_NAME.fullmatch(value):
            raise ValueError("نام تونل معتبر نیست")
        return value

    @field_validator("transport")
    @classmethod
    def valid_transport(cls, value):
        if value not in backpack_deploy.TRANSPORTS:
            raise ValueError("نوع انتقال پشتیبانی نمی‌شود")
        return value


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
    try:
        installed = backpack_client.ensure_backpack_sync(node_id, data.install_if_missing)["installed_now"]
        info = backpack_client.call_node_sync(node_id, "hello")
    except Exception as exc:
        with tx() as db:  # never keep a half-registered node
            db.execute("DELETE FROM backpack_nodes WHERE id=?", (node_id,))
        if isinstance(exc, backpack_client.BackpackError):
            raise HTTPException(502, str(exc)) from exc
        raise
    with tx() as db:
        audit(db, admin["username"], "backpack_node_added", f"{data.name} ({data.host}:{data.ssh_port})", client_ip(request))
        row = db.execute("SELECT * FROM backpack_nodes WHERE id=?", (node_id,)).fetchone()
    return {"node": backpack_client.public_node(row), "info": info, "installed": installed}


@router.post("/nodes/{node_id}/install")
def install_on_node(node_id: int, request: Request, admin: dict = Depends(require_admin)):
    try:
        result = backpack_client.ensure_backpack_sync(node_id)
    except backpack_client.BackpackError as exc:
        raise HTTPException(502, str(exc)) from exc
    with tx() as db:
        audit(db, admin["username"], "backpack_install", f"node={node_id}; installed={result['installed_now']}", client_ip(request))
    return {"ok": True, **result}


@router.post("/tunnels/deploy", status_code=201)
def deploy_tunnel(data: TunnelDeploy, request: Request, admin: dict = Depends(require_admin)):
    if data.iran_node_id == data.kharej_node_id:
        raise HTTPException(422, "نود ایران و خارج باید متفاوت باشند")
    with tx(False) as db:
        iran = db.execute("SELECT host FROM backpack_nodes WHERE id=?", (data.iran_node_id,)).fetchone()
        kharej = db.execute("SELECT host FROM backpack_nodes WHERE id=?", (data.kharej_node_id,)).fetchone()
        vpn = db.execute("SELECT * FROM vpn_servers WHERE id=? AND deleted_at IS NULL",
                         (data.vpn_server_id,)).fetchone() if data.vpn_server_id else None
    if not iran or not kharej:
        raise HTTPException(404, "نود پیدا نشد")
    if data.vpn_server_id and (not vpn or vpn["remote_node_id"] != data.kharej_node_id):
        raise HTTPException(422, "سرور VPN انتخاب‌شده روی نود خارج این تونل نصب نیست")
    try:
        address = clean_host(data.iran_address or iran["host"])
        if address in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("آدرس عمومی سرور ایران را وارد کنید؛ سرور خارج نمی‌تواند به localhost وصل شود")
        ports, carry_udp, public_port = data.ports, data.carry_udp, 0
        if vpn:
            public_port = data.public_port or vpn["port"]
            if data.transport == "udp" and vpn["protocol"] != "udp":
                raise ValueError("انتقال UDP ترافیک TCP را عبور نمی‌دهد؛ برای این VPN انتقال دیگری انتخاب کنید")
            mapping = f"{public_port}={vpn['port']}"
            ports = f"{ports},{mapping}" if ports.strip() else mapping
            carry_udp = carry_udp or vpn["protocol"] == "udp"
        result = backpack_deploy.deploy(
            data.iran_node_id, data.kharej_node_id, data.name, data.transport, data.tunnel_port,
            backpack_deploy.parse_ports(ports), address, preset=data.preset, carry_udp=carry_udp)
    except (ValueError, backpack_deploy.DeployError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except backpack_client.BackpackError as exc:
        raise HTTPException(502, str(exc)) from exc
    now = now_iso()
    with tx() as db:
        # an older pair with the same names is stale: its tunnels did not exist any more
        db.execute("DELETE FROM backpack_pairs WHERE (left_node_id=? AND left_tunnel=?) OR (right_node_id=? AND right_tunnel=?)",
                   (data.iran_node_id, result["iran_tunnel"], data.kharej_node_id, result["kharej_tunnel"]))
        db.execute("INSERT INTO backpack_pairs(left_node_id,left_tunnel,right_node_id,right_tunnel,created_at,vpn_server_id) VALUES(?,?,?,?,?,?)",
                   (data.iran_node_id, result["iran_tunnel"], data.kharej_node_id, result["kharej_tunnel"], now,
                    data.vpn_server_id or None))
        if vpn:  # new .ovpn files must point at the Iran end
            db.execute("UPDATE vpn_servers SET public_host=?,public_port=?,updated_at=? WHERE id=?",
                       (address, public_port, now, data.vpn_server_id))
        audit(db, admin["username"], "backpack_tunnel_deployed",
              f"{data.name}; iran={data.iran_node_id}; kharej={data.kharej_node_id}; {data.transport}:{data.tunnel_port}", client_ip(request))
    return {"ok": True, **result, "public_endpoint": f"{address}:{public_port}" if vpn else ""}


@router.delete("/nodes/{node_id}/tunnels/{name}")
def delete_tunnel(node_id: int, name: str, request: Request, both: bool = False, admin: dict = Depends(require_admin)):
    data = TunnelName(name=name)
    with tx(False) as db:
        pair = db.execute("SELECT * FROM backpack_pairs WHERE (left_node_id=? AND left_tunnel=?) OR (right_node_id=? AND right_tunnel=?)",
                          (node_id, data.name, node_id, data.name)).fetchone()
    targets = [(node_id, data.name)]
    if pair and both:
        targets = [(pair["left_node_id"], pair["left_tunnel"]), (pair["right_node_id"], pair["right_tunnel"])]
    for target_node, tunnel in targets:
        _call(target_node, "delete", {"name": tunnel})
    with tx() as db:
        if pair:
            db.execute("DELETE FROM backpack_pairs WHERE id=?", (pair["id"],))
            if pair["vpn_server_id"]:  # the published address no longer leads anywhere
                db.execute("UPDATE vpn_servers SET public_host='',public_port=0,updated_at=? WHERE id=?",
                           (now_iso(), pair["vpn_server_id"]))
        audit(db, admin["username"], "backpack_tunnel_deleted",
              "; ".join(f"node={n} tunnel={t}" for n, t in targets), client_ip(request))
    return {"ok": True}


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
    try:
        port = data.tunnel_port.strip()
        if not re.fullmatch(r"(?:(?:\d{1,3}\.){3}\d{1,3}:)?\d{1,5}", port) or not 1 <= int(port.rsplit(":", 1)[-1]) <= 65535:
            raise ValueError("پورت تونل باید عددی بین 1 و 65535 باشد")
        backpack_deploy.check_preset(data.preset, data.transport)
        server_addr = clean_host(data.server_addr) if data.role == "client" else ""
        ports = ",".join(backpack_deploy.parse_ports(data.ports)) if data.role == "server" else ""
    except (ValueError, backpack_deploy.DeployError) as exc:
        raise HTTPException(422, str(exc)) from exc
    token, carry_udp = data.token, data.carry_udp
    existing = any(isinstance(t, dict) and str(t.get("name", "")).casefold() == data.name.casefold()
                   for t in _call(node_id, "list") or [])
    if existing and not token:
        path = shlex.quote(f"/etc/backpack/{data.name}.toml")
        try:
            token = backpack_client.run_remote_sync(
                node_id, f"sed -n 's/^token *= *\"\\(.*\\)\"$/\\1/p' {path} | head -n1").strip()
        except backpack_client.BackpackError as exc:
            raise HTTPException(502, str(exc)) from exc
    if not token:
        raise HTTPException(422, "توکن مشترک (حداقل ۱۶ نویسه) را وارد کنید")
    if carry_udp is None:
        carry_udp = False
        if existing and data.role == "server":
            tune = _call(node_id, "settings", {"name": data.name}).get("tune") or {}
            carry_udp = bool(tune.get("acceptUDP"))
    body = backpack_deploy.reverse_form(data.role, data.transport, data.name, port, token, server_addr=server_addr,
                                        ports=ports, preset=data.preset, carry_udp=carry_udp)
    result = _call(node_id, "apply", body)
    with tx() as db:
        audit(db, admin["username"], "backpack_tunnel_applied",
              f"node={node_id}; tunnel={data.name}; role={data.role}; created={bool(result.get('created'))}", client_ip(request))
    return {"ok": True, "result": result}
