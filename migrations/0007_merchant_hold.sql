-- 0007_merchant_hold.sql
ALTER TABLE merchants ADD COLUMN IF NOT EXISTS hold_time_hours INT NOT NULL DEFAULT 24;
