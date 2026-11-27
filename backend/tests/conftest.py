"""Shared isolated-test harness for the DevicePulse backend.

Every test in this directory runs in-process against FastAPI's TestClient
with a mongomock-motor database and a mocked RevenueCat subscriber API.
No live backend, MongoDB, or network access is required.

Usage inside a test module::

    def test_something(iso):
        user = iso.seed_user()            # free user, Bearer headers
        pro = iso.seed_user(pro=True)     # Pro user (mocked active Play sub)
        r = iso.client.get("/api/entitlements/me", headers=user.headers)
"""

import asyncio
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("MONGO_URL", "mongodb://unused")
os.environ.setdefault("DB_NAME", "devicepulse_isolated_test")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# The sandbox sets proxy env vars whose NO_PROXY list contains bracketed
# IPv6 literals that httpx cannot parse when a client is created; the
# isolated tests make no external network calls, so drop them here.
for _var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
             "http_proxy", "https_proxy", "all_proxy",
             "NO_PROXY", "no_proxy"):
    os.environ.pop(_var, None)

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

from backend import server  # noqa: E402


# ---------------------------------------------------------------------------
# Fake HTTP clients (RevenueCat subscriber API + Emergent auth)
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPError(f"HTTP {self.status_code}")


def rc_subscriber(*, active=True, store="play_store", product="devicepulse_pro_monthly",
                  expires_in_days=30, sandbox=False, entitlement_id="pro",
                  grace_in_days=None):
    """Build a RevenueCat /v1/subscribers payload.

    active=False -> no entitlements/subscriptions (free user).
    grace_in_days -> grace_period_expires_date that far in the future
    (used while the regular expires_date is already past).
    """
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=expires_in_days)
    if not active:
        return {"subscriber": {"entitlements": {}, "subscriptions": {}}}
    ent = {"product_identifier": product,
           "expires_date": expires.isoformat().replace("+00:00", "Z")}
    if grace_in_days is not None:
        ent["grace_period_expires_date"] = (
            now + timedelta(days=grace_in_days)).isoformat().replace("+00:00", "Z")
    sub = {"store": store, "is_sandbox": sandbox,
           "expires_date": expires.isoformat().replace("+00:00", "Z")}
    return {"subscriber": {"entitlements": {entitlement_id: ent},
                           "subscriptions": {product: sub}}}


def make_http_client(rc_payload=None, rc_status=200, rc_exc=None):
    """Fake httpx.AsyncClient.

    RevenueCat subscriber lookups return rc_payload/rc_status (or raise
    rc_exc). Anything else (e.g. the Emergent auth session lookup) gets a
    401, i.e. "not a valid session".
    """
    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            if "api.revenuecat.com" in url:
                if rc_exc is not None:
                    raise rc_exc
                return _FakeResponse(rc_status, rc_payload)
            return _FakeResponse(401, {})

    return _FakeAsyncClient


class _FakePushResponse:
    status_code = 201

    def raise_for_status(self):
        return None


class _FakePushClient:
    """Push provider that always succeeds (201)."""

    async def post(self, *args, **kwargs):
        return _FakePushResponse()

    async def aclose(self):
        return None


class _FailingPushClient:
    """Push provider that always fails to connect."""

    async def post(self, *args, **kwargs):
        raise httpx.ConnectError("push provider unreachable")

    async def aclose(self):
        return None


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------

