import uuid
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/api/v1", tags=["analytics"])


@router.get("/metrics/timeseries")
async def timeseries(request: Request, run_tag: str | None = None, minutes: int = 1440):
    rows = await request.app.state.pool.fetch(
        """
        SELECT to_char(date_trunc('minute', ts), 'HH24:MI') AS t,
               count(*)::int AS req,
               avg(filled::int)::float AS fill,
               sum(coalesce(clearing_price, 0))::float AS rev,
               percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms)::float AS p99
        FROM auctions
        WHERE ($1::text IS NULL OR run_tag = $1)
          AND ts > now() - make_interval(mins => $2)
        GROUP BY date_trunc('minute', ts)
        ORDER BY date_trunc('minute', ts)
        """,
        run_tag,
        minutes,
    )
    return [dict(r) for r in rows]


@router.get("/metrics/breakdown")
async def breakdown(request: Request, dimension: str = "all", run_tag: str | None = None):
    rows = await request.app.state.pool.fetch(
        """
        SELECT p.name AS publisher, a.publisher_id, a.geo, a.device,
               count(*)::int AS auctions,
               sum(a.filled::int)::float AS filled,
               avg(a.filled::int)::float AS fill,
               sum(coalesce(a.clearing_price, 0))::float AS revenue
        FROM auctions a
        JOIN publishers p USING (publisher_id)
        WHERE ($1::text IS NULL OR a.run_tag = $1)
        GROUP BY p.name, a.publisher_id, a.geo, a.device
        """,
        run_tag,
    )
    return [dict(r) for r in rows]


@router.get("/alerts")
async def alerts(request: Request, run_tag: str | None = None):
    rows = await request.app.state.pool.fetch(
        "SELECT bidder, avg(timed_out::int)::float AS timeout_rate "
        "FROM bids WHERE ($1::text IS NULL OR run_tag = $1) "
        "GROUP BY bidder ORDER BY bidder",
        run_tag,
    )
    return [dict(r) for r in rows]


@router.get("/requests")
async def recent_requests(request: Request, limit: int = 8):
    rows = await request.app.state.pool.fetch(
        """
        SELECT request_id::text, run_tag, ts, publisher_id, geo, device,
               floor, winner, clearing_price AS price, filled, latency_ms
        FROM auctions
        ORDER BY ts DESC LIMIT $1
        """,
        max(1, min(limit, 50)),
    )
    return [{**dict(r), "ts": r["ts"].isoformat()} for r in rows]


@router.get("/requests/{request_id}")
async def lookup_request(request_id: str, request: Request, run_tag: str | None = None):
    try:
        rid = uuid.UUID(request_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid request_id UUID")
    auc = await request.app.state.pool.fetchrow(
        """
        SELECT request_id::text, run_tag, ts, publisher_id, geo, device, hour, floor,
               winner, clearing_price AS price, filled, latency_ms
        FROM auctions
        WHERE request_id=$1 AND ($2::text IS NULL OR run_tag=$2)
        ORDER BY ts DESC LIMIT 1
        """,
        rid,
        run_tag,
    )
    if not auc:
        raise HTTPException(status_code=404, detail="Request not found")
    bids = await request.app.state.pool.fetch(
        """
        SELECT bidder AS name, bid, latency_ms, timed_out
        FROM bids
        WHERE request_id=$1 AND run_tag=$2
        ORDER BY bidder
        """,
        rid,
        auc["run_tag"],
    )
    d = dict(auc)
    d["ts"] = d["ts"].isoformat()
    d["bidders"] = [dict(b) for b in bids]
    return d


@router.get("/metrics/compare")
async def compare_runs(request: Request):
    rows = await request.app.state.pool.fetch(
        """
        SELECT run_tag,
               count(*)::int AS auctions,
               avg(filled::int)::float AS fill_rate,
               avg(clearing_price) FILTER (WHERE filled)::float AS avg_price,
               percentile_cont(0.50) WITHIN GROUP (ORDER BY latency_ms)::float AS p50_ms,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::float AS p95_ms,
               percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms)::float AS p99_ms
        FROM auctions
        GROUP BY run_tag
        ORDER BY max(ts) DESC
        """
    )
    return [dict(r) for r in rows]
