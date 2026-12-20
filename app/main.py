from contextlib import asynccontextmanager
import time
import asyncpg
from fastapi import FastAPI
from . import config
from .auction import run_auction
from .floor import lookup as floor_lookup, lookup_with_source
from .logger import make_logger
from .models import BidRequest, BidResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await asyncpg.create_pool(config.DB_DSN, min_size=5, max_size=20)
    app.state.log = make_logger(config.LOG_MODE, pool)
    await app.state.log.start()
    yield
    await app.state.log.stop()  # flush remaining rows BEFORE closing the pool
    await pool.close()


app = FastAPI(lifespan=lifespan)


@app.post("/bid", response_model=BidResponse)
async def bid(req: BidRequest):
    if req.floor is None:
        if config.FLOOR_MODE == "model":
            req.floor = floor_lookup(req.publisher_id, req.geo, req.device, req.hour)
        else:
            req.floor = 1.0
    t0 = time.perf_counter()
    res, winner, price = await run_auction(req, config.MODE)
    lat = (time.perf_counter() - t0) * 1000
    await app.state.log.record(req, res, winner, price, lat)
    return BidResponse(filled=winner is not None, winner=winner, price=price, latency_ms=lat)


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
