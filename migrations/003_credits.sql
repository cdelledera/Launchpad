ALTER TABLE jobs ADD COLUMN credit_status TEXT;
ALTER TABLE jobs ADD COLUMN credit_payer TEXT;
ALTER TABLE jobs ADD COLUMN credit_reserved INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN credit_charged INTEGER;
CREATE TABLE credit_wallets (
    ws TEXT PRIMARY KEY REFERENCES spaces(id) ON DELETE CASCADE,
    available BIGINT NOT NULL DEFAULT 0 CHECK(available >= 0)
);
CREATE TABLE credit_entries (
    id TEXT PRIMARY KEY, ws TEXT NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
    job_id TEXT, kind TEXT NOT NULL, amount BIGINT NOT NULL, created DOUBLE PRECISION NOT NULL,
    UNIQUE(job_id, kind)
);
CREATE TABLE scrape_requests (
    ws TEXT NOT NULL REFERENCES spaces(id) ON DELETE CASCADE, nonce TEXT NOT NULL,
    config TEXT NOT NULL, job_id TEXT NOT NULL, PRIMARY KEY(ws, nonce)
);
