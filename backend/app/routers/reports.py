from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from ..common import EFFECTIVE_STATUS, ORDER_STATUS_FA, PAYMENT_STATUS_FA, csv_response, today_in_panel_tz
from ..db import tx
from ..security import current_admin

router = APIRouter(prefix="/reports", tags=["reports"])

JSON_ROW_LIMIT = 2000
CSV_ROW_LIMIT = 100_000


def month_start(value: date, months_back: int = 0) -> date:
    total = value.year * 12 + value.month - 1 - months_back
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)

TITLES = {
    "sales_daily": "گزارش فروش روزانه", "sales_monthly": "گزارش فروش ماهانه", "customers": "گزارش مشتریان",
    "orders": "گزارش سفارش‌ها", "payments": "گزارش پرداخت‌ها", "expired": "گزارش سفارش‌های منقضی‌شده",
}


def col(key, label):
    return {"key": key, "label": label}


def _sales(db, kind, d_from, d_to):
    if kind == "sales_daily":
        grp, fmt = "paid_at", "day"
    else:
        grp, fmt = "substr(paid_at,1,7)", "month"
    found = {r["k"]: r for r in db.execute(
        f"""SELECT {grp} AS k, COUNT(CASE WHEN status='success' THEN 1 END) AS ok_n, COALESCE(SUM(CASE WHEN status='success' THEN amount END),0) AS ok_sum,
            COUNT(CASE WHEN status='failed' THEN 1 END) AS fail_n FROM payments WHERE paid_at>=? AND paid_at<=? GROUP BY k""",
        (d_from.isoformat(), d_to.isoformat()))}
    keys = []
    if fmt == "day":
        d = d_from
        while d <= d_to:
            keys.append(d.isoformat())
            d += timedelta(days=1)
    else:
        m = month_start(d_from)
        while m <= d_to:
            keys.append(m.isoformat()[:7])
            m = date(m.year + (m.month == 12), (m.month % 12) + 1, 1)
    rows = [{"period": k, "success_count": found.get(k, {"ok_n": 0})["ok_n"], "success_total": found.get(k, {"ok_sum": 0})["ok_sum"],
             "failed_count": found.get(k, {"fail_n": 0})["fail_n"]} for k in keys]
    cols = [col("period", "روز" if fmt == "day" else "ماه"), col("success_count", "پرداخت موفق"),
            col("success_total", "مجموع فروش"), col("failed_count", "پرداخت ناموفق")]
    return cols, rows, {"total_sales": sum(r["success_total"] for r in rows), "success_count": sum(r["success_count"] for r in rows)}


def _orders_like(db, today, kind, d_from, d_to, status):
    where, params = "WHERE 1=1", {"today": today.isoformat()}
    date_col = "o.end_date" if kind == "expired" else "o.start_date"
    if kind == "expired":
        where += f" AND {EFFECTIVE_STATUS}='expired'"
    elif status:
        where += f" AND {EFFECTIVE_STATUS}=:status"
        params["status"] = status
    if d_from:
        where += f" AND {date_col}>=:d_from"
        params["d_from"] = d_from.isoformat()
    if d_to:
        where += f" AND {date_col}<=:d_to"
        params["d_to"] = d_to.isoformat()
    rs = db.execute(
        f"""SELECT o.id, c.name AS customer, o.service_name, COALESCE(p.name,'') AS plan, o.volume_gb, o.duration_days,
            o.start_date, o.end_date, o.price, {EFFECTIVE_STATUS} AS st,
            COALESCE((SELECT SUM(amount) FROM payments WHERE order_id=o.id AND status='success'),0) AS paid
            FROM orders o JOIN customers c ON c.id=o.customer_id LEFT JOIN plans p ON p.id=o.plan_id {where}
            ORDER BY {date_col} DESC, o.id DESC LIMIT {CSV_ROW_LIMIT}""", params).fetchall()
    rows = [{"id": r["id"], "customer": r["customer"], "service_name": r["service_name"], "plan": r["plan"],
             "volume_gb": r["volume_gb"], "duration_days": r["duration_days"], "start_date": r["start_date"],
             "end_date": r["end_date"], "price": r["price"], "paid": r["paid"], "remaining": max(0, r["price"] - r["paid"]),
             "status": ORDER_STATUS_FA[r["st"]]} for r in rs]
    cols = [col("id", "شماره سفارش"), col("customer", "مشتری"), col("service_name", "سرویس"), col("plan", "پلن"),
            col("volume_gb", "حجم (GB)"), col("duration_days", "مدت (روز)"), col("start_date", "تاریخ شروع"),
            col("end_date", "تاریخ پایان"), col("price", "قیمت"), col("paid", "پرداخت‌شده"), col("remaining", "مانده"), col("status", "وضعیت")]
    return cols, rows, {"count": len(rows), "price_total": sum(r["price"] for r in rows), "paid_total": sum(r["paid"] for r in rows)}


