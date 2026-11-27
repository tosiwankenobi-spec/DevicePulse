"""DevicePulse backend — Battery Health & Optimizer, retired (410).

The battery endpoints were retired: battery state lives on-device now, so
the server no longer synthesizes battery snapshots or records optimizer
runs. Every retired route answers 401 without a token and 410 Gone with
one.
"""

import pytest


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/battery", None),
    ("post", "/api/device/battery/optimize", {}),
])
def test_battery_endpoints_require_auth(iso, method, url, body):
    r = iso.client.request(method, url, json=body)
    assert r.status_code == 401


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/battery", None),
    ("post", "/api/device/battery/optimize", {}),
])
def test_battery_endpoints_are_gone_for_free_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/battery", None),
    ("post", "/api/device/battery/optimize", {}),
])
def test_battery_endpoints_are_gone_for_pro_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410
