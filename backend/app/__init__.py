"""SmartRoster Flask application factory."""

from flask import Flask, jsonify, request, g
from flask_cors import CORS

from app.api import register_blueprints
from app.config import CONFIG_BY_NAME
from app.extensions import ValidationError, db


def create_app(config_name: str = "development") -> Flask:
    """Create and configure the SmartRoster Flask application."""
    app = Flask(__name__)
    config_cls = CONFIG_BY_NAME.get(config_name, CONFIG_BY_NAME["development"])
    app.config.from_object(config_cls)

    db.init_app(app)
    CORS(app, resources={r"/api/*": {"origins": app.config.get("CORS_ORIGINS", "*")}})

    register_blueprints(app)
    _register_security_guard(app)
    _register_error_handlers(app)

    return app


def _register_security_guard(app: Flask) -> None:
    """Protect API routes and enforce role-based write permissions."""

    @app.before_request
    def protect_api():
        path = request.path

        if not path.startswith("/api/v1/") or request.method == "OPTIONS":
            return None

        public_paths = {
            "/api/v1/auth/register",
            "/api/v1/auth/login",
            "/api/v1/health",
            "/api/v1/health/health",
        }
        if path in public_paths:
            return None

        from app.api.auth import authenticate_request

        auth_error = authenticate_request()
        if auth_error is not None:
            return auth_error

        if request.method in ("GET", "HEAD"):
            return None

        if g.current_user.role not in ("ADMIN", "MANAGER"):
            return jsonify({"error": "Your role does not allow this action."}), 403

        return None


def _register_error_handlers(app: Flask) -> None:
    """Register standardized JSON error responses."""

    @app.errorhandler(ValidationError)
    def handle_validation_error(err: ValidationError):
        return jsonify({"error": "Validation failed", "details": err.messages}), 400

    @app.errorhandler(404)
    def handle_not_found(_err):
        return jsonify({"error": "Resource not found"}), 404

    @app.errorhandler(409)
    def handle_conflict(err):
        return jsonify({"error": "Conflict", "details": str(err)}), 409

    @app.errorhandler(500)
    def handle_internal_error(_err):
        return jsonify({"error": "Internal server error"}), 500
