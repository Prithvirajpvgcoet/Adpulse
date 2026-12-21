# API Reference

## Programmatic Auction & ML Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check (`{"ok": true}`) |
| `POST` | `/bid?debug=1` | Run simulated auction; `debug=1` includes per-bidder `bidders[]` |
| `GET` | `/stats` | Logger counters (`mode`, `written`, `queue_depth`, `dropped`, `failed`) |
| `GET` | `/recommend-floor` | Floor recommendation (`{floor, source, p_fill, expected_revenue}`) |

## Console Analytics & Lookup

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/metrics/timeseries` | Per-minute `req`, `fill`, `rev`, `p99` |
| `GET` | `/api/v1/metrics/breakdown` | Grouped counts, weighted fill, and revenue by publisher/geo/device |
| `GET` | `/api/v1/alerts` | Per-bidder timeout rates |
| `GET` | `/api/v1/requests/{request_id}` | Stored auction + per-bidder waterfall for a logged request |
| `GET` | `/api/v1/metrics/compare` | Per-`run_tag` summary for side-by-side benchmark comparison |

## Auth, Live Lots & Admin

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | Register a `customer` account, returns JWT |
| `POST` | `/auth/login` | Public | Authenticate user (`customer` or `admin`), returns JWT |
| `GET` | `/auth/me` | Bearer JWT | Current user profile |
| `GET` | `/api/v1/lots` | Public | List all lots |
| `GET` | `/api/v1/lots/{lot_id}` | Public | Lot snapshot + last 20 accepted bids |
| `POST` | `/api/v1/lots/{lot_id}/bid` | `customer`/`admin` | Atomic bid placement (cents, idempotent `bid_id`, anti-sniping) |
| `POST` | `/api/v1/lots` | `admin` | Create a new lot (recorded in `audit_log`) |
| `POST` | `/api/v1/lots/{lot_id}/{action}` | `admin` | `start`, `pause`, `extend`, or `close` lot (recorded in `audit_log`) |
| `GET` | `/api/v1/audit` | `admin` | Recent admin audit log entries |
| `WS` | `/ws/lots/{lot_id}` | Public | Real-time lot snapshots on every bid or status transition |
