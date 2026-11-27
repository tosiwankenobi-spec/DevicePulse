"""DevicePulse backend — Duplicate Photo AI, retired (410).

The duplicate-photo endpoints were retired: the app reads duplicates
directly on-device now, so the server no longer synthesizes groups, runs
scans, or records duplicate removals. Every retired route answers 401
without a token and 410 Gone with one.
"""

import pytest


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/duplicates", None),
    ("post", "/api/device/duplicates/scan", {}),
    ("post", "/api/device/duplicates/remove", {"group_ids": ["g1"]}),
])
def test_duplicate_endpoints_require_auth(iso, method, url, body):
    r = iso.client.request(method, url, json=body)
    assert r.status_code == 401


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/duplicates", None),
    ("post", "/api/device/duplicates/scan", {}),
    ("post", "/api/device/duplicates/remove", {"group_ids": ["g1"]}),
])
def test_duplicate_endpoints_are_gone_for_free_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/duplicates", None),
    ("post", "/api/device/duplicates/scan", {}),
    ("post", "/api/device/duplicates/remove", {"group_ids": ["g1"]}),
])
def test_duplicate_endpoints_are_gone_for_pro_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410
