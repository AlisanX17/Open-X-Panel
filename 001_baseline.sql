-- Baseline: the tables that already exist in Open X Panel 0.2.0 (safe on existing databases).
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
    username TEXT, action TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
INSERT OR IGNORE INTO settings(key,value) VALUES('panel_name','Open X Panel');
INSERT OR IGNORE INTO settings(key,value) VALUES('timezone','UTC');
