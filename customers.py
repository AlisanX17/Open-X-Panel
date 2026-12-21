from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from ..common import EFFECTIVE_STATUS, like_pattern, page_params, paged, today_in_panel_tz
from ..db import audit, now_iso, tx
from ..security import client_ip, current_admin, require_admin

router = APIRouter(prefix="/customers", tags=["customers"])


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    identifier: str | None = Field(default=None, max_length=64)
    phone: str = Field(default="", max_length=32)
    email: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=2000)
    is_active: bool = True

    @field_validator("name", "phone", "email", "notes", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("identifier", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        v = v.strip() if isinstance(v, str) else v
        return v or None

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if v and ("@" not in v or " " in v):
            raise ValueError("ایمیل نامعتبر است")
        return v


@router.get("")
def list_customers(q: str = "", active: int | None = Query(None, ge=0, le=1), pp=Depends(page_params),
                   admin: dict = Depends(current_admin)):
    where, params = "WHERE 1=1", {}
    if q.strip():
        where += " AND (c.name LIKE :q ESCAPE '\\' OR c.identifier LIKE :q ESCAPE '\\' OR c.phone LIKE :q ESCAPE '\\' OR c.email LIKE :q ESCAPE '\\' OR CAST(c.id AS TEXT)=:exact)"
        params.update(q=like_pattern(q), exact=q.strip())
    if active is not None:
        where += " AND c.is_active=:active"
        params["active"] = active
    select = """c.*, (SELECT COUNT(*) FROM orders WHERE customer_id=c.id) AS orders_count,
        COALESCE((SELECT SUM(amount) FROM payments WHERE customer_id=c.id AND status='success'),0) AS total_paid"""
    with tx(False) as db:
        return paged(db, select, "customers c", where, params, "c.id DESC", *pp)


@router.post("", status_code=201)
def create_customer(data: CustomerIn, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        cur = db.execute(
            "INSERT INTO customers(name,identifier,phone,email,notes,is_active,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (data.name, data.identifier, data.phone, data.email, data.notes, int(data.is_active), now, now))
        audit(db, admin["username"], "customer_created", f"مشتری #{cur.lastrowid}: {data.name}", client_ip(request))
    return {"id": cur.lastrowid}


@router.get("/{customer_id}")
def get_customer(customer_id: int, admin: dict = Depends(current_admin)):
    with tx(False) as db:
        c = db.execute("SELECT * FROM customers WHERE id=?", (customer_id,)).fetchone()
        if not c:
            raise HTTPException(404, "مشتری یافت نشد")
        today = today_in_panel_tz(db).isoformat()
        orders = db.execute(
            f"""SELECT o.*, {EFFECTIVE_STATUS} AS effective_status,
                COALESCE((SELECT SUM(amount) FROM payments WHERE order_id=o.id AND status='success'),0) AS paid_amount
                FROM orders o WHERE o.customer_id=:id ORDER BY o.id DESC""", {"id": customer_id, "today": today}).fetchall()
        payments = db.execute("SELECT * FROM payments WHERE customer_id=? ORDER BY paid_at DESC, id DESC", (customer_id,)).fetchall()
    paid = sum(p["amount"] for p in payments if p["status"] == "success")
    return {"customer": dict(c), "orders": [dict(o) for o in orders], "payments": [dict(p) for p in payments],
            "totals": {"orders": len(orders), "paid": paid, "ordered_value": sum(o["price"] for o in orders)}}


@router.put("/{customer_id}")
def update_customer(customer_id: int, data: CustomerIn, request: Request, admin: dict = Depends(current_admin)):
    with tx() as db:
        cur = db.execute(
            "UPDATE customers SET name=?,identifier=?,phone=?,email=?,notes=?,is_active=?,updated_at=? WHERE id=?",
            (data.name, data.identifier, data.phone, data.email, data.notes, int(data.is_active), now_iso(), customer_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "مشتری یافت نشد")
        audit(db, admin["username"], "customer_updated", f"مشتری #{customer_id}: {data.name}", client_ip(request))
    return {"ok": True}


@router.delete("/{customer_id}")
def delete_customer(customer_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT name FROM customers WHERE id=?", (customer_id,)).fetchone()
        if not row:
            raise HTTPException(404, "مشتری یافت نشد")
        used = db.execute("SELECT (SELECT COUNT(*) FROM orders WHERE customer_id=?)+(SELECT COUNT(*) FROM payments WHERE customer_id=?)",
                          (customer_id, customer_id)).fetchone()[0]
        if used:
            raise HTTPException(409, "این مشتری سفارش یا پرداخت دارد و قابل حذف نیست؛ به‌جای آن غیرفعالش کنید")
        db.execute("DELETE FROM customers WHERE id=?", (customer_id,))
        audit(db, admin["username"], "customer_deleted", f"مشتری #{customer_id}: {row['name']}", client_ip(request))
    return {"ok": True}
