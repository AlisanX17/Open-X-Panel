import sqlite3
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


@contextmanager
def tx(write: bool = True):
    """One transaction per block: commit on success, roll back on any error."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def audit(db, actor, action: str, detail: str, ip: str | None = None) -> None:
    """Append to the audit log. Never pass passwords, tokens or secrets in `detail`."""
    db.execute(
        "INSERT INTO activity(created_at,username,action,detail,ip) VALUES(?,?,?,?,?)",
        (now_iso(), actor, action, detail[:240], ip),
    )


def _migration_files():
    return sorted(config.MIGRATIONS_DIR.glob("*.sql"))


def _backup_before_migrating(conn: sqlite3.Connection, pending: list[str]) -> None:
    """Copy the existing database (consistent snapshot) before touching its schema."""
    has_data = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0
    if not has_data or not pending:
        return
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = config.BACKUP_DIR / f"openx-before-{pending[0].split('_')[0]}-{stamp}.db"
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    backups = sorted(config.BACKUP_DIR.glob("openx-before-*.db"))
    for old in backups[:-10]:
        old.unlink(missing_ok=True)


def migrate() -> list[str]:
    """Apply pending SQL migrations in order. Returns the versions applied."""
    conn = connect()
    applied: list[str] = []
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        pending = [f for f in _migration_files() if f.stem not in done]
        _backup_before_migrating(conn, [f.stem for f in pending])
        for f in pending:
            sql = f.read_text(encoding="utf-8")
            try:
                conn.executescript(
                    "BEGIN;\n" + sql + f"\nINSERT INTO schema_migrations(version,applied_at) VALUES('{f.stem}','{now_iso()}');\nCOMMIT;"
                )
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            applied.append(f.stem)
    finally:
        conn.close()
    return applied


def get_settings(db) -> dict:
    values = dict(config.DEFAULT_SETTINGS)
    for row in db.execute("SELECT key,value FROM settings"):
        values[row["key"]] = row["value"]
    return values
