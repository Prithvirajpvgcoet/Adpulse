import asyncio
import time
import pytest
from app.auction import resolve, run_auction
from app.bidders import BIDDERS
from app.models import BidRequest


def R(*bids):  # (name, bid, latency, timed_out)
    return [(n, b, 10.0, b is None) for n, b in bids]


def test_no_bids():
    assert resolve(R(("A", None), ("B", None)), 0.5) == (None, None)


def test_all_below_floor():
    assert resolve(R(("A", 0.3), ("B", 0.4)), 0.5) == (None, None)


def test_single_valid_pays_floor_rule():
    w, p = resolve(R(("A", 0.9), ("B", 0.2)), 0.5)
    assert w == "A" and p == pytest.approx(0.5)


def test_second_price():
    w, p = resolve(R(("A", 2.0), ("B", 1.5), ("C", 1.0)), 0.5)
    assert w == "A" and p == pytest.approx(1.51)


def test_tie_is_deterministic():
    assert resolve(R(("B", 1.0), ("A", 1.0)), 0.5)[0] == "A"


def test_floor_above_second():
    # B (0.6) is below floor (1.0) and discarded, leaving 1 valid bid -> pays floor (1.0)
    w, p = resolve(R(("A", 2.0), ("B", 0.6)), 1.0)
    assert w == "A" and p == pytest.approx(1.0)


def test_two_valid_bids_at_floor():
    # Both A (2.0) and B (1.0) >= floor (1.0) -> pays max(1.0, 1.0) + 0.01 = 1.01
    w, p = resolve(R(("A", 2.0), ("B", 1.0)), 1.0)
    assert w == "A" and p == pytest.approx(1.01)


def test_price_never_exceeds_bid():
    w, p = resolve(R(("A", 1.0), ("B", 1.0)), 0.5)
    assert p <= 1.0


class Slow:
    name = "S"

    async def bid(self, r):
        await asyncio.sleep(0.2)


class Fast:
    name = "F"

    async def bid(self, r):
        return 1.0


@pytest.mark.asyncio
async def test_timeout_dropped():
    req = BidRequest(
        request_id="00000000-0000-0000-0000-000000000001",
        publisher_id="p1",
        geo="US",
        device="ctv",
        hour=20,
        floor=0.1,
    )
    res, w, p = await run_auction(req, "concurrent", [Slow(), Fast()])
    assert w == "F" and any(r[3] for r in res)


def test_bidder_value_deterministic():
    req = BidRequest(
        request_id="00000000-0000-0000-0000-000000000002",
        publisher_id="p3",
        geo="US",
        device="ctv",
        hour=20,
        floor=1.0,
    )
    for b in BIDDERS:
        assert b.value(req) == b.value(req)


class FixedSleepBidder:
    def __init__(self, name, delay_s, val):
        self.name = name
        self.delay_s = delay_s
        self.val = val

    async def bid(self, r):
        await asyncio.sleep(self.delay_s)
        return self.val


@pytest.mark.asyncio
async def test_concurrent_faster_than_naive():
    req = BidRequest(
        request_id="00000000-0000-0000-0000-000000000003",
        publisher_id="p1",
        geo="US",
        device="ctv",
        hour=20,
        floor=0.1,
    )
    bidders = [FixedSleepBidder(n, 0.02, 1.0) for n in ("A", "B", "C", "D")]

    t0 = time.perf_counter()
    await run_auction(req, "concurrent", bidders)
    t_conc = time.perf_counter() - t0

    t0 = time.perf_counter()
    await run_auction(req, "naive", bidders)
    t_naive = time.perf_counter() - t0

    assert t_conc < t_naive * 0.6
