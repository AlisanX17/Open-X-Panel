"""Emergency admin tools:  docker compose exec openx-api python -m app.cli reset-password <username>"""
import getpass
import sys

from .db import audit, migrate, now_iso, tx
from .security import check_password_strength, hash_password
from fastapi import HTTPException


def reset_password(username: str) -> int:
    migrate()
    password = getpass.getpass("رمز جدید: ")
    if password != getpass.getpass("تکرار رمز: "):
        print("رمزها یکسان نیستند.")
        return 1
    try:
        check_password_strength(password, username)
    except HTTPException as exc:
        print(exc.detail)
        return 1
    with tx() as db:
        cur = db.execute("UPDATE admins SET password_hash=?, password_changed_at=?, is_active=1 WHERE username=?",
                         (hash_password(password), now_iso(), username))
        if cur.rowcount == 0:
            print("مدیری با این نام کاربری پیدا نشد.")
            return 1
        db.execute("DELETE FROM sessions WHERE username=? COLLATE NOCASE", (username,))
        audit(db, None, "cli_password_reset", f"رمز مدیر {username} از طریق CLI بازنشانی شد")
    print("رمز بازنشانی شد و همه نشست‌های این مدیر بسته شدند.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "reset-password":
        sys.exit(reset_password(sys.argv[2]))
    print("استفاده: python -m app.cli reset-password <username>")
    sys.exit(2)
