import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from ..db import audit, now_iso, tx
from ..security import check_password_strength, client_ip, hash_password, require_admin

router = APIRouter(prefix="/admins", tags=["admins"])


class AdminCreate(BaseModel):
    username: str
    display_name: str = Field(default="", max_length=80)
    password: str = Field(min_length=1, max_length=256)
    role: Literal["admin", "operator"] = "operator"

    @field_validator("username")
    @classmethod
    def _username(cls, v):
        v = v.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", v):
            raise ValueError("نام کاربری باید ۳ تا ۳۲ نویسه انگلیسی، عدد، نقطه، خط تیره یا زیرخط باشد")
        return v

    @field_validator("display_name", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class AdminUpdate(BaseModel):
    display_name: str = Field(default="", max_length=80)
    role: Literal["admin", "operator"]
    is_active: bool


class PasswordReset(BaseModel):
    new_password: str = Field(min_length=1, max_length=256)


def _is_last_active_admin(db, admin_id: int) -> bool:
    return db.execute("SELECT COUNT(*) FROM admins WHERE role='admin' AND is_active=1 AND id<>?", (admin_id,)).fetchone()[0] == 0


@router.get("")
def list_admins(admin: dict = Depends(require_admin)):
    with tx(False) as db:
        rows = db.execute(
            """SELECT a.id,a.username,a.display_name,a.role,a.is_active,a.created_at,a.last_login_at,a.password_changed_at,
               (SELECT COUNT(*) FROM activity WHERE username=a.username COLLATE NOCASE) AS activity_count
               FROM admins a ORDER BY a.id""").fetchall()
    return [dict(r) for r in rows]


@router.post("", status_code=201)
def create_admin(data: AdminCreate, request: Request, admin: dict = Depends(require_admin)):
    check_password_strength(data.password, data.username)
    with tx() as db:
        cur = db.execute(
            "INSERT INTO admins(username,display_name,password_hash,role,is_active,created_at,password_changed_at) VALUES(?,?,?,?,1,?,?)",
            (data.username, data.display_name, hash_password(data.password), data.role, now_iso(), now_iso()))
        audit(db, admin["username"], "admin_created", f"مدیر {data.username} با نقش {data.role} ساخته شد", client_ip(request))
    return {"id": cur.lastrowid}


@router.put("/{admin_id}")
def update_admin(admin_id: int, data: AdminUpdate, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        target = db.execute("SELECT * FROM admins WHERE id=?", (admin_id,)).fetchone()
        if not target:
            raise HTTPException(404, "مدیر یافت نشد")
        if admin_id == admin["id"] and (data.role != target["role"] or not data.is_active):
            raise HTTPException(409, "نمی‌توانید نقش یا وضعیت حساب خودتان را تغییر دهید")
        removes_admin = target["role"] == "admin" and target["is_active"] and not (data.role == "admin" and data.is_active)
        if removes_admin and _is_last_active_admin(db, admin_id):
            raise HTTPException(409, "این آخرین مدیر اصلی فعال است و نمی‌توان آن را غیرفعال یا تنزل داد")
        db.execute("UPDATE admins SET display_name=?, role=?, is_active=? WHERE id=?",
                   (data.display_name, data.role, int(data.is_active), admin_id))
        if data.role != target["role"] or not data.is_active:
            db.execute("DELETE FROM sessions WHERE username=? COLLATE NOCASE", (target["username"],))
        changes = []
        if data.role != target["role"]:
            changes.append(f"نقش {target['role']}→{data.role}")
        if bool(target["is_active"]) != data.is_active:
            changes.append("فعال شد" if data.is_active else "غیرفعال شد")
        audit(db, admin["username"], "admin_updated", f"مدیر {target['username']}: " + ("، ".join(changes) or "ویرایش مشخصات"), client_ip(request))
    return {"ok": True}


@router.post("/{admin_id}/password")
def reset_password(admin_id: int, data: PasswordReset, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        target = db.execute("SELECT username FROM admins WHERE id=?", (admin_id,)).fetchone()
        if not target:
            raise HTTPException(404, "مدیر یافت نشد")
        check_password_strength(data.new_password, target["username"])
        db.execute("UPDATE admins SET password_hash=?, password_changed_at=? WHERE id=?",
                   (hash_password(data.new_password), now_iso(), admin_id))
        db.execute("DELETE FROM sessions WHERE username=? COLLATE NOCASE", (target["username"],))
        audit(db, admin["username"], "admin_password_reset", f"رمز مدیر {target['username']} بازنشانی شد", client_ip(request))
    return {"ok": True}


@router.delete("/{admin_id}")
def delete_admin(admin_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        target = db.execute("SELECT * FROM admins WHERE id=?", (admin_id,)).fetchone()
        if not target:
            raise HTTPException(404, "مدیر یافت نشد")
        if admin_id == admin["id"]:
            raise HTTPException(409, "نمی‌توانید حساب خودتان را حذف کنید")
        if target["role"] == "admin" and target["is_active"] and _is_last_active_admin(db, admin_id):
            raise HTTPException(409, "آخرین مدیر اصلی فعال قابل حذف نیست")
        db.execute("DELETE FROM sessions WHERE username=? COLLATE NOCASE", (target["username"],))
        db.execute("DELETE FROM admins WHERE id=?", (admin_id,))
        audit(db, admin["username"], "admin_deleted", f"مدیر {target['username']} حذف شد", client_ip(request))
    return {"ok": True}
