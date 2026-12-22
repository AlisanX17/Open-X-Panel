ALTER TABLE vpn_servers ADD COLUMN remote_node_id INTEGER REFERENCES backpack_nodes(id) ON DELETE SET NULL;
CREATE UNIQUE INDEX idx_vpn_servers_remote_node ON vpn_servers(remote_node_id) WHERE remote_node_id IS NOT NULL;
