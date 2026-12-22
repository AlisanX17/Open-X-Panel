CREATE TABLE pasarguard_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    uuid TEXT NOT NULL UNIQUE,
    inbound_tag TEXT NOT NULL DEFAULT 'OPENX-VLESS',
    flow TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_by TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    is_enabled INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT
);
CREATE INDEX idx_pasarguard_users_deleted
ON pasarguard_users(deleted_at);
