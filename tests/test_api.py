import httpx
import pytest
from app.main import app


class StubLogger:
    def __init__(self):
        self.records = []

    async def record(self, req, res, winner, price, lat):
        self.records.append((req.request_id, req.floor, winner, price, lat))

    def stats(self):
        return {"mode": "stub", "written": len(self.records)}


@pytest.mark.asyncio
async def test_api_health_bid_stats_recommend():
    app.state.log = StubLogger()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"ok": True}

        r_bid = await client.post(
            "/bid",
            json={
                "request_id": "00000000-0000-0000-0000-000000000101",
                "publisher_id": "p1",
                "geo": "US",
                "device": "ctv",
                "hour": 20,
                "floor": 0.5,
            },
        )
        assert r_bid.status_code == 200
        data = r_bid.json()
        assert {"filled", "winner", "price", "latency_ms"} <= set(data.keys())

        r_stats = await client.get("/stats")
        assert r_stats.status_code == 200
        assert r_stats.json() == {"mode": "stub", "written": 1}

        r_rec = await client.get(
            "/recommend-floor",
            params={"publisher_id": "p3", "geo": "US", "device": "mobile_app", "hour": 20},
        )
        assert r_rec.status_code == 200
        assert "floor" in r_rec.json() and "source" in r_rec.json()
