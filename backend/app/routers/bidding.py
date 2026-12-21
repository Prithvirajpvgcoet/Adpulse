import time
from fastapi import APIRouter, Request
from .. import config
from ..auction import run_auction
from ..floor import lookup as floor_lookup, lookup_detail
from ..models import BidRequest, BidResponse, BidderDetail

router = APIRouter(tags=["bidding"])


@router.post("/bid", response_model=BidResponse, response_model_exclude_none=True)
async def bid(req: BidRequest, request: Request, debug: bool = False):
    if req.floor is None:
        if config.FLOOR_MODE == "model":
            req.floor = floor_lookup(req.publisher_id, req.geo, req.device, req.hour)
        else:
            req.floor = 1.0
    t0 = time.perf_counter()
    res, winner, price = await run_auction(req, config.MODE)
    lat = (time.perf_counter() - t0) * 1000
    await request.app.state.log.record(req, res, winner, price, lat)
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


@router.get("/recommend-floor")
async def recommend_floor(publisher_id: str, geo: str, device: str, hour: int):
    return lookup_detail(publisher_id, geo, device, hour)


@router.get("/stats")
async def stats(request: Request):
    return request.app.state.log.stats()


@router.get("/health")
async def health():
    return {"ok": True}
