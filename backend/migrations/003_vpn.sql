-- VPN users (OpenVPN clients managed through the host agent) and daily traffic.
-- The old customers/plans/orders/payments tables are left untouched (no data is dropped).
CREATE TABLE vpn_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,   -- also the OpenVPN certificate name; never reused
    note TEXT NOT NULL DEFAULT '',
    volume_bytes INTEGER NOT NULL DEFAULT 0 CHECK (volume_bytes >= 0),   -- 0 = unlimited
    used_bytes INTEGER NOT NULL DEFAULT 0 CHECK (used_bytes >= 0),
    agent_total_bytes INTEGER NOT NULL DEFAULT 0,   -- last cumulative counter seen from the agent
    expires_at TEXT,                                 -- UTC ISO time, NULL = no expiry
    is_enabled INTEGER NOT NULL DEFAULT 1,           -- manual switch
    blocked_reason TEXT NOT NULL DEFAULT '' CHECK (blocked_reason IN ('','volume','expired')),
    agent_disabled INTEGER NOT NULL DEFAULT 0,       -- what the host currently enforces
    last_seen_at TEXT,
    last_ip TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX idx_vpn_users_deleted ON vpn_users(deleted_at);
CREATE INDEX idx_vpn_users_expires ON vpn_users(expires_at);

CREATE TABLE vpn_traffic_daily (
    day TEXT PRIMARY KEY,           -- YYYY-MM-DD (UTC)
    bytes INTEGER NOT NULL DEFAULT 0
);
