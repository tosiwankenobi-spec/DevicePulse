"""DevicePulse backend — Large File Cleanup, retired (410).

The large-file endpoints were retired: the app reads large files directly
on-device now, so the server no longer synthesizes file lists, runs scans,
or records large-file deletions. Every retired route answers 401 without a
token and 410 Gone with one.
"""

import pytest


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/large-files", None),
    ("post", "/api/device/large-files/scan", {}),
    ("post", "/api/device/large-files/delete", {"file_ids": ["f1"]}),
])
def test_large_file_endpoints_require_auth(iso, method, url, body):
    r = iso.client.request(method, url, json=body)
    assert r.status_code == 401


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/large-files", None),
    ("post", "/api/device/large-files/scan", {}),
    ("post", "/api/device/large-files/delete", {"file_ids": ["f1"]}),
])
def test_large_file_endpoints_are_gone_for_free_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_free()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410


@pytest.mark.parametrize("method,url,body", [
    ("get", "/api/device/large-files", None),
    ("post", "/api/device/large-files/scan", {}),
    ("post", "/api/device/large-files/delete", {"file_ids": ["f1"]}),
])
def test_large_file_endpoints_are_gone_for_pro_users(iso, method, url, body):
    user = iso.seed_user()
    iso.set_rc_pro()
    r = iso.client.request(method, url, headers=user["headers"], json=body)
    assert r.status_code == 410
