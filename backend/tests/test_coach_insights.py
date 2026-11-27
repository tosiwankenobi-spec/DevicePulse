"""DevicePulse backend — AI Health Coach upgrade tests (isolated).

The insights feed is deterministic (no LLM calls): wins celebrate crossed
milestones, patterns surface a monthly plan around the top cleanup
category. Acking a win hides it permanently; acks are per-user.
"""

import uuid
from datetime import datetime, timedelta, timezone


def _insert_cleanup(iso, user_id, categories, reclaimed_mb=100.0, hours_ago=1):
    completed_at = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    iso.insert("cleanups", {
        "id": str(uuid.uuid4()),
        "device_id": user_id, "categories": categories,
        "reclaimed_mb": reclaimed_mb, "completed_at": completed_at})


def _insights(iso, user):
    return iso.client.get("/api/coach/insights",
                          headers=user["headers"]).json()


def test_insights_require_auth(iso):
    assert iso.client.get("/api/coach/insights").status_code == 401
    assert iso.client.post("/api/coach/insights/win_first_clean/ack").status_code == 401


def test_no_pattern_below_three_cleanups(iso):
    user = iso.seed_user()
    _insert_cleanup(iso, user["user_id"], ["Junk files"])
    _insert_cleanup(iso, user["user_id"], ["Junk files"])
    r = iso.client.get("/api/coach/insights", headers=user["headers"])
    assert r.status_code == 200, r.text
    assert "pattern" not in [i["kind"] for i in r.json()]


def test_top_category_surfaces_plan(iso):
    user = iso.seed_user()
    uid = user["user_id"]
    _insert_cleanup(iso, uid, ["Duplicates"])
    _insert_cleanup(iso, uid, ["Duplicates"])
    _insert_cleanup(iso, uid, ["Junk files"])
    r = iso.client.get("/api/coach/insights", headers=user["headers"])
    pattern = next((i for i in r.json() if i["kind"] == "pattern"), None)
    assert pattern is not None
    assert pattern["key"] == "pattern_duplicates"
    assert "Duplicates" in pattern["title"]
    assert pattern["action_route"] == "/smart-scan"


def test_tie_breaks_alphabetically(iso):
    user = iso.seed_user()
    uid = user["user_id"]
    _insert_cleanup(iso, uid, ["Duplicates"])
    _insert_cleanup(iso, uid, ["Junk files"])
    _insert_cleanup(iso, uid, ["Large files"])
    r = iso.client.get("/api/coach/insights", headers=user["headers"])
    pattern = next((i for i in r.json() if i["kind"] == "pattern"), None)
    assert pattern["key"] == "pattern_duplicates"


def test_first_cleanup_win_appears(iso):
    user = iso.seed_user()
    _insert_cleanup(iso, user["user_id"], ["Junk files"])
    wins = [i["key"] for i in _insights(iso, user) if i["kind"] == "win"]
    assert "win_first_clean" in wins


def test_gb_milestone_appears_from_reclaimed_total(iso):
    user = iso.seed_user()
    _insert_cleanup(iso, user["user_id"], ["Large files"], reclaimed_mb=1200.0)
    wins = [i["key"] for i in _insights(iso, user) if i["kind"] == "win"]
    assert "win_gb_1" in wins
    assert "win_gb_5" not in wins


def test_no_wins_for_fresh_user(iso):
    user = iso.seed_user()
    wins = [i["key"] for i in _insights(iso, user) if i["kind"] == "win"]
    assert wins == []


def test_ack_unknown_key_rejected(iso):
    user = iso.seed_user()
    r = iso.client.post("/api/coach/insights/not_a_real_win/ack",
                        headers=user["headers"])
    assert r.status_code == 400


def test_ack_removes_win_permanently(iso):
    user = iso.seed_user()
    _insert_cleanup(iso, user["user_id"], ["Junk files"])
    h = user["headers"]
    assert "win_first_clean" in [i["key"] for i in _insights(iso, user)
                                 if i["kind"] == "win"]
    ack = iso.client.post("/api/coach/insights/win_first_clean/ack", headers=h)
    assert ack.status_code == 200
    assert ack.json() == {"acknowledged": True, "key": "win_first_clean"}
    assert "win_first_clean" not in [i["key"] for i in _insights(iso, user)
                                     if i["kind"] == "win"]


def test_acking_one_win_does_not_hide_other_unseen_wins(iso):
    user = iso.seed_user()
    for _ in range(5):
        _insert_cleanup(iso, user["user_id"], ["Junk files"])
    h = user["headers"]
    iso.client.post("/api/coach/insights/win_first_clean/ack", headers=h)
    wins = [i["key"] for i in _insights(iso, user) if i["kind"] == "win"]
    assert "win_first_clean" not in wins
    assert "win_clean_5" in wins


def test_ack_is_per_user(iso):
    a = iso.seed_user(prefix="IA_")
    b = iso.seed_user(prefix="IB_")
    _insert_cleanup(iso, a["user_id"], ["Junk files"])
    _insert_cleanup(iso, b["user_id"], ["Junk files"])
    iso.client.post("/api/coach/insights/win_first_clean/ack",
                    headers=a["headers"])
    wins_a = [i["key"] for i in _insights(iso, a) if i["kind"] == "win"]
    wins_b = [i["key"] for i in _insights(iso, b) if i["kind"] == "win"]
    assert "win_first_clean" not in wins_a
    assert "win_first_clean" in wins_b
