"""In-process release smoke test (no live Mongo daemon required).

Verifies the current contract end to end: free endpoints answer, retired
simulated endpoints return 410, Pro-gated endpoints fail closed (503 while
RevenueCat is unconfigured, 403 for a free user), and a verified Pro user
can use the Pro surface.
"""

FREE_OK = [
    ("get", "/api/", None),
    ("get", "/api/healthz", None),
    ("get", "/api/device/health", None),
    ("get", "/api/auth/me", None),
    ("get", "/api/auth/sessions", None),
    ("get", "/api/referral", None),
    ("post", "/api/referral/invite", None),
    ("get", "/api/reminders", None),
    ("get", "/api/streak", None),
    ("get", "/api/device/health-trend", None),
    ("get", "/api/forecast", None),
    ("get", "/api/pulse/daily", None),
    ("get", "/api/widget/summary", None),
    ("get", "/api/nudges/active", None),
    ("get", "/api/coach/daily", None),
    ("get", "/api/coach/insights", None),
]

RETIRED_410 = [
    ("get", "/api/device/storage", None),
    ("post", "/api/device/scan", None),
    ("get", "/api/device/cache-breakdown", None),
    ("post", "/api/forecast/quick-fix", None),
    ("get", "/api/device/duplicates", None),
    ("post", "/api/device/duplicates/scan", None),
    ("get", "/api/device/security", None),
    ("post", "/api/device/security/scan", None),
    ("get", "/api/device/battery", None),
    ("post", "/api/device/battery/optimize", None),
    ("get", "/api/device/large-files", None),
    ("post", "/api/device/large-files/scan", None),
    ("get", "/api/device/memory", None),
    ("post", "/api/device/memory/boost", None),
    ("post", "/api/autoclean/run-if-due", None),
]

PRO_GATED = [
    ("get", "/api/history", None),
    ("get", "/api/history/summary", None),
    ("get", "/api/family/group", None),
    ("get", "/api/reports/mine", None),
    ("get", "/api/coach/history", None),
    ("post", "/api/family/create", None),
    ("post", "/api/reports/generate", None),
    ("post", "/api/coach/chat", {"message": "hi"}),
    ("put", "/api/autoclean/schedule",
     {"enabled": True, "frequency": "daily", "categories": ["Junk files"]}),
    ("get", "/api/pro/routines", None),
]


def test_release_free_user_flows(iso):
    user = iso.seed_user()
    h = user["headers"]

    for method, path, body in FREE_OK:
        r = iso.client.request(method, path, headers=h, json=body)
        assert r.status_code == 200, f"{method.upper()} {path}: {r.status_code} {r.text[:120]}"

    for method, path, body in RETIRED_410:
        r = iso.client.request(method, path, headers=h, json=body)
        assert r.status_code == 410, f"{method.upper()} {path}: {r.status_code}"

    # RevenueCat unconfigured: verification fails closed with 503.
    r = iso.client.get("/api/entitlements/me", headers=h)
    assert r.status_code == 503
    r = iso.client.post("/api/entitlements/sync", headers=h, json={"is_pro": True})
    assert r.status_code == 503

    # A client-supplied Pro flag changes nothing while unconfigured.
    for method, path, body in PRO_GATED:
        r = iso.client.request(method, path, headers=h, json=body)
        assert r.status_code == 503, f"{method.upper()} {path}: {r.status_code}"

    # Free user with RevenueCat answering "not Pro": 403 on Pro endpoints.
    iso.set_rc_free()
    for method, path, body in PRO_GATED:
        r = iso.client.request(method, path, headers=h, json=body)
        assert r.status_code == 403, f"{method.upper()} {path}: {r.status_code}"

    # Free (non-Pro) writes still work.
    assert iso.client.put("/api/reminders", headers=h, json={
        "device_id": "self", "low_storage": True, "weekly_cleanup": True,
        "after_downloads": True, "battery_alerts": True}).status_code == 200
    assert iso.client.post("/api/device/clean", headers=h, json={
        "categories": ["junk", "cache"], "reclaimable_mb": 128}).status_code == 200
    assert iso.client.post("/api/device/readings", headers=h, json={
        "storage_total_mb": 128000, "storage_free_mb": 31744,
        "battery_pct": 81}).status_code == 200

    # AI recommendations fall back deterministically without an LLM key.
    recs = iso.client.post("/api/ai/recommendations", json={
        "health_score": 82, "storage_used_pct": 45, "battery_health_pct": 73,
        "duplicates_mb": 480, "junk_mb": 890, "threats": 0, "platform": "android"})
    assert recs.status_code == 200 and len(recs.json()) == 4


def test_release_pro_user_flows(iso):
    user = iso.seed_user()
    h = user["headers"]
    iso.set_rc_pro()

    r = iso.client.get("/api/entitlements/me", headers=h)
    assert r.status_code == 200 and r.json()["is_pro"] is True

    assert iso.client.post("/api/device/clean", headers=h, json={
        "categories": ["junk"], "reclaimable_mb": 128}).status_code == 200
    assert iso.client.get("/api/history", headers=h).status_code == 200
    assert iso.client.get("/api/history/summary", headers=h).status_code == 200
    assert iso.client.get("/api/pro/routines", headers=h).status_code == 200

    assert iso.client.post("/api/family/create", headers=h).status_code == 200
    assert iso.client.post("/api/family/leave", headers=h).status_code == 200

    report = iso.client.post("/api/reports/generate", headers=h)
    assert report.status_code == 200, report.text
    share_code = report.json()["share_code"]
    assert iso.client.get(f"/api/reports/{share_code}").status_code == 200
    assert iso.client.get(f"/r/{share_code}").status_code == 200

    assert iso.client.put("/api/autoclean/schedule", headers=h, json={
        "enabled": True, "frequency": "daily",
        "categories": ["Junk files"]}).status_code == 200
    assert iso.client.get("/api/autoclean/schedule", headers=h).status_code == 200
    # run-if-due is retired: 410 even for a Pro user.
    assert iso.client.post("/api/autoclean/run-if-due", headers=h).status_code == 410

    # Coach chat is Pro-gated but needs an LLM key for a real reply.
    assert iso.client.post("/api/coach/chat", headers=h,
                           json={"message": "What should I clean first?"}).status_code == 503
    assert iso.client.get("/api/coach/history", headers=h).status_code == 200

    # Push (fake provider): register + test + reminder all succeed.
    assert iso.client.post("/api/register-push", headers=h, json={
        "user_id": user["user_id"], "platform": "android",
        "device_token": "test-token"}).status_code == 201
    assert iso.client.post("/api/push/test", headers=h).status_code == 200
    assert iso.client.post("/api/push/cleanup-reminder", headers=h).status_code == 200
