import asyncio
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .common import integrity_message
from .db import audit, migrate, now_iso, tx
from . import worker
from .routers import activity, admins, auth, backpack, customers, dashboard, orders, payments, plans, reports, settings, vpn, pasarguard
from .security import csrf_guard, hash_password

FIELD_FA = {
    "name": "نام", "identifier": "شناسه", "phone": "تلفن", "email": "ایمیل", "notes": "توضیحات", "customer_id": "مشتری",
    "plan_id": "پلن", "service_name": "نام سرویس", "volume_gb": "حجم", "duration_days": "مدت اعتبار", "start_date": "تاریخ شروع",
    "end_date": "تاریخ پایان", "price": "قیمت", "amount": "مبلغ", "tx_id": "شناسه تراکنش", "method": "روش پرداخت",
    "paid_at": "تاریخ پرداخت", "status": "وضعیت", "username": "نام کاربری", "password": "رمز عبور", "role": "نقش",
    "panel_name": "نام پنل", "timezone": "منطقه زمانی", "accent_color": "رنگ", "logo": "لوگو", "currency_label": "واحد پول",
    "session_hours": "مدت نشست", "max_login_attempts": "حداکثر تلاش ورود", "lockout_minutes": "مدت قفل ورود",
    "display_name": "نام نمایشی", "description": "توضیحات", "date_from": "از تاریخ", "date_to": "تا تاریخ", "order_id": "سفارش", "volume_gb": "حجم", "note": "توضیحات", "expires_at": "تاریخ پایان", "enabled": "وضعیت", "reset_usage": "ریست مصرف",
}


def bootstrap_first_admin() -> None:
    """On the first start after upgrading from 0.2.0, turn the .env admin into the first main admin."""
    with tx() as db:
        if db.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0:
            if len(config.ADMIN_PASSWORD) < 14:
                raise RuntimeError("برای ساخت اولین مدیر، ADMIN_PASSWORD (حداقل ۱۴ نویسه) را در .env تنظیم کنید.")
            db.execute("INSERT INTO admins(username,display_name,password_hash,role,is_active,created_at,password_changed_at) VALUES(?,?,?,?,1,?,?)",
                       (config.ADMIN_USERNAME, "مدیر اصلی", hash_password(config.ADMIN_PASSWORD), "admin", now_iso(), now_iso()))
            audit(db, config.ADMIN_USERNAME, "admin_bootstrap", "اولین مدیر اصلی از تنظیمات محیطی ساخته شد")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if len(config.SESSION_SECRET) < 32:
        raise RuntimeError("SESSION_SECRET را روی مقدار تصادفی حداقل ۳۲ نویسه تنظیم کنید.")
    applied = migrate()
    bootstrap_first_admin()
    with tx() as db:
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
        if applied:
            audit(db, None, "migration", "اعمال migration: " + ", ".join(applied))
    task = asyncio.create_task(worker.loop()) if config.WORKER_ENABLED else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Open X Panel API", version=config.APP_VERSION, lifespan=lifespan, dependencies=[Depends(csrf_guard)],
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS or ["localhost"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    messages, fields = [], []
    for err in exc.errors():
        name = str(err["loc"][-1]) if err.get("loc") else ""
        if err.get("type") == "value_error" and err.get("msg", "").startswith("Value error, "):
            messages.append(err["msg"][len("Value error, "):])
        else:
            fields.append(FIELD_FA.get(name, name))
    detail = "؛ ".join(messages)
    if fields:
        detail = (detail + "؛ " if detail else "") + "مقدار نامعتبر یا ناقص: " + "، ".join(dict.fromkeys(fields))
    return JSONResponse({"detail": detail or "ورودی نامعتبر"}, status_code=422)


@app.exception_handler(sqlite3.IntegrityError)
async def integrity_handler(request: Request, exc: sqlite3.IntegrityError):
    return JSONResponse({"detail": integrity_message(exc)}, status_code=409)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "Open X Panel API", "version": config.APP_VERSION}


@app.get("/api/version")
def version():
    return {"current": config.APP_VERSION, "update_mode": "manual", "note": "به‌روزرسانی پس از تهیه پشتیبان انجام شود."}


for module in (auth, settings, vpn, pasarguard, backpack, plans, admins, activity, dashboard, customers, orders, payments, reports):
    app.include_router(module.router, prefix="/api")

if config.FRONTEND_DIR:
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
