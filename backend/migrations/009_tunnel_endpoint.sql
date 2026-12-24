ALTER TABLE vpn_servers ADD COLUMN public_host TEXT NOT NULL DEFAULT '';
ALTER TABLE vpn_servers ADD COLUMN public_port INTEGER NOT NULL DEFAULT 0;
ALTER TABLE backpack_pairs ADD COLUMN vpn_server_id INTEGER;
