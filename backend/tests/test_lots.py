import httpx
import pytest
from fastapi import HTTPException
from app.auth import create_token, decode_token, hash_password, verify_password
from app.main import app


def test_password_hash_and_verify():
    h = hash_password("secret123")
    assert verify_password("secret123", h)
    assert not verify_password("wrong", h)


def test_jwt_roundtrip_and_tamper():
    tok = create_token("u1", "a@b.com", "Alice", "customer")
    claims = decode_token(tok)
    assert claims["sub"] == "u1"
    assert claims["role"] == "customer"

    bad = tok[:-2] + "xx"
    with pytest.raises(HTTPException) as exc:
        decode_token(bad)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_admin_lot_role_guard_and_console_views():
    class DummyPool:
        async def fetchrow(self, sql, *args):
            return {
                "lot_id": "00000000-0000-4000-8000-000000000199",
                "title": "Test Lot",
                "description": "",
                "floor_cents": 500,
                "min_inc_cents": 100,
                "duration_s": 60,
                "high_bid_cents": None,
                "high_bidder_id": None,
                "high_bidder_name": None,
                "status": "pending",
                "ends_at": None,
                "version": 1,
                "created_at": None,
            }

    app.state.pool = DummyPool()
    transport = httpx.ASGITransport(app=app)
    payload = {"title": "Test Lot", "floor_cents": 500, "min_inc_cents": 100, "duration_s": 60}

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_no_auth = await client.post("/api/v1/lots", json=payload)
        assert r_no_auth.status_code == 401

        cust_tok = create_token("00000000-0000-4000-8000-0000000000c1", "alice@adpulse.local", "Alice", "customer")
        r_cust = await client.post("/api/v1/lots", json=payload, headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_cust.status_code == 403

        adm_tok = create_token("00000000-0000-4000-8000-0000000000a1", "admin@adpulse.local", "Admin", "admin")
        r_adm = await client.post("/api/v1/lots", json=payload, headers={"Authorization": f"Bearer {adm_tok}"})
        assert r_adm.status_code == 200
        assert r_adm.json()["title"] == "Test Lot"

        import os
        fe_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
        assert os.path.isfile(os.path.join(fe_dir, "index.html"))
        assert os.path.isfile(os.path.join(fe_dir, "customer.html"))
        assert os.path.isfile(os.path.join(fe_dir, "admin.html"))


@pytest.mark.asyncio
async def test_forecast_and_my_bids_endpoints():
    import datetime as dt

    class UnifiedPool:
        async def fetchrow(self, sql, *args):
            return {"sample_n": 10, "hist_win_rate": 0.7}

        async def fetch(self, sql, *args):
            return [{
                "lot_id": "00000000-0000-4000-8000-000000000101",
                "title": "StreamTV US CTV Prime (20:00)",
                "publisher_id": "p8",
                "geo": "US",
                "device": "ctv",
                "status": "open",
                "high_bid_cents": 1500,
                "high_bidder_id": "00000000-0000-4000-8000-0000000000c1",
                "high_bidder_name": "Alice",
                "my_max_bid_cents": 1500,
                "my_proxy_cents": 2000,
                "last_bid_at": dt.datetime(2026, 12, 21, 10, 0, tzinfo=dt.timezone.utc),
            }]

    app.state.pool = UnifiedPool()
    transport = httpx.ASGITransport(app=app)
    cust_tok = create_token("00000000-0000-4000-8000-0000000000c1", "alice@adpulse.local", "Alice", "customer")
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_fc = await client.get(
            "/api/v1/forecast",
            params={"publisher_id": "p8", "geo": "US", "device": "ctv", "hour": 20, "bid": 2.0},
        )
        assert r_fc.status_code == 200
        assert r_fc.json()["sample_n"] == 10 and r_fc.json()["hist_win_rate"] == 0.7

        r_mb = await client.get("/api/v1/my-bids", headers={"Authorization": f"Bearer {cust_tok}"})
        assert r_mb.status_code == 200
        assert r_mb.json()[0]["outcome"] == "Leading"
        assert r_mb.json()[0]["my_proxy_cents"] == 2000


@pytest.mark.asyncio
async def test_lot_strategy_endpoint():
    class StratTx:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

    class StratConn:
        def transaction(self): return StratTx()
        async def fetchrow(self, sql, *args):
            return {
                "lot_id": "00000000-0000-4000-8000-000000000101",
                "title": "StreamTV US CTV Prime (20:00)",
                "description": "",
                "publisher_id": "p8",
                "geo": "US",
                "device": "ctv",
                "hour": 20,
                "floor_cents": 100,
                "min_inc_cents": 50,
                "duration_s": 120,
                "high_bid_cents": None,
                "high_bidder_id": None,
                "high_bidder_name": None,
                "status": "open",
                "ends_at": None,
                "version": 1,
                "created_at": None,
            }
        async def fetch(self, sql, *args):
            return []

    class StratPool:
        def acquire(self):
            class Ctx:
                async def __aenter__(self): return StratConn()
                async def __aexit__(self, *a): return False
            return Ctx()
        async def fetchrow(self, sql, *args):
            if "percentile_cont" in sql:
                return {"sample_n": 20, "p25": 1.2, "p50": 1.8, "p75": 2.4}
            return {"bid_count": 3, "unique_bidders": 2}

    app.state.pool = StratPool()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/v1/strategy/00000000-0000-4000-8000-000000000101")
        assert r.status_code == 200
        d = r.json()
        assert d["zone"] == "Bargain"
        assert d["p25"] == 1.2 and d["p50"] == 1.8 and d["p75"] == 2.4
        assert d["suggested_max_cents"] == 180
        assert d["unique_bidders"] == 2
