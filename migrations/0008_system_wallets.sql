
CREATE TABLE IF NOT EXISTS system_wallets (
    id BIGSERIAL PRIMARY KEY,
    currency VARCHAR(16) NOT NULL,
    network VARCHAR(32) NOT NULL,
    address TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO system_wallets (currency, network, address, enabled) 
SELECT 'USDT', 'TRC20', 'TXYZ... (Добавьте ваш кошелек)', true
WHERE NOT EXISTS (SELECT 1 FROM system_wallets);
