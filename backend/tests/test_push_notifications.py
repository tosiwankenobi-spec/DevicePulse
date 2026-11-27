"""DevicePulse backend — Push notification tests (isolated).

The push provider is faked: a 201-responding client for the happy path,
a 401-responding client for the "bad key" path, and a raising client for
the "provider unreachable" path. Push failures never break the endpoint
that triggered them — register-push maps a bad key to a controlled 500,
and push/test + cleanup-reminder degrade to {"sent": false}.
"""

import asyncio

import pytest

from backend import server


class _Push401Client:
    """Provider that rejects the key (mirrors the old 'placeholder' key)."""

    class _Resp:
        status_code = 401

        def raise_for_status(self):
            return None

    async def post(self, *args, **kwargs):
        return self._Resp()

    async def aclose(self):
        return None


def _body(user_id):
    return {"user_id": user_id, "platform": "android",
            "device_token": "ExponentPushToken[test-token]"}


def test_register_push_requires_bearer(iso):
    r = iso.client.post("/api/register-push", json=_body("x"))
    assert r.status_code == 401


def test_register_push_validates_body(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/register-push", headers=user["headers"],
                        json={"platform": "ios"})
    assert r.status_code == 422


def test_register_push_succeeds_with_working_provider(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/register-push", headers=user["headers"],
                        json=_body(user["user_id"]))
    assert r.status_code == 201, r.text


def test_register_push_bad_key_is_controlled_500(iso):
    user = iso.seed_user()
    iso.set_push(_Push401Client())
    r = iso.client.post("/api/register-push", headers=user["headers"],
                        json=_body(user["user_id"]))
    assert r.status_code == 500, r.text
    assert "EMERGENT_PUSH_KEY" in r.text


def test_server_still_alive_after_bad_push(iso):
    user = iso.seed_user()
    iso.set_push(_Push401Client())
    iso.client.post("/api/register-push", headers=user["headers"],
                    json=_body(user["user_id"]))
    r = iso.client.get("/api/")
    assert r.status_code == 200
    assert r.json().get("app") == "DevicePulse"


def test_push_test_requires_bearer(iso):
    assert iso.client.post("/api/push/test").status_code == 401
    assert iso.client.post(
        "/api/push/test",
        headers={"Authorization": "Bearer nope-abc-xyz"}).status_code == 401


def test_push_test_graceful_when_provider_unreachable(iso):
    user = iso.seed_user()
    iso.set_push_failing()
    r = iso.client.post("/api/push/test", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False
    assert "reason" in r.json()


def test_push_test_sends_when_provider_works(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/push/test", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() == {"sent": True}


def test_cleanup_reminder_requires_bearer(iso):
    assert iso.client.post("/api/push/cleanup-reminder").status_code == 401


def test_cleanup_reminder_graceful_when_provider_unreachable(iso):
    user = iso.seed_user()
    iso.set_push_failing()
    r = iso.client.post("/api/push/cleanup-reminder", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False


def test_family_join_succeeds_even_though_owner_push_fails(iso):
    owner = iso.seed_user(prefix="FAMOWN_")
    member = iso.seed_user(prefix="FAMMEM_")
    iso.set_rc_pro()
    iso.set_push_failing()
    code = iso.client.post("/api/family/create",
                           headers=owner["headers"]).json()["invite_code"]
    r = iso.client.post("/api/family/join", headers=member["headers"],
                        json={"invite_code": code})
    assert r.status_code == 200, r.text
    assert any(m["user_id"] == member["user_id"] for m in r.json()["members"])
    r2 = iso.client.get("/api/family/group", headers=owner["headers"])
    assert r2.status_code == 200
    assert any(m["user_id"] == member["user_id"]
               for m in r2.json()["members"]), \
        "membership not persisted after push failure"


def test_send_push_rejects_more_than_100_recipients():
    recipients = [f"u{i}" for i in range(101)]
    with pytest.raises(ValueError, match="max 100"):
        asyncio.run(server.send_push(recipients, {"title": "t", "message": "m"}))


def test_send_push_requires_title_and_message():
    with pytest.raises(ValueError, match="title and message"):
        asyncio.run(server.send_push(["u1"], {"title": "only"}))
    with pytest.raises(ValueError, match="title and message"):
        asyncio.run(server.send_push(["u1"], {"message": "only"}))


def test_ai_returns_four_recs_without_llm_key(iso):
    r = iso.client.post("/api/ai/recommendations", json={
        "health_score": 68, "storage_used_pct": 73.6,
        "battery_health_pct": 87, "duplicates_mb": 320.0,
        "junk_mb": 900.0, "threats": 1, "platform": "android"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert isinstance(data, list) and len(data) == 4
    for rec in data:
        assert "title" in rec and "description" in rec and "impact" in rec
        assert rec["impact"] in ("low", "medium", "high")


def test_ai_recommendations_rate_limited_after_ten_per_minute(iso):
    """Runs last in this module: the limiter is per client host, shared
    across calls with a key set."""
    iso.set_llm_key()
    iso.install_fake_llm(fail=True)  # each call falls back, but still counts
    last = None
    for _ in range(11):
        last = iso.client.post("/api/ai/recommendations", json={
            "health_score": 68, "storage_used_pct": 73.6,
            "battery_health_pct": 87, "duplicates_mb": 320.0,
            "junk_mb": 900.0, "threats": 1, "platform": "android"})
    assert last.status_code == 429, \
        "11th recommendations call within a minute should be rate-limited"
