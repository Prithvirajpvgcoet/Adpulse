import asyncio
import pytest
from app.logger import BatchLogger, build_rows
from app.models import BidRequest


class FakeConn:
    def __init__(self, store):
        self.store = store

    async def copy_records_to_table(self, table, records, columns):
        self.store[table].extend(records)


class FakeTx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeAcquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakePool:
    def __init__(self):
        self.store = {"auctions": [], "bids": []}
        self.conn = FakeConn(self.store)

    def acquire(self):
        class Ctx:
            def __init__(self, conn):
                self.conn = conn

            async def __aenter__(self):
                self.conn.transaction = lambda: FakeTx()
                return self.conn

            async def __aexit__(self, exc_type, exc, tb):
                return False

        return Ctx(self.conn)


@pytest.mark.asyncio
async def test_batch_logger_flushes_on_stop():
    pool = FakePool()
    logger = BatchLogger(pool)
    await logger.start()

    for i in range(12):
        req = BidRequest(
            request_id=f"00000000-0000-0000-0000-{i:012d}",
            publisher_id="p1",
            geo="US",
            device="ctv",
            hour=20,
            floor=1.0,
        )
        res = [("A", 1.5, 10.0, False), ("B", None, 50.0, True)]
        await logger.record(req, res, "A", 1.0, 12.3)

    await logger.stop()
    assert logger.written == 12
    assert logger.dropped == 0
    assert logger.failed == 0
    assert len(pool.store["auctions"]) == 12
    assert len(pool.store["bids"]) == 24


@pytest.mark.asyncio
async def test_batch_logger_backpressure_drops():
    pool = FakePool()
    logger = BatchLogger(pool)
    logger.q = asyncio.Queue(maxsize=2)  # do not start consumer so queue fills
    req = BidRequest(
        request_id="00000000-0000-0000-0000-000000000099",
        publisher_id="p1",
        geo="US",
        device="ctv",
        hour=20,
        floor=1.0,
    )
    res = [("A", 1.5, 10.0, False)]
    for _ in range(5):
        await logger.record(req, res, "A", 1.0, 10.0)
    assert logger.dropped == 3
