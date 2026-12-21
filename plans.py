from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from ..common import like_pattern, page_params, paged
from ..db import audit, now_iso, tx
from ..security import client_ip, current_admin, require_admin

router = APIRouter(prefix="/plans", tags=["plans"])


class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    volume_gb: float = Field(ge=0, le=1_000_000)
    duration_days: int = Field(gt=0, le=3650)
    price: int = Field(ge=0, le=10**12)
    description: str = Field(default="", max_length=1000)
    is_active: bool = True

    @field_validator("name", "description", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


@router.get("")
def list_plans(q: str = "", active: int | None = Query(None, ge=0, le=1), pp=Depends(page_params),
               admin: dict = Depends(current_admin)):
    where, params = "WHERE 1=1", {}
    if q.strip():
        where += " AND p.name LIKE :q ESCAPE '\\'"
        params["q"] = like_pattern(q)
    if active is not None:
        where += " AND p.is_active=:active"
        params["active"] = active
    with tx(False) as db:
        return paged(db, "p.*", "plans p", where, params, "p.id DESC", *pp)


@router.post("", status_code=201)
def create_plan(data: PlanIn, request: Request, admin: dict = Depends(current_admin)):
    now = now_iso()
    with tx() as db:
        cur = db.execute(
            "INSERT INTO plans(name,volume_gb,duration_days,price,description,is_active,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (data.name, data.volume_gb, data.duration_days, data.price, data.description, int(data.is_active), now, now))
        audit(db, admin["username"], "plan_created", f"پلن #{cur.lastrowid}: {data.name}", client_ip(request))
    return {"id": cur.lastrowid}


@router.put("/{plan_id}")
def update_plan(plan_id: int, data: PlanIn, request: Request, admin: dict = Depends(current_admin)):
    with tx() as db:
        cur = db.execute(
            "UPDATE plans SET name=?,volume_gb=?,duration_days=?,price=?,description=?,is_active=?,updated_at=? WHERE id=?",
            (data.name, data.volume_gb, data.duration_days, data.price, data.description, int(data.is_active), now_iso(), plan_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "پلن یافت نشد")
        audit(db, admin["username"], "plan_updated", f"پلن #{plan_id}: {data.name}", client_ip(request))
    return {"ok": True}


@router.delete("/{plan_id}")
def delete_plan(plan_id: int, request: Request, admin: dict = Depends(require_admin)):
    with tx() as db:
        row = db.execute("SELECT name FROM plans WHERE id=?", (plan_id,)).fetchone()
        if not row:
            raise HTTPException(404, "پلن یافت نشد")
        db.execute("DELETE FROM plans WHERE id=?", (plan_id,))
        audit(db, admin["username"], "plan_deleted", f"پلن #{plan_id}: {row['name']}", client_ip(request))
    return {"ok": True}
