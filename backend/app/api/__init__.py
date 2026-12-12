from app.api.auth import auth_bp
from app.api.brands import brands_bp
from app.api.calendar import calendar_bp
from app.api.dashboard import dashboard_bp
from app.api.employees import employees_bp
from app.api.health import health_bp
from app.api.pods import pods_bp
from app.api.rosters import rosters_bp


def register_blueprints(app):
    app.register_blueprint(auth_bp, url_prefix="/api/v1/auth")
    app.register_blueprint(health_bp, url_prefix="/api/v1")
    app.register_blueprint(dashboard_bp, url_prefix="/api/v1/dashboard")
    app.register_blueprint(pods_bp, url_prefix="/api/v1/pods")
    app.register_blueprint(brands_bp, url_prefix="/api/v1/brands")
    app.register_blueprint(employees_bp, url_prefix="/api/v1/employees")
    app.register_blueprint(calendar_bp, url_prefix="/api/v1/calendar")
    app.register_blueprint(rosters_bp, url_prefix="/api/v1/rosters")

