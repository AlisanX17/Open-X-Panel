import json
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from ..common import EFFECTIVE_STATUS, like_pattern, page_params, paged, today_in_panel_tz
from ..db import audit, now_iso, tx
from ..security import client_ip, current_admin, require_admin

router = APIRouter(prefix="/orders", tags=["orders"])

TRACKED = ("customer_id", "plan_id", "service_name", "volume_gb", "duration_days", "start_date", "end_date", "price", "status", "notes")

ORDER_SELECT = f"""o.*, c.name AS customer_name, p.name AS plan_name, {EFFECTIVE_STATUS} AS effective_status,
    COALESCE((SELECT SUM(amount) FROM payments WHERE order_id=o.id AND status='success'),0) AS paid_amount,
    CAST(julianday(o.end_date) - julianday(:today) AS INTEGER) AS days_left"""
ORDER_FROM = "orders o JOIN customers c ON c.id=o.customer_id LEFT JOIN plans p ON p.id=o.plan_id"


class OrderIn(BaseModel):
    customer_id: int
    plan_id: int | None = None
    service_name: str = Field(min_length=1, max_length=120)
    volume_gb: float | None = Field(default=None, ge=0, le=1_000_000)
    duration_days: int | None = Field(default=None, gt=0, le=3650)
    start_date: date | None = None
    end_date: date | None = None
    price: int | None = Field(default=None, ge=0, le=10**12)
    status: Literal["active", "inactive", "expired"] = "active"
    notes: str = Field(default="", max_length=2000)

    @field_validator("service_name", "notes", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


def resolve(db, data: OrderIn, today: date) -> dict:
    """Fill gaps from the chosen plan and derive the missing date/duration."""
    if not db.execute("SELECT 1 FROM customers WHERE id=?", (data.customer_id,)).fetchone():
        raise HTTPException(422, "مشتری انتخاب‌شده وجود ندارد")
    plan = None
    if data.plan_id is not None:
        plan = db.execute("SELECT * FROM plans WHERE id=?", (data.plan_id,)).fetchone()
        if not plan:
            raise HTTPException(422, "پلن انتخاب‌شده وجود ندارد")
    volume = data.volume_gb if data.volume_gb is not None else (plan["volume_gb"] if plan else None)
    price = data.price if data.price is not None else (plan["price"] if plan else None)
    duration = data.duration_days if data.duration_days is not None else (plan["duration_days"] if plan else None)
    if volume is None or price is None:
        raise HTTPException(422, "حجم و قیمت را وارد کنید یا یک پلن انتخاب کنید")
    start = data.start_date or today
    if data.end_date is not None:
        end = data.end_date
        if end < start:
            raise HTTPException(422, "تاریخ پایان نباید قبل از تاریخ شروع باشد")
        duration = duration or max(1, (end - start).days)
    else:
        if duration is None:
            raise HTTPException(422, "مدت اعتبار یا تاریخ پایان را وارد کنید")
        end = start + timedelta(days=duration)
    return {"customer_id": data.customer_id, "plan_id": data.plan_id, "service_name": data.service_name,
            "volume_gb": volume, "duration_days": duration, "start_date": start.isoformat(),
            "end_date": end.isoformat(), "price": price, "status": data.status, "notes": data.notes}


@router.get("")
def list_orders(q: str = "", status: Literal["active", "inactive", "expired"] | None = None,
                customer_id: int | None = None, plan_id: int | None = None,
                expiring_in: int | None = Query(None, ge=0, le=365), pp=Depends(page_params),
                admin: dict = Depends(current_admin)):
    with tx(False) as db:
        today = today_in_panel_tz(db)
        where, params = "WHERE 1=1", {"today": today.isoformat()}
        if q.strip():
            where += " AND (o.service_name LIKE :q ESCAPE '\\' OR c.name LIKE :q ESCAPE '\\' OR CAST(o.id AS TEXT)=:exact)"
            params.update(q=like_pattern(q), exact=q.strip())
        if status:
            where += f" AND {EFFECTIVE_STATUS}=:status"
            params["status"] = status
        if customer_id:
            where += " AND o.customer_id=:customer_id"
            params["customer_id"] = customer_id
        if plan_id:
            where += " AND o.plan_id=:plan_id"
            params["plan_id"] = plan_id
        if expiring_in is not None:
            where += " AND o.status='active' AND o.end_date >= :today AND o.end_date <= :limit_date"
            params["limit_date"] = (today + timedelta(days=expiring_in)).isoformat()
        return paged(db, ORDER_SELECT, ORDER_FROM, where, params, "o.id DESC", *pp)


@router.post("", status_code=201)
def create_order(data: OrderIn, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        v = resolve(db, data, today_in_panel_tz(db))
        cur = db.execute(
            """INSERT INTO orders(customer_id,plan_id,service_name,volume_gb,duration_days,start_date,end_date,price,status,notes,created_by,created_at,updated_at)
               VALUES(:customer_id,:plan_id,:service_name,:volume_gb,:duration_days,:start_date,:end_date,:price,:status,:notes,:by,:now,:now)""",
            {**v, "by": admin["username"], "now": now})
        oid = cur.lastrowid
        db.execute("INSERT INTO order_history(order_id,admin_username,action,changes,created_at) VALUES(?,?,?,?,?)",
                   (oid, admin["username"], "created", json.dumps(v, ensure_ascii=False), now))
        audit(db, admin["username"], "order_created", f"سفارش #{oid}: {v['service_name']}", client_ip(request))
    return {"id": oid}


@router.get("/{order_id}")
def get_order(order_id: int, admin: dict = Depends(current_admin)):
    with tx(False) as db:
        today = today_in_panel_tz(db).isoformat()
        o = db.execute(f"SELECT {ORDER_SELECT} FROM {ORDER_FROM} WHERE o.id=:id", {"id": order_id, "today": today}).fetchone()
        if not o:
            raise HTTPException(404, "سفارش یافت نشد")
        history = db.execute("SELECT * FROM order_history WHERE order_id=? ORDER BY id DESC", (order_id,)).fetchall()
        payments = db.execute("SELECT * FROM payments WHERE order_id=? ORDER BY paid_at DESC, id DESC", (order_id,)).fetchall()
    order = dict(o)
    order["remaining"] = max(0, order["price"] - order["paid_amount"])
    return {"order": order, "history": [{**dict(h), "changes": json.loads(h["changes"] or "{}")} for h in history],
            "payments": [dict(p) for p in payments]}


@router.put("/{order_id}")
def update_order(order_id: int, data: OrderIn, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        old = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not old:
            raise HTTPException(404, "سفارش یافت نشد")
        v = resolve(db, data, today_in_panel_tz(db))
        diff = {k: [old[k], v[k]] for k in TRACKED if old[k] != v[k]}
        db.execute(
            """UPDATE orders SET customer_id=:customer_id,plan_id=:plan_id,service_name=:service_name,volume_gb=:volume_gb,
               duration_days=:duration_days,start_date=:start_date,end_date=:end_date,price=:price,status=:status,notes=:notes,updated_at=:now WHERE id=:id""",
            {**v, "now": now, "id": order_id})
        if diff:
            action = "status_changed" if set(diff) == {"status"} else "updated"
            db.execute("INSERT INTO order_history(order_id,admin_username,action,changes,created_at) VALUES(?,?,?,?,?)",
                       (order_id, admin["username"], action, json.dumps(diff, ensure_ascii=False), now))
            audit(db, admin["username"], "order_updated", f"سفارش #{order_id}: تغییر {len(diff)} فیلد", client_ip(request))
    return {"ok": True, "changed": list(diff)}


@router.delete("/{order_id}")
def delete_order(order_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT service_name FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, "سفارش یافت نشد")
        if db.execute("SELECT COUNT(*) FROM payments WHERE order_id=?", (order_id,)).fetchone()[0]:
            raise HTTPException(409, "این سفارش پرداخت ثبت‌شده دارد و قابل حذف نیست؛ وضعیت آن را غیرفعال کنید")
        db.execute("DELETE FROM orders WHERE id=?", (order_id,))
        audit(db, admin["username"], "order_deleted", f"سفارش #{order_id}: {row['service_name']}", client_ip(request))
    return {"ok": True}
