-- one-time (psql as admin)
CREATE ROLE adpulse_ro LOGIN PASSWORD 'ro_pw';
GRANT CONNECT ON DATABASE adpulse TO adpulse_ro;
GRANT USAGE ON SCHEMA public TO adpulse_ro;
GRANT SELECT ON publishers, auctions, bids TO adpulse_ro;
ALTER ROLE adpulse_ro SET statement_timeout = '2s';
ALTER ROLE adpulse_ro SET default_transaction_read_only = on;
