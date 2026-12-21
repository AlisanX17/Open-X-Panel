CREATE TABLE backpack_pairs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    left_node_id INTEGER NOT NULL REFERENCES backpack_nodes(id) ON DELETE CASCADE,
    left_tunnel TEXT NOT NULL,
    right_node_id INTEGER NOT NULL REFERENCES backpack_nodes(id) ON DELETE CASCADE,
    right_tunnel TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (left_node_id <> right_node_id),
    UNIQUE(left_node_id, left_tunnel),
    UNIQUE(right_node_id, right_tunnel)
);
CREATE INDEX idx_backpack_pairs_right ON backpack_pairs(right_node_id, right_tunnel);
