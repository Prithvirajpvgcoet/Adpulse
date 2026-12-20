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
