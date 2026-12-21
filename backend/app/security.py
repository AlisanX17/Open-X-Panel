import hashlib
import hmac
import secrets
import threading
import time
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request

from . import config
from .db import tx

PBKDF2_ITERATIONS = 310_000


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(stored: str, candidate: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", candidate.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


# Used to spend the same time when the username does not exist (no user enumeration by timing).
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def check_password_strength(password: str, username: str = "") -> None:
    if len(password) < config.MIN_PASSWORD_LENGTH:
        raise HTTPException(422, f"رمز عبور باید حداقل {config.MIN_PASSWORD_LENGTH} نویسه باشد")
    if len(password) > 128:
        raise HTTPException(422, "رمز عبور بیش از حد طولانی است")
    if username and password.lower() == username.lower():
        raise HTTPException(422, "رمز عبور نباید با نام کاربری یکی باشد")
    if len(set(password)) < 5:
        raise HTTPException(422, "رمز عبور بیش از حد ساده است")


# ---------- sessions ----------
def token_digest(token: str) -> str:
    return hmac.new(config.SESSION_SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def client_ip(request: Request) -> str:
    if config.TRUST_CF_HEADER:
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf and len(cf) <= 45:
            return cf
    # The API is only published on loopback; X-Real-IP is supplied by the bundled web proxy.
    real = request.headers.get("x-real-ip", "").strip()
    if real and len(real) <= 45:
        return real
    return request.client.host if request.client else "unknown"


def forwarded_proto(request: Request) -> str:
    return request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()


def cookie_secure(request: Request) -> bool:
    setting = config.COOKIE_SECURE
    if setting is True or str(setting).lower() == "true":
        return True
    if setting is False or str(setting).lower() == "false":
        return False
    return (forwarded_proto(request) or request.url.scheme).lower() == "https"


def current_admin(request: Request) -> dict:
    token = request.cookies.get("ox_session", "")
    if not token:
        raise HTTPException(401, "ورود لازم است")
    with tx(False) as db:
        row = db.execute(
            """SELECT a.id, a.username, a.display_name, a.role
               FROM sessions s JOIN admins a ON a.username = s.username COLLATE NOCASE
               WHERE s.token_hash = ? AND s.expires_at > ? AND a.is_active = 1""",
            (token_digest(token), int(time.time())),
        ).fetchone()
    if not row:
        raise HTTPException(401, "نشست منقضی شده است")
    return dict(row)


def require_admin(admin: dict = Depends(current_admin)) -> dict:
    if admin["role"] != "admin":
        raise HTTPException(403, "این عملیات فقط برای مدیر اصلی مجاز است")
    return admin


def csrf_guard(request: Request) -> None:
    """Every state-changing API call must carry the custom header (blocks cross-site form posts)."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-requested-with") != config.CSRF_HEADER_VALUE:
            raise HTTPException(403, "درخواست نامعتبر")


# ---------- login throttling (per process) ----------
class LoginLimiter:
    def __init__(self):
        self._attempts: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, window: float) -> list[float]:
        now = time.time()
        return [t for t in self._attempts.get(key, []) if now - t < window]

    def blocked(self, keys: list[str], limit: int, window: float) -> bool:
        with self._lock:
            return any(len(self._recent(k, window)) >= limit for k in keys)

    def fail(self, keys: list[str], window: float) -> None:
        with self._lock:
            for k in keys:
                self._attempts[k] = self._recent(k, window) + [time.time()]
            if len(self._attempts) > 5000:  # bound memory
                self._attempts.clear()

    def clear(self, keys: list[str]) -> None:
        with self._lock:
            for k in keys:
                self._attempts.pop(k, None)


limiter = LoginLimiter()


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False
