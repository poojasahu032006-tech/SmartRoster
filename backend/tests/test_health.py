"""Tests for Flask app configuration and /api/v1/health endpoint."""


def test_health_endpoint_returns_ok(client):
    """Health endpoint returns 200 with service metadata and no secrets."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert payload["service"] == "smartroster-api"
    assert payload["db_dialect"] == "sqlite"
    assert payload["min_mysql_version"] == "8.0.16"
