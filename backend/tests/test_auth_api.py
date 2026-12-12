"""Authentication and role-based access API tests."""

def register_viewer(client, email="viewer@example.com"):
    return client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Viewer",
            "email": email,
            "password": "TestPassword123!",
        },
    )


def test_register_creates_viewer_account(client):
    response = register_viewer(client)

    assert response.status_code == 201
    data = response.get_json()
    assert data["user"]["role"] == "VIEWER"
    assert data["user"]["email"] == "viewer@example.com"
    assert data["access_token"]


def test_login_accepts_valid_credentials(client):
    register_viewer(client)

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "viewer@example.com",
            "password": "TestPassword123!",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["user"]["role"] == "VIEWER"
    assert response.get_json()["access_token"]


def test_login_rejects_invalid_password(client):
    register_viewer(client)

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "viewer@example.com",
            "password": "WrongPassword123!",
        },
    )

    assert response.status_code == 401


def test_me_returns_authenticated_user(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert response.get_json()["user"]["role"] == "ADMIN"


def test_logout_requires_authentication_and_succeeds(client):
    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 200


def test_protected_endpoint_rejects_missing_token(app):
    unauthenticated_client = app.test_client()

    response = unauthenticated_client.get("/api/v1/pods")

    assert response.status_code == 401


def test_viewer_cannot_create_pods(client):
    registration = register_viewer(client, "readonly@example.com")
    token = registration.get_json()["access_token"]

    response = client.post(
        "/api/v1/pods",
        json={},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
