CREATE TABLE admins_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','operator','reseller')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    password_changed_at TEXT,
    volume_quota_bytes INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);

INSERT INTO admins_new (
    id, username, display_name, password_hash, role,
    is_active, created_at, last_login_at, password_changed_at,
    volume_quota_bytes, notes
)
SELECT
    id, username, display_name, password_hash, role,
    is_active, created_at, last_login_at, password_changed_at,
    volume_quota_bytes, notes
FROM admins;

DROP TABLE admins;
ALTER TABLE admins_new RENAME TO admins;
