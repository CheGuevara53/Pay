-- 0006_trader_settings.sql
ALTER TABLE traders ADD COLUMN IF NOT EXISTS hold_time_hours INT NOT NULL DEFAULT 24;

CREATE TABLE IF NOT EXISTS trader_merchants (
    id BIGSERIAL PRIMARY KEY,
    trader_id BIGINT NOT NULL REFERENCES traders(id) ON DELETE CASCADE,
    merchant_id BIGINT NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    enabled BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(trader_id, merchant_id)
);
CREATE INDEX IF NOT EXISTS idx_trader_merchants ON trader_merchants(trader_id);
