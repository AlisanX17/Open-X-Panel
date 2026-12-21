"""Multi-server background worker for Open X Panel."""
import asyncio
import logging
import threading
from datetime import datetime, timezone

from . import agent_client, config
from .db import audit, now_iso, tx

log = logging.getLogger("openx.worker")

# Compatibility state for the primary server.
STATE = {
    "reachable": False,
    "management": False,
    "online": [],
    "updated": None,
    "error": "",
}

# Latest state, keyed by vpn_servers.id.
SERVER_STATES = {}
_lock = threading.Lock()

STATUS_SQL = (
    "(CASE WHEN u.is_enabled=0 THEN 'disabled' "
    "WHEN u.blocked_reason<>'' THEN u.blocked_reason "
    "WHEN u.expires_at IS NOT NULL AND u.expires_at<=:now THEN 'expired' "
    "WHEN u.volume_bytes>0 AND u.used_bytes>=u.volume_bytes THEN 'volume' "
    "ELSE 'active' END)"
)


def desired_block(row, now: str) -> str:
    if row["expires_at"] and row["expires_at"] <= now:
        return "expired"
    if row["volume_bytes"] > 0 and row["used_bytes"] >= row["volume_bytes"]:
        return "volume"
    return ""


def _set_server_state(server_id, state):
    SERVER_STATES[int(server_id)] = state
    if int(server_id) == 1:
        STATE.update(state)


def sync_once() -> dict:
    """One full multi-server synchronization cycle."""
    with _lock:
        return _sync()


def _sync() -> dict:
    result = {"usage": False, "pushed": 0, "servers": 0}
    now = now_iso()

    with tx(False) as db:
        servers = db.execute(
            "SELECT id,status FROM vpn_servers WHERE deleted_at IS NULL ORDER BY id"
        ).fetchall()

    active_servers = [
        dict(server) for server in servers
        if server["status"] == "active"
    ]
    result["servers"] = len(active_servers)

    # Pull usage and online state independently for every active server.
    for server in active_servers:
        server_id = int(server["id"])

        try:
            snap = agent_client.call_for(
                server_id, "GET", "/status", timeout=15
            )
            state = {
                "reachable": True,
                "management": bool(snap.get("management")),
                "online": snap.get("online", []),
                "updated": now,
                "error": "",
            }
            _set_server_state(server_id, state)
        except agent_client.AgentError as exc:
            _set_server_state(server_id, {
                "reachable": False,
                "management": False,
                "online": [],
                "updated": now,
                "error": str(exc),
            })
            log.warning(
                "Agent unavailable for VPN server %s: %s",
                server_id, exc
            )
            continue

        if not snap.get("management"):
            continue

        result["usage"] = True
        totals = snap.get("totals", {})
        online = {
            c["name"].lower(): c
            for c in snap.get("online", [])
            if c.get("name")
        }
        today = datetime.now(timezone.utc).date().isoformat()
        added_total = 0

        with tx() as db:
            users = db.execute(
                """SELECT id,username,used_bytes,agent_total_bytes
                   FROM vpn_users
                   WHERE server_id=? AND deleted_at IS NULL""",
                (server_id,)
            ).fetchall()

            for user in users:
                total_info = totals.get(user["username"])
                if total_info is not None:
                    total = (
                        int(total_info.get("rx", 0))
                        + int(total_info.get("tx", 0))
                    )
                    previous = int(user["agent_total_bytes"] or 0)
                    delta = total - previous if total >= previous else total

                    if delta or total != previous:
                        db.execute(
                            """UPDATE vpn_users
                               SET used_bytes=used_bytes+?,
                                   agent_total_bytes=?
                               WHERE id=? AND server_id=?""",
                            (delta, total, user["id"], server_id)
                        )
                        added_total += delta

                connection = online.get(user["username"].lower())
                if connection:
                    ip = (
                        connection.get("real_address") or ""
                    ).rsplit(":", 1)[0][:64]
                    db.execute(
                        """UPDATE vpn_users
                           SET last_seen_at=?,last_ip=?
                           WHERE id=? AND server_id=?""",
                        (now, ip, user["id"], server_id)
                    )

            if added_total:
                db.execute(
                    """INSERT INTO vpn_traffic_by_server(server_id,day,bytes)
                       VALUES(?,?,?)
                       ON CONFLICT(server_id,day)
                       DO UPDATE SET bytes=bytes+excluded.bytes""",
                    (server_id, today, added_total)
                )
                # Keep the existing aggregate traffic chart working.
                db.execute(
                    """INSERT INTO vpn_traffic_daily(day,bytes)
                       VALUES(?,?)
                       ON CONFLICT(day)
                       DO UPDATE SET bytes=bytes+excluded.bytes""",
                    (today, added_total)
                )

    # Calculate expiry/volume blocks for users on every server.
    with tx() as db:
        users = db.execute(
            """SELECT * FROM vpn_users
               WHERE deleted_at IS NULL
                 AND is_enabled=1
                 AND blocked_reason=''"""
        ).fetchall()

        for user in users:
            reason = desired_block(user, now)
            if reason:
                db.execute(
                    """UPDATE vpn_users
                       SET blocked_reason=?,updated_at=?
                       WHERE id=?""",
                    (reason, now, user["id"])
                )
                audit(
                    db, None, "vpn_auto_blocked",
                    f"{user['username']}: " + (
                        "اتمام حجم" if reason == "volume"
                        else "اتمام مدت اعتبار"
                    )
                )

        pending = db.execute(
            """SELECT u.id,u.username,u.server_id,
                      (u.is_enabled=0 OR u.blocked_reason<>'') AS want_off
               FROM vpn_users u
               JOIN vpn_servers s ON s.id=u.server_id
               WHERE u.deleted_at IS NULL
                 AND s.status='active'
                 AND u.agent_disabled <>
                     (u.is_enabled=0 OR u.blocked_reason<>'')"""
        ).fetchall()

    # Enforce each user's state through the Agent of their own server.
    for user in pending:
        server_id = int(user["server_id"])
        try:
            agent_client.call_for(
                server_id,
                "POST",
                f"/clients/{user['username']}/"
                f"{'disable' if user['want_off'] else 'enable'}",
                timeout=15,
            )
        except agent_client.AgentError as exc:
            log.warning(
                "Agent push failed for user %s on server %s: %s",
                user["id"], server_id, exc
            )
            continue

        with tx() as db:
            db.execute(
                """UPDATE vpn_users SET agent_disabled=?
                   WHERE id=? AND server_id=?""",
                (int(user["want_off"]), user["id"], server_id)
            )
        result["pushed"] += 1

    return result


async def loop():
    while True:
        try:
            await asyncio.to_thread(sync_once)
        except Exception:
            log.exception("Worker cycle failed")
        await asyncio.sleep(config.WORKER_SECONDS)
