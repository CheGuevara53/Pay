CREATE TABLE IF NOT EXISTS currency_pairs (
    id BIGSERIAL PRIMARY KEY,
    base VARCHAR(16) NOT NULL,
    quote VARCHAR(16) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT true,
    UNIQUE(base, quote)
);
INSERT INTO currency_pairs (base, quote) VALUES ('USDT', 'RUB') ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS rate_providers (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(128) NOT NULL,
    type VARCHAR(16) NOT NULL CHECK (type IN ('api','url','manual')),
    endpoint_url TEXT,
    http_method VARCHAR(8) DEFAULT 'GET',
    headers JSONB,
    response_path TEXT,
    extract_regex TEXT,
    refresh_interval_sec INT DEFAULT 60,
    min_value NUMERIC(24,8),
    max_value NUMERIC(24,8),
    enabled BOOLEAN NOT NULL DEFAULT true,
    last_fetched_at TIMESTAMPTZ,
    last_value NUMERIC(24,8),
    last_error TEXT,
    created_by BIGINT REFERENCES staff(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS provider_pairs (
    id BIGSERIAL PRIMARY KEY,
    provider_id BIGINT NOT NULL REFERENCES rate_providers(id) ON DELETE CASCADE,
    pair_id BIGINT NOT NULL REFERENCES currency_pairs(id) ON DELETE CASCADE,
    priority INT NOT NULL DEFAULT 0,
    UNIQUE(provider_id, pair_id)
);

CREATE TABLE IF NOT EXISTS base_rates (
    pair_id BIGINT PRIMARY KEY REFERENCES currency_pairs(id) ON DELETE CASCADE,
    rate NUMERIC(24,8) NOT NULL,
    provider_id BIGINT REFERENCES rate_providers(id) ON DELETE SET NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_stale BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS user_markups (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    user_type VARCHAR(16) NOT NULL CHECK (user_type IN ('merchant','trader')),
    pair_id BIGINT NOT NULL REFERENCES currency_pairs(id) ON DELETE CASCADE,
    markup_bps INT NOT NULL,
    valid_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_until TIMESTAMPTZ,
    created_by BIGINT REFERENCES staff(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_user_markups_user ON user_markups(user_type, user_id, pair_id);

CREATE TABLE IF NOT EXISTS rate_history (
    id BIGSERIAL PRIMARY KEY,
    pair_id BIGINT NOT NULL REFERENCES currency_pairs(id) ON DELETE CASCADE,
    rate NUMERIC(24,8) NOT NULL,
    provider_id BIGINT REFERENCES rate_providers(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
