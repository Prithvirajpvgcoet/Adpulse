-- run: psql -v tag=optimized -f sql/analytics.sql   (psql variable :'tag')

-- Q1 fill rate and revenue per publisher (JOIN)
SELECT p.publisher_id, p.name, p.tier, count(*) AS auctions,
       round(avg(a.filled::int)::numeric, 4) AS fill_rate,
       round(sum(coalesce(a.clearing_price, 0))::numeric, 2) AS revenue
FROM auctions a JOIN publishers p USING (publisher_id)
WHERE a.run_tag = :'tag'
GROUP BY 1, 2, 3
ORDER BY revenue DESC;

-- Q2 revenue by geo x device with subtotals (ROLLUP)
SELECT geo, device, count(*) AS auctions,
       round(sum(coalesce(clearing_price, 0))::numeric, 2) AS revenue
FROM auctions
WHERE run_tag = :'tag'
GROUP BY ROLLUP (geo, device)
ORDER BY geo NULLS LAST, device NULLS LAST;

-- Q3 server-side latency percentiles per run (ordered-set aggregate)
SELECT run_tag, count(*) AS n,
       percentile_cont(0.50) WITHIN GROUP (ORDER BY latency_ms) AS p50,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
       percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms) AS p99
FROM auctions
WHERE run_tag IN ('baseline', 'concurrent', 'optimized')
GROUP BY run_tag
ORDER BY p99;

-- Q4 top 3 publishers per geo by revenue (window function)
WITH r AS (
    SELECT geo, publisher_id, sum(coalesce(clearing_price, 0)) AS rev
    FROM auctions
    WHERE run_tag = :'tag'
    GROUP BY geo, publisher_id
)
SELECT *
FROM (
    SELECT r.*, RANK() OVER (PARTITION BY geo ORDER BY rev DESC) AS rk
    FROM r
) x
WHERE rk <= 3
ORDER BY geo, rk;

-- Q5 bidder win rate and timeout rate (JOIN bids to auctions)
SELECT b.bidder, count(*) AS calls,
       round(avg(b.timed_out::int)::numeric, 4) AS timeout_rate,
       round(avg((a.winner = b.bidder)::int)::numeric, 4) AS win_rate
FROM bids b
JOIN auctions a ON a.run_tag = b.run_tag AND a.request_id = b.request_id
WHERE b.run_tag = :'tag'
GROUP BY b.bidder
ORDER BY b.bidder;

-- Q6 per-minute fill rate and drops of more than 10 points (LAG)
WITH m AS (
    SELECT date_trunc('minute', ts) AS minute, 100 * avg(filled::int) AS fill
    FROM auctions
    WHERE run_tag = :'tag'
    GROUP BY 1
)
SELECT minute,
       round(fill::numeric, 1) AS fill_pct,
       round((fill - lag(fill) OVER w)::numeric, 1) AS delta_pts,
       (fill - lag(fill) OVER w) < -10 AS dropped_flag
FROM m
WINDOW w AS (ORDER BY minute)
ORDER BY minute;
