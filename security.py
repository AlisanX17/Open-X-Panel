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
GB = 1024 ** 3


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
    return request.client.host if request.client else "unknown"


def current_admin(request: Request) -> dict:
    token = request.cookies.get("ox_session", "")
    if not token:
        raise HTTPException(401, "ورود لازم است")
    with tx(False) as db:
        row = db.execute(
            """SELECT a.id, a.username, a.display_name, a.role,
                      COALESCE(a.volume_quota_bytes, 0) AS volume_quota_bytes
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


def is_reseller(admin: dict) -> bool:
    return admin.get("role") == "reseller"


def is_full_admin(admin: dict) -> bool:
    return admin.get("role") == "admin"


def assert_user_owner(db, user_row, admin: dict) -> None:
    """Resellers may only touch users they created. Admins/operators see all."""
    if is_reseller(admin) and (user_row["created_by"] or "").lower() != admin["username"].lower():
        raise HTTPException(403, "دسترسی به این کاربر مجاز نیست")


def reseller_used_bytes(db, username: str) -> int:
    row = db.execute(
        """SELECT COALESCE(SUM(volume_bytes), 0) FROM vpn_users
           WHERE deleted_at IS NULL AND created_by = ? COLLATE NOCASE""",
        (username,),
    ).fetchone()
    return int(row[0] or 0)


def assert_reseller_quota(
    db,
    admin: dict,
    additional_bytes: int = 0,
    exclude_user_id: int | None = None,
) -> None:
    """Enforce a positive, finite quota for every reseller."""
    if not is_reseller(admin):
        return

    quota = int(admin.get("volume_quota_bytes") or 0)
    if quota <= 0:
        raise HTTPException(403, "سهمیه نماینده معتبر نیست؛ با مدیر اصلی تماس بگیرید")

    if additional_bytes <= 0:
        raise HTTPException(422, "حجم کاربر باید بیشتر از صفر باشد")

    used = reseller_used_bytes(db, admin["username"])
    if exclude_user_id:
        old = db.execute(
            "SELECT volume_bytes FROM vpn_users WHERE id=? AND deleted_at IS NULL",
            (exclude_user_id,),
        ).fetchone()
        if old:
            used -= int(old[0] or 0)

    if used + additional_bytes > quota:
        remain_gb = max(0, (quota - used) / GB)
        raise HTTPException(
            409,
            f"سهمیه حجم کافی نیست. باقیمانده: {remain_gb:.2f} گیگابایت",
        )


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
