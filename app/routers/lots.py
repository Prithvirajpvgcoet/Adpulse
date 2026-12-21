import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from ..auth import record_audit, require_role
from ..lots import (
    CreateLotRequest,
    PlaceBidRequest,
    _serialize_lot,
    admin_transition,
    get_lot_snapshot,
    hub as lot_hub,
    place_bid,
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
    row = await request.app.state.pool.fetchrow(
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
    await record_audit(request.app.state.pool, user, "lot.create", str(lid), req.title.strip())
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
