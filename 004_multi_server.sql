CREATE TABLE vpn_servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    port INTEGER NOT NULL UNIQUE,
    protocol TEXT NOT NULL DEFAULT 'udp'
        CHECK (protocol IN ('udp', 'tcp')),
    subnet TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('provisioning', 'active', 'stopped', 'failed')),
    instance_name TEXT NOT NULL UNIQUE,
    config_dir TEXT NOT NULL,
    management_port INTEGER NOT NULL UNIQUE,
    agent_socket TEXT NOT NULL UNIQUE,
    token_file TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

INSERT INTO vpn_servers (
    id, name, description, port, protocol, subnet,
    status, instance_name, config_dir, management_port,
    agent_socket, token_file, created_at, updated_at
)
VALUES (
    1,
    'سرور اصلی',
    'سرور OpenVPN فعلی',
    1194,
    'udp',
    '10.8.0.0/24',
    'active',
    'server',
    '/etc/openvpn/server',
    7505,
    '/var/lib/openx-agent/run/agent.sock',
    '/etc/openx-agent/token',
    datetime('now'),
    datetime('now')
);

ALTER TABLE vpn_users
ADD COLUMN server_id INTEGER NOT NULL DEFAULT 1;

CREATE INDEX idx_vpn_users_server
ON vpn_users(server_id);

CREATE TABLE vpn_traffic_by_server (
    server_id INTEGER NOT NULL DEFAULT 1,
    day TEXT NOT NULL,
    bytes INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (server_id, day)
);

INSERT INTO vpn_traffic_by_server (server_id, day, bytes)
SELECT 1, day, bytes FROM vpn_traffic_daily;
