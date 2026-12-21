import asyncio
import datetime as dt
import uuid
from fastapi import HTTPException, WebSocket
from pydantic import BaseModel, Field


class CreateLotRequest(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=300)
    floor_cents: int = Field(ge=0)
    min_inc_cents: int = Field(default=100, gt=0)
    duration_s: int = Field(default=120, gt=5, le=3600)


class PlaceBidRequest(BaseModel):
    bid_id: str
    amount_cents: int = Field(gt=0)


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
                raise HTTPException(
                    status_code=409,
                    detail=f"Bid must be at least {min_req} cents",
                )

            now = dt.datetime.now(dt.timezone.utc)
            new_ends = row["ends_at"]
            extended = False
            if new_ends and (new_ends - now).total_seconds() <= 5.0:
                new_ends = new_ends + dt.timedelta(seconds=10)
                extended = True

            await c.execute(
                """
                UPDATE lots
                SET high_bid_cents=$2, high_bidder_id=$3, high_bidder_name=$4,
                    ends_at=$5, version=version+1
                WHERE lot_id=$1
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

        snap = await get_lot_snapshot(pool, lot_id)
        snap["extended"] = extended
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
                    await c.execute(
                        "UPDATE lots SET status='closed', version=version+1 WHERE lot_id=$1",
                        lot_uuid,
                    )
        snap = await get_lot_snapshot(pool, lot_id)
        await hub.broadcast(lot_id, snap)
        return snap


async def ensure_seed_lots(pool) -> None:
    async with pool.acquire() as c:
        cnt = await c.fetchval("SELECT count(*) FROM lots")
        if cnt and cnt > 0:
            return
        seeds = [
            (
                uuid.UUID("00000000-0000-4000-8000-000000000101"),
                "US CTV Prime Slot (20:00)",
                "High-demand connected TV inventory, 30-second pre-roll.",
                1000,
                100,
                120,
            ),
            (
                uuid.UUID("00000000-0000-4000-8000-000000000102"),
                "UK Mobile App Evening Bundle",
                "In-app interstitials across UK publishers, 18:00-22:00.",
                500,
                50,
                120,
            ),
        ]
        for lid, title, desc, floor_c, inc_c, dur in seeds:
            await c.execute(
                """
                INSERT INTO lots(lot_id, title, description, floor_cents, min_inc_cents, duration_s, status)
                VALUES($1, $2, $3, $4, $5, $6, 'pending')
                ON CONFLICT (lot_id) DO NOTHING
                """,
                lid,
                title,
                desc,
                floor_c,
                inc_c,
                dur,
            )
