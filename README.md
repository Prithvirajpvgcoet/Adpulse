# AdPulse Lite

A concurrent ad-auction simulator in FastAPI/asyncio with batched PostgreSQL `COPY` logging, SQL analytics, an XGBoost floor-price model, and paired offline A/B evaluation.

## Documentation

- [Architecture & Directory Layout](docs/architecture.md)
- [REST & WebSocket API Reference](docs/api.md)
- [Deployment & Environment Variables](docs/deployment.md)
- [Engineering & AI-Assisted Coding Log](NOTES.md)

## Architecture

```mermaid
flowchart LR
    LG["loadgen (httpx, asyncio)"] -->|POST /bid| API["FastAPI /bid"]
    API --> AUC["auction.run_auction (4 mock bidders, 50 ms timeout)"]
    AUC -->|second-price + floor| LOG["logger (sync INSERT | queue -> batch -> COPY)"]
    LOG -->|asyncpg pool| PG[("PostgreSQL 16: publishers, auctions, bids")]
    PG --> SQL["sql/analytics.sql (6 queries)"]
    SIM["ml/gen_data.py (offline simulator)"] --> TRAIN["ml/train.py -> floor_table.json"]
    TRAIN --> API
```

## Quick Start

1. **Start PostgreSQL 16** (requires Docker Desktop running):
   ```powershell
   docker compose up -d
   ```
2. **Apply schema & seed data**:
   ```powershell
   Get-Content sql/schema.sql | docker exec -i adpulse-postgres psql -U adpulse -d adpulse
   ```
3. **Run the API server** (switch `MODE`, `LOG_MODE`, `RUN_TAG` per config):
   ```powershell
   $env:MODE="concurrent"; $env:LOG_MODE="batched"; $env:RUN_TAG="optimized"
   .\venv\Scripts\uvicorn.exe app.main:app --workers 1 --log-level warning
   ```
4. **Open the AdPulse Console** (served directly by FastAPI at `/console/`):
   ```text
   http://127.0.0.1:8000/console/
   ```
   Pages: **Overview** (metrics, SVG charts, insights), **Reports** (client-side grouping, sorting, CSV export), **Bid inspector** (`POST /bid?debug=1` waterfall + price explanation), **Floors** (`GET /recommend-floor`), and **Performance** (`GET /stats` + `results/benchmarks.csv` loader). When the backend is unreachable or **Use sample data** is checked, the console switches its status badge to `Sample data`.
5. **Run the load generator**:
   ```powershell
   .\venv\Scripts\python.exe loadtest/loadgen.py --config optimized --n 20000 --concurrency 200
   ```
5. **Run unit tests**:
   ```powershell
   .\venv\Scripts\pytest.exe -q
   ```

## Offline ML Pipeline (M9–M12)

```powershell
.\venv\Scripts\python.exe -m ml.gen_data
.\venv\Scripts\python.exe -m ml.train
.\venv\Scripts\python.exe -m ml.build_floor_table
.\venv\Scripts\python.exe -m ml.ab_sim
```

## Design Decisions

- **50 ms bidder timeout with `asyncio.wait_for`**: Cancels slow bidder coroutines on timeout so tasks do not pile up under load.
- **Second-price + floor auction**: Single valid bid pays `floor`; two or more valid bids pay `min(top_bid, max(second_bid, floor) + 0.01)`.
- **Bounded queue + batched `COPY`**: Moves PostgreSQL writes off the `/bid` hot path; drops and counts when `QUEUE_MAX` (50,000) is reached instead of blocking requests.
- **Offline simulator for ML**: Reuses `Bidder.value()` and `auction.resolve()` with per-request seeded latency so A/B arms are paired.
- **Precomputed floor table (`ml/floor_table.json`)**: `/bid` and `/recommend-floor` perform a dictionary lookup (`segment -> geo|device -> *`) rather than calling `model.predict` on the request path.

## Limitations

- Synthetic data and mock bidders; ML models learn the simulator's coded multipliers rather than real-world traffic.
- Single machine, single worker process (`--workers 1`).
- Closed-loop load generator (`loadtest/loadgen.py`) hides queueing delay (coordinated omission); open-loop `--rate`/`--duration` mode is included for fixed-arrival testing.
- Hard `kill -9` on the server loses queued, unflushed rows in `BatchLogger`; graceful shutdown (`SIGINT`) flushes the queue before closing the DB pool.
- AdPulse Console (`web/index.html`) is a single static HTML/CSS/JS page with no login, read-only reporting, and hand-drawn SVG charts.
- In production, `/api/v1/*` and `/console/` should be gated behind authentication.

## Next Steps

- Kafka ingestion for decoupled auction event logging.
- Java or Go hot path for multi-core CPU-bound scaling.
- Real OpenRTB request/response fields and online floor-model exploration/retraining.
