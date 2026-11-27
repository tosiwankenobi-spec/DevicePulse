"""DevicePulse backend — Smart Nudges tests (isolated).

Current contract: at most one nudge is ever returned, picked by priority
(forecast > reclaim > security). Reclaimable space is the phone's measured
cache only — a fresh user with no reading gets no nudge, and there is no
security fallback: the app cannot measure security state, so the security
candidate never fires.
"""

from datetime import datetime, timedelta, timezone

TOTAL_MB = 128000.0


def _reading(iso, user, cache_mb, free_mb=31744.0):
    return iso.client.post("/api/device/readings", headers=user["headers"],
                           json={"storage_total_mb": TOTAL_MB,
                                 "storage_free_mb": free_mb,
                                 "cache_mb": cache_mb, "battery_pct": 81})


def test_nudges_require_auth(iso):
    assert iso.client.get("/api/nudges/active").status_code == 401
    assert iso.client.post("/api/nudges/storage_reclaim/dismiss").status_code == 401


def test_fresh_user_gets_no_nudge(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() is None


def test_measured_cache_triggers_reclaim(iso):
    user = iso.seed_user()
    _reading(iso, user, cache_mb=2000.0)
    body = iso.client.get("/api/nudges/active", headers=user["headers"]).json()
    assert body is not None
    assert body["type"] == "storage_reclaim"
    assert "2.0 GB" in body["message"]
    assert body["cta_route"] == "/smart-scan"


def test_small_cache_triggers_nothing_not_a_security_fallback(iso):
    user = iso.seed_user()
    _reading(iso, user, cache_mb=100.0)
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() is None  # no invented security issue as a fallback


def test_dismiss_unknown_type_rejected(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/nudges/not_a_real_type/dismiss",
                        headers=user["headers"])
    assert r.status_code == 400


def test_dismissing_the_only_candidate_returns_null(iso):
    user = iso.seed_user()
    h = user["headers"]
    _reading(iso, user, cache_mb=2000.0)
    r = iso.client.post("/api/nudges/storage_reclaim/dismiss", headers=h)
    assert r.status_code == 200
    assert r.json() == {"dismissed": True, "type": "storage_reclaim"}
    assert iso.client.get("/api/nudges/active", headers=h).json() is None


def test_dismissal_cooldown_expires_after_24h(iso):
    user = iso.seed_user()
    h = user["headers"]
    _reading(iso, user, cache_mb=2000.0)
    iso.client.post("/api/nudges/storage_reclaim/dismiss", headers=h)
    assert iso.client.get("/api/nudges/active", headers=h).json() is None
    # Backdate the dismissal past the 24h cooldown: the nudge returns.
    old = datetime.now(timezone.utc) - timedelta(hours=25)
    iso.update_one("nudge_dismissals", {"user_id": user["user_id"]},
                   {"$set": {"dismissed_at": old}})
    body = iso.client.get("/api/nudges/active", headers=h).json()
    assert body is not None and body["type"] == "storage_reclaim"


def test_dismissal_is_per_user(iso):
    uid_a = iso.seed_user(prefix="NA_")
    uid_b = iso.seed_user(prefix="NB_")
    _reading(iso, uid_a, cache_mb=2000.0)
    _reading(iso, uid_b, cache_mb=2000.0)
    iso.client.post("/api/nudges/storage_reclaim/dismiss", headers=uid_a["headers"])
    assert iso.client.get("/api/nudges/active",
                          headers=uid_a["headers"]).json() is None
    body_b = iso.client.get("/api/nudges/active", headers=uid_b["headers"]).json()
    assert body_b is not None and body_b["type"] == "storage_reclaim"
