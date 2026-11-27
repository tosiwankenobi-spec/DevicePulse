"""DevicePulse backend — real-readings-only contract (isolated).

Covers CHANGES.md: every number the server returns comes from a reading
the phone actually measured. Before any reading, scores are null; retired
simulated endpoints return HTTP 410; /device/clean no longer invents
before/after scores.

Runs in-process (TestClient + mongomock-motor). No live backend needed.
"""

from datetime import datetime, timedelta, timezone

import pytest

TOTAL_MB = 128000.0   # 125 GB
FREE_MB = 31744.0     # 31 GB free -> score 82, 75% used
READING = {"storage_total_mb": TOTAL_MB, "storage_free_mb": FREE_MB,
           "cache_mb": 512.0, "battery_pct": 81, "charging": False}


def _post_reading(iso, user, **overrides):
    body = {**READING, **overrides}
    return iso.client.post("/api/device/readings", headers=user["headers"],
                           json=body)


def _seed_reading(iso, user_id, total_mb, free_mb, measured_at, cache_mb=None,
                  battery_pct=None):
    doc = {"user_id": user_id, "storage_total_mb": total_mb,
           "storage_free_mb": free_mb,
           "measured_at": measured_at.isoformat() if isinstance(measured_at, datetime)
                          else measured_at}
    if cache_mb is not None:
        doc["cache_mb"] = cache_mb
    if battery_pct is not None:
        doc["battery_pct"] = battery_pct
    iso.insert("device_readings", doc)


# ---------- Posting a reading ----------

def test_post_reading_returns_real_score(iso):
    user = iso.seed_user()
    r = _post_reading(iso, user)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "score": 82}


def test_post_reading_rejects_free_above_total(iso):
    user = iso.seed_user()
    r = _post_reading(iso, user, storage_free_mb=TOTAL_MB + 1)
    assert r.status_code == 422, r.text


def test_post_reading_validates_ranges(iso):
    user = iso.seed_user()
    assert _post_reading(iso, user, storage_total_mb=0).status_code == 422
    assert _post_reading(iso, user, battery_pct=101).status_code == 422
    assert _post_reading(iso, user, storage_free_mb=-1).status_code == 422


def test_post_reading_requires_auth(iso):
    r = iso.client.post("/api/device/readings", json=READING)
    assert r.status_code == 401


# ---------- Health: null before a reading, real after ----------

def test_health_is_null_before_any_reading(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/device/health", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() == {"score": None, "status": None, "storage_used_gb": None,
                        "storage_total_gb": None, "battery_pct": None,
                        "measured_at": None}


