import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from .. import agent_client, worker, backpack_client
from ..common import csv_response, like_pattern, page_params
from ..db import audit, now_iso, tx
from ..security import client_ip, current_admin, require_admin

router = APIRouter(prefix="/vpn", tags=["vpn"])
GB = 1024 ** 3
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
STATUSES = ("active", "disabled", "volume", "expired")


def _agent(fn, *a, **k):
    try:
        return fn(*a, **k)
    except agent_client.AgentError as exc:
        raise HTTPException(exc.status if exc.status in (404, 409, 503) else 502, str(exc))


def _expiry_from_now(days: int) -> str | None:
    if days <= 0:
        return None
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds")


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    volume_gb: float = Field(default=0, ge=0, le=100_000, description="0 = نامحدود")
    duration_days: int = Field(default=30, ge=0, le=3650, description="0 = بدون انقضا")
    note: str = Field(default="", max_length=500)
    server_id: int = Field(default=1, ge=1)

    @field_validator("username")
    @classmethod
    def _name(cls, v):
        v = v.strip()
        if not NAME_RE.fullmatch(v) or v.lower() in ("server", "ca"):
            raise ValueError("نام کاربری فقط حروف انگلیسی، عدد، - و _ (حداکثر ۳۲ نویسه، شروع با حرف یا عدد) و نباید server باشد")
        return v

    @field_validator("note", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class UserUpdate(BaseModel):
    note: str | None = Field(default=None, max_length=500)
    volume_gb: float | None = Field(default=None, ge=0, le=100_000)
    expires_at: str | None = Field(default=None, description="تاریخ پایان YYYY-MM-DD؛ رشته خالی = بدون انقضا")

    @field_validator("expires_at")
    @classmethod
    def _date(cls, v):
        if v in (None, ""):
            return v
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError:
            raise ValueError("تاریخ پایان نامعتبر است")
        return v


class Renew(BaseModel):
    volume_gb: float = Field(ge=0, le=100_000)
    duration_days: int = Field(ge=0, le=3650)
    reset_usage: bool = True


class Toggle(BaseModel):
    enabled: bool


class RemoteServerCreate(BaseModel):
    node_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=64)
    port: int = Field(default=1195, ge=1024, le=65535)
    protocol: str = Field(default="udp")
    subnet: str = Field(default="10.9.0.0/24")

    @field_validator("protocol")
    @classmethod
    def valid_protocol(cls, value):
        if value not in {"udp", "tcp"}:
            raise ValueError("پروتکل باید udp یا tcp باشد")
        return value

    @field_validator("name")
    @classmethod
    def valid_server_name(cls, value):
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
            raise ValueError("نام سرور نامعتبر است")
        return value

    @field_validator("subnet")
    @classmethod
    def valid_subnet(cls, value):
        import ipaddress
        try:
            network = ipaddress.ip_network(value, strict=True)
        except ValueError as exc:
            raise ValueError("Subnet نامعتبر است") from exc
        if network.version != 4 or network.prefixlen < 16 or network.prefixlen > 28 or network.overlaps(ipaddress.ip_network("10.8.0.0/24")):
            raise ValueError("Subnet باید IPv4 و بین /16 تا /28 و بدون هم‌پوشانی با 10.8.0.0/24 باشد")
        return str(network)


def _public(row, now: str, online: dict) -> dict:
    d = {k: row[k] for k in ("id", "username", "note", "volume_bytes", "used_bytes", "expires_at", "is_enabled", "last_seen_at", "last_ip", "created_at", "created_by")}
    status = "disabled" if not row["is_enabled"] else (row["blocked_reason"] or worker.desired_block(row, now) or "active")
    d["status"] = status
    c = online.get((int(row["server_id"]), row["username"].lower()))
    d["online"] = bool(c)
    d["online_ip"] = (c["real_address"].rsplit(":", 1)[0] if c else None)
    d["remaining_bytes"] = max(0, row["volume_bytes"] - row["used_bytes"]) if row["volume_bytes"] else None
    return d


