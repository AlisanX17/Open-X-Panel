from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from ..common import PAYMENT_STATUS_FA, like_pattern, page_params, paged, today_in_panel_tz
from ..db import audit, now_iso, tx
from ..security import client_ip, current_admin, require_admin

router = APIRouter(prefix="/payments", tags=["payments"])

PAY_SELECT = "p.*, c.name AS customer_name, o.service_name AS order_service"
PAY_FROM = "payments p JOIN customers c ON c.id=p.customer_id LEFT JOIN orders o ON o.id=p.order_id"


class PaymentIn(BaseModel):
    customer_id: int
    order_id: int | None = None
    amount: int = Field(gt=0, le=10**12)
    tx_id: str | None = Field(default=None, max_length=100)
    method: str = Field(min_length=1, max_length=40)
    status: Literal["success", "failed", "pending"] = "success"
    paid_at: date | None = None
    notes: str = Field(default="", max_length=1000)

    @field_validator("method", "notes", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("tx_id", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        v = v.strip() if isinstance(v, str) else v
        return v or None


def _check_links(db, data: PaymentIn) -> None:
    if not db.execute("SELECT 1 FROM customers WHERE id=?", (data.customer_id,)).fetchone():
        raise HTTPException(422, "مشتری انتخاب‌شده وجود ندارد")
    if data.order_id is not None:
        o = db.execute("SELECT customer_id FROM orders WHERE id=?", (data.order_id,)).fetchone()
        if not o:
            raise HTTPException(422, "سفارش انتخاب‌شده وجود ندارد")
        if o["customer_id"] != data.customer_id:
            raise HTTPException(422, "این سفارش متعلق به مشتری انتخاب‌شده نیست")


def payment_filters(q="", status=None, method=None, customer_id=None, order_id=None, date_from=None, date_to=None):
    where, params = "WHERE 1=1", {}
    if q.strip():
        where += " AND (p.tx_id LIKE :q ESCAPE '\\' OR c.name LIKE :q ESCAPE '\\' OR p.method LIKE :q ESCAPE '\\' OR CAST(p.id AS TEXT)=:exact)"
        params.update(q=like_pattern(q), exact=q.strip())
    for col, val in (("status", status), ("method", method), ("customer_id", customer_id), ("order_id", order_id)):
        if val:
            where += f" AND p.{col}=:{col}"
            params[col] = val
    if date_from:
        where += " AND p.paid_at >= :date_from"
        params["date_from"] = date_from.isoformat()
    if date_to:
        where += " AND p.paid_at <= :date_to"
        params["date_to"] = date_to.isoformat()
    return where, params


@router.get("")
def list_payments(q: str = "", status: Literal["success", "failed", "pending"] | None = None, method: str | None = None,
                  customer_id: int | None = None, order_id: int | None = None, date_from: date | None = None,
                  date_to: date | None = None, pp=Depends(page_params), admin: dict = Depends(current_admin)):
    where, params = payment_filters(q, status, method, customer_id, order_id, date_from, date_to)
    with tx(False) as db:
        result = paged(db, PAY_SELECT, PAY_FROM, where, params, "p.paid_at DESC, p.id DESC", *pp)
        s = db.execute(f"""SELECT COALESCE(SUM(CASE WHEN p.status='success' THEN p.amount END),0) AS success_total,
            COUNT(CASE WHEN p.status='success' THEN 1 END) AS success_count,
            COUNT(CASE WHEN p.status='failed' THEN 1 END) AS failed_count,
            COUNT(CASE WHEN p.status='pending' THEN 1 END) AS pending_count FROM {PAY_FROM} {where}""", params).fetchone()
    result["summary"] = dict(s)
    return result


@router.post("", status_code=201)
def create_payment(data: PaymentIn, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        _check_links(db, data)
        paid_at = (data.paid_at or today_in_panel_tz(db)).isoformat()
        cur = db.execute(
            """INSERT INTO payments(customer_id,order_id,amount,tx_id,method,status,paid_at,notes,created_by,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (data.customer_id, data.order_id, data.amount, data.tx_id, data.method, data.status, paid_at, data.notes, admin["username"], now, now))
        audit(db, admin["username"], "payment_created", f"پرداخت #{cur.lastrowid}: {data.amount} ({PAYMENT_STATUS_FA[data.status]})", client_ip(request))
    return {"id": cur.lastrowid}


@router.put("/{payment_id}")
def update_payment(payment_id: int, data: PaymentIn, request: Request, admin: dict = Depends(current_admin)):
    with tx() as db:
        old = db.execute("SELECT paid_at FROM payments WHERE id=?", (payment_id,)).fetchone()
        if not old:
            raise HTTPException(404, "پرداخت یافت نشد")
        _check_links(db, data)
        db.execute(
            """UPDATE payments SET customer_id=?,order_id=?,amount=?,tx_id=?,method=?,status=?,paid_at=?,notes=?,updated_at=? WHERE id=?""",
            (data.customer_id, data.order_id, data.amount, data.tx_id, data.method, data.status,
             (data.paid_at.isoformat() if data.paid_at else old["paid_at"]), data.notes, now_iso(), payment_id))
        audit(db, admin["username"], "payment_updated", f"پرداخت #{payment_id}: {data.amount} ({PAYMENT_STATUS_FA[data.status]})", client_ip(request))
    return {"ok": True}


@router.delete("/{payment_id}")
def delete_payment(payment_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT amount FROM payments WHERE id=?", (payment_id,)).fetchone()
        if not row:
            raise HTTPException(404, "پرداخت یافت نشد")
        db.execute("DELETE FROM payments WHERE id=?", (payment_id,))
        audit(db, admin["username"], "payment_deleted", f"پرداخت #{payment_id}: {row['amount']}", client_ip(request))
    return {"ok": True}
