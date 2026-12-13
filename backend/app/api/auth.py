"""Authentication and user-management routes for SmartRoster."""

from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models.user import USER_ROLES, User


auth_bp = Blueprint("auth", __name__)


def _serializer():
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt="smartroster-auth-token",
    )


def _user_payload(user):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _create_access_token(user):
    return _serializer().dumps({"user_id": user.id})


def authenticate_request():
    """Validate the bearer token and load the current active user."""
    header = request.headers.get("Authorization", "")
    parts = header.split()

    if len(parts) != 2 or parts[0].lower() != "bearer":
        return jsonify({"error": "Authentication required."}), 401

    try:
        token_data = _serializer().loads(parts[1], max_age=43200)
        user_id = token_data.get("user_id")
    except SignatureExpired:
        return jsonify({"error": "Session expired. Please sign in again."}), 401
    except (BadSignature, AttributeError, TypeError):
        return jsonify({"error": "Invalid authentication token."}), 401

    if not isinstance(user_id, int):
        return jsonify({"error": "Invalid authentication token."}), 401

    user = db.session.get(User, user_id)

    if user is None or not user.is_active:
        return jsonify({"error": "Account is inactive or unavailable."}), 401

    g.current_user = user
    return None


def roles_required(*allowed_roles):
    """Restrict a route to users with one of the specified roles."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = getattr(g, "current_user", None)

            if user is None:
                auth_error = authenticate_request()
                if auth_error is not None:
                    return auth_error
                user = g.current_user

            if user.role not in allowed_roles:
                return jsonify({"error": "You do not have permission to perform this action."}), 403

            return view(*args, **kwargs)

        return wrapped
    return decorator


@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "A valid JSON request body is required."}), 400

    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password")

    if not all(isinstance(value, str) for value in (full_name, email, password)):
        return jsonify({"error": "Full name, email and password are required."}), 400

    full_name = full_name.strip()
    email = email.strip().lower()

    if not full_name or len(full_name) > 120:
        return jsonify({"error": "Enter a valid full name (maximum 120 characters)."}), 400

    if not email or len(email) > 255 or "@" not in email:
        return jsonify({"error": "Enter a valid email address."}), 400

    if len(password) < 8:
        return jsonify({"error": "Password must contain at least 8 characters."}), 400

    existing = db.session.scalar(
        select(User).where(func.lower(User.email) == email)
    )
    if existing:
        return jsonify({"error": "An account with this email already exists."}), 409

    # The first account becomes Admin; subsequent public registrations are Viewers.
    account_count = db.session.scalar(select(func.count()).select_from(User)) or 0
    role = "ADMIN" if account_count == 0 else "VIEWER"

    user = User(
        full_name=full_name,
        email=email,
        password_hash=generate_password_hash(password),
        role=role,
        is_active=True,
    )

    try:
        db.session.add(user)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "An account with this email already exists."}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception("User registration failed")
        return jsonify({"error": "Could not create the account."}), 500

    return jsonify({
        "message": "Account created successfully.",
        "access_token": _create_access_token(user),
        "user": _user_payload(user),
    }), 201


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "A valid JSON request body is required."}), 400

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify({"error": "Email and password are required."}), 400

    email = email.strip().lower()

    user = db.session.scalar(
        select(User).where(func.lower(User.email) == email)
    )

    if user is None or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password."}), 401

    if not user.is_active:
        return jsonify({"error": "This account is inactive. Contact an Admin."}), 403

    return jsonify({
        "message": "Login successful.",
        "access_token": _create_access_token(user),
        "user": _user_payload(user),
    }), 200


@auth_bp.get("/me")
def current_user():
    auth_error = authenticate_request()
    if auth_error is not None:
        return auth_error

    return jsonify({"user": _user_payload(g.current_user)}), 200


@auth_bp.post("/logout")
def logout():
    # The frontend clears the locally stored access token on logout.
    return jsonify({"message": "Logout successful."}), 200


@auth_bp.get("/users")
@roles_required("ADMIN")
def list_users():
    users = db.session.scalars(
        select(User).order_by(User.id.asc())
    ).all()

    return jsonify({
        "users": [_user_payload(user) for user in users]
    }), 200


@auth_bp.patch("/users/<int:user_id>/role")
@roles_required("ADMIN")
def update_user_role(user_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "A valid JSON request body is required."}), 400

    new_role = data.get("role")

    if new_role not in USER_ROLES:
        return jsonify({"error": "Role must be ADMIN, MANAGER or VIEWER."}), 400

    target = db.session.get(User, user_id)

    if target is None:
        return jsonify({"error": "User not found."}), 404

    if target.role == "ADMIN" and target.is_active and new_role != "ADMIN":
        active_admins = db.session.scalars(
            select(User).where(
                User.role == "ADMIN",
                User.is_active.is_(True),
            )
        ).all()

        if len(active_admins) <= 1:
            return jsonify({"error": "At least one active Admin must remain."}), 400

    target.role = new_role

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("User role update failed")
        return jsonify({"error": "Could not update user role."}), 500

    return jsonify({
        "message": "User role updated successfully.",
        "user": _user_payload(target),
    }), 200


@auth_bp.patch("/users/<int:user_id>/status")
@roles_required("ADMIN")
def update_user_status(user_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not isinstance(data.get("is_active"), bool):
        return jsonify({"error": "is_active must be true or false."}), 400

    target = db.session.get(User, user_id)

    if target is None:
        return jsonify({"error": "User not found."}), 404

    new_status = data["is_active"]

    if target.id == g.current_user.id and not new_status:
        return jsonify({"error": "You cannot deactivate your own account."}), 400

    if target.role == "ADMIN" and target.is_active and not new_status:
        active_admins = db.session.scalars(
            select(User).where(
                User.role == "ADMIN",
                User.is_active.is_(True),
            )
        ).all()

        if len(active_admins) <= 1:
            return jsonify({"error": "At least one active Admin must remain."}), 400

    target.is_active = new_status

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("User status update failed")
        return jsonify({"error": "Could not update user status."}), 500

    return jsonify({
        "message": "User account updated successfully.",
        "user": _user_payload(target),
    }), 200
