"""Authentication endpoints and reusable role-based access controls."""

from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models import User

auth_bp = Blueprint("auth", __name__)

TOKEN_SALT = "smartroster-auth-v1"
TOKEN_MAX_AGE = 12 * 60 * 60


def _serializer():
    return URLSafeTimedSerializer(
        current_app.config["SECRET_KEY"],
        salt=TOKEN_SALT,
    )


def _user_payload(user):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
    }


def token_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")

        if scheme.lower() != "bearer" or not token:
            return jsonify({"error": "Authentication required."}), 401

        try:
            user_id = _serializer().loads(token, max_age=TOKEN_MAX_AGE)
        except SignatureExpired:
            return jsonify({"error": "Access token expired. Please sign in again."}), 401
        except BadSignature:
            return jsonify({"error": "Invalid access token."}), 401

        user = db.session.get(User, user_id)
        if user is None or not user.is_active:
            return jsonify({"error": "User account is unavailable."}), 401

        g.current_user = user
        return view(*args, **kwargs)

    return wrapped


def roles_required(*allowed_roles):
    def decorator(view):
        @wraps(view)
        @token_required
        def wrapped(*args, **kwargs):
            if g.current_user.role not in allowed_roles:
                return jsonify({"error": "You do not have permission for this action."}), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator


@auth_bp.post("/register")
def register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password")

    if not isinstance(full_name, str) or not full_name.strip():
        return jsonify({"error": "Full name is required."}), 400
    if len(full_name.strip()) > 120:
        return jsonify({"error": "Full name must be at most 120 characters."}), 400
    if not isinstance(email, str) or not email.strip() or "@" not in email:
        return jsonify({"error": "A valid email address is required."}), 400
    if not isinstance(password, str) or len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters."}), 400

    normalized_email = email.strip().lower()
    existing = db.session.scalar(
        select(User).where(User.email == normalized_email)
    )
    if existing:
        return jsonify({"error": "An account with this email already exists."}), 409

    user = User(
        full_name=full_name.strip(),
        email=normalized_email,
        password_hash=generate_password_hash(password),
        role="VIEWER",
    )
    db.session.add(user)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("User registration failed")
        return jsonify({"error": "Could not create account."}), 500

    token = _serializer().dumps(user.id)
    return jsonify({
        "message": "Account created successfully.",
        "access_token": token,
        "user": _user_payload(user),
    }), 201


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    email = data.get("email")
    password = data.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify({"error": "Email and password are required."}), 400

    user = db.session.scalar(
        select(User).where(User.email == email.strip().lower())
    )
    if user is None or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email or password."}), 401
    if not user.is_active:
        return jsonify({"error": "This account is inactive."}), 403

    token = _serializer().dumps(user.id)
    return jsonify({
        "message": "Signed in successfully.",
        "access_token": token,
        "user": _user_payload(user),
    }), 200


@auth_bp.get("/me")
@token_required
def current_user():
    return jsonify({"user": _user_payload(g.current_user)}), 200


@auth_bp.post("/logout")
@token_required
def logout():
    return jsonify({"message": "Signed out. Clear the access token on this device."}), 200
def authenticate_request():
    """Validate the bearer token and attach the active user to request context."""
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")

    if scheme.lower() != "bearer" or not token:
        return jsonify({"error": "Authentication required."}), 401

    try:
        user_id = _serializer().loads(token, max_age=TOKEN_MAX_AGE)
    except SignatureExpired:
        return jsonify({"error": "Access token expired. Please sign in again."}), 401
    except BadSignature:
        return jsonify({"error": "Invalid access token."}), 401

    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        return jsonify({"error": "User account is unavailable."}), 401

    g.current_user = user
    return None
