import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from ..auth import get_current_user, record_audit, require_role
from ..floor import lookup_detail
from ..lots import (
    CreateLotRequest,
    PlaceBidRequest,
    ProxyBidRequest,
    _serialize_lot,
    admin_transition,
    get_lot_snapshot,
    hub as lot_hub,
    place_bid,
    set_proxy_bid,
)

router = APIRouter(tags=["lots"])


@router.get("/api/v1/lots")
async def list_lots(request: Request):
    rows = await request.app.state.pool.fetch("SELECT * FROM lots ORDER BY created_at DESC")
    return [_serialize_lot(r) for r in rows]


@router.post("/api/v1/lots")
async def create_lot(
    req: CreateLotRequest,
    request: Request,
    user: dict = Depends(require_role("admin")),
):
    lid = uuid.uuid4()
    rec = lookup_detail(req.publisher_id, req.geo, req.device, req.hour)
    floor_c = req.floor_cents if req.floor_cents is not None else int(round(rec["floor"] * 100))
    row = await request.app.state.pool.fetchrow(
        """
        INSERT INTO lots(
            lot_id, title, description, publisher_id, geo, device, hour,
            floor_cents, expected_p_fill, expected_rev, min_inc_cents, duration_s, status
        )
        VALUES($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, 'pending')
        RETURNING *
        """,
        lid,
        req.title.strip(),
        req.description.strip(),
        req.publisher_id,
        req.geo,
        req.device,
        req.hour,
        floor_c,
        rec["p_fill"],
        rec["expected_revenue"],
        req.min_inc_cents,
        req.duration_s,
    )
    await record_audit(
        request.app.state.pool,
        user,
        "lot.create",
        str(lid),
        f"{req.title.strip()} ({req.publisher_id}/{req.geo}/{req.device}) floor=${floor_c/100:.2f}",
    )
    return _serialize_lot(row)


@router.get("/api/v1/lots/{lot_id}")
async def get_lot(lot_id: str, request: Request):
    return await get_lot_snapshot(request.app.state.pool, lot_id)


@router.post("/api/v1/lots/{lot_id}/bid")
async def bid_lot(
    lot_id: str,
    req: PlaceBidRequest,
    request: Request,
    user: dict = Depends(require_role("customer", "admin")),
):
    return await place_bid(request.app.state.pool, lot_id, user, req)


@router.post("/api/v1/lots/{lot_id}/proxy")
async def proxy_lot(
    lot_id: str,
    req: ProxyBidRequest,
    request: Request,
    user: dict = Depends(require_role("customer", "admin")),
):
    return await set_proxy_bid(request.app.state.pool, lot_id, user, req)


@router.get("/api/v1/my-bids")
async def my_bids(request: Request, user: dict = Depends(get_current_user)):
    uid = uuid.UUID(user["sub"])
    rows = await request.app.state.pool.fetch(
        """
        SELECT l.lot_id::text, l.title, l.publisher_id, l.geo, l.device, l.status,
               l.high_bid_cents, l.high_bidder_id::text, l.high_bidder_name,
               max(b.amount_cents)::int AS my_max_bid_cents,
               p.max_cents AS my_proxy_cents,
               max(b.ts) AS last_bid_at
        FROM lot_bids b
        JOIN lots l USING (lot_id)
        LEFT JOIN lot_proxies p ON p.lot_id = l.lot_id AND p.user_id = $1
        WHERE b.user_id = $1 AND b.accepted = true
        GROUP BY l.lot_id, l.title, l.publisher_id, l.geo, l.device, l.status,
                 l.high_bid_cents, l.high_bidder_id, l.high_bidder_name, p.max_cents
        ORDER BY max(b.ts) DESC
        """,
        uid,
    )
    out = []
    for r in rows:
        d = dict(r)
        d["last_bid_at"] = d["last_bid_at"].isoformat() if d.get("last_bid_at") else None
        if d["status"] == "closed":
            d["outcome"] = "Won" if d["high_bidder_id"] == user["sub"] else "Lost"
        else:
            d["outcome"] = "Leading" if d["high_bidder_id"] == user["sub"] else "Outbid"
        out.append(d)
    return out


@router.get("/api/v1/forecast")
async def bid_forecast(
    request: Request,
    publisher_id: str,
    geo: str,
    device: str,
    hour: int,
    bid: float,
):
    rec = lookup_detail(publisher_id, geo, device, hour)
    row = await request.app.state.pool.fetchrow(
        """
        SELECT count(*)::int AS sample_n,
               avg((clearing_price <= $5)::int)::float AS hist_win_rate
        FROM auctions
        WHERE filled = true AND geo = $1 AND device = $2
        """,
        geo,
        device,
    )
    return {
        "recommended_floor": rec["floor"],
        "model_p_fill": rec["p_fill"],
        "sample_n": row["sample_n"] if row else 0,
        "hist_win_rate": row["hist_win_rate"] if row else None,
        "bid": bid,
    }


@router.post("/api/v1/lots/{lot_id}/{action}")
async def control_lot(
    lot_id: str,
    action: str,
    request: Request,
    user: dict = Depends(require_role("admin")),
):
    if action not in ("start", "pause", "extend", "close"):
        raise HTTPException(status_code=404, detail="Unknown action")
    snap = await admin_transition(request.app.state.pool, lot_id, action)
    await record_audit(request.app.state.pool, user, f"lot.{action}", lot_id, f"status={snap['status']}")
    return snap


@router.websocket("/ws/lots/{lot_id}")
async def ws_lot(ws: WebSocket, lot_id: str):
    await lot_hub.connect(lot_id, ws)
    try:
        snap = await get_lot_snapshot(ws.app.state.pool, lot_id)
        await ws.send_json(snap)
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        lot_hub.disconnect(lot_id, ws)
    except Exception:
        lot_hub.disconnect(lot_id, ws)
