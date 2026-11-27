"""DevicePulse backend — Security signals, retired (410).

The security endpoints were retired: session revocation stays available
via POST /auth/sessions/{sid}/revoke, but the server no longer synthesizes
security findings or records scans/resolutions. Every retired route
answers 401 without a token and 410 Gone with one.
"""

import pytest


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/security", None),
    ("post", "/api/device/security/scan", {}),
    ("post", "/api/device/security/findings/abc123/resolve", {}),
])
def test_security_endpoints_require_auth(iso, method, url, body):
    r = iso.client.request(method, url, json=body)
    assert r.status_code == 401


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/security", None),
    ("post", "/api/device/security/scan", {}),
    ("post", "/api/device/security/findings/abc123/resolve", {}),
])
def test_security_endpoints_are_gone_for_free_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/security", None),
    ("post", "/api/device/security/scan", {}),
    ("post", "/api/device/security/findings/abc123/resolve", {}),
])
def test_security_endpoints_are_gone_for_pro_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410
