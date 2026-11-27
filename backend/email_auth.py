"""
DevicePulse — email and password sign-in for the Render server (server.py).

How to add it (see docs/email-password-signin.md):
  1. Put this file next to server.py.
  2. In server.py, after `api_router` and `db` are created, add:
         from email_auth import build_email_auth_router
         api_router.include_router(build_email_auth_router(db))
     (before `app.include_router(api_router)`).

An email that already belongs to a Google/Microsoft account is refused here, so
nobody can take over an account just by knowing its email address. Passwords are stored only as scrypt hashes.
"""
import hashlib, hmac, re, secrets, uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSION_DAYS = 7
MAX_FAILS = 8  # per email per 15 minutes


class Credentials(BaseModel):
    email: str
    password: str
    name: str | None = None


def _hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
        return hmac.compare_digest(_hash(password, bytes.fromhex(salt_hex)).split("$")[2], digest_hex)
    except Exception:
        return False


def _clean(c: Credentials) -> tuple[str, str]:
    email = c.email.strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise HTTPException(400, "Please enter a valid email address.")
    if len(c.password) < 8 or len(c.password) > 128:
        raise HTTPException(400, "Password must be 8 to 128 characters.")
    return email, c.password


async def create_session(db, user: dict, method: str = "password") -> dict:
    token = secrets.token_urlsafe(32)
    await db.user_sessions.insert_one({
        "user_id": user["user_id"],
        "session_token": token,
        "expires_at": datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS),
        "created_at": datetime.now(timezone.utc),
        "method": method,
    })
    safe = {k: user.get(k) for k in ("user_id", "email", "name", "picture")}
    return {"session_token": token, "user": safe}


def build_email_auth_router(db) -> APIRouter:
    r = APIRouter()

    async def _session_for(user: dict) -> dict:
        return await create_session(db, user)

    @r.post("/auth/email/register")
    async def register(c: Credentials):
        email, password = _clean(c)
        existing = await db.users.find_one({"email": email}, {"_id": 0})
        if existing and existing.get("password_hash"):
            raise HTTPException(409, "An account with this email already exists. Please sign in.")
        if existing:
            # Never attach a password to someone else's Google/Microsoft account without
            # proving they own the email (that needs verification emails, not built yet).
            raise HTTPException(409, "This email already signs in with Google or Microsoft. Please use that button.")
        user = {
            "user_id": f"user_{uuid.uuid4().hex[:12]}",
            "email": email,
            "name": (c.name or email.split("@")[0]).strip()[:80],
            "picture": None,
            "password_hash": _hash(password),
            "created_at": datetime.now(timezone.utc),
        }
        await db.users.insert_one(dict(user))
        return await _session_for(user)

    @r.post("/auth/email/login")
    async def login(c: Credentials, request: Request):
        email, password = _clean(c)
        since = datetime.now(timezone.utc) - timedelta(minutes=15)
        if await db.login_failures.count_documents({"email": email, "at": {"$gte": since}}) >= MAX_FAILS:
            raise HTTPException(429, "Too many attempts. Please wait 15 minutes and try again.")
        user = await db.users.find_one({"email": email}, {"_id": 0})
        if not user or not user.get("password_hash") or not _verify(password, user["password_hash"]):
            await db.login_failures.insert_one({"email": email, "at": datetime.now(timezone.utc)})
            raise HTTPException(401, "Email or password is incorrect.")
        return await _session_for(user)

    return r
