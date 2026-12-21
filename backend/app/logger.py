import asyncio
import datetime as dt
import uuid
from . import config

A_COLS = [
    "request_id", "run_tag", "ts", "publisher_id", "geo", "device", "hour", "floor",
    "n_bids", "n_timeouts", "winner", "clearing_price", "filled", "latency_ms",
]
B_COLS = ["request_id", "run_tag", "bidder", "bid", "latency_ms", "timed_out"]


def build_rows(req, res, winner, price, lat):
    rid = uuid.UUID(req.request_id)
    floor = req.floor if req.floor is not None else 1.0
    a = (
        rid,
        config.RUN_TAG,
        dt.datetime.now(dt.timezone.utc),
        req.publisher_id,
        req.geo,
        req.device,
        req.hour,
        floor,
        sum(1 for r in res if r[1] is not None),
        sum(1 for r in res if r[3]),
        winner,
        price,
        winner is not None,
        lat,
    )
    b = [(rid, config.RUN_TAG, n, bid, l, to) for n, bid, l, to in res]
    return a, b


class SyncLogger:
    def __init__(self, pool):
        self.pool = pool
        self.written = 0

    async def start(self):
        pass

    async def stop(self):
        pass

    async def record(self, req, res, winner, price, lat):
        a, b = build_rows(req, res, winner, price, lat)
        async with self.pool.acquire() as c, c.transaction():
            await c.execute(
                f"INSERT INTO auctions({','.join(A_COLS)}) VALUES("
                + ",".join(f"${i + 1}" for i in range(len(A_COLS)))
                + ")",
                *a,
            )
            await c.executemany(
                f"INSERT INTO bids({','.join(B_COLS)}) VALUES($1,$2,$3,$4,$5,$6)",
                b,
            )
        self.written += 1

    def stats(self):
        return {"mode": "sync", "written": self.written}


class BatchLogger:
    def __init__(self, pool):
        self.pool = pool
        self.q = asyncio.Queue(maxsize=config.QUEUE_MAX)
        self.written = self.dropped = self.failed = 0
        self.task = None

    async def start(self):
        self.task = asyncio.create_task(self._run())

    async def record(self, req, res, winner, price, lat):
        try:
            self.q.put_nowait(build_rows(req, res, winner, price, lat))
        except asyncio.QueueFull:
            self.dropped += 1

    async def stop(self):
        await self.q.put(None)  # sentinel; waits if queue is full, which is fine at shutdown
        await self.task

    async def _flush(self, batch):
        arows = [a for a, _ in batch]
        brows = [r for _, b in batch for r in b]
        try:
            async with self.pool.acquire() as c, c.transaction():
                await c.copy_records_to_table("auctions", records=arows, columns=A_COLS)
                await c.copy_records_to_table("bids", records=brows, columns=B_COLS)
            self.written += len(batch)
        except Exception as e:
            self.failed += len(batch)
            print("flush failed:", e)

    async def _run(self):
        loop, done = asyncio.get_running_loop(), False
        while not done:
            item = await self.q.get()
            if item is None:
                break
            batch = [item]
            deadline = loop.time() + config.FLUSH_S
            while len(batch) < config.MAX_BATCH:
                t = deadline - loop.time()
                if t <= 0:
                    break
                try:
                    item = await asyncio.wait_for(self.q.get(), t)
                except asyncio.TimeoutError:
                    break
                if item is None:
                    done = True
                    break
                batch.append(item)
            await self._flush(batch)
        rest = []
        while not self.q.empty():
            it = self.q.get_nowait()
            if it is not None:
                rest.append(it)
        if rest:
            await self._flush(rest)

    def stats(self):
        return {
            "mode": "batched",
            "queue_depth": self.q.qsize(),
            "dropped": self.dropped,
            "written": self.written,
            "failed": self.failed,
        }


def make_logger(mode: str, pool):
    return SyncLogger(pool) if mode == "sync" else BatchLogger(pool)
