from contextlib import asynccontextmanager
import asyncpg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from . import config
from .auth import ensure_seed_users
from .logger import make_logger
from .lots import ensure_seed_lots
from .routers import admin, analytics, auth, bidding, lots


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await asyncpg.create_pool(config.DB_DSN, min_size=5, max_size=20)
    app.state.pool = pool
    await ensure_seed_users(pool)
    await ensure_seed_lots(pool)
    app.state.log = make_logger(config.LOG_MODE, pool)
    await app.state.log.start()
    yield
    await app.state.log.stop()  # flush remaining rows BEFORE closing the pool
    await pool.close()


app = FastAPI(title="AdPulse REST API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "null",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(auth.router)
app.include_router(bidding.router)
app.include_router(analytics.router)
app.include_router(lots.router)
app.include_router(admin.router)
