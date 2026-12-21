import uuid
import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from ..auth import (
    LoginRequest,
    RegisterRequest,
    create_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register")
async def auth_register(req: RegisterRequest, request: Request):
    uid = uuid.uuid4()
    pw_hash = hash_password(req.password)
    email = req.email.lower().strip()
    name = req.name.strip()
    try:
        await request.app.state.pool.execute(
            "INSERT INTO users(user_id, email, name, password_hash, role) VALUES($1, $2, $3, $4, 'customer')",
            uid,
            email,
            name,
            pw_hash,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(status_code=409, detail="Email already registered")
    token = create_token(str(uid), email, name, "customer")
    return {"token": token, "user": {"user_id": str(uid), "email": email, "name": name, "role": "customer"}}


@router.post("/login")
async def auth_login(req: LoginRequest, request: Request):
    row = await request.app.state.pool.fetchrow(
        "SELECT user_id, email, name, password_hash, role FROM users WHERE email=$1",
        req.email.lower().strip(),
    )
    if not row or not verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_token(str(row["user_id"]), row["email"], row["name"], row["role"])
    return {
        "token": token,
        "user": {"user_id": str(row["user_id"]), "email": row["email"], "name": row["name"], "role": row["role"]},
    }


@router.get("/me")
async def auth_me(user: dict = Depends(get_current_user)):
    return {"user_id": user["sub"], "email": user["email"], "name": user["name"], "role": user["role"]}
