-- sql/schema.sql
CREATE TABLE IF NOT EXISTS publishers(
    publisher_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    tier TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auctions(
    request_id UUID NOT NULL,
    run_tag TEXT NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT now(),
    publisher_id TEXT NOT NULL REFERENCES publishers,
    geo TEXT NOT NULL,
    device TEXT NOT NULL,
    hour SMALLINT NOT NULL,
    floor DOUBLE PRECISION NOT NULL,
    n_bids SMALLINT NOT NULL,
    n_timeouts SMALLINT NOT NULL,
    winner TEXT,
    clearing_price DOUBLE PRECISION,
    filled BOOLEAN NOT NULL,
    latency_ms REAL NOT NULL,
    PRIMARY KEY (run_tag, request_id)
);

CREATE TABLE IF NOT EXISTS bids(
    request_id UUID NOT NULL,
    run_tag TEXT NOT NULL,
    bidder TEXT NOT NULL,
    bid DOUBLE PRECISION,
    latency_ms REAL NOT NULL,
    timed_out BOOLEAN NOT NULL,
    FOREIGN KEY (run_tag, request_id) REFERENCES auctions
);

CREATE INDEX IF NOT EXISTS ix_auc_pub_ts ON auctions(publisher_id, ts);
CREATE INDEX IF NOT EXISTS ix_auc_tag ON auctions(run_tag);
CREATE INDEX IF NOT EXISTS ix_bids_req ON bids(run_tag, request_id);

INSERT INTO publishers VALUES
    ('p1', 'NewsDaily', 'premium'),
    ('p2', 'SportsHub', 'premium'),
    ('p3', 'GameZone', 'mid'),
    ('p4', 'CookBook', 'mid'),
    ('p5', 'TechBlog', 'mid'),
    ('p6', 'CityGuide', 'long_tail'),
    ('p7', 'MemeFeed', 'long_tail'),
    ('p8', 'StreamTV', 'premium'),
    ('p9', 'AppNest', 'mid'),
    ('p10', 'QuizTime', 'long_tail')
ON CONFLICT DO NOTHING;


CREATE TABLE IF NOT EXISTS users(
    user_id UUID PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('customer', 'admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS lots(
    lot_id UUID PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    floor_cents INT NOT NULL CHECK (floor_cents >= 0),
    min_inc_cents INT NOT NULL DEFAULT 100 CHECK (min_inc_cents > 0),
    duration_s INT NOT NULL DEFAULT 120 CHECK (duration_s > 0),
    high_bid_cents INT,
    high_bidder_id UUID REFERENCES users(user_id),
    high_bidder_name TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'open', 'paused', 'closed')),
    ends_at TIMESTAMPTZ,
    version INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS lot_bids(
    bid_id UUID PRIMARY KEY,
    lot_id UUID NOT NULL REFERENCES lots(lot_id),
    user_id UUID NOT NULL REFERENCES users(user_id),
    user_name TEXT NOT NULL,
    amount_cents INT NOT NULL,
    accepted BOOLEAN NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_lot_bids_lot_ts ON lot_bids(lot_id, ts DESC);

CREATE TABLE IF NOT EXISTS audit_log(
    audit_id UUID PRIMARY KEY,
    actor_id UUID REFERENCES users(user_id),
    actor_email TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    ts TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit_log(ts DESC);

ALTER TABLE lots ADD COLUMN IF NOT EXISTS publisher_id TEXT NOT NULL DEFAULT 'p1' REFERENCES publishers;
ALTER TABLE lots ADD COLUMN IF NOT EXISTS geo TEXT NOT NULL DEFAULT 'US';
ALTER TABLE lots ADD COLUMN IF NOT EXISTS device TEXT NOT NULL DEFAULT 'ctv';
ALTER TABLE lots ADD COLUMN IF NOT EXISTS hour SMALLINT NOT NULL DEFAULT 20;
ALTER TABLE lots ADD COLUMN IF NOT EXISTS expected_p_fill DOUBLE PRECISION;
ALTER TABLE lots ADD COLUMN IF NOT EXISTS expected_rev DOUBLE PRECISION;

CREATE TABLE IF NOT EXISTS lot_proxies(
    lot_id UUID NOT NULL REFERENCES lots(lot_id),
    user_id UUID NOT NULL REFERENCES users(user_id),
    user_name TEXT NOT NULL,
    max_cents INT NOT NULL CHECK (max_cents > 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (lot_id, user_id)
);
