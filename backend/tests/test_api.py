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

        r_cors = await client.options(
            "/health",
            headers={"Origin": "http://localhost:5500", "Access-Control-Request-Method": "GET"},
        )
        assert r_cors.status_code == 200
        assert r_cors.headers.get("access-control-allow-origin") == "http://localhost:5500"


@pytest.mark.asyncio
async def test_request_lookup_compare_and_audit_endpoints():
    import datetime as dt
    from app.auth import create_token

    class LookupPool:
        async def fetchrow(self, sql, *args):
            return {
                "request_id": "00000000-0000-4000-8000-000000000555",
                "run_tag": "optimized",
                "ts": dt.datetime(2026, 12, 21, 10, 0, tzinfo=dt.timezone.utc),
                "publisher_id": "p1",
                "geo": "US",
                "device": "ctv",
                "hour": 20,
                "floor": 1.0,
                "winner": "C",
                "price": 1.51,
                "filled": True,
                "latency_ms": 22.5,
            }

        async def fetch(self, sql, *args):
            if "FROM auctions" in sql and "ORDER BY ts DESC" in sql:
                return [{"request_id": "00000000-0000-4000-8000-000000000555", "run_tag": "live", "ts": dt.datetime(2026, 12, 21, 10, 0, tzinfo=dt.timezone.utc), "publisher_id": "p8", "geo": "US", "device": "ctv", "floor": 2.15, "winner": "Alice", "price": 2.5, "filled": True, "latency_ms": 0.0}]
            if "FROM bids" in sql:
                return [{"name": "A", "bid": 1.5, "latency_ms": 18.0, "timed_out": False}]
            if "GROUP BY run_tag" in sql:
                return [
                    {"run_tag": "baseline", "auctions": 100, "fill_rate": 0.6, "avg_price": 1.4, "p50_ms": 80.0, "p95_ms": 140.0, "p99_ms": 190.0},
                    {"run_tag": "optimized", "auctions": 100, "fill_rate": 0.6, "avg_price": 1.4, "p50_ms": 24.0, "p95_ms": 42.0, "p99_ms": 49.0},
                ]
            return [{"audit_id": "a1", "actor_email": "admin@adpulse.local", "action": "lot.start", "target_id": "l1", "detail": "status=open", "ts": dt.datetime(2026, 12, 21, 10, 0, tzinfo=dt.timezone.utc)}]

    app.state.pool = LookupPool()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_list = await client.get("/api/v1/requests?limit=5")
        assert r_list.status_code == 200 and r_list.json()[0]["run_tag"] == "live"

        r_req = await client.get("/api/v1/requests/00000000-0000-4000-8000-000000000555")
        assert r_req.status_code == 200
        assert r_req.json()["winner"] == "C" and len(r_req.json()["bidders"]) == 1

        r_cmp = await client.get("/api/v1/metrics/compare")
        assert r_cmp.status_code == 200 and len(r_cmp.json()) == 2

        cust_tok = create_token("u1", "a@b.com", "Alice", "customer")
        r_aud_403 = await client.get("/api/v1/audit", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_aud_403.status_code == 403

        adm_tok = create_token("a1", "admin@adpulse.local", "Admin", "admin")
        r_aud = await client.get("/api/v1/audit", headers={"Authorization": f"Bearer {adm_tok}"})
        assert r_aud.status_code == 200 and r_aud.json()[0]["action"] == "lot.start"
