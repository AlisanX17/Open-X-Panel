import base64
import re

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator

from .. import config
from ..db import audit, get_settings, tx
from ..security import client_ip, current_admin, require_admin, valid_timezone

router = APIRouter(tags=["settings"])
MAX_LOGO_BYTES = 200 * 1024
MAGIC = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/webp": b"RIFF"}


class SettingsInput(BaseModel):
    panel_name: str | None = Field(default=None, min_length=2, max_length=60)
    timezone: str | None = Field(default=None, min_length=1, max_length=40)
    accent_color: str | None = None
    logo: str | None = None  # "" removes the logo
    currency_label: str | None = Field(default=None, min_length=1, max_length=20)
    session_hours: int | None = Field(default=None, ge=1, le=72)
    max_login_attempts: int | None = Field(default=None, ge=3, le=20)
    lockout_minutes: int | None = Field(default=None, ge=1, le=120)

    @field_validator("panel_name", "currency_label")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        if v is not None and not valid_timezone(v.strip()):
            raise ValueError("منطقه زمانی نامعتبر است (نمونه: Asia/Tehran)")
        return v.strip() if v else v

    @field_validator("accent_color")
    @classmethod
    def _color(cls, v):
        if v is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise ValueError("رنگ باید به شکل #RRGGBB باشد")
        return v

    @field_validator("logo")
    @classmethod
    def _logo(cls, v):
        if not v:
            return v
        m = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", v)
        if not m:
            raise ValueError("لوگو باید تصویر PNG، JPEG یا WebP باشد")
        raw = base64.b64decode(m.group(2), validate=True)
        if len(raw) > MAX_LOGO_BYTES:
            raise ValueError("حجم لوگو نباید بیشتر از ۲۰۰ کیلوبایت باشد")
        if not raw.startswith(MAGIC[m.group(1)]):
            raise ValueError("محتوای فایل با نوع تصویر مطابقت ندارد")
        return v


@router.get("/branding")
def branding():
    """Public: only what the login screen needs to look right."""
    with tx(False) as db:
        s = get_settings(db)
    return {k: s[k] for k in ("panel_name", "accent_color", "logo")}


@router.get("/settings")
def read_settings(admin: dict = Depends(current_admin)):
    with tx(False) as db:
        s = get_settings(db)
    return {**s, "session_hours": int(s["session_hours"]), "max_login_attempts": int(s["max_login_attempts"]),
            "lockout_minutes": int(s["lockout_minutes"]), "backend_version": config.APP_VERSION}


@router.put("/settings")
def save_settings(data: SettingsInput, request: Request, admin: dict = Depends(require_admin)):
    changes = {k: str(v) for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    with tx() as db:
        for k, v in changes.items():
            db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
        audit(db, admin["username"], "settings_updated", "تنظیمات تغییر کرد: " + "، ".join(changes) if changes else "بدون تغییر",
              client_ip(request))
    return {"ok": True}
