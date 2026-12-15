from fastapi.testclient import TestClient

from app.main import app
from app.core.config import get_settings


client = TestClient(app)


def test_health_check_returns_success():
    response = client.get("/api/v1/health")

    assert response.status_code == 200


def test_health_check_returns_expected_response():
    settings = get_settings()

    response = client.get("/api/v1/health")

    assert response.json() == {
        "status": "healthy",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


def test_unknown_endpoint_returns_not_found():
    response = client.get("/api/v1/unknown")

    assert response.status_code == 404


from unittest.mock import patch

from sqlalchemy.exc import OperationalError


def test_readiness_when_database_available():
    with patch("app.api.v1.health.engine.connect"):
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json()["database"] == "connected"


def test_readiness_when_database_unavailable():
    with patch(
        "app.api.v1.health.engine.connect",
        side_effect=OperationalError(
            "SELECT 1",
            {},
            Exception("Connection failed"),
        ),
    ):
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Database unavailable"
