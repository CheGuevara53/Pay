-- Универсальные сессии (заменяют staff_sessions)
CREATE TABLE IF NOT EXISTS auth_sessions (
    id            BIGSERIAL PRIMARY KEY,
    subject_type  VARCHAR(16) NOT NULL,   -- staff | merchant | trader
    subject_id    BIGINT      NOT NULL,
    token_hash    VARCHAR(64) NOT NULL UNIQUE,
    ip            VARCHAR(64),
    user_agent    VARCHAR(512),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at    TIMESTAMPTZ NOT NULL,
    revoked_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_subject
    ON auth_sessions(subject_type, subject_id);

CREATE TABLE IF NOT EXISTS merchants (
    id             BIGSERIAL PRIMARY KEY,
    email          VARCHAR(255) NOT NULL UNIQUE,
    password_hash  VARCHAR(255) NOT NULL,
    name           VARCHAR(255) NOT NULL,
    company_name   VARCHAR(255),
    status         VARCHAR(16)  NOT NULL DEFAULT 'active',   -- active | blocked
    kyc_status     VARCHAR(16)  NOT NULL DEFAULT 'none',     -- none|pending|approved|rejected
    created_by     BIGINT REFERENCES staff(id),
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_merchants_status ON merchants(status);

CREATE TABLE IF NOT EXISTS traders (
    id             BIGSERIAL PRIMARY KEY,
    email          VARCHAR(255) NOT NULL UNIQUE,
    password_hash  VARCHAR(255) NOT NULL,
    name           VARCHAR(255) NOT NULL,
    status         VARCHAR(16)  NOT NULL DEFAULT 'active',
    kyc_status     VARCHAR(16)  NOT NULL DEFAULT 'none',
    created_by     BIGINT REFERENCES staff(id),
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_traders_status ON traders(status);