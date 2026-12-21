# Deployment & Operations

## Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `MODE` | `concurrent` | `naive` (sequential) or `concurrent` (`asyncio.gather`) |
| `LOG_MODE` | `batched` | `sync` (per-request `INSERT`) or `batched` (`Queue` + `COPY`) |
| `FLOOR_MODE` | `fixed` | `fixed` (`1.0`) or `model` (`ml/floor_table.json`) |
| `RUN_TAG` | `dev` | Tag separating benchmark runs in PostgreSQL |
| `TIMEOUT_MS` | `50` | Per-bidder timeout in milliseconds |
| `DB_DSN` | `postgresql://adpulse:adpulse@localhost:5432/adpulse` | PostgreSQL connection string |
| `JWT_SECRET` | `adpulse-dev-secret-change-in-prod` | HMAC secret for JWT signing (override in production) |

## Local Startup

```powershell
cd D:\AdPulse
docker compose up -d
Get-Content sql/schema.sql | docker exec -i adpulse-postgres psql -U adpulse -d adpulse
.\venv\Scripts\uvicorn.exe app.main:app --workers 1 --reload
```

Open `http://127.0.0.1:8000/console/`.

## Production Hardening Checklist

- Set a strong `JWT_SECRET` and rotate it via environment/secret manager.
- Restrict `CORSMiddleware` `allow_origins` to your production domain (remove `"null"`).
- Gate `/api/v1/metrics/*`, `/api/v1/requests/*`, and `/stats` behind admin/ops authentication.
- Run behind TLS (`https://` and `wss://`) and a reverse proxy (Nginx/Caddy/ALB).
