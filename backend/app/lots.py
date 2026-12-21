import asyncio
import datetime as dt
import uuid
from typing import Literal
from fastapi import HTTPException, WebSocket
from pydantic import BaseModel, Field
from .floor import lookup_detail


class CreateLotRequest(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=300)
    publisher_id: str = "p1"
    geo: Literal["US", "UK", "DE", "IN"] = "US"
    device: Literal["ctv", "mobile_app", "mobile_web", "desktop"] = "ctv"
    hour: int = Field(default=20, ge=0, le=23)
    floor_cents: int | None = Field(default=None, ge=0)
    min_inc_cents: int = Field(default=100, gt=0)
    duration_s: int = Field(default=120, gt=5, le=3600)


class PlaceBidRequest(BaseModel):
    bid_id: str
    amount_cents: int = Field(gt=0)


class ProxyBidRequest(BaseModel):
    max_cents: int = Field(gt=0)


class LotHub:
    def __init__(self):
        self._conns: dict[str, set[WebSocket]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def lock_for(self, lot_id: str) -> asyncio.Lock:
        if lot_id not in self._locks:
            self._locks[lot_id] = asyncio.Lock()
        return self._locks[lot_id]

    async def connect(self, lot_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._conns.setdefault(lot_id, set()).add(ws)

    def disconnect(self, lot_id: str, ws: WebSocket) -> None:
        s = self._conns.get(lot_id)
        if s:
            s.discard(ws)

    async def broadcast(self, lot_id: str, payload: dict) -> None:
        conns = list(self._conns.get(lot_id, ()))
        dead = []
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(lot_id, ws)


hub = LotHub()


def _serialize_lot(row) -> dict:
    d = dict(row)
    d["lot_id"] = str(d["lot_id"])
    if d.get("high_bidder_id") is not None:
        d["high_bidder_id"] = str(d["high_bidder_id"])
    if d.get("ends_at") is not None:
        d["ends_at"] = d["ends_at"].isoformat()
    if d.get("created_at") is not None:
        d["created_at"] = d["created_at"].isoformat()
    d["server_now"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return d


async def _settle_lot(conn, row) -> None:
    lot_uuid = row["lot_id"]
    bid_rows = await conn.fetch(
        "SELECT user_name, max(amount_cents) AS max_c FROM lot_bids "
        "WHERE lot_id=$1 AND accepted=true GROUP BY user_name",
        lot_uuid,
    )
    n_bids = len(bid_rows)
    filled = row["high_bid_cents"] is not None
    clearing = round(row["high_bid_cents"] / 100.0, 4) if filled else None
    await conn.execute(
        """
        INSERT INTO auctions(
            request_id, run_tag, ts, publisher_id, geo, device, hour, floor,
            n_bids, n_timeouts, winner, clearing_price, filled, latency_ms
        )
        VALUES($1, 'live', now(), $2, $3, $4, $5, $6, $7, 0, $8, $9, $10, 0.0)
        ON CONFLICT (run_tag, request_id) DO NOTHING
        """,
        lot_uuid,
        row["publisher_id"],
        row["geo"],
        row["device"],
        row["hour"],
        round(row["floor_cents"] / 100.0, 4),
        n_bids,
        row["high_bidder_name"],
        clearing,
        filled,
    )
    for b in bid_rows:
        await conn.execute(
            """
            INSERT INTO bids(request_id, run_tag, bidder, bid, latency_ms, timed_out)
            VALUES($1, 'live', $2, $3, 0.0, false)
            """,
            lot_uuid,
            b["user_name"],
            round(b["max_c"] / 100.0, 4),
        )


async def _auto_close_if_expired(conn, lot_uuid: uuid.UUID):
    row = await conn.fetchrow("SELECT * FROM lots WHERE lot_id=$1 FOR UPDATE", lot_uuid)
    if not row:
        raise HTTPException(status_code=404, detail="Lot not found")
    now = dt.datetime.now(dt.timezone.utc)
    if row["status"] == "open" and row["ends_at"] and row["ends_at"] <= now:
        row = await conn.fetchrow(
            "UPDATE lots SET status='closed', version=version+1 WHERE lot_id=$1 RETURNING *",
            lot_uuid,
        )
        await _settle_lot(conn, row)
    return row


async def get_lot_snapshot(pool, lot_id: str) -> dict:
    lot_uuid = uuid.UUID(lot_id)
    async with pool.acquire() as c, c.transaction():
        row = await _auto_close_if_expired(c, lot_uuid)
        bids = await c.fetch(
            "SELECT bid_id::text, user_id::text, user_name, amount_cents, ts "
            "FROM lot_bids WHERE lot_id=$1 AND accepted=true ORDER BY ts DESC LIMIT 20",
            lot_uuid,
        )
    snap = _serialize_lot(row)
    snap["bids"] = [{**dict(b), "ts": b["ts"].isoformat()} for b in bids]
    return snap


async def _apply_anti_snipe(conn, row):
    now = dt.datetime.now(dt.timezone.utc)
    ends = row["ends_at"]
    if ends and (ends - now).total_seconds() <= 5.0:
        return ends + dt.timedelta(seconds=10), True
    return ends, False


async def _run_proxies(conn, lot_uuid: uuid.UUID, row) -> tuple[object, bool]:
    """Resolve competing auto-bid proxies after a new bid or proxy update."""
    proxies = await conn.fetch(
        "SELECT user_id, user_name, max_cents FROM lot_proxies "
        "WHERE lot_id=$1 ORDER BY max_cents DESC, updated_at ASC",
        lot_uuid,
    )
    if not proxies:
        return row, False

    top = proxies[0]
    cur_high = row["high_bid_cents"]
    cur_leader = row["high_bidder_id"]
    inc = row["min_inc_cents"]
    floor_c = row["floor_cents"]

    if cur_high is None:
        target = min(top["max_cents"], floor_c)
        if top["max_cents"] < floor_c:
            return row, False
    elif cur_leader == top["user_id"]:
        return row, False
    else:
        needed = cur_high + inc
        if top["max_cents"] < needed:
            return row, False
        second_max = proxies[1]["max_cents"] if len(proxies) > 1 else cur_high
        target = min(top["max_cents"], max(needed, min(top["max_cents"], second_max + inc)))
        if len(proxies) > 1 and proxies[1]["max_cents"] == top["max_cents"]:
            target = top["max_cents"]

    new_ends, ext = await _apply_anti_snipe(conn, row)
    row = await conn.fetchrow(
        """
        UPDATE lots
        SET high_bid_cents=$2, high_bidder_id=$3, high_bidder_name=$4,
            ends_at=$5, version=version+1
        WHERE lot_id=$1 RETURNING *
        """,
        lot_uuid,
        target,
        top["user_id"],
        top["user_name"],
        new_ends,
    )
    await conn.execute(
        """
        INSERT INTO lot_bids(bid_id, lot_id, user_id, user_name, amount_cents, accepted)
        VALUES($1, $2, $3, $4, $5, true)
        """,
        uuid.uuid4(),
        lot_uuid,
        top["user_id"],
        top["user_name"],
        target,
    )
    return row, ext


async def place_bid(pool, lot_id: str, user: dict, req: PlaceBidRequest) -> dict:
    lot_uuid = uuid.UUID(lot_id)
    bid_uuid = uuid.UUID(req.bid_id)
    user_uuid = uuid.UUID(user["sub"])

    async with hub.lock_for(lot_id):
        async with pool.acquire() as c, c.transaction():
            dup = await c.fetchrow("SELECT bid_id FROM lot_bids WHERE bid_id=$1", bid_uuid)
            if dup:
                snap = await get_lot_snapshot(pool, lot_id)
                snap["duplicate"] = True
                return snap

            row = await _auto_close_if_expired(c, lot_uuid)
            if row["status"] != "open":
                raise HTTPException(status_code=409, detail=f"Lot is {row['status']}")

            min_req = (
                row["floor_cents"]
                if row["high_bid_cents"] is None
                else row["high_bid_cents"] + row["min_inc_cents"]
            )
            if req.amount_cents < min_req:
                raise HTTPException(status_code=409, detail=f"Bid must be at least {min_req} cents")

            new_ends, ext = await _apply_anti_snipe(c, row)
            row = await c.fetchrow(
                """
                UPDATE lots
                SET high_bid_cents=$2, high_bidder_id=$3, high_bidder_name=$4,
                    ends_at=$5, version=version+1
                WHERE lot_id=$1 RETURNING *
                """,
                lot_uuid,
                req.amount_cents,
                user_uuid,
                user["name"],
                new_ends,
            )
            await c.execute(
                """
                INSERT INTO lot_bids(bid_id, lot_id, user_id, user_name, amount_cents, accepted)
                VALUES($1, $2, $3, $4, $5, true)
                """,
                bid_uuid,
                lot_uuid,
                user_uuid,
                user["name"],
                req.amount_cents,
            )
            row, ext2 = await _run_proxies(c, lot_uuid, row)
            ext = ext or ext2

        snap = await get_lot_snapshot(pool, lot_id)
        snap["extended"] = ext
        await hub.broadcast(lot_id, snap)
        return snap


async def set_proxy_bid(pool, lot_id: str, user: dict, req: ProxyBidRequest) -> dict:
    lot_uuid = uuid.UUID(lot_id)
    user_uuid = uuid.UUID(user["sub"])
    async with hub.lock_for(lot_id):
        async with pool.acquire() as c, c.transaction():
            row = await _auto_close_if_expired(c, lot_uuid)
            if row["status"] != "open":
                raise HTTPException(status_code=409, detail=f"Lot is {row['status']}")
            min_req = (
                row["floor_cents"]
                if row["high_bid_cents"] is None
                else row["high_bid_cents"] + row["min_inc_cents"]
            )
            if req.max_cents < min_req and row["high_bidder_id"] != user_uuid:
                raise HTTPException(status_code=409, detail=f"Max auto-bid must be at least {min_req} cents")
            await c.execute(
                """
                INSERT INTO lot_proxies(lot_id, user_id, user_name, max_cents, updated_at)
                VALUES($1, $2, $3, $4, now())
                ON CONFLICT (lot_id, user_id)
                DO UPDATE SET max_cents=EXCLUDED.max_cents, updated_at=now()
                """,
                lot_uuid,
                user_uuid,
                user["name"],
                req.max_cents,
            )
            row, ext = await _run_proxies(c, lot_uuid, row)
        snap = await get_lot_snapshot(pool, lot_id)
        snap["extended"] = ext
        await hub.broadcast(lot_id, snap)
        return snap


async def admin_transition(pool, lot_id: str, action: str) -> dict:
    lot_uuid = uuid.UUID(lot_id)
    async with hub.lock_for(lot_id):
        async with pool.acquire() as c, c.transaction():
            row = await c.fetchrow("SELECT * FROM lots WHERE lot_id=$1 FOR UPDATE", lot_uuid)
            if not row:
                raise HTTPException(status_code=404, detail="Lot not found")
            now = dt.datetime.now(dt.timezone.utc)
            if action == "start":
                if row["status"] == "closed":
                    raise HTTPException(status_code=409, detail="Lot already closed")
                ends = now + dt.timedelta(seconds=row["duration_s"])
                await c.execute(
                    "UPDATE lots SET status='open', ends_at=$2, version=version+1 WHERE lot_id=$1",
                    lot_uuid,
                    ends,
                )
            elif action == "pause":
                if row["status"] != "open":
                    raise HTTPException(status_code=409, detail="Lot is not open")
                await c.execute(
                    "UPDATE lots SET status='paused', version=version+1 WHERE lot_id=$1",
                    lot_uuid,
                )
            elif action == "extend":
                if row["status"] != "open" or not row["ends_at"]:
                    raise HTTPException(status_code=409, detail="Lot is not open")
                await c.execute(
                    "UPDATE lots SET ends_at=ends_at + interval '30 seconds', version=version+1 WHERE lot_id=$1",
                    lot_uuid,
                )
            elif action == "close":
                if row["status"] != "closed":
                    row = await c.fetchrow(
                        "UPDATE lots SET status='closed', version=version+1 WHERE lot_id=$1 RETURNING *",
                        lot_uuid,
                    )
                    await _settle_lot(c, row)
        snap = await get_lot_snapshot(pool, lot_id)
        await hub.broadcast(lot_id, snap)
        return snap


async def ensure_seed_lots(pool) -> None:
    async with pool.acquire() as c:
        cnt = await c.fetchval("SELECT count(*) FROM lots")
        if cnt and cnt > 0:
            return
        d1 = lookup_detail("p8", "US", "ctv", 20)
        d2 = lookup_detail("p3", "UK", "mobile_app", 19)
        seeds = [
            (
                uuid.UUID("00000000-0000-4000-8000-000000000101"),
                "StreamTV US CTV Prime (20:00)",
                "Connected TV pre-roll slot in US evening peak.",
                "p8", "US", "ctv", 20,
                int(round(d1["floor"] * 100)),
                d1["p_fill"],
                d1["expected_revenue"],
                100, 120,
            ),
            (
                uuid.UUID("00000000-0000-4000-8000-000000000102"),
                "GameZone UK Mobile App (19:00)",
                "In-app interstitials across UK mobile gamers.",
                "p3", "UK", "mobile_app", 19,
                int(round(d2["floor"] * 100)),
                d2["p_fill"],
                d2["expected_revenue"],
                50, 120,
            ),
        ]
        for lid, title, desc, pub, geo, dev, hr, floor_c, pf, er, inc_c, dur in seeds:
            await c.execute(
                """
                INSERT INTO lots(
                    lot_id, title, description, publisher_id, geo, device, hour,
                    floor_cents, expected_p_fill, expected_rev, min_inc_cents, duration_s, status
                )
                VALUES($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, 'pending')
                ON CONFLICT (lot_id) DO NOTHING
                """,
                lid, title, desc, pub, geo, dev, hr, floor_c, pf, er, inc_c, dur,
            )
