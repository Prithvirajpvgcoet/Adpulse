from contextlib import asynccontextmanager
import os
import time
import uuid
import asyncpg
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from . import config
from .auction import run_auction
from .auth import (
    LoginRequest,
    RegisterRequest,
    create_token,
    ensure_seed_users,
    get_current_user,
    hash_password,
    record_audit,
    require_role,
    verify_password,
)
from .floor import lookup as floor_lookup, lookup_detail
from .logger import make_logger
from .lots import (
    CreateLotRequest,
    PlaceBidRequest,
    _serialize_lot,
    admin_transition,
    ensure_seed_lots,
    get_lot_snapshot,
    hub as lot_hub,
    place_bid,
)
from .models import BidRequest, BidResponse, BidderDetail


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await asyncpg.create_pool(config.DB_DSN, min_size=5, max_size=20)
    app.state.pool = pool
    await ensure_seed_users(pool)
    await ensure_seed_lots(pool)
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
    return lookup_detail(publisher_id, geo, device, hour)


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


@app.post("/auth/register")
async def auth_register(req: RegisterRequest):
    uid = uuid.uuid4()
    pw_hash = hash_password(req.password)
    try:
        await app.state.pool.execute(
            "INSERT INTO users(user_id, email, name, password_hash, role) VALUES($1, $2, $3, $4, 'customer')",
            uid,
            req.email.lower().strip(),
            req.name.strip(),
            pw_hash,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(status_code=409, detail="Email already registered")
    token = create_token(str(uid), req.email.lower().strip(), req.name.strip(), "customer")
    return {"token": token, "user": {"user_id": str(uid), "email": req.email.lower().strip(), "name": req.name.strip(), "role": "customer"}}


@app.post("/auth/login")
async def auth_login(req: LoginRequest):
    row = await app.state.pool.fetchrow(
        "SELECT user_id, email, name, password_hash, role FROM users WHERE email=$1",
        req.email.lower().strip(),
    )
    if not row or not verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_token(str(row["user_id"]), row["email"], row["name"], row["role"])
    return {"token": token, "user": {"user_id": str(row["user_id"]), "email": row["email"], "name": row["name"], "role": row["role"]}}


@app.get("/auth/me")
async def auth_me(user: dict = Depends(get_current_user)):
    return {"user_id": user["sub"], "email": user["email"], "name": user["name"], "role": user["role"]}


@app.get("/api/v1/lots")
async def list_lots():
    rows = await app.state.pool.fetch("SELECT * FROM lots ORDER BY created_at DESC")
    return [_serialize_lot(r) for r in rows]


@app.post("/api/v1/lots")
async def create_lot(req: CreateLotRequest, user: dict = Depends(require_role("admin"))):
    lid = uuid.uuid4()
    row = await app.state.pool.fetchrow(
        """
        INSERT INTO lots(lot_id, title, description, floor_cents, min_inc_cents, duration_s, status)
        VALUES($1, $2, $3, $4, $5, $6, 'pending')
        RETURNING *
        """,
        lid,
        req.title.strip(),
        req.description.strip(),
        req.floor_cents,
        req.min_inc_cents,
        req.duration_s,
    )
    await record_audit(app.state.pool, user, "lot.create", str(lid), req.title.strip())
    return _serialize_lot(row)


@app.get("/api/v1/lots/{lot_id}")
async def get_lot(lot_id: str):
    return await get_lot_snapshot(app.state.pool, lot_id)


@app.post("/api/v1/lots/{lot_id}/bid")
async def bid_lot(lot_id: str, req: PlaceBidRequest, user: dict = Depends(require_role("customer", "admin"))):
    return await place_bid(app.state.pool, lot_id, user, req)


@app.post("/api/v1/lots/{lot_id}/{action}")
async def control_lot(lot_id: str, action: str, user: dict = Depends(require_role("admin"))):
    if action not in ("start", "pause", "extend", "close"):
        raise HTTPException(status_code=404, detail="Unknown action")
    snap = await admin_transition(app.state.pool, lot_id, action)
    await record_audit(app.state.pool, user, f"lot.{action}", lot_id, f"status={snap['status']}")
    return snap


@app.get("/api/v1/requests/{request_id}")
async def lookup_request(request_id: str, run_tag: str | None = None):
    try:
        rid = uuid.UUID(request_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid request_id UUID")
    auc = await app.state.pool.fetchrow(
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
    bids = await app.state.pool.fetch(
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


@app.get("/api/v1/metrics/compare")
async def compare_runs():
    rows = await app.state.pool.fetch(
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


@app.get("/api/v1/audit")
async def get_audit(user: dict = Depends(require_role("admin"))):
    rows = await app.state.pool.fetch(
        "SELECT audit_id::text, actor_email, action, target_id, detail, ts "
        "FROM audit_log ORDER BY ts DESC LIMIT 30"
    )
    return [{**dict(r), "ts": r["ts"].isoformat()} for r in rows]


@app.websocket("/ws/lots/{lot_id}")
async def ws_lot(ws: WebSocket, lot_id: str):
    await lot_hub.connect(lot_id, ws)
    try:
        snap = await get_lot_snapshot(app.state.pool, lot_id)
        await ws.send_json(snap)
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        lot_hub.disconnect(lot_id, ws)
    except Exception:
        lot_hub.disconnect(lot_id, ws)


_WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "web")
if os.path.isdir(_WEB_DIR):
    app.mount("/console", StaticFiles(directory=_WEB_DIR, html=True), name="console")