def test_health_reflects_the_latest_reading(iso):
    user = iso.seed_user()
    _post_reading(iso, user)
    r = iso.client.get("/api/device/health", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["score"] == 82
    assert body["status"] == "Good"
    assert body["storage_used_gb"] == 94.0
    assert body["storage_total_gb"] == 125.0
    assert body["battery_pct"] == 81
    assert body["measured_at"] is not None


# ---------- Daily Pulse: null before, cached per day after ----------

def test_pulse_daily_is_null_before_any_reading(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/pulse/daily", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["score"] is None
    assert body["status"] is None
    assert body["headline"] == "Run a Smart Scan on your phone to get today's reading."
    assert body["delta"] == 0
    assert body["storage_used_pct"] is None
    assert body["battery_pct"] is None
    # A day with no reading is not cached.
    assert iso.count("pulse_daily", {"user_id": user["user_id"]}) == 0


def test_pulse_daily_uses_the_real_reading_and_caches_it(iso):
    user = iso.seed_user()
    _post_reading(iso, user)
    r1 = iso.client.get("/api/pulse/daily", headers=user["headers"])
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["score"] == 82
    assert body["status"] == "Good"
    assert body["storage_used_pct"] == 75
    assert body["battery_pct"] == 81
    assert body["delta"] == 0
    assert iso.count("pulse_daily", {"user_id": user["user_id"]}) == 1
    # Second call the same day returns the cached card.
    r2 = iso.client.get("/api/pulse/daily", headers=user["headers"])
    assert r2.json() == body


def test_pulse_daily_delta_reflects_yesterday(iso):
    user = iso.seed_user()
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    iso.insert("pulse_daily", {"user_id": user["user_id"], "date": yesterday,
                               "score": 70, "status": "Good",
                               "headline": "Yesterday.", "delta": 0,
                               "storage_used_pct": 80, "battery_pct": 70,
                               "security_ok": None})
    _post_reading(iso, user)
    r = iso.client.get("/api/pulse/daily", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["delta"] == 12  # 82 - 70


# ---------- Widget: live snapshot, never cached ----------

def test_widget_summary_is_null_before_any_reading(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/widget/summary", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["score"] is None
    assert body["status"] is None
    assert body["storage_used_gb"] is None
    assert body["updated_at"] is not None
    assert iso.count("pulse_daily", {"user_id": user["user_id"]}) == 0


def test_widget_summary_reflects_the_latest_reading(iso):
    user = iso.seed_user()
    _post_reading(iso, user)
    r = iso.client.get("/api/widget/summary", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["score"] == 82
    assert body["status"] == "Good"
    assert body["storage_used_pct"] == 75
    assert body["storage_used_gb"] == 94.0
    assert body["storage_total_gb"] == 125.0
    assert body["battery_pct"] == 81


# ---------- Forecast: slope from real readings only ----------

def test_forecast_is_null_with_no_readings(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/forecast", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_gb"] is None
    assert body["days_until_full"] is None
    assert body["has_trend"] is False


def test_forecast_has_no_trend_with_a_single_reading(iso):
    user = iso.seed_user()
    _post_reading(iso, user)
    r = iso.client.get("/api/forecast", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_gb"] == 125.0
    assert body["free_gb"] == 31.0
    assert body["used_gb"] == 94.0
    assert body["days_until_full"] is None
    assert body["has_trend"] is False


def test_forecast_projects_from_two_readings_a_day_apart(iso):
    user = iso.seed_user()
    t0 = datetime.now(timezone.utc) - timedelta(days=2)
    t1 = datetime.now(timezone.utc)
    _seed_reading(iso, user["user_id"], TOTAL_MB, 64000.0, t0)
    _seed_reading(iso, user["user_id"], TOTAL_MB, FREE_MB, t1)
    r = iso.client.get("/api/forecast", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    # Free space fell 31.5 GB in 2 days -> ~15.75 GB/day; 31 GB left -> 1 day.
    assert body["has_trend"] is True
    assert body["days_until_full"] == 1
    assert body["daily_growth_gb"] == pytest.approx(15.75, abs=0.1)
    assert len(body["projection"]) >= 2


def test_forecast_with_no_growth_has_trend_but_no_date(iso):
    user = iso.seed_user()
    t0 = datetime.now(timezone.utc) - timedelta(days=2)
    t1 = datetime.now(timezone.utc)
    _seed_reading(iso, user["user_id"], TOTAL_MB, FREE_MB, t0)
    _seed_reading(iso, user["user_id"], TOTAL_MB, FREE_MB, t1)
    r = iso.client.get("/api/forecast", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["has_trend"] is True
    assert body["days_until_full"] is None
    assert body["daily_growth_gb"] == 0


# ---------- Health trend: weekly points from real readings ----------

def test_health_trend_is_empty_with_no_readings(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/device/health-trend", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() == {"points": [], "change": None, "current": None}


def test_health_trend_uses_weekly_real_readings(iso):
    user = iso.seed_user()
    _seed_reading(iso, user["user_id"], TOTAL_MB, 64000.0,
                  datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc))
    _seed_reading(iso, user["user_id"], TOTAL_MB, FREE_MB,
                  datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc))
    r = iso.client.get("/api/device/health-trend", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["points"]) == 2
    assert body["points"][0]["score"] == 98  # 50% free -> 45 + 75
    assert body["points"][1]["score"] == 82
    assert body["change"] == 82 - 98
    assert body["current"] == 82


# ---------- Clean: no invented scores ----------

def test_clean_returns_no_invented_scores(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/device/clean", headers=user["headers"],
                        json={"categories": ["junk", "cache"],
                              "reclaimable_mb": 777.0})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reclaimed_mb"] == 777.0
    assert body["health_before"] is None
    assert body["health_after"] is None  # no reading yet: no score to show


def test_clean_health_after_uses_the_real_reading(iso):
    user = iso.seed_user()
    _post_reading(iso, user)
    r = iso.client.post("/api/device/clean", headers=user["headers"],
                        json={"categories": ["junk"], "reclaimable_mb": 100.0})
    assert r.status_code == 200, r.text
    assert r.json()["health_after"] == 82


def test_history_is_pro_gated(iso):
    user = iso.seed_user()
    iso.client.post("/api/device/clean", headers=user["headers"],
                    json={"categories": ["junk"], "reclaimable_mb": 42.0})
    iso.set_rc_free()
    r = iso.client.get("/api/history", headers=user["headers"])
    assert r.status_code == 403, r.text
    r = iso.client.get("/api/history/summary", headers=user["headers"])
    assert r.status_code == 403, r.text

    iso.set_rc_pro()
    r = iso.client.get("/api/history", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert any(x["reclaimed_mb"] == 42.0 for x in r.json())
    r = iso.client.get("/api/history/summary", headers=user["headers"])
    assert r.json()["total_cleanups"] == 1
    assert r.json()["total_reclaimed_mb"] == 42.0


# ---------- Retired simulated endpoints return 410 ----------

RETIRED = [
    ("GET", "/api/device/storage", None),
    ("POST", "/api/device/scan", None),
    ("GET", "/api/device/cache-breakdown", None),
    ("POST", "/api/forecast/quick-fix", None),
    ("GET", "/api/device/duplicates", None),
    ("POST", "/api/device/duplicates/scan", None),
    ("POST", "/api/device/duplicates/remove", {"group_ids": ["x"]}),
    ("GET", "/api/device/security", None),
    ("POST", "/api/device/security/scan", None),
    ("POST", "/api/device/security/findings/x/resolve", None),
    ("GET", "/api/device/battery", None),
    ("POST", "/api/device/battery/optimize", None),
    ("GET", "/api/device/large-files", None),
    ("POST", "/api/device/large-files/scan", None),
    ("POST", "/api/device/large-files/delete", {"file_ids": ["x"]}),
    ("GET", "/api/device/memory", None),
    ("POST", "/api/device/memory/boost", None),
    ("POST", "/api/autoclean/run-if-due", None),
    ("POST", "/api/family/remote-clean/someone", None),
]


@pytest.mark.parametrize("method,path,body", RETIRED)
def test_retired_endpoint_returns_410(iso, method, path, body):
    user = iso.seed_user()
    r = iso.client.request(method, path, headers=user["headers"], json=body)
    assert r.status_code == 410, f"{method} {path}: {r.status_code} {r.text[:120]}"


@pytest.mark.parametrize("method,path,body", RETIRED)
def test_retired_endpoint_still_requires_auth_where_applicable(iso, method, path, body):
    # /device/storage and /device/scan never required auth, so they 410
    # even without a token; every other retired endpoint 401s first.
    r = iso.client.request(method, path, json=body)
    if path in ("/api/device/storage", "/api/device/scan"):
        assert r.status_code == 410, f"{method} {path}: {r.status_code}"
    else:
        assert r.status_code == 401, f"{method} {path}: {r.status_code}"


# ---------- Nudges: measured cache only ----------

def test_fresh_user_gets_no_nudge(iso):
    user = iso.seed_user()
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() is None


def test_measured_cache_triggers_reclaim_nudge(iso):
    user = iso.seed_user()
    _post_reading(iso, user, cache_mb=2000.0)
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["type"] == "storage_reclaim"
    assert "2.0 GB" in body["message"]


def test_small_cache_triggers_no_nudge(iso):
    user = iso.seed_user()
    _post_reading(iso, user, cache_mb=100.0)
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert r.json() is None


def test_forecast_nudge_outranks_reclaim_and_dismiss_falls_through(iso):
    user = iso.seed_user()
    t0 = datetime.now(timezone.utc) - timedelta(days=2)
    t1 = datetime.now(timezone.utc)
    _seed_reading(iso, user["user_id"], TOTAL_MB, 100000.0, t0, cache_mb=2000.0)
    _seed_reading(iso, user["user_id"], TOTAL_MB, 20000.0, t1, cache_mb=2000.0)
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.json()["type"] == "storage_forecast"

    r = iso.client.post("/api/nudges/storage_forecast/dismiss",
                        headers=user["headers"])
    assert r.status_code == 200, r.text
    r = iso.client.get("/api/nudges/active", headers=user["headers"])
    assert r.json()["type"] == "storage_reclaim"


def test_dismiss_unknown_nudge_type_is_400(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/nudges/bogus/dismiss", headers=user["headers"])
    assert r.status_code == 400, r.text
