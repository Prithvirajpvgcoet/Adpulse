# AdPulse Architecture

AdPulse combines two complementary auction workflows on one FastAPI + PostgreSQL codebase:

1. **Programmatic RTB Simulator (`POST /bid`)**: Concurrent mock-bidder fan-out (`asyncio.gather` + 50 ms `asyncio.wait_for`), second-price + floor resolution, and decoupled logging (`SyncLogger` vs. `BatchLogger` bounded queue + PostgreSQL `COPY`).
2. **Multi-User Live Lot Auctions (`/api/v1/lots/*`, `/ws/lots/*`)**: Role-based JWT authentication (`customer`, `admin`), per-lot serialized bid validation with anti-sniping, real-time WebSocket broadcasts, and an immutable admin audit log.

## Directory Layout

```text
AdPulse/
├── app/
│   ├── main.py          # FastAPI app, lifespan, REST & WebSocket routes
│   ├── config.py        # Environment-driven configuration
│   ├── models.py        # Pydantic request/response schemas
│   ├── bidders.py       # Deterministic mock bidders (A-D)
│   ├── auction.py       # Concurrent/naive bidder fan-out & pure resolve()
│   ├── logger.py        # SyncLogger & BatchLogger (COPY)
│   ├── floor.py         # Precomputed floor-table lookup
│   ├── auth.py          # scrypt password hashing, HS256 JWT, RBAC, audit_log
│   └── lots.py          # Live lot state machine, anti-sniping & WebSocket hub
├── web/
│   ├── index.html       # Semantic shell
│   ├── css/styles.css   # Design tokens (light/dark) & responsive layout
│   └── js/
│       ├── app.js       # Hash router & sidebar bindings
│       ├── config.js    # Runtime config, localStorage, auth state
│       ├── api.js       # Fetch wrapper, sample-data fallback, formatters
│       ├── charts.js    # Hand-drawn SVG lineChart() & client resolve()
│       └── views/       # overview, reports, inspector, floors, performance, admin, auth, bidder
├── ml/                  # Offline simulator, XGBoost training, floor table & A/B sim
├── sql/                 # PostgreSQL schema, analytics queries, read-only role
├── loadtest/            # Closed-loop & open-loop load generator
├── tests/               # pytest unit & API tests
└── docs/                # Architecture, API reference, and deployment guide
```

## Database Schema

- **RTB Logs**: `publishers`, `auctions` (`PRIMARY KEY (run_tag, request_id)`), `bids`
- **Live Auctions & Auth**: `users`, `lots`, `lot_bids` (`bid_id` idempotency key), `audit_log`
