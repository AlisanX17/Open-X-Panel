ALTER TABLE vpn_servers
ADD COLUMN server_type TEXT NOT NULL DEFAULT 'openvpn'
CHECK (server_type IN ('openvpn', 'pasarguard'));
