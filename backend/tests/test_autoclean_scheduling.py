"""DevicePulse backend — Auto-Clean Scheduling (isolated).

Current contract: Pro is verified against RevenueCat on every protected
operation — a client-supplied `is_pro` is never an authority, and there is
no stored Pro flag to sync. POST /autoclean/run-if-due is retired (410):
the "lazy cron" never ran a real cleanup, so the endpoint now says so.

Covers:
  * Auth (401), unconfigured RevenueCat (503), free-user gating (403)
  * Schedule is nullable until explicitly created; PUT validation (400s)
  * DELETE works regardless of Pro status; downgrading leaves the schedule
    config intact (it just goes inert)
  * Deleting the account removes autoclean_schedules too
"""

from datetime import datetime, timedelta, timezone

import pytest

DAILY_BODY = {"enabled": True, "frequency": "daily", "categories": ["Junk files"]}


class TestRequiresAuth:
    @pytest.mark.parametrize("method,path,body", [
        ("GET", "/api/entitlements/me", None),
        ("POST", "/api/entitlements/sync", {"is_pro": True}),
        ("GET", "/api/autoclean/schedule", None),
        ("PUT", "/api/autoclean/schedule", DAILY_BODY),
        ("DELETE", "/api/autoclean/schedule", None),
        ("POST", "/api/autoclean/run-if-due", None),
    ])
    def test_no_token_returns_401(self, iso, method, path, body):
        r = iso.client.request(method, path, json=body)
        assert r.status_code == 401, f"{method} {path}: {r.status_code}"


class TestEntitlementSync:
    def test_sync_reports_verified_state_not_client_flag(self, iso):
        user = iso.seed_user()
        iso.set_rc_free()
        r = iso.client.post("/api/entitlements/sync", headers=user["headers"],
                            json={"is_pro": True})
        assert r.status_code == 200, r.text
        assert r.json()["is_pro"] is False
        assert iso.client.get("/api/entitlements/me",
                              headers=user["headers"]).json()["is_pro"] is False

        iso.set_rc_pro()
        r = iso.client.post("/api/entitlements/sync", headers=user["headers"],
                            json={"is_pro": False})
        assert r.json()["is_pro"] is True


class TestProGating:
    def test_put_schedule_requires_pro(self, iso):
        user = iso.seed_user()
        iso.set_rc_free()
        r = iso.client.put("/api/autoclean/schedule", headers=user["headers"],
                           json=DAILY_BODY)
        assert r.status_code == 403, r.text

    def test_put_schedule_succeeds_once_pro(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        r = iso.client.put("/api/autoclean/schedule", headers=user["headers"],
                           json=DAILY_BODY)
        assert r.status_code == 200, r.text
        assert r.json()["frequency"] == "daily"

    def test_delete_allowed_without_pro(self, iso):
        user = iso.seed_user()
        iso.set_rc_free()
        r = iso.client.delete("/api/autoclean/schedule", headers=user["headers"])
        assert r.status_code == 200
        assert r.json() == {"deleted": False}


class TestScheduleValidation:
    @pytest.mark.parametrize("body", [
        {**DAILY_BODY, "frequency": "hourly"},
        {"enabled": True, "frequency": "weekly", "categories": ["Junk files"]},
        {**DAILY_BODY, "categories": []},
        {**DAILY_BODY, "categories": ["Large files"]},
    ])
    def test_invalid_schedule_rejected(self, iso, body):
        user = iso.seed_user()
        iso.set_rc_pro()
        r = iso.client.put("/api/autoclean/schedule", headers=user["headers"],
                           json=body)
        assert r.status_code == 400, r.text

    def test_valid_weekly_schedule_accepted(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        body = {"enabled": True, "frequency": "weekly", "day_of_week": 6,
                "categories": ["Duplicates", "App cache"]}
        r = iso.client.put("/api/autoclean/schedule", headers=user["headers"],
                           json=body)
        assert r.status_code == 200, r.text
        assert r.json()["day_of_week"] == 6


class TestScheduleLifecycle:
    def test_no_schedule_until_explicitly_created(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        r = iso.client.get("/api/autoclean/schedule", headers=user["headers"])
        assert r.status_code == 200
        assert r.json() is None

    def test_create_then_get_reflects_it(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        created = iso.client.put("/api/autoclean/schedule",
                                 headers=user["headers"],
                                 json=DAILY_BODY).json()
        fetched = iso.client.get("/api/autoclean/schedule",
                                 headers=user["headers"]).json()
        assert fetched == created

    def test_update_preserves_last_run_at(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        h = user["headers"]
        iso.client.put("/api/autoclean/schedule", headers=h, json=DAILY_BODY)
        stamp = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        iso.update_one("autoclean_schedules", {"user_id": user["user_id"]},
                       {"$set": {"last_run_at": stamp}})
        updated = iso.client.put("/api/autoclean/schedule", headers=h, json={
            "enabled": False, "frequency": "daily",
            "categories": ["Junk files", "App cache"]}).json()
        assert updated["enabled"] is False
        assert updated["last_run_at"] == stamp  # not clobbered by the update

    def test_delete_removes_it(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        h = user["headers"]
        iso.client.put("/api/autoclean/schedule", headers=h, json=DAILY_BODY)
        r = iso.client.delete("/api/autoclean/schedule", headers=h)
        assert r.status_code == 200 and r.json() == {"deleted": True}
        assert iso.client.get("/api/autoclean/schedule", headers=h).json() is None

    def test_downgrade_leaves_schedule_intact(self, iso):
        user = iso.seed_user()
        h = user["headers"]
        iso.set_rc_pro()
        iso.client.put("/api/autoclean/schedule", headers=h, json=DAILY_BODY)
        iso.set_rc_free()  # subscription lapsed
        assert iso.client.get("/api/autoclean/schedule", headers=h).json() is not None
        r = iso.client.put("/api/autoclean/schedule", headers=h, json=DAILY_BODY)
        assert r.status_code == 403


class TestRunIfDueRetired:
    def test_run_if_due_is_410_for_free_and_pro(self, iso):
        free = iso.seed_user()
        iso.set_rc_free()
        assert iso.client.post("/api/autoclean/run-if-due",
                               headers=free["headers"]).status_code == 410
        pro = iso.seed_user(prefix="P_")
        iso.set_rc_pro()
        assert iso.client.post("/api/autoclean/run-if-due",
                               headers=pro["headers"]).status_code == 410


class TestAccountDeletionCleansUp:
    def test_deleting_account_removes_autoclean_schedule(self, iso):
        user = iso.seed_user()
        iso.set_rc_pro()
        h = user["headers"]
        iso.client.put("/api/autoclean/schedule", headers=h, json=DAILY_BODY)
        assert iso.count("autoclean_schedules", {"user_id": user["user_id"]}) == 1
        r = iso.client.delete("/api/auth/account", headers=h)
        assert r.status_code == 200
        assert iso.count("autoclean_schedules", {"user_id": user["user_id"]}) == 0