class Iso:
    """One isolated app instance: fresh mock DB + TestClient."""

    def __init__(self, client, db, monkeypatch):
        self.client = client
        self.db = db
        self._mp = monkeypatch

    # -- RevenueCat ------------------------------------------------------
    def set_rc(self, payload=None, status=200, exc=None):
        """Configure the mocked RevenueCat subscriber API (key present)."""
        server.REVENUECAT_SECRET_API_KEY = "test-secret-key"
        self._mp.setattr(httpx, "AsyncClient",
                         make_http_client(payload, status, exc))

    def set_rc_pro(self, **kwargs):
        self.set_rc(rc_subscriber(active=True, **kwargs))

    def set_rc_free(self):
        self.set_rc(rc_subscriber(active=False))

    def clear_rc(self):
        server.REVENUECAT_SECRET_API_KEY = None

    # -- Push ------------------------------------------------------------
    def set_push(self, client):
        server._push_client = client

    def set_push_failing(self):
        server._push_client = _FailingPushClient()

    # -- LLM -------------------------------------------------------------
    def set_llm_key(self, key="test-llm-key"):
        server.EMERGENT_LLM_KEY = key

    def install_fake_llm(self, reply="Try a Smart Scan first.", fail=False):
        """Prime sys.modules with a fake emergentintegrations.llm.chat so
        coach/recommendation calls succeed (or fail, when fail=True)
        without a real provider."""
        import sys
        import types

        chat_mod = types.ModuleType("emergentintegrations.llm.chat")

        class UserMessage:
            def __init__(self, text):
                self.text = text

        class LlmChat:
            def __init__(self, *args, **kwargs):
                pass

            def with_model(self, *args, **kwargs):
                return self

            async def send_message(self, msg):
                if fail:
                    raise RuntimeError("LLM down")
                return reply

        chat_mod.LlmChat = LlmChat
        chat_mod.UserMessage = UserMessage
        llm_mod = types.ModuleType("emergentintegrations.llm")
        llm_mod.chat = chat_mod
        pkg = types.ModuleType("emergentintegrations")
        pkg.llm = llm_mod
        self._mp.setitem(sys.modules, "emergentintegrations", pkg)
        self._mp.setitem(sys.modules, "emergentintegrations.llm", llm_mod)
        self._mp.setitem(sys.modules, "emergentintegrations.llm.chat", chat_mod)

    # -- Users -----------------------------------------------------------
    def seed_user(self, prefix="T_", name="Test User", pro=False):
        """Insert a user + valid session into the mock DB.

        pro=True configures the mocked RevenueCat API to report an active
        Play Store subscription for this user (Pro is verified against
        RevenueCat, never from a stored flag).
        """
        user_id = f"{prefix}user_{uuid.uuid4().hex[:12]}"
        token = f"{prefix}tok_{uuid.uuid4().hex}"
        sid = uuid.uuid4().hex[:12]

        async def seed():
            await self.db.users.insert_one({
                "user_id": user_id,
                "email": f"{prefix}{uuid.uuid4().hex[:6]}@example.com",
                "name": name,
                "picture": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
            await self.db.user_sessions.insert_one({
                "session_token": token,
                "sid": sid,
                "user_id": user_id,
                "created_at": datetime.now(timezone.utc),
                "expires_at": datetime.now(timezone.utc) + timedelta(days=7),
            })

        asyncio.run(seed())
        if pro:
            self.set_rc_pro()
        return {"user_id": user_id, "token": token, "sid": sid,
                "headers": {"Authorization": f"Bearer {token}"}}

    def seed_session(self, user_id, token, sid=None, expired=False):
        """Insert an extra session row for an existing user."""
        sid = sid or uuid.uuid4().hex[:12]
        delta = timedelta(days=-1) if expired else timedelta(days=7)

        async def seed():
            await self.db.user_sessions.insert_one({
                "session_token": token,
                "sid": sid,
                "user_id": user_id,
                "created_at": datetime.now(timezone.utc),
                "expires_at": datetime.now(timezone.utc) + delta,
            })

        asyncio.run(seed())
        return {"token": token, "sid": sid,
                "headers": {"Authorization": f"Bearer {token}"}}

    # -- Direct DB helpers (readings, cleanups, docs) --------------------
    def insert(self, collection, doc):
        async def run():
            await self.db[collection].insert_one(doc.copy())
        asyncio.run(run())

    def update_one(self, collection, query, update):
        async def run():
            return await self.db[collection].update_one(query, update)
        return asyncio.run(run())

    def find_one(self, collection, query):
        async def run():
            return await self.db[collection].find_one(query, {"_id": 0})
        return asyncio.run(run())

    def count(self, collection, query=None):
        async def run():
            return await self.db[collection].count_documents(query or {})
        return asyncio.run(run())


@pytest.fixture()
def iso(monkeypatch):
    """Fresh isolated app per test: clean mock DB, no keys, fake push."""
    mock = AsyncMongoMockClient()
    saved = {a: getattr(server, a) for a in
             ("db", "client", "REVENUECAT_SECRET_API_KEY",
              "EMERGENT_LLM_KEY", "_push_client")}
    server.client = mock
    server.db = mock[os.environ["DB_NAME"]]
    server.REVENUECAT_SECRET_API_KEY = None
    server.EMERGENT_LLM_KEY = None
    server._push_client = _FakePushClient()
    # No real network in isolated tests: the fake HTTP client answers
    # RevenueCat with "not Pro" by default and 401 for anything else
    # (e.g. the Emergent auth session lookup). set_rc()/set_rc_pro()/
    # set_rc_free() override it per test.
    monkeypatch.setattr(httpx, "AsyncClient",
                        make_http_client(rc_subscriber(active=False)))
    try:
        with TestClient(server.app) as tc:
            yield Iso(tc, server.db, monkeypatch)
    finally:
        for attr, value in saved.items():
            setattr(server, attr, value)
