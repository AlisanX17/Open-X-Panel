-- Reseller / partner admins with volume quota
-- Role 'reseller' can only manage users they created, within their volume quota.

-- SQLite does not support ALTER COLUMN easily; recreate constraint via new table pattern is heavy.
-- We keep role as TEXT and enforce allowed values in application code.
-- Add quota columns (0 = unlimited).

ALTER TABLE admins ADD COLUMN volume_quota_bytes INTEGER NOT NULL DEFAULT 0;
ALTER TABLE admins ADD COLUMN notes TEXT NOT NULL DEFAULT '';

-- Index for ownership filtering on vpn_users
CREATE INDEX IF NOT EXISTS idx_vpn_users_created_by ON vpn_users(created_by);
