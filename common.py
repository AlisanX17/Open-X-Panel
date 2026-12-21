import csv
import io
import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import Query
from fastapi.responses import Response

from .db import get_settings

ORDER_STATUS_FA = {"active": "فعال", "inactive": "غیرفعال", "expired": "منقضی‌شده"}
PAYMENT_STATUS_FA = {"success": "موفق", "failed": "ناموفق", "pending": "در انتظار"}

# Status as the user sees it: an "active" order past its end date counts as expired.
EFFECTIVE_STATUS = "(CASE WHEN o.status='active' AND o.end_date < :today THEN 'expired' ELSE o.status END)"


def today_in_panel_tz(db) -> date:
    tz_name = get_settings(db).get("timezone", "UTC")
    try:
        return datetime.now(ZoneInfo(tz_name)).date()
    except Exception:
        return datetime.now(ZoneInfo("UTC")).date()


def like_pattern(q: str) -> str:
    q = q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q}%"


def page_params(page: int = Query(1, ge=1, le=100000), page_size: int = Query(20, ge=1, le=100)):
    return page, page_size


def paged(db, select: str, frm: str, where: str, params: dict, order: str, page: int, size: int) -> dict:
    """`select`, `frm`, `where` and `order` are fixed strings from our own code, never user input."""
    total = db.execute(f"SELECT COUNT(*) FROM {frm} {where}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT {select} FROM {frm} {where} ORDER BY {order} LIMIT :_limit OFFSET :_offset",
        {**params, "_limit": size, "_offset": (page - 1) * size},
    ).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "page": page, "page_size": size}


def _csv_safe(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value  # neutralise spreadsheet formula injection
    return value


def csv_response(filename: str, columns: list[dict], rows: list[dict]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([c["label"] for c in columns])
    for r in rows:
        writer.writerow([_csv_safe(r.get(c["key"], "")) for c in columns])
    return Response(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


UNIQUE_MESSAGES = {
    "customers.identifier": "این شناسه قبلاً برای مشتری دیگری ثبت شده است",
    "plans.name": "پلنی با این نام وجود دارد",
    "payments.tx_id": "این شناسه تراکنش قبلاً ثبت شده است",
    "vpn_users.username": "این نام کاربری VPN قبلاً استفاده شده است (نام حذف‌شده‌ها هم دوباره قابل استفاده نیست)",
    "admins.username": "این نام کاربری قبلاً استفاده شده است",
}


def integrity_message(exc: sqlite3.IntegrityError) -> str:
    text = str(exc)
    for key, msg in UNIQUE_MESSAGES.items():
        if key in text:
            return msg
    if "FOREIGN KEY" in text:
        return "این مورد به رکوردهای دیگر وابسته است یا رکورد مرتبط وجود ندارد"
    return "تعارض در داده‌ها"
