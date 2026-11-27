"""DevicePulse backend — Predictive Storage tests (isolated).

The forecast is the slope of real free-space readings: it needs two
readings at least a day apart, otherwise there is no trend. The one-tap
quick fix is retired (410) — it ran a simulated cleanup, which the
real-readings contract no longer allows.
"""

from datetime import datetime, timedelta, timezone

TOTAL_MB = 128000.0


def _seed_reading(iso, user_id, free_mb, measured_at):
    iso.insert("device_readings", {
        "user_id": user_id, "storage_total_mb": TOTAL_MB,
        "storage_free_mb": free_mb,
        "measured_at": measured_at.isoformat()})


def _two_readings(iso, user, free_then, free_now, days_apart=2):
    t1 = datetime.now(timezone.utc)
    t0 = t1 - timedelta(days=days_apart)
    _seed_reading(iso, user["user_id"], free_then, t0)
    _seed_reading(iso, user["user_id"], free_now, t1)


def test_forecast_and_quick_fix_require_auth(iso):
    assert iso.client.get("/api/forecast").status_code == 401
    assert iso.client.post("/api/forecast/quick-fix").status_code == 401


def test_quick_fix_is_retired(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/forecast/quick-fix", headers=user["headers"])
    assert r.status_code == 410


def test_fresh_user_has_no_trend(iso):
    user = iso.seed_user()
    body = iso.client.get("/api/forecast", headers=user["headers"]).json()
    assert body["has_trend"] is False
    assert body["daily_growth_gb"] is None
    assert body["days_until_full"] is None


def test_growing_free_space_has_trend_but_no_date(iso):
    user = iso.seed_user()
    _two_readings(iso, user, 31744.0, 64000.0)  # free space went UP
    body = iso.client.get("/api/forecast", headers=user["headers"]).json()
    assert body["has_trend"] is True
    assert body["daily_growth_gb"] == 0
    assert body["days_until_full"] is None


def test_projection_is_capped(iso):
    user = iso.seed_user()
    # 1.0 GB/day growth, 100 GB free -> 100 days out; projection capped.
    _two_readings(iso, user, 104448.0, 102400.0)
    body = iso.client.get("/api/forecast", headers=user["headers"]).json()
    assert body["days_until_full"] == 100
    assert len(body["projection"]) == 14  # 13 steps + final full day
    assert body["projection"][-1] == {"day": 100, "used_gb": 125.0, "pct": 100}


def test_forecast_nudge_fires_only_when_days_are_short(iso):
    user = iso.seed_user()
    # Fast shrink: 0 days until full -> forecast nudge (priority 0).
    _two_readings(iso, user, 100000.0, 20000.0)
    body = iso.client.get("/api/nudges/active", headers=user["headers"]).json()
    assert body is not None
    assert body["type"] == "storage_forecast"
    assert "day" in body["message"]
    assert body["cta_route"] == "/forecast"


def test_slow_growth_does_not_trigger_forecast_nudge(iso):
    user = iso.seed_user()
    # ~0.49 GB/day, ~97 GB free -> ~197 days out: no forecast nudge.
    _two_readings(iso, user, 100000.0, 99000.0)
    body = iso.client.get("/api/forecast", headers=user["headers"]).json()
    assert body["days_until_full"] > 14
    nudge = iso.client.get("/api/nudges/active", headers=user["headers"]).json()
    assert nudge is None  # no cache reported either, so nothing qualifies
