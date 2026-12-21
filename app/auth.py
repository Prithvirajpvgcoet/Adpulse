import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field
from . import config


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"{salt.hex()}:{dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split(":", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def create_token(user_id: str, email: str, name: str, role: str) -> str:
    hdr = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = {
        "sub": user_id,
        "email": email,
        "name": name,
        "role": role,
        "exp": int(time.time()) + config.JWT_TTL_S,
    }
    body = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{hdr}.{body}".encode("ascii")
    sig = _b64url(hmac.new(config.JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{hdr}.{body}.{sig}"


def decode_token(token: str) -> dict:
    try:
        hdr, body, sig = token.split(".")
        signing_input = f"{hdr}.{body}".encode("ascii")
        expected_sig = _b64url(
            hmac.new(config.JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("bad signature")
        payload = json.loads(_b64url_decode(body))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("token expired")
        return payload
    except Exception as e:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from e


async def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    return decode_token(authorization[7:].strip())


def require_role(*roles: str):
    async def _guard(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return _guard


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=4, max_length=120)


class LoginRequest(BaseModel):
    email: str
    password: str


async def ensure_seed_users(pool) -> None:
    seeds = [
        ("00000000-0000-4000-8000-0000000000a1", "admin@adpulse.local", "Admin", "admin123", "admin"),
        ("00000000-0000-4000-8000-0000000000c1", "alice@adpulse.local", "Alice", "bidder123", "customer"),
        ("00000000-0000-4000-8000-0000000000c2", "bob@adpulse.local", "Bob", "bidder123", "customer"),
    ]
    async with pool.acquire() as c:
        for uid, email, name, pw, role in seeds:
            await c.execute(
                """
                INSERT INTO users(user_id, email, name, password_hash, role)
                VALUES($1, $2, $3, $4, $5)
                ON CONFLICT (email) DO NOTHING
                """,
                uuid.UUID(uid),
                email,
                name,
                hash_password(pw),
                role,
            )


async def record_audit(pool, user: dict, action: str, target_id: str, detail: str = "") -> None:
    try:
        await pool.execute(
            """
            INSERT INTO audit_log(audit_id, actor_id, actor_email, action, target_id, detail)
            VALUES($1, $2, $3, $4, $5, $6)
            """,
            uuid.uuid4(),
            uuid.UUID(user["sub"]),
            user.get("email", ""),
            action,
            target_id,
            detail,
        )
    except Exception:
        pass
