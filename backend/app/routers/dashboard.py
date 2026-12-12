import time
from datetime import datetime, timedelta, timezone

import psutil
from fastapi import APIRouter, Depends

from .. import config, worker
from ..db import now_iso, tx
from ..security import current_admin

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(admin: dict = Depends(current_admin)):
    now = now_iso()
    today = datetime.now(timezone.utc).date()
    soon = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(timespec="seconds")
    with tx(False) as db:
        by_status = {r["st"]: r["n"] for r in db.execute(
            f"SELECT {worker.STATUS_SQL} AS st, COUNT(*) AS n FROM vpn_users u WHERE u.deleted_at IS NULL GROUP BY st", {"now": now})}
        expiring = db.execute(
            "SELECT COUNT(*) FROM vpn_users WHERE deleted_at IS NULL AND is_enabled=1 AND expires_at>? AND expires_at<=?", (now, soon)).fetchone()[0]
        used_total = db.execute("SELECT COALESCE(SUM(used_bytes),0) FROM vpn_users WHERE deleted_at IS NULL").fetchone()[0]
        start = (today - timedelta(days=29)).isoformat()
        tmap = {r["day"]: r["bytes"] for r in db.execute("SELECT day,bytes FROM vpn_traffic_daily WHERE day>=?", (start,))}
        daily = [{"label": (today - timedelta(days=29 - i)).isoformat()} for i in range(30)]
        for row in daily:
            row["value"] = tmap.get(row["label"], 0)
        if admin["role"] == "admin":
            recent = db.execute("SELECT created_at,username,action,detail FROM activity ORDER BY id DESC LIMIT 8").fetchall()
        else:
            recent = db.execute("SELECT created_at,username,action,detail FROM activity WHERE username=? COLLATE NOCASE ORDER BY id DESC LIMIT 8", (admin["username"],)).fetchall()

    vm = psutil.virtual_memory()
    try:
        disk = psutil.disk_usage(str(config.DATA_DIR))
    except OSError:
        disk = psutil.disk_usage("/")
    server = {
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "memory_percent": vm.percent, "memory_used_gb": round(vm.used / 1024**3, 2), "memory_total_gb": round(vm.total / 1024**3, 2),
        "disk_percent": disk.percent, "disk_used_gb": round(disk.used / 1024**3, 2), "disk_total_gb": round(disk.total / 1024**3, 2),
        "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
    }
    return {
        "users": {"total": sum(by_status.values()), "active": by_status.get("active", 0), "disabled": by_status.get("disabled", 0),
                  "volume": by_status.get("volume", 0), "expired": by_status.get("expired", 0), "expiring_soon": expiring,
                  "online": len(worker.STATE.get("online", []))},
        "traffic": {"used_total": used_total, "today": daily[-1]["value"], "last30": sum(d["value"] for d in daily)},
        "daily": daily,
        "agent": {k: worker.STATE[k] for k in ("reachable", "management", "updated", "error")},
        "server": server,
        "recent_activity": [dict(r) for r in recent],
    }
