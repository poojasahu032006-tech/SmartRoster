"""Pytest fixtures using isolated in-memory SQLite (zero external DB access)."""

import pytest
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import User


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    """Ensure SQLite enforces foreign key constraints during unit tests."""
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.fixture()
def app():
    """Create a fresh Flask test application and isolated in-memory database."""
    application = create_app("testing")
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Return a test client authenticated as a temporary admin."""
    with app.app_context():
        user = User(
            full_name="Test Admin",
            email="test-admin@smartroster.local",
            password_hash=generate_password_hash("TestPassword123!"),
            role="ADMIN",
            is_active=True,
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


@pytest.fixture()
def db_session(app):
    """Return the active SQLAlchemy session for model tests."""
    return db.session
