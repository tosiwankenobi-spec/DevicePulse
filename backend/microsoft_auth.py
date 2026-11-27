"""
DevicePulse — "Continue with Microsoft" for the Render server.

Needs these Render environment variables (see docs/microsoft-signin.md):
  MS_CLIENT_ID        Application (client) ID from the Azure portal
  MS_CLIENT_SECRET    Client secret "Value" from the Azure portal
  MS_REDIRECT_URI     https://devicepulse-api.onrender.com/api/auth/microsoft/callback
  MS_ALLOWED_RETURNS  comma list of where users may be sent back, e.g.
                      https://your-site.lovable.app/auth/callback,devicepulse://

Flow: app opens /auth/microsoft/start -> Microsoft -> /auth/microsoft/callback,
which sends the user back with a one-time `ms_code` (valid 5 minutes, single use)
that the app trades for a normal DevicePulse session at /auth/microsoft/exchange.
Microsoft accounts are matched by their Microsoft ID; an email already used by
another sign-in method is refused so accounts can't be taken over.
"""
import os, secrets, uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
try:
    from email_auth import create_session
except ModuleNotFoundError:  # imported as backend.microsoft_auth (test suite)
    from backend.email_auth import create_session

AUTHORITY = "https://login.microsoftonline.com/common/oauth2/v2.0"
SCOPES = "openid email profile User.Read"


class ExchangeBody(BaseModel):
    code: str


def return_allowed(url: str, allowed: str) -> bool:
    """Only send people back to places Jeff listed. Exact prefix match per entry."""
    entries = [a.strip() for a in allowed.split(",") if a.strip()]
    return any(url == a or (a.endswith("://") and url.startswith(a)) or url.startswith(a + "?") for a in entries)


def build_microsoft_auth_router(db) -> APIRouter:
    r = APIRouter()

    def cfg(name: str) -> str:
        v = os.environ.get(name, "")
        if not v:
            raise HTTPException(503, "Microsoft sign-in is not set up on the server yet.")
        return v

    @r.get("/auth/microsoft/start")
    async def start(redirect: str):
        if not return_allowed(redirect, cfg("MS_ALLOWED_RETURNS")):
            raise HTTPException(400, "This return address is not allowed.")
        state = secrets.token_urlsafe(24)
        await db.ms_states.insert_one({"state": state, "redirect": redirect,
                                       "at": datetime.now(timezone.utc)})
        q = urlencode({"client_id": cfg("MS_CLIENT_ID"), "response_type": "code",
                       "redirect_uri": cfg("MS_REDIRECT_URI"), "scope": SCOPES,
                       "state": state, "prompt": "select_account"})
        return RedirectResponse(f"{AUTHORITY}/authorize?{q}")

    def back(redirect: str, **params) -> RedirectResponse:
        sep = "&" if "?" in redirect else "?"
        return RedirectResponse(f"{redirect}{sep}{urlencode(params)}")

    @r.get("/auth/microsoft/callback")
    async def callback(state: str, code: str | None = None, error: str | None = None):
        row = await db.ms_states.find_one_and_delete({"state": state})
        if not row or row["at"].replace(tzinfo=timezone.utc) < datetime.now(timezone.utc) - timedelta(minutes=10):
            raise HTTPException(400, "Sign-in expired. Please try again.")
        redirect = row["redirect"]
        if error or not code:
            return back(redirect, ms_error="Microsoft sign-in was cancelled.")
        async with httpx.AsyncClient(timeout=15) as http:
            tok = await http.post(f"{AUTHORITY}/token", data={
                "client_id": cfg("MS_CLIENT_ID"), "client_secret": cfg("MS_CLIENT_SECRET"),
                "grant_type": "authorization_code", "code": code,
                "redirect_uri": cfg("MS_REDIRECT_URI"), "scope": SCOPES})
            if tok.status_code != 200:
                return back(redirect, ms_error="Microsoft didn't accept the sign-in. Please try again.")
            me = await http.get("https://graph.microsoft.com/v1.0/me",
                                headers={"Authorization": f"Bearer {tok.json()['access_token']}"})
        if me.status_code != 200:
            return back(redirect, ms_error="Couldn't read your Microsoft profile.")
        prof = me.json()
        email = (prof.get("mail") or prof.get("userPrincipalName") or "").strip().lower()
        if "@" not in email:
            return back(redirect, ms_error="Your Microsoft account has no email address.")
        oid = prof.get("id")
        user = await db.users.find_one({"ms_id": oid}, {"_id": 0}) if oid else None
        if not user and await db.users.find_one({"email": email}, {"_id": 1}):
            return back(redirect, ms_error="This email already has a DevicePulse account. Please sign in the way you did before.")
        if not user:
            user = {"user_id": f"user_{uuid.uuid4().hex[:12]}", "email": email,
                    "name": (prof.get("displayName") or email.split("@")[0])[:80],
                    "picture": None, "ms_id": oid, "created_at": datetime.now(timezone.utc)}
            await db.users.insert_one(dict(user))
        one_time = secrets.token_urlsafe(32)
        await db.ms_codes.insert_one({"code": one_time, "user_id": user["user_id"],
                                      "at": datetime.now(timezone.utc)})
        return back(redirect, ms_code=one_time)

    @r.post("/auth/microsoft/exchange")
    async def exchange(body: ExchangeBody):
        row = await db.ms_codes.find_one_and_delete({"code": body.code})
        if not row or row["at"].replace(tzinfo=timezone.utc) < datetime.now(timezone.utc) - timedelta(minutes=5):
            raise HTTPException(401, "Sign-in code expired. Please try again.")
        user = await db.users.find_one({"user_id": row["user_id"]}, {"_id": 0})
        if not user:
            raise HTTPException(401, "Account not found.")
        return await create_session(db, user, method="microsoft")

    return r
