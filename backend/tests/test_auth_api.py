
"""Authentication and role-based access API tests."""

import pytest
from itsdangerous import URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.models import User


def register_viewer(client, email="viewer@example.com"):
    return client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Viewer",
            "email": email,
            "password": "TestPassword123!",
        },
    )


def create_role_client(app, role, email):
    """Create an authenticated test client for a given role."""
    with app.app_context():
        user = User(
            full_name=f"Test {role.title()}",
            email=email,
            password_hash=generate_password_hash("TestPassword123!"),
            role=role,
        )
        db.session.add(user)
        db.session.commit()

        serializer = URLSafeTimedSerializer(
            app.config["SECRET_KEY"],
            salt="smartroster-auth-token",
        )
        token = serializer.dumps({"user_id": user.id})

    test_client = app.test_client()
    test_client.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    return test_client


# -------------------- AUTHENTICATION --------------------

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


# -------------------- VIEWER PERMISSIONS --------------------

def test_viewer_cannot_create_pods(client):
    registration = register_viewer(client, "readonly@example.com")
    token = registration.get_json()["access_token"]

    response = client.post(
        "/api/v1/pods",
        json={},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "method,path",
    [
        ("post", "/api/v1/employees"),
        ("post", "/api/v1/calendar/time-off"),
        ("post", "/api/v1/calendar/holidays"),
        ("post", "/api/v1/brands"),
        ("post", "/api/v1/rosters/generate"),
    ],
)
def test_viewer_cannot_perform_write_operations(app, method, path):
    viewer = create_role_client(
        app,
        "VIEWER",
        f"viewer-{path.split('/')[-1]}@example.com",
    )

    response = getattr(viewer, method)(path, json={})

    assert response.status_code == 403


# -------------------- MANAGER PERMISSIONS --------------------

@pytest.mark.parametrize(
    "method,path",
    [
        ("post", "/api/v1/pods"),
        ("patch", "/api/v1/pods/1"),
        ("post", "/api/v1/brands"),
        ("patch", "/api/v1/brands/1"),
        ("post", "/api/v1/brands/1/processes"),
        ("post", "/api/v1/calendar/holidays"),
    ],
)
def test_manager_cannot_change_admin_only_configuration(app, method, path):
    manager = create_role_client(
        app,
        "MANAGER",
        f"manager-config-{path.split('/')[-1]}@example.com",
    )

    response = getattr(manager, method)(path, json={})

    assert response.status_code == 403


@pytest.mark.parametrize(
    "method,path",
    [
        ("post", "/api/v1/employees"),
        ("post", "/api/v1/calendar/time-off"),
        ("post", "/api/v1/rosters/generate"),
    ],
)
def test_manager_can_access_operational_write_routes(app, method, path):
    manager = create_role_client(
        app,
        "MANAGER",
        f"manager-operations-{path.split('/')[-1]}@example.com",
    )

    response = getattr(manager, method)(path, json={})

    # Invalid payload may return 400, but must not return 403.
    assert response.status_code != 403


# -------------------- ADMIN PERMISSIONS --------------------

@pytest.mark.parametrize(
    "method,path",
    [
        ("post", "/api/v1/pods"),
        ("post", "/api/v1/brands"),
        ("post", "/api/v1/calendar/holidays"),
    ],
)
def test_admin_can_access_admin_only_routes(client, method, path):
    response = getattr(client, method)(path, json={})

    # Invalid payload may return 400, but ADMIN must not get 403.
    assert response.status_code != 403


# -------------------- READ ACCESS --------------------

@pytest.mark.parametrize("role", ["ADMIN", "MANAGER", "VIEWER"])
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/pods",
        "/api/v1/brands",
        "/api/v1/employees",
        "/api/v1/calendar/holidays",
        "/api/v1/calendar/time-off",
        "/api/v1/rosters",
    ],
)
def test_all_roles_can_access_read_routes(app, role, path):
    user = create_role_client(
        app,
        role,
        f"reader-{role.lower()}-{path.split('/')[-1]}@example.com",
    )

    response = user.get(path)

    assert response.status_code == 200
