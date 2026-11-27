"""DevicePulse backend — auth gating + per-user scoping (IDOR) tests (isolated).

Current contract (vs. the original integration version):
  * GET /device/health now requires auth; GET /device/storage and
    POST /device/scan are retired (410) and never required auth.
  * /history, /history/summary, /family/* and /reports/* are Pro-gated:
    a verified Pro user (mocked RevenueCat) is used wherever the test
    needs to read them.
  * GET /device/cache-breakdown and POST /family/remote-clean/* are
    retired (410).
  * GET /device/health-trend returns no points until the phone has
    reported real readings (no invented baseline).

Runs in-process (TestClient + mongomock-motor). No live backend needed.
"""

import pytest

# Endpoints that MUST require auth (401 without a Bearer token).
PROTECTED = [
    ("GET", "/api/device/health", None),
    ("GET", "/api/auth/me", None),
    ("GET", "/api/history", None),
    ("GET", "/api/streak", None),
    ("GET", "/api/forecast", None),
    ("POST", "/api/forecast/quick-fix", None),
    ("GET", "/api/device/health-trend", None),
    ("GET", "/api/reminders", None),
    ("PUT", "/api/reminders", {"device_id": "x", "low_storage": True,
                               "weekly_cleanup": True, "after_downloads": True,
                               "battery_alerts": False}),
    ("GET", "/api/referral", None),
    ("POST", "/api/referral/invite", {}),
    ("POST", "/api/streak/freeze", {}),
    ("GET", "/api/family/group", None),
    ("POST", "/api/family/create", None),
    ("POST", "/api/family/join", {"invite_code": "X"}),
    ("POST", "/api/family/leave", None),
    ("POST", "/api/family/remote-clean/does-not-exist", None),
    ("POST", "/api/device/clean", {"categories": ["junk"], "reclaimable_mb": 100.0}),
    ("GET", "/api/device/cache-breakdown", None),
    ("GET", "/api/auth/sessions", None),
    ("POST", "/api/auth/sessions/does-not-exist/revoke", {}),
    ("DELETE", "/api/auth/account", None),
    ("GET", "/api/coach/daily", None),
    ("GET", "/api/coach/history", None),
    ("DELETE", "/api/coach/history", None),
    ("POST", "/api/coach/chat", {"message": "hi"}),
    ("GET", "/api/pulse/daily", None),
    ("GET", "/api/widget/summary", None),
    ("GET", "/api/nudges/active", None),
    ("POST", "/api/nudges/storage_reclaim/dismiss", None),
    ("GET", "/api/coach/insights", None),
    ("POST", "/api/coach/insights/win_first_clean/ack", None),
    ("GET", "/api/reports/mine", None),
    ("POST", "/api/reports/generate", None),
    ("GET", "/api/entitlements/me", None),
    ("POST", "/api/entitlements/sync", {"is_pro": True}),
    ("GET", "/api/autoclean/schedule", None),
    ("PUT", "/api/autoclean/schedule", {"enabled": True, "frequency": "daily",
                                        "categories": ["Junk files"]}),
    ("DELETE", "/api/autoclean/schedule", None),
    ("POST", "/api/autoclean/run-if-due", None),
    ("GET", "/api/device/duplicates", None),
    ("POST", "/api/device/duplicates/scan", None),
    ("POST", "/api/device/duplicates/remove", {"group_ids": ["does-not-exist"]}),
    ("GET", "/api/device/security", None),
    ("POST", "/api/device/security/scan", None),
    ("POST", "/api/device/security/findings/does-not-exist/resolve", None),
    ("GET", "/api/device/battery", None),
    ("POST", "/api/device/battery/optimize", None),
    ("GET", "/api/device/large-files", None),
    ("POST", "/api/device/large-files/scan", None),
    ("POST", "/api/device/large-files/delete", {"file_ids": ["does-not-exist"]}),
    ("GET", "/api/device/memory", None),
    ("POST", "/api/device/memory/boost", None),
    ("GET", "/api/pro/routines", None),
]

# Retired endpoints that never required auth (410 even without a token).
RETIRED_PUBLIC = [
    ("GET", "/api/device/storage", None),
    ("POST", "/api/device/scan", None),
]


