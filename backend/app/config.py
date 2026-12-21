import os

TIMEOUT_MS = int(os.getenv("TIMEOUT_MS", "50"))
MODE = os.getenv("MODE", "concurrent")          # naive | concurrent
LOG_MODE = os.getenv("LOG_MODE", "batched")       # sync | batched
FLOOR_MODE = os.getenv("FLOOR_MODE", "fixed")     # fixed | model
RUN_TAG = os.getenv("RUN_TAG", "dev")
DB_DSN = os.getenv("DB_DSN", "postgresql://adpulse:adpulse@localhost:5432/adpulse")
MAX_BATCH = int(os.getenv("MAX_BATCH", "500"))
FLUSH_S = float(os.getenv("FLUSH_S", "1.0"))
QUEUE_MAX = int(os.getenv("QUEUE_MAX", "50000"))
JWT_SECRET = os.getenv("JWT_SECRET", "adpulse-dev-secret-change-in-prod")
JWT_TTL_S = int(os.getenv("JWT_TTL_S", "86400"))
