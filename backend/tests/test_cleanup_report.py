"""DevicePulse backend — Shareable Cleanup Report tests (isolated).

GET /reports/mine and POST /reports/generate are Pro-gated; GET
/reports/{share_code} and GET /r/{share_code} are intentionally public.
Each generate call mints a new share code and freezes a snapshot of the
user's real history; regenerating never mutates an older shared report.
"""

import uuid
from datetime import datetime, timedelta, timezone


def _insert_cleanup(iso, user_id, hours_ago, reclaimed_mb=100.0, categories=None):
    completed_at = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    iso.insert("cleanups", {
        "id": str(uuid.uuid4()), "device_id": user_id,
        "categories": categories or ["Junk files"],
        "reclaimed_mb": reclaimed_mb, "completed_at": completed_at})


def _pro_user(iso, prefix="CRPT_", name="Reporty Tester"):
    user = iso.seed_user(prefix=prefix, name=name)
    iso.set_rc_pro()
    return user


def test_reports_require_auth(iso):
    assert iso.client.get("/api/reports/mine").status_code == 401
    assert iso.client.post("/api/reports/generate").status_code == 401


def test_public_view_does_not_require_auth(iso):
    # A bogus code with no token should 404 (not found), never 401.
    assert iso.client.get("/api/reports/CR-NOTREAL").status_code == 404


def test_reports_are_pro_gated(iso):
    user = iso.seed_user()
    iso.set_rc_free()
    assert iso.client.get("/api/reports/mine", headers=user["headers"]).status_code == 403
    assert iso.client.post("/api/reports/generate",
                           headers=user["headers"]).status_code == 403


def test_no_report_until_explicitly_generated(iso):
    user = _pro_user(iso)
    r = iso.client.get("/api/reports/mine", headers=user["headers"])
    assert r.status_code == 200
    assert r.json() is None


def test_generate_creates_a_report_with_share_code(iso):
    user = _pro_user(iso)
    h = user["headers"]
    r = iso.client.post("/api/reports/generate", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["share_code"].startswith("CR-")
    assert body["total_cleanups"] == 0
    assert body["total_reclaimed_mb"] == 0
    assert body["display_name"] == "Reporty"  # first name only
    r2 = iso.client.get("/api/reports/mine", headers=h)
    assert r2.json()["share_code"] == body["share_code"]


def test_regenerate_mints_a_new_code_and_mine_returns_the_latest(iso):
    user = _pro_user(iso)
    h = user["headers"]
    first = iso.client.post("/api/reports/generate", headers=h).json()
    second = iso.client.post("/api/reports/generate", headers=h).json()
    assert first["share_code"] != second["share_code"]
    latest = iso.client.get("/api/reports/mine", headers=h).json()
    assert latest["share_code"] == second["share_code"]
    # The OLD code still resolves publicly — regenerating didn't delete it.
    r = iso.client.get(f"/api/reports/{first['share_code']}")
    assert r.status_code == 200
    assert r.json()["share_code"] == first["share_code"]


def test_report_reflects_real_history_not_fabricated(iso):
    user = _pro_user(iso)
    h = user["headers"]
    for _ in range(4):
        _insert_cleanup(iso, user["user_id"], hours_ago=2, reclaimed_mb=250.0,
                        categories=["Junk files"])
    report = iso.client.post("/api/reports/generate", headers=h).json()
    assert report["total_cleanups"] == 4
    assert report["total_reclaimed_mb"] == 1000.0
    assert report["total_reclaimed_gb"] == round(1000.0 / 1024, 2)
    assert report["top_category"] == "Junk files"
    # Cross-check against the same source-of-truth endpoints used elsewhere.
    streak = iso.client.get("/api/streak", headers=h).json()
    forecast = iso.client.get("/api/forecast", headers=h).json()
    assert report["current_streak_weeks"] == streak["current_streak_weeks"]
    assert report["days_until_full"] == forecast["days_until_full"]


def test_two_users_with_different_histories_get_different_reports(iso):
    a = _pro_user(iso, prefix="CRPT_A_", name="Alice Aardvark")
    b = _pro_user(iso, prefix="CRPT_B_", name="Bob Builder")
    for _ in range(6):
        _insert_cleanup(iso, a["user_id"], hours_ago=1, reclaimed_mb=400.0,
                        categories=["Duplicates"])
    ra = iso.client.post("/api/reports/generate", headers=a["headers"]).json()
    rb = iso.client.post("/api/reports/generate", headers=b["headers"]).json()
    assert ra["total_cleanups"] != rb["total_cleanups"]
    assert ra["total_reclaimed_mb"] != rb["total_reclaimed_mb"]
    assert ra["display_name"] == "Alice"
    assert rb["display_name"] == "Bob"
    assert ra["top_category"] == "Duplicates"
    assert rb["top_category"] is None  # not enough history for a pattern yet


def test_public_view_matches_generated_report(iso):
    user = _pro_user(iso)
    h = user["headers"]
    _insert_cleanup(iso, user["user_id"], hours_ago=3, reclaimed_mb=150.0)
    generated = iso.client.post("/api/reports/generate", headers=h).json()
    r = iso.client.get(f"/api/reports/{generated['share_code']}")
    assert r.status_code == 200
    assert r.json() == generated


def test_public_view_never_exposes_user_id_or_email(iso):
    user = _pro_user(iso)
    generated = iso.client.post("/api/reports/generate",
                                headers=user["headers"]).json()
    body = iso.client.get(f"/api/reports/{generated['share_code']}").json()
    assert "user_id" not in body
    assert "email" not in body
    assert user["user_id"] not in str(body)


def test_unknown_share_code_is_404(iso):
    assert iso.client.get("/api/reports/CR-ZZZZZZ").status_code == 404


def test_share_code_lookup_is_case_insensitive(iso):
    user = _pro_user(iso)
    generated = iso.client.post("/api/reports/generate",
                                headers=user["headers"]).json()
    r = iso.client.get(f"/api/reports/{generated['share_code'].lower()}")
    assert r.status_code == 200
    assert r.json()["share_code"] == generated["share_code"]


def test_html_page_renders_real_stats(iso):
    user = _pro_user(iso)
    h = user["headers"]
    for _ in range(3):
        _insert_cleanup(iso, user["user_id"], hours_ago=1, reclaimed_mb=800.0,
                        categories=["Large files"])
    generated = iso.client.post("/api/reports/generate", headers=h).json()
    assert generated["top_category"] == "Large files"
    r = iso.client.get(f"/r/{generated['share_code']}")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("content-type", "")
    assert "Reporty" in r.text
    assert f"{generated['total_reclaimed_gb']} GB" in r.text
    assert "Large files" in r.text


def test_html_page_unknown_code_is_404_page_not_json(iso):
    r = iso.client.get("/r/CR-NOPE00")
    assert r.status_code == 404
    assert "text/html" in r.headers.get("content-type", "")
    assert "not found" in r.text.lower()


def test_deleting_account_removes_cleanup_reports(iso):
    user = _pro_user(iso, prefix="CRPT_DEL_")
    h = user["headers"]
    generated = iso.client.post("/api/reports/generate", headers=h).json()
    assert iso.count("cleanup_reports", {"user_id": user["user_id"]}) == 1
    r = iso.client.delete("/api/auth/account", headers=h)
    assert r.status_code == 200
    assert iso.count("cleanup_reports", {"user_id": user["user_id"]}) == 0
    assert iso.client.get(f"/api/reports/{generated['share_code']}").status_code == 404
