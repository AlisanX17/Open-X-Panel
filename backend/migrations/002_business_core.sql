-- Multi-admin accounts, customers, plans, orders (+history) and payments.
ALTER TABLE activity ADD COLUMN ip TEXT;

CREATE TABLE admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','operator')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    password_changed_at TEXT
);

CREATE TABLE customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    identifier TEXT UNIQUE COLLATE NOCASE,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_customers_name ON customers(name);

CREATE TABLE plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    volume_gb REAL NOT NULL CHECK (volume_gb >= 0),
    duration_days INTEGER NOT NULL CHECK (duration_days > 0),
    price INTEGER NOT NULL CHECK (price >= 0),
    description TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    plan_id INTEGER REFERENCES plans(id) ON DELETE SET NULL,
    service_name TEXT NOT NULL,
    volume_gb REAL NOT NULL CHECK (volume_gb >= 0),
    duration_days INTEGER NOT NULL CHECK (duration_days > 0),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price >= 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive','expired')),
    notes TEXT NOT NULL DEFAULT '',
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_orders_end_date ON orders(end_date);

CREATE TABLE order_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    admin_username TEXT,
    action TEXT NOT NULL,
    changes TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX idx_order_history_order ON order_history(order_id);

CREATE TABLE payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    order_id INTEGER REFERENCES orders(id) ON DELETE SET NULL,
    amount INTEGER NOT NULL CHECK (amount > 0),
    tx_id TEXT UNIQUE COLLATE NOCASE,
    method TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('success','failed','pending')),
    paid_at TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_payments_customer ON payments(customer_id);
CREATE INDEX idx_payments_paid_at ON payments(paid_at);

CREATE INDEX idx_activity_username ON activity(username);

INSERT OR IGNORE INTO settings(key,value) VALUES('accent_color','#ff8a24');
INSERT OR IGNORE INTO settings(key,value) VALUES('logo','');
INSERT OR IGNORE INTO settings(key,value) VALUES('currency_label','تومان');
INSERT OR IGNORE INTO settings(key,value) VALUES('session_hours','8');
INSERT OR IGNORE INTO settings(key,value) VALUES('max_login_attempts','8');
INSERT OR IGNORE INTO settings(key,value) VALUES('lockout_minutes','5');
