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


class StubPool:
    async def fetch(self, sql, *args):
        if "to_char" in sql:
            return [{"t": "14:00", "req": 100, "fill": 0.65, "rev": 85.0, "p99": 48.0}]
        if "JOIN publishers" in sql:
            return [{
                "publisher": "NewsDaily",
                "publisher_id": "p1",
                "geo": "US",
                "device": "ctv",
                "auctions": 100,
                "filled": 65.0,
                "fill": 0.65,
                "revenue": 85.0,
            }]
        return [{"bidder": "A", "timeout_rate": 0.03}]


@pytest.mark.asyncio
async def test_api_health_bid_stats_recommend_and_console():
    app.state.log = StubLogger()
    app.state.pool = StubPool()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"ok": True}

        payload = {
            "request_id": "00000000-0000-0000-0000-000000000101",
            "publisher_id": "p1",
            "geo": "US",
            "device": "ctv",
            "hour": 20,
            "floor": 0.5,
        }
        r_bid = await client.post("/bid", json=payload)
        assert r_bid.status_code == 200
        data = r_bid.json()
        assert {"filled", "winner", "price", "latency_ms"} <= set(data.keys())
        assert "bidders" not in data

        r_dbg = await client.post("/bid?debug=1", json=payload)
        assert r_dbg.status_code == 200
        dbg = r_dbg.json()
        assert len(dbg["bidders"]) == 4
        assert {"name", "bid", "latency_ms", "timed_out"} <= set(dbg["bidders"][0].keys())

        r_stats = await client.get("/stats")
        assert r_stats.status_code == 200
        assert r_stats.json() == {"mode": "stub", "written": 2}

        r_rec = await client.get(
            "/recommend-floor",
            params={"publisher_id": "p3", "geo": "US", "device": "mobile_app", "hour": 20},
        )
        assert r_rec.status_code == 200
        assert {"floor", "source", "p_fill", "expected_revenue"} <= set(r_rec.json().keys())

        r_ts = await client.get("/api/v1/metrics/timeseries")
        assert r_ts.status_code == 200 and r_ts.json()[0]["t"] == "14:00"

        r_bd = await client.get("/api/v1/metrics/breakdown")
        assert r_bd.status_code == 200 and r_bd.json()[0]["publisher"] == "NewsDaily"

        r_al = await client.get("/api/v1/alerts")
        assert r_al.status_code == 200 and r_al.json()[0]["bidder"] == "A"

        r_con = await client.get("/console/")
        assert r_con.status_code == 200
        assert "AdPulse Console" in r_con.text
        assert "Model outcome" in r_con.text
