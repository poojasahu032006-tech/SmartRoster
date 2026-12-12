"""Health-check endpoint for SmartRoster Flask API."""

from flask import Blueprint, current_app, jsonify
from sqlalchemy.engine import make_url

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health_check():
    """Report API readiness and database configuration without exposing credentials."""
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    dialect = make_url(db_uri).drivername if db_uri else "unconfigured"
    return (
        jsonify(
            {
                "status": "ok",
                "service": "smartroster-api",
                "db_dialect": dialect,
                "min_mysql_version": current_app.config.get("MIN_MYSQL_VERSION", "8.0.16"),
            }
        ),
        200,
    )