class TestProtectedRequireAuth:
    @pytest.mark.parametrize("method,path,body", PROTECTED)
    def test_no_token_returns_401(self, iso, method, path, body):
        r = iso.client.request(method, path, json=body)
        assert r.status_code == 401, f"{method} {path}: {r.status_code}"


class TestRetiredPublicEndpoints:
    @pytest.mark.parametrize("method,path,body", RETIRED_PUBLIC)
    def test_410_without_token(self, iso, method, path, body):
        r = iso.client.request(method, path, json=body)
        assert r.status_code == 410, f"{method} {path}: {r.status_code}"


class TestAuthSessionInvalid:
    def test_bogus_session_id_returns_401(self, iso):
        r = iso.client.post("/api/auth/session",
                            json={"session_id": "definitely-not-a-real-session-id-xyz"})
        assert r.status_code == 401, f"Expected 401, got {r.status_code}: {r.text[:200]}"


class TestSeededSessionFlow:
    def test_me_returns_seeded_user(self, iso):
        user = iso.seed_user()
        r = iso.client.get("/api/auth/me", headers=user["headers"])
        assert r.status_code == 200
        assert r.json()["user_id"] == user["user_id"]

    def test_clean_persists_and_pro_history_reflects(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        r = iso.client.post("/api/device/clean", headers=h,
                            json={"categories": ["junk", "cache"],
                                  "reclaimable_mb": 777.0})
        assert r.status_code == 200
        assert r.json()["reclaimed_mb"] == 777.0

        # History is Pro-gated: free users cannot read it.
        iso.set_rc_free()
        assert iso.client.get("/api/history", headers=h).status_code == 403
        iso.set_rc_pro()
        r2 = iso.client.get("/api/history", headers=h)
        assert r2.status_code == 200
        assert any(x["reclaimed_mb"] == 777.0 for x in r2.json())

    def test_family_group_create_and_leave(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        h = user["headers"]
        r0 = iso.client.get("/api/family/group", headers=h)
        assert r0.status_code == 200 and r0.json() is None

        r = iso.client.post("/api/family/create", headers=h)
        assert r.status_code == 200
        body = r.json()
        assert body["is_owner"] is True
        assert body["invite_code"].startswith("FAM-")
        assert len(body["members"]) == 1
        assert body["members"][0]["user_id"] == user["user_id"]

        assert iso.client.get("/api/family/group", headers=h).json()["id"] == body["id"]

        r2 = iso.client.post("/api/family/leave", headers=h)
        assert r2.status_code == 200 and r2.json() == {"left": True}
        r3 = iso.client.post("/api/family/leave", headers=h)
        assert r3.status_code == 400  # no longer in a group

    def test_family_join_flow(self, iso):
        owner = iso.seed_user(prefix="OWN_")
        member = iso.seed_user(prefix="MEM_")
        iso.set_rc_pro()
        ho = owner["headers"]
        hm = member["headers"]
        code = iso.client.post("/api/family/create", headers=ho).json()["invite_code"]
        r = iso.client.post("/api/family/join", headers=hm,
                            json={"invite_code": code})
        assert r.status_code == 200, r.text
        joined = r.json()
        assert joined["is_owner"] is False
        assert len(joined["members"]) == 2

        group = iso.client.get("/api/family/group", headers=ho).json()
        assert {m["user_id"] for m in group["members"]} == {
            owner["user_id"], member["user_id"]}

        # Remote clean is retired: 410 even for the group owner.
        r2 = iso.client.post(
            f"/api/family/remote-clean/{member['user_id']}", headers=ho)
        assert r2.status_code == 410

    def test_join_rejects_unknown_invite_code(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        r = iso.client.post("/api/family/join", headers=user["headers"],
                            json={"invite_code": "FAM-NOPE99"})
        assert r.status_code == 404

    def test_streak_and_freeze_once_per_month(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        r = iso.client.get("/api/streak", headers=h)
        assert r.status_code == 200
        assert "current_streak_weeks" in r.json()

        r1 = iso.client.post("/api/streak/freeze", headers=h)
        assert r1.status_code == 200, r1.text
        r2 = iso.client.post("/api/streak/freeze", headers=h)
        assert r2.status_code == 400

    def test_forecast_and_health_trend_empty_for_fresh_user(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        r = iso.client.get("/api/forecast", headers=h)
        assert r.status_code == 200
        assert r.json()["total_gb"] is None  # no readings yet: no invented totals

        r2 = iso.client.get("/api/device/health-trend", headers=h)
        assert r2.status_code == 200
        assert r2.json()["points"] == []  # no invented baseline

    def test_reminders_get_put(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        r = iso.client.get("/api/reminders", headers=h)
        assert r.status_code == 200
        prefs = r.json()
        prefs["battery_alerts"] = True
        r2 = iso.client.put("/api/reminders", headers=h, json=prefs)
        assert r2.status_code == 200
        assert r2.json()["battery_alerts"] is True

    def test_referral_and_invite(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        r = iso.client.get("/api/referral", headers=h)
        assert r.status_code == 200
        assert r.json()["invited_count"] == 0
        r2 = iso.client.post("/api/referral/invite", headers=h)
        assert r2.status_code == 200
        assert r2.json()["invited_count"] == 1

    def test_cache_breakdown_is_retired(self, iso):
        user = iso.seed_user()
        r = iso.client.get("/api/device/cache-breakdown", headers=user["headers"])
        assert r.status_code == 410


class TestIDORScoping:
    def test_two_unrelated_users_isolated_family_and_history(self, iso):
        u1 = iso.seed_user(prefix="A_")
        u2 = iso.seed_user(prefix="B_")
        iso.set_rc_pro()
        h1 = u1["headers"]
        h2 = u2["headers"]

        r = iso.client.post("/api/family/create", headers=h1)
        assert r.status_code == 200
        group_a_id = r.json()["id"]
        r = iso.client.post("/api/device/clean", headers=h1,
                            json={"categories": ["junk"], "reclaimable_mb": 111.0})
        assert r.status_code == 200

        r_fam = iso.client.post("/api/family/create", headers=h2)
        assert r_fam.status_code == 200
        assert r_fam.json()["id"] != group_a_id
        assert not any(m["user_id"] == u1["user_id"]
                       for m in r_fam.json()["members"]), \
            "IDOR: user B sees user A in their family group"

        r_hist = iso.client.get("/api/history", headers=h2)
        assert r_hist.status_code == 200
        assert not any(x["reclaimed_mb"] == 111.0 for x in r_hist.json()), \
            "IDOR: user B sees user A's history entry"


class TestExpiredSession:
    def test_expired_token_returns_401(self, iso):
        user = iso.seed_user()
        expired = iso.seed_session(user["user_id"], "expired-token-xyz",
                                   expired=True)
        r = iso.client.get("/api/auth/me", headers=expired["headers"])
        assert r.status_code == 401, f"Expected 401, got {r.status_code}"


class TestInvalidTokenShape:
    def test_missing_bearer_prefix_returns_401(self, iso):
        r = iso.client.get("/api/auth/me", headers={"Authorization": "not-a-real-token"})
        assert r.status_code == 401

    def test_unknown_bearer_token_returns_401(self, iso):
        r = iso.client.get("/api/auth/me",
                           headers={"Authorization": "Bearer unknown-token-abc"})
        assert r.status_code == 401


class TestSessionsListAndRevoke:
    def test_sessions_list_marks_current(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        r = iso.client.get("/api/auth/sessions", headers=h)
        assert r.status_code == 200, r.text
        data = r.json()
        assert isinstance(data, list) and len(data) >= 1
        for s in data:
            assert {"sid", "created_at", "expires_at", "current"} <= set(s.keys())
        currents = [s for s in data if s["current"]]
        assert len(currents) == 1
        assert currents[0]["sid"] == user["sid"]

    def test_sessions_list_only_own_user(self, iso):
        u1 = iso.seed_user(prefix="LA_")
        u2 = iso.seed_user(prefix="LB_")
        r = iso.client.get("/api/auth/sessions", headers=u1["headers"])
        assert r.status_code == 200
        sids = [s["sid"] for s in r.json()]
        assert u1["sid"] in sids
        assert u2["sid"] not in sids, "IDOR: user A sees user B's session sid"

    def test_revoke_own_extra_session(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        extra = iso.seed_session(user["user_id"], "extra-token-xyz")
        r = iso.client.post(f"/api/auth/sessions/{extra['sid']}/revoke", headers=h)
        assert r.status_code == 200 and r.json() == {"revoked": True}
        r2 = iso.client.get("/api/auth/me", headers=extra["headers"])
        assert r2.status_code == 401
        r3 = iso.client.get("/api/auth/me", headers=h)
        assert r3.status_code == 200

    def test_revoke_nonexistent_sid_returns_revoked_false(self, iso):
        user = iso.seed_user()
        r = iso.client.post("/api/auth/sessions/nonexistent0/revoke",
                            headers=user["headers"])
        assert r.status_code == 200 and r.json() == {"revoked": False}

    def test_cannot_revoke_other_users_sid(self, iso):
        u1 = iso.seed_user(prefix="R1_")
        u2 = iso.seed_user(prefix="R2_")
        r = iso.client.post(f"/api/auth/sessions/{u1['sid']}/revoke",
                            headers=u2["headers"])
        assert r.status_code == 200 and r.json() == {"revoked": False}, \
            "IDOR: user B was able to revoke user A's session"
        r2 = iso.client.get("/api/auth/me", headers=u1["headers"])
        assert r2.status_code == 200


class TestAccountDeletion:
    def test_delete_removes_user_sessions_and_data(self, iso):
        user = iso.seed_user(prefix="DEL_")
        h = user["headers"]
        iso.set_rc_pro()
        assert iso.client.post("/api/device/clean", headers=h,
                               json={"categories": ["junk"],
                                     "reclaimable_mb": 42.0}).status_code == 200
        assert iso.client.post("/api/family/create", headers=h).status_code == 200
        assert iso.client.get("/api/referral", headers=h).status_code == 200
        assert iso.client.get("/api/reminders", headers=h).status_code == 200

        r = iso.client.delete("/api/auth/account", headers=h)
        assert r.status_code == 200 and r.json() == {"deleted": True}

        r2 = iso.client.get("/api/auth/me", headers=h)
        assert r2.status_code == 401

        assert iso.find_one("users", {"user_id": user["user_id"]}) is None
        assert iso.count("user_sessions", {"user_id": user["user_id"]}) == 0
        assert iso.count("cleanups", {"device_id": user["user_id"]}) == 0
        assert iso.count("family_memberships", {"user_id": user["user_id"]}) == 0
        assert iso.count("family_groups", {"owner_id": user["user_id"]}) == 0
        assert iso.count("referrals", {"device_id": user["user_id"]}) == 0
        assert iso.count("reminders", {"device_id": user["user_id"]}) == 0

    def test_delete_leaves_other_user_data_untouched(self, iso):
        a = iso.seed_user(prefix="KA_")
        b = iso.seed_user(prefix="KB_")
        iso.set_rc_pro()
        ha, hb = a["headers"], b["headers"]
        iso.client.post("/api/device/clean", headers=ha,
                        json={"categories": ["junk"], "reclaimable_mb": 10.0})
        iso.client.post("/api/device/clean", headers=hb,
                        json={"categories": ["junk"], "reclaimable_mb": 20.0})
        b_group_id = iso.client.post("/api/family/create", headers=hb).json()["id"]

        r = iso.client.delete("/api/auth/account", headers=ha)
        assert r.status_code == 200

        r2 = iso.client.get("/api/auth/me", headers=hb)
        assert r2.status_code == 200 and r2.json()["user_id"] == b["user_id"]
        r3 = iso.client.get("/api/history", headers=hb)
        assert r3.status_code == 200 and any(
            x["reclaimed_mb"] == 20.0 for x in r3.json())
        r4 = iso.client.get("/api/family/group", headers=hb)
        assert r4.status_code == 200 and r4.json()["id"] == b_group_id

    def test_delete_owner_account_transfers_family_ownership(self, iso):
        owner = iso.seed_user(prefix="FAMDEL_OWN_")
        member = iso.seed_user(prefix="FAMDEL_MEM_")
        iso.set_rc_pro()
        ho, hm = owner["headers"], member["headers"]
        group = iso.client.post("/api/family/create", headers=ho).json()
        iso.client.post("/api/family/join", headers=hm,
                        json={"invite_code": group["invite_code"]})

        r = iso.client.delete("/api/auth/account", headers=ho)
        assert r.status_code == 200

        r2 = iso.client.get("/api/family/group", headers=hm)
        assert r2.status_code == 200
        body = r2.json()
        assert body["id"] == group["id"]
        assert body["is_owner"] is True
        assert len(body["members"]) == 1
        assert body["members"][0]["user_id"] == member["user_id"]
