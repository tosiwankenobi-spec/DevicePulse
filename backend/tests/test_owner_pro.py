"""Owner Pro entitlement: complimentary, server-side, never stripped by billing."""
import asyncio
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "devicepulse_test")

from backend import server  # noqa: E402


class _FakeUsers:
    def __init__(self):
        self.updates = []

    async def update_one(self, query, update):
        self.updates.append((query, update))


def _run(user, monkeypatch):
    fake = _FakeUsers()
    monkeypatch.setattr(server.db, "users", fake)
    # No RevenueCat configured: owner must still get Pro, others must not.
    monkeypatch.setattr(server, "REVENUECAT_SECRET_API_KEY", None)
    return asyncio.run(server.verified_pro(user)), fake


def test_owner_emails_get_free_pro(monkeypatch):
    for email in ("tosiwankenobi@gmail.com", "jeff@verolane.ca", " Jeff@Verolane.ca "):
        state, fake = _run({"user_id": "u1", "email": email}, monkeypatch)
        assert state["is_pro"] is True
        assert state["product_id"] == "owner"
        assert state["expires_at"] > "2099-01-01"  # app UI requires a future expiry
        assert fake.updates[0][1]["$set"]["is_pro"] is True


def test_non_owner_still_needs_revenuecat(monkeypatch):
    fake = _FakeUsers()
    monkeypatch.setattr(server.db, "users", fake)
    monkeypatch.setattr(server, "REVENUECAT_SECRET_API_KEY", None)
    try:
        asyncio.run(server.verified_pro({"user_id": "u2", "email": "someone@example.com"}))
        raise AssertionError("expected 503")
    except server.HTTPException as exc:
        assert exc.status_code == 503