def _online_map() -> dict:
    return {
        (int(server_id), c["name"].lower()): c
        for server_id, state in worker.SERVER_STATES.items()
        for c in state.get("online", [])
    }


def _where(q: str, status: str, params: dict) -> str:
    where = "WHERE u.deleted_at IS NULL"
    if q.strip():
        where += " AND (u.username LIKE :q ESCAPE '\\' OR u.note LIKE :q ESCAPE '\\')"
        params["q"] = like_pattern(q)
    if status in STATUSES:
        where += f" AND {worker.STATUS_SQL}=:st"
        params["st"] = status
    elif status == "online":
        clauses = []
        for idx, (server_id, state) in enumerate(worker.SERVER_STATES.items()):
            names = [c["name"] for c in state.get("online", [])]
            if not names:
                continue
            marks = []
            for j, name in enumerate(names):
                key = f"on_{idx}_{j}"
                marks.append(":" + key)
                params[key] = name
            sid_key = f"sid_{idx}"
            params[sid_key] = int(server_id)
            clauses.append(f"(u.server_id=:{sid_key} AND u.username COLLATE NOCASE IN ({','.join(marks)}))")
        where += " AND (" + " OR ".join(clauses) + ")" if clauses else " AND 0"
    elif status == "expiring":
        where += " AND u.expires_at IS NOT NULL AND u.expires_at>:now AND u.expires_at<=:soon AND u.is_enabled=1"
    return where


@router.get("/users")
def list_users(q: str = "", status: str = "", format: str = "", pp=Depends(page_params), admin: dict = Depends(current_admin)):
    page, size = pp
    now = now_iso()
    params = {"now": now, "soon": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(timespec="seconds")}
    where = _where(q, status, params)
    with tx(False) as db:
        total = db.execute(f"SELECT COUNT(*) FROM vpn_users u {where}", params).fetchone()[0]
        if format == "csv":
            rows = db.execute(f"SELECT u.* FROM vpn_users u {where} ORDER BY u.id DESC LIMIT 20000", params).fetchall()
        else:
            rows = db.execute(f"SELECT u.* FROM vpn_users u {where} ORDER BY u.id DESC LIMIT :l OFFSET :o",
                              {**params, "l": size, "o": (page - 1) * size}).fetchall()
    online = _online_map()
    items = [_public(r, now, online) for r in rows]
    if format == "csv":
        fa = {"active": "فعال", "disabled": "غیرفعال", "volume": "اتمام حجم", "expired": "منقضی"}
        for i in items:
            i["status_fa"] = fa[i["status"]]
            i["volume_gb"] = round(i["volume_bytes"] / GB, 3) if i["volume_bytes"] else "نامحدود"
            i["used_gb"] = round(i["used_bytes"] / GB, 3)
        cols = [{"key": k, "label": l} for k, l in (("username", "نام کاربری"), ("status_fa", "وضعیت"), ("volume_gb", "حجم (GB)"), ("used_gb", "مصرف (GB)"),
                                                  ("expires_at", "پایان اعتبار (UTC)"), ("last_seen_at", "آخرین اتصال"), ("created_at", "تاریخ ساخت"), ("note", "توضیحات"))]
        return csv_response("vpn-users.csv", cols, items)
    return {"items": items, "total": total, "page": page, "page_size": size}


def _get(db, user_id: int):
    row = db.execute("SELECT * FROM vpn_users WHERE id=? AND deleted_at IS NULL", (user_id,)).fetchone()
    if not row:
        raise HTTPException(404, "کاربر پیدا نشد")
    return row


@router.get("/users/{user_id}")
def get_user(user_id: int, admin: dict = Depends(current_admin)):
    with tx(False) as db:
        return _public(_get(db, user_id), now_iso(), _online_map())