def _customers(db, d_from, d_to):
    where, params = "WHERE 1=1", {}
    if d_from:
        where += " AND substr(c.created_at,1,10)>=:d_from"
        params["d_from"] = d_from.isoformat()
    if d_to:
        where += " AND substr(c.created_at,1,10)<=:d_to"
        params["d_to"] = d_to.isoformat()
    rs = db.execute(
        f"""SELECT c.id,c.name,COALESCE(c.identifier,'') AS identifier,c.phone,c.email,c.is_active,substr(c.created_at,1,10) AS registered,
            (SELECT COUNT(*) FROM orders WHERE customer_id=c.id) AS orders_count,
            COALESCE((SELECT SUM(amount) FROM payments WHERE customer_id=c.id AND status='success'),0) AS total_paid
            FROM customers c {where} ORDER BY c.id DESC LIMIT {CSV_ROW_LIMIT}""", params).fetchall()
    rows = [{**dict(r), "is_active": "فعال" if r["is_active"] else "غیرفعال"} for r in rs]
    cols = [col("id", "شناسه"), col("name", "نام"), col("identifier", "شناسه تماس"), col("phone", "تلفن"), col("email", "ایمیل"),
            col("is_active", "وضعیت"), col("registered", "تاریخ ثبت‌نام"), col("orders_count", "تعداد سفارش"), col("total_paid", "مجموع پرداخت")]
    return cols, rows, {"count": len(rows), "total_paid": sum(r["total_paid"] for r in rows)}


def _payments(db, d_from, d_to, status):
    where, params = "WHERE 1=1", {}
    if status:
        where += " AND p.status=:status"
        params["status"] = status
    if d_from:
        where += " AND p.paid_at>=:d_from"
        params["d_from"] = d_from.isoformat()
    if d_to:
        where += " AND p.paid_at<=:d_to"
        params["d_to"] = d_to.isoformat()
    rs = db.execute(
        f"""SELECT p.id,p.paid_at,c.name AS customer,p.order_id,p.amount,COALESCE(p.tx_id,'') AS tx_id,p.method,p.status
            FROM payments p JOIN customers c ON c.id=p.customer_id {where} ORDER BY p.paid_at DESC, p.id DESC LIMIT {CSV_ROW_LIMIT}""", params).fetchall()
    rows = [{**dict(r), "order_id": r["order_id"] or "", "status": PAYMENT_STATUS_FA[r["status"]]} for r in rs]
    cols = [col("id", "شناسه"), col("paid_at", "تاریخ"), col("customer", "مشتری"), col("order_id", "سفارش"), col("amount", "مبلغ"),
            col("tx_id", "شناسه تراکنش"), col("method", "روش پرداخت"), col("status", "وضعیت")]
    ok = [r for r in rs if r["status"] == "success"]
    return cols, rows, {"count": len(rows), "success_total": sum(r["amount"] for r in ok), "success_count": len(ok),
                        "failed_count": sum(1 for r in rs if r["status"] == "failed")}


@router.get("/{kind}")
def report(kind: Literal["sales_daily", "sales_monthly", "customers", "orders", "payments", "expired"],
           date_from: date | None = None, date_to: date | None = None,
           status: str | None = Query(None, max_length=20), format: Literal["json", "csv"] = "json",
           admin: dict = Depends(current_admin)):
    if date_from and date_to and date_to < date_from:
        raise HTTPException(422, "بازه تاریخ نامعتبر است")
    if status and status not in (*ORDER_STATUS_FA, *PAYMENT_STATUS_FA):
        raise HTTPException(422, "وضعیت نامعتبر است")
    with tx(False) as db:
        today = today_in_panel_tz(db)
        if kind in ("sales_daily", "sales_monthly"):
            d_to = date_to or today
            d_from = date_from or (d_to - timedelta(days=29) if kind == "sales_daily" else month_start(d_to, 11))
            if kind == "sales_daily" and (d_to - d_from).days > 730:
                raise HTTPException(422, "بازه روزانه حداکثر ۲ سال است")
            if kind == "sales_monthly" and (d_to - d_from).days > 3660:
                raise HTTPException(422, "بازه ماهانه حداکثر ۱۰ سال است")
            cols, rows, summary = _sales(db, kind, d_from, d_to)
        elif kind == "customers":
            cols, rows, summary = _customers(db, date_from, date_to)
        elif kind == "payments":
            if status and status not in PAYMENT_STATUS_FA:
                raise HTTPException(422, "وضعیت پرداخت نامعتبر است")
            cols, rows, summary = _payments(db, date_from, date_to, status)
        else:
            if status and status not in ORDER_STATUS_FA:
                raise HTTPException(422, "وضعیت سفارش نامعتبر است")
            cols, rows, summary = _orders_like(db, today, kind, date_from, date_to, status)
    if format == "csv":
        return csv_response(f"openx-{kind}-{today.isoformat()}.csv", cols, rows)
    return {"kind": kind, "title": TITLES[kind], "columns": cols, "rows": rows[:JSON_ROW_LIMIT],
            "truncated": len(rows) > JSON_ROW_LIMIT, "total_rows": len(rows), "summary": summary}
