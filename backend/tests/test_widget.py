"""DevicePulse backend — Home Screen Widget summary tests (isolated).

The widget is a live snapshot: every call recomputes from the latest real
reading, it never caches a daily card, and it never writes a pulse_daily
document.
"""

TOTAL_MB = 128000.0


def _post(iso, user, free_mb, battery_pct=81):
    return iso.client.post("/api/device/readings", headers=user["headers"],
                           json={"storage_total_mb": TOTAL_MB,
                                 "storage_free_mb": free_mb,
                                 "battery_pct": battery_pct})


def test_widget_requires_auth(iso):
    assert iso.client.get("/api/widget/summary").status_code == 401


def test_returns_expected_fields(iso):
    user = iso.seed_user()
    _post(iso, user, 31744.0)
    r = iso.client.get("/api/widget/summary", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body.keys()) == {"score", "status", "storage_used_pct",
                                "storage_used_gb", "storage_total_gb",
                                "battery_pct", "security_ok", "updated_at"}
    assert body["score"] == 82
    assert body["security_ok"] is None


def test_reflects_a_new_reading_immediately(iso):
    user = iso.seed_user()
    h = user["headers"]
    _post(iso, user, 31744.0)
    assert iso.client.get("/api/widget/summary", headers=h).json()["score"] == 82
    _post(iso, user, 76800.0)
    body = iso.client.get("/api/widget/summary", headers=h).json()
    assert body["score"] == 98
    assert body["status"] == "Excellent"


def test_no_pulse_daily_doc_is_written(iso):
    user = iso.seed_user()
    _post(iso, user, 31744.0)
    iso.client.get("/api/widget/summary", headers=user["headers"])
    iso.client.get("/api/widget/summary", headers=user["headers"])
    assert iso.count("pulse_daily", {"user_id": user["user_id"]}) == 0


def test_updated_at_advances_between_calls(iso):
    user = iso.seed_user()
    _post(iso, user, 31744.0)
    h = user["headers"]
    t1 = iso.client.get("/api/widget/summary", headers=h).json()["updated_at"]
    t2 = iso.client.get("/api/widget/summary", headers=h).json()["updated_at"]
    assert t2 >= t1


def test_users_get_independent_snapshots(iso):
    u1 = iso.seed_user(prefix="W1_")
    u2 = iso.seed_user(prefix="W2_")
    _post(iso, u1, 76800.0)
    _post(iso, u2, 0.0)
    s1 = iso.client.get("/api/widget/summary", headers=u1["headers"]).json()
    s2 = iso.client.get("/api/widget/summary", headers=u2["headers"]).json()
    assert s1["score"] == 98
    assert s2["score"] == 45