@router.post("/users", status_code=201)
def create_user(data: UserCreate, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        server = db.execute(
            "SELECT id,status FROM vpn_servers WHERE id=?", (data.server_id,)
        ).fetchone()
        if not server or server["status"] != "active":
            raise HTTPException(400, "سرور انتخاب‌شده فعال نیست")

        cur = db.execute(
            "INSERT INTO vpn_users(username,note,volume_bytes,expires_at,created_by,created_at,updated_at,server_id) VALUES(?,?,?,?,?,?,?,?)",
            (data.username, data.note, int(data.volume_gb * GB),
             _expiry_from_now(data.duration_days), admin["username"],
             now, now, data.server_id))
        uid = cur.lastrowid
    try:
        _agent(agent_client.call_for, data.server_id,
               "POST", "/clients", {"name": data.username})
    except HTTPException:
        with tx() as db:  # undo: the VPN certificate was not created
            db.execute("DELETE FROM vpn_users WHERE id=?", (uid,))
        raise
    with tx() as db:
        audit(db, admin["username"], "vpn_user_created",
              f"{data.username} — حجم {data.volume_gb or 'نامحدود'} گیگ، مدت {data.duration_days or 'نامحدود'} روز", client_ip(request))
    return {"id": uid}


@router.put("/users/{user_id}")
def update_user(user_id: int, data: UserUpdate, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        row = _get(db, user_id)
        fields = data.model_dump(exclude_unset=True)
        vol = int(fields["volume_gb"] * GB) if fields.get("volume_gb") is not None else row["volume_bytes"]
        exp = row["expires_at"]
        if "expires_at" in fields:
            exp = (fields["expires_at"] + "T23:59:59+00:00") if fields["expires_at"] else None
        note = fields["note"].strip() if fields.get("note") is not None else row["note"]
        probe = {"expires_at": exp, "volume_bytes": vol, "used_bytes": row["used_bytes"]}
        block = worker.desired_block(probe, now)
        db.execute("UPDATE vpn_users SET note=?,volume_bytes=?,expires_at=?,blocked_reason=?,updated_at=? WHERE id=?", (note, vol, exp, block, now, user_id))
        audit(db, admin["username"], "vpn_user_updated", f"{row['username']}: " + "، ".join(fields) if fields else row["username"], client_ip(request))
    return {"ok": True}


@router.post("/users/{user_id}/renew")
def renew_user(user_id: int, data: Renew, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        row = _get(db, user_id)
        base = datetime.now(timezone.utc)
        if not data.reset_usage and row["expires_at"] and row["expires_at"] > now:
            base = datetime.fromisoformat(row["expires_at"])
        exp = (base + timedelta(days=data.duration_days)).isoformat(timespec="seconds") if data.duration_days else None
        used = 0 if data.reset_usage else row["used_bytes"]
        vol = int(data.volume_gb * GB)
        block = worker.desired_block({"expires_at": exp, "volume_bytes": vol, "used_bytes": used}, now)
        db.execute("UPDATE vpn_users SET volume_bytes=?,used_bytes=?,expires_at=?,blocked_reason=?,updated_at=? WHERE id=?", (vol, used, exp, block, now, user_id))
        audit(db, admin["username"], "vpn_user_renewed", f"{row['username']} — حجم {data.volume_gb or 'نامحدود'} گیگ، {data.duration_days or 'نامحدود'} روز", client_ip(request))
    worker.sync_once()  # apply the change on the host right away
    return {"ok": True}


@router.post("/users/{user_id}/toggle")
def toggle_user(user_id: int, data: Toggle, request: Request, admin: dict = Depends(current_admin)):
    with tx() as db:
        row = _get(db, user_id)
        db.execute("UPDATE vpn_users SET is_enabled=?, updated_at=? WHERE id=?", (int(data.enabled), now_iso(), user_id))
        audit(db, admin["username"], "vpn_user_enabled" if data.enabled else "vpn_user_disabled", row["username"], client_ip(request))
    worker.sync_once()
    return {"ok": True}


@router.post("/users/{user_id}/reset-usage")
def reset_usage(user_id: int, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        row = _get(db, user_id)
        block = worker.desired_block({"expires_at": row["expires_at"], "volume_bytes": row["volume_bytes"], "used_bytes": 0}, now)
        db.execute("UPDATE vpn_users SET used_bytes=0, blocked_reason=?, updated_at=? WHERE id=?", (block, now, user_id))
        audit(db, admin["username"], "vpn_usage_reset", row["username"], client_ip(request))
    worker.sync_once()
    return {"ok": True}


@router.post("/users/{user_id}/kick")
def kick_user(user_id: int, request: Request, admin: dict = Depends(current_admin)):
    with tx(False) as db:
        row = _get(db, user_id)
    res = _agent(agent_client.call_for, row["server_id"],
                 "POST", f"/clients/{row['username']}/kill")
    with tx() as db:
        audit(db, admin["username"], "vpn_user_kicked", row["username"], client_ip(request))
    return {"ok": True, "killed": bool(res.get("killed"))}


@router.get("/users/{user_id}/config")
def download_config(user_id: int, request: Request, admin: dict = Depends(current_admin)):
    with tx(False) as db:
        row = _get(db, user_id)
    text = _agent(agent_client.call_for, row["server_id"],
                  "GET", f"/clients/{row['username']}/ovpn", raw=True)
    with tx(False) as db:
        server = db.execute("SELECT public_host,public_port FROM vpn_servers WHERE id=?", (row["server_id"],)).fetchone()
    if server and server["public_host"]:  # users connect to the Iran end of the tunnel
        remote = f"remote {server['public_host']} {server['public_port']}"
        text = re.sub(r"(?m)^remote[ \t]+\S+[ \t]+\d+[^\r\n]*", lambda _: remote, text)
    with tx() as db:
        audit(db, admin["username"], "vpn_config_downloaded", row["username"], client_ip(request))
    return Response(content=text, media_type="application/x-openvpn-profile",
                    headers={"Content-Disposition": f'attachment; filename="{row["username"]}.ovpn"', "Cache-Control": "no-store"})


@router.delete("/users/{user_id}")
def delete_user(user_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx(False) as db:
        row = _get(db, user_id)
    _agent(agent_client.call_for, row["server_id"],
           "DELETE", f"/clients/{row['username']}")
    with tx() as db:
        db.execute("UPDATE vpn_users SET deleted_at=?, is_enabled=0, updated_at=? WHERE id=?", (now_iso(), now_iso(), user_id))
        audit(db, admin["username"], "vpn_user_deleted", row["username"] + " (گواهی باطل شد)", client_ip(request))
    return {"ok": True}


@router.get("/online")
def online(admin: dict = Depends(current_admin)):
    with tx(False) as db:
        servers = db.execute(
            "SELECT id,name FROM vpn_servers WHERE deleted_at IS NULL ORDER BY id"
        ).fetchall()
        users = db.execute("""
            SELECT u.*,s.name AS server_name
            FROM vpn_users u
            LEFT JOIN vpn_servers s ON s.id=u.server_id
            WHERE u.deleted_at IS NULL
        """).fetchall()

    user_map = {
        (int(u["server_id"]), u["username"].lower()): u
        for u in users
    }

    items = []
    agents = []

    for server in servers:
        sid = int(server["id"])
        state = worker.SERVER_STATES.get(sid, {
            "reachable": False,
            "management": False,
            "online": [],
            "updated": None,
            "error": "هنوز اطلاعاتی از Agent دریافت نشده است",
        })

        agents.append({
            "server_id": sid,
            "server_name": server["name"],
            "reachable": state.get("reachable", False),
            "management": state.get("management", False),
            "updated": state.get("updated"),
            "error": state.get("error", ""),
        })

        for c in state.get("online", []):
            username = c.get("name", "")
            u = user_map.get((sid, username.lower()))
            address = c.get("real_address") or ""

            items.append({
                "username": username,
                "server_id": sid,
                "server_name": server["name"],
                "id": u["id"] if u else None,
                "ip": address.rsplit(":", 1)[0],
                "virtual_address": c.get("virtual_address", ""),
                "connected_at": c.get("connected_at"),
                "session_rx": c.get("rx", 0),
                "session_tx": c.get("tx", 0),
                "used_bytes": u["used_bytes"] if u else None,
                "volume_bytes": u["volume_bytes"] if u else None,
            })

    return {"items": items, "agents": agents}


@router.get("/agent")
def agent_status(admin: dict = Depends(current_admin)):
    try:
        info = agent_client.call("GET", "/health", timeout=5)
    except agent_client.AgentError as exc:
        return {"reachable": False, "error": str(exc)}
    return {"reachable": True, "version": info.get("version"), "management": worker.STATE.get("management", False)}


@router.post("/servers/remote", status_code=201)
def create_remote_server(data: RemoteServerCreate, request: Request, admin: dict = Depends(require_admin)):
    with tx(False) as db:
        node = db.execute("SELECT id,name,ssh_username FROM backpack_nodes WHERE id=?", (data.node_id,)).fetchone()
        if not node:
            raise HTTPException(404, "نود SSH/BackPack پیدا نشد؛ ابتدا آن را در بخش نودها ثبت کنید")
        if node["ssh_username"] != "root":
            raise HTTPException(400, "برای نصب OpenVPN روی نود خارج، نود باید با کاربر root ثبت شده باشد")
        exists = db.execute("SELECT id FROM vpn_servers WHERE remote_node_id=?", (data.node_id,)).fetchone()
        if exists:
            raise HTTPException(409, "این نود قبلاً به‌عنوان سرور VPN ثبت شده است")
        name_used = db.execute("SELECT id FROM vpn_servers WHERE name=?", (data.name,)).fetchone()
        if name_used:
            raise HTTPException(409, "نام این سرور قبلاً ثبت شده است")
        existing_subnets = [r[0] for r in db.execute("SELECT subnet FROM vpn_servers").fetchall()]
        blocked_ports = [int(r[0]) for r in db.execute("SELECT port FROM vpn_servers").fetchall()]
        next_management_key = int(db.execute("SELECT COALESCE(MAX(management_port),7505)+1 FROM vpn_servers").fetchone()[0])
    import ipaddress
    used_networks = [ipaddress.ip_network(x, strict=True) for x in existing_subnets]
    selected_subnet = data.subnet
    requested_network = ipaddress.ip_network(selected_subnet, strict=True)
    if any(requested_network.overlaps(n) for n in used_networks):
        selected_subnet = ""
        for octet in range(9, 251):
            candidate = ipaddress.ip_network(f"10.{octet}.0.0/24")
            if all(not candidate.overlaps(n) for n in used_networks):
                selected_subnet = str(candidate)
                break
        if not selected_subnet:
            raise HTTPException(409, "زیرشبکه آزاد برای سرور جدید پیدا نشد")
    try:
        install_result = backpack_client.install_remote_vpn_sync(
            data.node_id, data.name, data.port, data.protocol, selected_subnet, blocked_ports
        )
        selected_port = int(install_result["port"])
        with tx(False) as db:
            port_collision = db.execute("SELECT 1 FROM vpn_servers WHERE port=?", (selected_port,)).fetchone()
        if port_collision:
            backpack_client.uninstall_remote_vpn_sync(data.node_id)
            raise HTTPException(409, f"پورت انتخاب‌شده خودکار ({selected_port}) هم‌زمان در پنل ثبت شده بود؛ نصب خارج بازگردانی شد.")
        install_log = install_result["log"]
    except backpack_client.BackpackError as exc:
        raise HTTPException(502, str(exc)) from exc
    now = now_iso()
    try:
        with tx() as db:
            cur = db.execute(
                """INSERT INTO vpn_servers
                (name,description,port,protocol,subnet,status,instance_name,config_dir,
                 management_port,agent_socket,token_file,created_at,updated_at,remote_node_id)
                VALUES(?,?,?,?,?,'active',?,?,?,?,?,?,?,?)""",
                (data.name, f"Remote VPN via SSH node {node['name']}", selected_port, data.protocol,
                 selected_subnet, f"remote-{data.node_id}", f"/remote/{data.node_id}",
                 next_management_key, f"/remote/{data.node_id}/agent.sock", f"/remote/{data.node_id}/token",
                 now, now, data.node_id))
            server_id = cur.lastrowid
            audit(db, admin["username"], "remote_vpn_server_created",
                  f"{data.name}; node={data.node_id}; port={selected_port}/{data.protocol}", client_ip(request))
    except Exception:
        try:
            backpack_client.uninstall_remote_vpn_sync(data.node_id)
        except backpack_client.BackpackError:
            pass
        raise
    try:
        agent_client.call_for(server_id, "GET", "/health", timeout=15)
    except agent_client.AgentError as exc:
        try:
            backpack_client.uninstall_remote_vpn_sync(data.node_id)
        except backpack_client.BackpackError as cleanup_exc:
            with tx() as db:
                db.execute("UPDATE vpn_servers SET status='failed',updated_at=? WHERE id=?", (now_iso(), server_id))
            raise HTTPException(502, "Agent پاسخ نداد و پاک‌سازی خودکار هم ناموفق بود؛ رکورد سرور برای بازیابی نگه داشته شد: " + str(cleanup_exc)) from cleanup_exc
        with tx() as db:
            db.execute("DELETE FROM vpn_servers WHERE id=?", (server_id,))
        raise HTTPException(502, "OpenVPN نصب شد اما Remote Agent پاسخ نداد؛ نصب خارج بازگردانی شد: " + str(exc)) from exc
    return {"ok": True, "server_id": server_id, "port": selected_port, "subnet": selected_subnet,
            "firewall_note": f"پورت {selected_port}/{data.protocol} را در فایروال پنل ارائه‌دهنده سرور خارج نیز باز کنید.",
            "install_log": install_log[-500:]}


@router.delete("/servers/{server_id}")
def delete_remote_server(server_id: int, request: Request, admin: dict = Depends(require_admin)):
    if int(server_id) == 1:
        raise HTTPException(400, "سرور اصلی پنل قابل حذف از این بخش نیست")
    with tx(False) as db:
        row = db.execute("SELECT * FROM vpn_servers WHERE id=?", (server_id,)).fetchone()
        if not row:
            raise HTTPException(404, "سرور پیدا نشد")
        if row["remote_node_id"] is None:
            raise HTTPException(400, "حذف این نوع سرور از راه دور پشتیبانی نمی‌شود")
        users = db.execute("SELECT COUNT(*) FROM vpn_users WHERE server_id=? AND deleted_at IS NULL", (server_id,)).fetchone()[0]
        if users:
            raise HTTPException(409, f"ابتدا {users} کاربر فعال/حذف‌نشده این سرور را حذف کنید")
    try:
        log = backpack_client.uninstall_remote_vpn_sync(int(row["remote_node_id"]))
    except backpack_client.BackpackError as exc:
        raise HTTPException(502, str(exc)) from exc
    with tx() as db:
        db.execute("UPDATE vpn_servers SET status='stopped',remote_node_id=NULL,public_host='',public_port=0,deleted_at=?,updated_at=? WHERE id=?",
                   (now_iso(), now_iso(), server_id))
        worker.SERVER_STATES.pop(int(server_id), None)
        audit(db, admin["username"], "remote_vpn_server_removed",
              f"{row['name']} node={row['remote_node_id']}", client_ip(request))
    return {"ok": True, "note": "فقط Open-X Remote VPN حذف شد؛ پکیج‌ها و سرویس‌های دیگر باقی ماندند.", "log": log[-300:]}


@router.get("/servers")
def list_servers(admin: dict = Depends(current_admin)):
    with tx(False) as db:
        rows = db.execute("""
            SELECT s.id, s.name, s.description, s.port, s.protocol,
                   s.subnet, s.status, s.created_at, s.remote_node_id, s.public_host, s.public_port,
                   (SELECT COUNT(*) FROM vpn_users u
                    WHERE u.server_id=s.id AND u.deleted_at IS NULL) AS users
            FROM vpn_servers s
            WHERE s.deleted_at IS NULL
            ORDER BY s.id
        """).fetchall()
    return {"items": [dict(row) for row in rows]}
