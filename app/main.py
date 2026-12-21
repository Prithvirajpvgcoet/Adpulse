from contextlib import asynccontextmanager
import os
import time
import asyncpg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from . import config
from .auction import run_auction
from .floor import lookup as floor_lookup, lookup_with_source
from .logger import make_logger
from .models import BidRequest, BidResponse, BidderDetail


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await asyncpg.create_pool(config.DB_DSN, min_size=5, max_size=20)
    app.state.pool = pool
    app.state.log = make_logger(config.LOG_MODE, pool)
    await app.state.log.start()
    yield
    await app.state.log.stop()  # flush remaining rows BEFORE closing the pool
    await pool.close()


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500", "http://127.0.0.1:5500", "null"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.post("/bid", response_model=BidResponse, response_model_exclude_none=True)
async def bid(req: BidRequest, debug: bool = False):
    if req.floor is None:
        if config.FLOOR_MODE == "model":
            req.floor = floor_lookup(req.publisher_id, req.geo, req.device, req.hour)
        else:
            req.floor = 1.0
    t0 = time.perf_counter()
    res, winner, price = await run_auction(req, config.MODE)
    lat = (time.perf_counter() - t0) * 1000
    await app.state.log.record(req, res, winner, price, lat)
    detail = (
        [BidderDetail(name=n, bid=b, latency_ms=l, timed_out=to) for n, b, l, to in res]
        if debug
        else None
    )
    return BidResponse(
        filled=winner is not None,
        winner=winner,
        price=price,
        latency_ms=lat,
        bidders=detail,
    )


@app.get("/recommend-floor")
async def recommend_floor(publisher_id: str, geo: str, device: str, hour: int):
    fl, source = lookup_with_source(publisher_id, geo, device, hour)
    return {"floor": fl, "source": source}


@app.get("/stats")
async def stats():
    return app.state.log.stats()


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/api/v1/metrics/timeseries")
async def timeseries(run_tag: str | None = None, minutes: int = 60):
    rows = await app.state.pool.fetch(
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


@app.get("/api/v1/metrics/breakdown")
async def breakdown(dimension: str = "all", run_tag: str | None = None):
    rows = await app.state.pool.fetch(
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


@app.get("/api/v1/alerts")
async def alerts(run_tag: str | None = None):
    rows = await app.state.pool.fetch(
        "SELECT bidder, avg(timed_out::int)::float AS timeout_rate "
        "FROM bids WHERE ($1::text IS NULL OR run_tag = $1) "
        "GROUP BY bidder ORDER BY bidder",
        run_tag,
    )
    return [dict(r) for r in rows]


_WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "web")
if os.path.isdir(_WEB_DIR):
    app.mount("/console", StaticFiles(directory=_WEB_DIR, html=True), name="console")
