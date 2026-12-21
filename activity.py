from fastapi import APIRouter, Depends

from ..common import like_pattern, page_params, paged
from ..db import tx
from ..security import current_admin

router = APIRouter(tags=["activity"])


@router.get("/activity")
def list_activity(q: str = "", username: str = "", pp=Depends(page_params), admin: dict = Depends(current_admin)):
    """Admins see the whole audit log; operators only see their own entries."""
    where, params = "WHERE 1=1", {}
    if admin["role"] != "admin":
        username = admin["username"]
    if username.strip():
        where += " AND a.username=:username COLLATE NOCASE"
        params["username"] = username.strip()
    if q.strip():
        where += " AND (a.action LIKE :q ESCAPE '\\' OR a.detail LIKE :q ESCAPE '\\')"
        params["q"] = like_pattern(q)
    with tx(False) as db:
        return paged(db, "a.id,a.created_at,a.username,a.action,a.detail,a.ip", "activity a", where, params, "a.id DESC", *pp)
