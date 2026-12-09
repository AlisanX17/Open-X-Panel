import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field

APP_VERSION = "0.2.0"
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "openx.db"
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"
SESSION_SECONDS = 8 * 60 * 60

app = FastAPI(title="Open X Panel API", version=APP_VERSION)
allowed_hosts = [x.strip() for x in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if x.strip()]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts or ["localhost"])

def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
            username TEXT, action TEXT NOT NULL, detail TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        )""")
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('panel_name','Open X Panel')")
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('timezone','UTC')")

@app.on_event("startup")
def startup():
    if not ADMIN_PASSWORD or len(ADMIN_PASSWORD) < 14:
        raise RuntimeError("Set ADMIN_PASSWORD to a strong value of at least 14 characters.")
    if len(SESSION_SECRET) < 32:
        raise RuntimeError("Set SESSION_SECRET to a random value of at least 32 characters.")
    init_db()

def hash_password(password: str) -> bytes:
    salt = bytes.fromhex(os.getenv("ADMIN_PASSWORD_SALT", ""))
    if len(salt) < 16:
        salt = hashlib.sha256(SESSION_SECRET.encode()).digest()[:16]
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)

EXPECTED_PASSWORD_HASH = None

def verify_password(candidate: str) -> bool:
    # Derive the expected hash at process start; never store the clear-text password.
    global EXPECTED_PASSWORD_HASH
    if EXPECTED_PASSWORD_HASH is None:
        EXPECTED_PASSWORD_HASH = hash_password(ADMIN_PASSWORD)
    return hmac.compare_digest(hash_password(candidate), EXPECTED_PASSWORD_HASH)

def token_digest(token: str) -> str:
    return hmac.new(SESSION_SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()

def log_event(username: str | None, action: str, detail: str):
    with connect() as db:
        db.execute(
            "INSERT INTO activity(created_at,username,action,detail) VALUES(?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(), username, action, detail[:240]),
        )

def current_admin(request: Request) -> str:
    token = request.cookies.get("ox_session", "")
    if not token:
        raise HTTPException(status_code=401, detail="ورود لازم است")
    with connect() as db:
        row = db.execute(
            "SELECT username,expires_at FROM sessions WHERE token_hash=?",
            (token_digest(token),),
        ).fetchone()
    if not row or row["expires_at"] < int(time.time()):
        raise HTTPException(status_code=401, detail="نشست منقضی شده است")
    return str(row["username"])

class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

class SettingsInput(BaseModel):
    panel_name: str = Field(min_length=2, max_length=60)
    timezone: str = Field(min_length=1, max_length=40)

_login_attempts: dict[str, list[float]] = {}

@app.get("/api/health")
def health():
    return {"status": "ok", "service": "Open X Panel API", "version": APP_VERSION}

@app.post("/api/login")
def login(data: LoginInput, request: Request, response: Response):
    client = request.client.host if request.client else "unknown"
    now = time.time()
    attempts = [t for t in _login_attempts.get(client, []) if now - t < 300]
    if len(attempts) >= 8:
        raise HTTPException(status_code=429, detail="تلاش‌های زیاد؛ چند دقیقه بعد دوباره امتحان کنید")
    if not hmac.compare_digest(data.username.encode(), ADMIN_USERNAME.encode()) or not verify_password(data.password):
        attempts.append(now)
        _login_attempts[client] = attempts
        log_event(data.username[:64], "login_failed", "ورود ناموفق")
        raise HTTPException(status_code=401, detail="نام کاربری یا رمز عبور اشتباه است")
    _login_attempts.pop(client, None)
    token = secrets.token_urlsafe(48)
    with connect() as db:
        db.execute("INSERT INTO sessions(token_hash,username,expires_at) VALUES(?,?,?)",
                   (token_digest(token), ADMIN_USERNAME, int(now) + SESSION_SECONDS))
    response.set_cookie(
        "ox_session", token, httponly=True, secure=COOKIE_SECURE,
        samesite="strict", max_age=SESSION_SECONDS, path="/",
    )
    log_event(ADMIN_USERNAME, "login_success", "ورود مدیر")
    return {"ok": True, "username": ADMIN_USERNAME}

@app.post("/api/logout")
def logout(request: Request, response: Response):
    username = current_admin(request)
    token = request.cookies.get("ox_session", "")
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token),))
    response.delete_cookie("ox_session", path="/", httponly=True, secure=COOKIE_SECURE, samesite="strict")
    log_event(username, "logout", "خروج مدیر")
    return {"ok": True}

@app.get("/api/me")
def me(request: Request):
    return {"username": current_admin(request), "version": APP_VERSION}

@app.get("/api/metrics")
def metrics(request: Request):
    current_admin(request)
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(DATA_DIR))
    boot = datetime.fromtimestamp(psutil.boot_time(), timezone.utc).isoformat()
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.25),
        "memory_percent": vm.percent,
        "memory_used_gb": round(vm.used / (1024 ** 3), 2),
        "memory_total_gb": round(vm.total / (1024 ** 3), 2),
        "disk_percent": disk.percent,
        "disk_used_gb": round(disk.used / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
        "boot_time": boot,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }

@app.get("/api/activity")
def activity(request: Request, limit: int = 50):
    current_admin(request)
    limit = max(1, min(limit, 100))
    with connect() as db:
        rows = db.execute(
            "SELECT id,created_at,username,action,detail FROM activity ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]

@app.get("/api/settings")
def get_settings(request: Request):
    current_admin(request)
    with connect() as db:
        rows = db.execute("SELECT key,value FROM settings").fetchall()
    return {row["key"]: row["value"] for row in rows}

@app.put("/api/settings")
def save_settings(data: SettingsInput, request: Request, x_requested_with: str | None = Header(default=None)):
    username = current_admin(request)
    if x_requested_with != "OpenXPanel":
        raise HTTPException(status_code=403, detail="درخواست نامعتبر")
    with connect() as db:
        db.executemany("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       [("panel_name", data.panel_name.strip()), ("timezone", data.timezone.strip())])
    log_event(username, "settings_updated", "تنظیمات پنل تغییر کرد")
    return {"ok": True}

@app.get("/api/version")
def version(request: Request):
    current_admin(request)
    return {"current": APP_VERSION, "update_mode": "manual", "note": "به‌روزرسانی پس از بررسی نسخه و تهیه پشتیبان انجام شود."}
