from fastapi import APIRouter, Depends, Request
from ..auth import require_role

router = APIRouter(prefix="/api/v1", tags=["admin"])


@router.get("/audit")
async def get_audit(request: Request, user: dict = Depends(require_role("admin"))):
    rows = await request.app.state.pool.fetch(
        "SELECT audit_id::text, actor_email, action, target_id, detail, ts "
        "FROM audit_log ORDER BY ts DESC LIMIT 30"
    )
    return [{**dict(r), "ts": r["ts"].isoformat()} for r in rows]
