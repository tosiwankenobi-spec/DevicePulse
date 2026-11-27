"""DevicePulse backend — Daily Pulse Check tests (isolated).

The card is computed from the latest real reading only. There is no
invented baseline and no "cleaned recently" boost: _compute_daily_pulse_score
always reports cleaned_last_24h=False, so the headline never claims a
cleanup effect that wasn't measured.
"""

import pytest

TOTAL_MB = 128000.0


def _reading(free_mb, battery_pct=81):
    return {"storage_total_mb": TOTAL_MB, "storage_free_mb": free_mb,
            "battery_pct": battery_pct}


def _post(iso, user, free_mb):
    return iso.client.post("/api/device/readings", headers=user["headers"],
                           json=_reading(free_mb))


def test_pulse_requires_auth(iso):
    assert iso.client.get("/api/pulse/daily").status_code == 401


@pytest.mark.parametrize("free_mb,score,status", [
    (76800.0, 98, "Excellent"),   # 60% free
    (31744.0, 82, "Good"),        # 31 GB free of 125 GB
    (12800.0, 60, "Needs Attention"),  # 10% free
    (0.0, 45, "Poor"),            # completely full
])
def test_score_and_status_bands(iso, free_mb, score, status):
    user = iso.seed_user()
    _post(iso, user, free_mb)
    r = iso.client.get("/api/pulse/daily", headers=user["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["score"] == score
    assert body["status"] == status
    assert 35 <= body["score"] <= 98


def test_headlines_match_the_reading(iso):
    user = iso.seed_user()
    h = user["headers"]
    # Great shape.
    _post(iso, user, 76800.0)
    assert iso.client.get("/api/pulse/daily", headers=h).json()["headline"] == \
        "Your device is in great shape today."
    # Tight storage: Good score but >=80% used.
    user2 = iso.seed_user(prefix="TIGHT_")
    _post(iso, user2, 19200.0)  # 15% free -> score 68, 85% used
    assert iso.client.get("/api/pulse/daily", headers=user2["headers"]).json()["headline"] == \
        "Storage is getting tight — a quick scan would help."
    # Needs attention.
    user3 = iso.seed_user(prefix="LOW_")
    _post(iso, user3, 12800.0)
    assert iso.client.get("/api/pulse/daily", headers=user3["headers"]).json()["headline"] == \
        "Your device could use some attention today."


def test_users_get_independent_cards(iso):
    u1 = iso.seed_user(prefix="P1_")
    u2 = iso.seed_user(prefix="P2_")
    _post(iso, u1, 76800.0)
    _post(iso, u2, 0.0)
    c1 = iso.client.get("/api/pulse/daily", headers=u1["headers"]).json()
    c2 = iso.client.get("/api/pulse/daily", headers=u2["headers"]).json()
    assert c1["score"] == 98 and c1["status"] == "Excellent"
    assert c2["score"] == 45 and c2["status"] == "Poor"


def test_card_shape(iso):
    user = iso.seed_user()
    _post(iso, user, 31744.0)
    body = iso.client.get("/api/pulse/daily", headers=user["headers"]).json()
    assert set(body.keys()) == {"date", "score", "status", "headline", "delta",
                                "storage_used_pct", "battery_pct", "security_ok"}
    assert body["security_ok"] is None  # not measurable by the app
