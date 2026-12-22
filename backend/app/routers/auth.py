import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import config
from ..db import audit, get_settings, now_iso, tx
from ..security import (DUMMY_HASH, check_password_strength, client_ip, current_admin, hash_password,
                        limiter, token_digest, verify_password)

router = APIRouter(tags=["auth"])


def _secure_cookie(request: Request) -> bool:
    """Set Secure only when the externally visible request is HTTPS.

    Uvicorn is started with --proxy-headers, so request.url.scheme reflects
    the trusted reverse-proxy X-Forwarded-Proto value. This also allows the
    documented plain-HTTP development/alternate-port setup to retain a
    session instead of silently dropping a Secure cookie.
    """
    return config.COOKIE_SECURE and request.url.scheme.lower() == "https"


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


@router.post("/login")
def login(data: LoginInput, request: Request, response: Response):
    ip = client_ip(request)
    username = data.username.strip()
    keys = [f"ip:{ip}", f"user:{username.lower()}"]
    with tx(False) as db:
        s = get_settings(db)
    limit, window = int(s["max_login_attempts"]), int(s["lockout_minutes"]) * 60
    if limiter.blocked(keys, limit, window):
        raise HTTPException(429, "تلاش‌های زیاد؛ چند دقیقه بعد دوباره امتحان کنید")

    with tx(False) as db:
        admin = db.execute("SELECT * FROM admins WHERE username=?", (username,)).fetchone()
    ok = verify_password(admin["password_hash"] if admin else DUMMY_HASH, data.password)
    if not admin or not admin["is_active"] or not ok:
        limiter.fail(keys, window)
        with tx() as db:
            who = admin["username"] if admin else None
            audit(db, who, "login_failed", "ورود ناموفق" + ("" if admin else " (کاربر ناشناس)"), ip)
        raise HTTPException(401, "نام کاربری یا رمز عبور اشتباه است")

    limiter.clear(keys)
    token = secrets.token_urlsafe(48)
    seconds = int(s["session_hours"]) * 3600
    with tx() as db:
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
        db.execute("INSERT INTO sessions(token_hash,username,expires_at) VALUES(?,?,?)",
                   (token_digest(token), admin["username"], int(time.time()) + seconds))
        db.execute("UPDATE admins SET last_login_at=? WHERE id=?", (now_iso(), admin["id"]))
        audit(db, admin["username"], "login_success", "ورود مدیر", ip)
    response.set_cookie("ox_session", token, httponly=True, secure=_secure_cookie(request),
                        samesite="strict", max_age=seconds, path="/")
    return {"ok": True, "username": admin["username"], "role": admin["role"]}


@router.post("/logout")
def logout(request: Request, response: Response, admin: dict = Depends(current_admin)):
    token = request.cookies.get("ox_session", "")
    with tx() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token),))
        audit(db, admin["username"], "logout", "خروج مدیر", client_ip(request))
    response.delete_cookie("ox_session", path="/", httponly=True, secure=_secure_cookie(request), samesite="strict")
    return {"ok": True}


@router.get("/me")
def me(admin: dict = Depends(current_admin)):
    return {**admin, "version": config.APP_VERSION}


@router.post("/me/password")
def change_own_password(data: PasswordChangeInput, request: Request, admin: dict = Depends(current_admin)):
    with tx() as db:
        row = db.execute("SELECT password_hash FROM admins WHERE id=?", (admin["id"],)).fetchone()
        if not verify_password(row["password_hash"], data.current_password):
            raise HTTPException(403, "رمز عبور فعلی اشتباه است")
        check_password_strength(data.new_password, admin["username"])
        db.execute("UPDATE admins SET password_hash=?, password_changed_at=? WHERE id=?",
                   (hash_password(data.new_password), now_iso(), admin["id"]))
        keep = token_digest(request.cookies.get("ox_session", ""))
        db.execute("DELETE FROM sessions WHERE username=? COLLATE NOCASE AND token_hash<>?", (admin["username"], keep))
        audit(db, admin["username"], "password_changed", "تغییر رمز عبور توسط خود مدیر", client_ip(request))
    return {"ok": True}
