-- 0005_frozen_balance.sql
ALTER TABLE merchants ADD COLUMN IF NOT EXISTS frozen_balance_minor BIGINT NOT NULL DEFAULT 0;
ALTER TABLE traders ADD COLUMN IF NOT EXISTS frozen_balance_minor BIGINT NOT NULL DEFAULT 0;
