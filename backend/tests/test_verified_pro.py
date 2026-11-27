"""DevicePulse backend — server-side Pro verification (isolated).

Covers the subscription contract PRO-SETUP.md describes: the server never
trusts a client-supplied Pro flag. Every protected operation re-reads
canonical billing state from the RevenueCat subscriber API.

All 17 tests run in-process (TestClient + mongomock-motor) with a mocked
RevenueCat API. No live backend, MongoDB, or real purchase is involved.
"""

import os

import httpx
import pytest

from conftest import rc_subscriber


# ---------- No RevenueCat key configured: fail closed with 503 ----------

def test_me_without_key_is_503(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 503, r.text


def test_sync_without_key_is_503_even_when_client_claims_pro(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/entitlements/sync", headers=user["headers"],
                        json={"is_pro": True})
    assert r.status_code == 503, r.text


# ---------- Active subscription ----------

def test_active_play_subscription_is_pro(iso):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_pro"] is True
    assert body["product_id"] == "devicepulse_pro_monthly"
    assert body["expires_at"] is not None
    assert body["verified_at"] is not None


def test_sync_returns_verified_state(iso):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.post("/api/entitlements/sync", headers=user["headers"],
                        json={"is_pro": False})
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is True


# ---------- Not Pro ----------

def test_expired_subscription_is_not_pro(iso):
    user = iso.seed_user()
    iso.set_rc(rc_subscriber(active=True, expires_in_days=-1))
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is False


def test_non_play_store_purchase_is_not_pro(iso):
    user = iso.seed_user()
    iso.set_rc(rc_subscriber(active=True, store="app_store"))
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is False


def test_sandbox_subscription_rejected_by_default(iso):
    user = iso.seed_user()
    iso.set_rc(rc_subscriber(active=True, sandbox=True))
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is False


def test_sandbox_subscription_allowed_when_env_flag_set(iso, monkeypatch):
    user = iso.seed_user()
    monkeypatch.setenv("REVENUECAT_ALLOW_SANDBOX", "true")
    iso.set_rc(rc_subscriber(active=True, sandbox=True))
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is True


def test_unknown_subscriber_is_not_pro(iso):
    user = iso.seed_user()
    iso.set_rc(status=404, payload={})
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is False


def test_missing_entitlement_is_not_pro(iso):
    user = iso.seed_user()
    iso.set_rc({"subscriber": {"entitlements": {}, "subscriptions": {}}})
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is False


def test_grace_period_still_counts_as_pro(iso):
    user = iso.seed_user()
    # Regular expiry is past, but the grace period is still in the future.
    iso.set_rc(rc_subscriber(active=True, expires_in_days=-2, grace_in_days=3))
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is True


def test_revenuecat_outage_fails_closed_with_502(iso):
    user = iso.seed_user()
    iso.set_rc(exc=httpx.ConnectError("revenuecat unreachable"))
    r = iso.client.get("/api/entitlements/me", headers=user["headers"])
    assert r.status_code == 502, r.text


# ---------- Client-supplied Pro flag is never an authority ----------

def test_sync_ignores_client_claim_of_pro(iso):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.post("/api/entitlements/sync", headers=user["headers"],
                        json={"is_pro": True})
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is False


def test_sync_ignores_client_claim_of_free(iso):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.post("/api/entitlements/sync", headers=user["headers"],
                        json={"is_pro": False})
    assert r.status_code == 200, r.text
    assert r.json()["is_pro"] is True


def test_verified_state_is_persisted_to_the_user_record(iso):
    user = iso.seed_user()
    iso.set_rc_pro()
    iso.client.post("/api/entitlements/sync", headers=user["headers"], json={})
    stored = iso.find_one("users", {"user_id": user["user_id"]})
    assert stored["is_pro"] is True
    assert stored["pro_expires_at"] is not None

    iso.set_rc_free()
    iso.client.post("/api/entitlements/sync", headers=user["headers"], json={})
    stored = iso.find_one("users", {"user_id": user["user_id"]})
    assert stored["is_pro"] is False


def test_stored_flag_alone_never_grants_pro(iso):
    """A stale is_pro=True left on the user record must not open Pro
    endpoints once RevenueCat says the subscription is gone."""
    user = iso.seed_user()
    iso.set_rc_free()
    # Directly plant a stale Pro flag the way the old stored-flag design did.
    iso.update_one("users", {"user_id": user["user_id"]},
                   {"$set": {"is_pro": True}})
    r = iso.client.put("/api/pro/routines", headers=user["headers"],
                       json={"routine_id": "storage", "step_id": "measure",
                             "completed": True})
    assert r.status_code == 403, r.text


# ---------- Pro gating on protected endpoints ----------

def test_free_user_is_403_on_pro_routines(iso):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.get("/api/pro/routines", headers=user["headers"])
    assert r.status_code == 403, r.text


def test_pro_user_can_use_pro_routines(iso):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.get("/api/pro/routines", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() == []

    r = iso.client.put("/api/pro/routines", headers=user["headers"],
                       json={"routine_id": "storage", "step_id": "measure",
                             "completed": True})
    assert r.status_code == 200, r.text
    assert r.json()["completed"] is True

    r = iso.client.put("/api/pro/routines", headers=user["headers"],
                       json={"routine_id": "storage", "step_id": "nope",
                             "completed": True})
    assert r.status_code == 422, r.text
