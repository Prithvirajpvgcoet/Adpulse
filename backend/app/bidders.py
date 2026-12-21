import asyncio
import math
import random
from dataclasses import dataclass

GEO = {"US": 1.6, "UK": 1.3, "DE": 1.2, "IN": 0.5}
DEV = {"ctv": 1.8, "mobile_app": 1.3, "mobile_web": 1.0, "desktop": 0.9}
PUB = {f"p{i}": 0.8 + 0.05 * (i - 1) for i in range(1, 11)}  # 0.80 .. 1.25


def hour_mult(h: int) -> float:
    return 1.25 if 18 <= h <= 22 else 1.0


@dataclass
class Bidder:
    name: str
    base: float
    no_bid_p: float

    def value(self, req) -> float | None:
        r = random.Random(f"{req.request_id}-{self.name}")  # deterministic stream
        if r.random() < self.no_bid_p:
            return None
        m = GEO[req.geo] * DEV[req.device] * hour_mult(req.hour) * PUB[req.publisher_id]
        return round(self.base * m * r.lognormvariate(0, 0.35), 4)

    def latency_s(self) -> float:  # unseeded on purpose
        if random.random() < 0.03:
            return random.uniform(0.080, 0.150)
        return min(0.045, random.lognormvariate(math.log(0.020), 0.35))

    async def bid(self, req) -> float | None:
        await asyncio.sleep(self.latency_s())
        return self.value(req)


BIDDERS = [
    Bidder("A", 1.0, 0.10),
    Bidder("B", 0.9, 0.20),
    Bidder("C", 1.1, 0.15),
    Bidder("D", 0.8, 0.30),
]
