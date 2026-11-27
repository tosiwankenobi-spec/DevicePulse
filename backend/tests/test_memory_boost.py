"""DevicePulse backend — Memory/RAM Boost, retired (410).

The memory-boost endpoints were retired: RAM state lives on-device now,
so the server no longer synthesizes RAM snapshots or records boosts.
Every retired route answers 401 without a token and 410 Gone with one.
"""

import pytest


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/memory", None),
    ("post", "/api/device/memory/boost", {}),
])
def test_memory_endpoints_require_auth(iso, method, url, body):
    r = iso.client.request(method, url, json=body)
    assert r.status_code == 401


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/memory", None),
    ("post", "/api/device/memory/boost", {}),
])
def test_memory_endpoints_are_gone_for_free_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/memory", None),
    ("post", "/api/device/memory/boost", {}),
])
def test_memory_endpoints_are_gone_for_pro_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410
