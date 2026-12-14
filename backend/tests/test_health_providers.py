"""Health warmup + auth provider discovery endpoints (1.0.6)."""

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

os.environ.setdefault("MONGO_URL", "mongodb://unused")
os.environ.setdefault("DB_NAME", "devicepulse_health_test")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend import server  # noqa: E402

MS_VARS = ("MS_CLIENT_ID", "MS_CLIENT_SECRET", "MS_REDIRECT_URI", "MS_ALLOWED_RETURNS")


def _client():
    mock_mongo = AsyncMongoMockClient()
    server.client = mock_mongo
    server.db = mock_mongo["devicepulse_health_test"]
    return TestClient(server.app)


def test_health_needs_no_auth_or_database():
    with _client() as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_providers_hides_microsoft_until_configured(monkeypatch):
    for name in MS_VARS:
        monkeypatch.delenv(name, raising=False)
    with _client() as client:
        response = client.get("/api/auth/providers")
    assert response.status_code == 200
    assert response.json() == {"google": True, "email": True, "microsoft": False}


def test_providers_reports_microsoft_when_configured(monkeypatch):
    for name in MS_VARS:
        monkeypatch.setenv(name, "configured-for-test")
    with _client() as client:
        response = client.get("/api/auth/providers")
    assert response.status_code == 200
    assert response.json()["microsoft"] is True


def test_providers_requires_all_microsoft_vars(monkeypatch):
    for name in MS_VARS:
        monkeypatch.setenv(name, "configured-for-test")
    monkeypatch.delenv("MS_CLIENT_SECRET")
    with _client() as client:
        response = client.get("/api/auth/providers")
    assert response.json()["microsoft"] is False
