import asyncio
import time
from .bidders import BIDDERS
from .config import TIMEOUT_MS

T = TIMEOUT_MS / 1000


async def call_bidder(b, req, timeout_s: float):
    t0 = time.perf_counter()
    try:
        bid = await asyncio.wait_for(b.bid(req), timeout_s)  # cancels the inner task on timeout
        return b.name, bid, (time.perf_counter() - t0) * 1000, False
    except asyncio.TimeoutError:
        return b.name, None, (time.perf_counter() - t0) * 1000, True


def resolve(results, floor: float):
    valid = [(bid, name) for name, bid, _, to in results if bid is not None and bid >= floor]
    if not valid:
        return None, None
    valid.sort(key=lambda x: (-x[0], x[1]))
    top_bid, winner = valid[0]
    if len(valid) == 1:
        return winner, round(floor, 4)  # single valid bid pays the floor
    price = min(top_bid, max(valid[1][0], floor) + 0.01)  # second price + 1 cent
    return winner, round(price, 4)


async def run_auction(req, mode: str = "concurrent", bidders=BIDDERS):
    if mode == "concurrent":
        res = await asyncio.gather(*(call_bidder(b, req, T) for b in bidders))
    else:  # naive baseline: one after another
        res = [await call_bidder(b, req, T) for b in bidders]
    floor = req.floor if req.floor is not None else 1.0
    winner, price = resolve(res, floor)
    return res, winner, price
