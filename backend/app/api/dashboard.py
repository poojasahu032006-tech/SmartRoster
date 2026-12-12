"""Dashboard summary API."""

from flask import Blueprint, jsonify
from sqlalchemy import func, select

from app.extensions import db
from app.models import Brand, BrandProcess, Employee, Roster, RosterConflict

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/summary")
def dashboard_summary():
    """Return live workforce, brand, process, and latest roster metrics."""

    active_employees = db.session.scalar(
        select(func.count())
        .select_from(Employee)
        .where(Employee.is_active.is_(True))
    ) or 0

    active_brands = db.session.scalar(
        select(func.count())
        .select_from(Brand)
        .where(Brand.is_active.is_(True))
    ) or 0

    active_processes = db.session.scalar(
        select(func.count())
        .select_from(BrandProcess)
        .where(BrandProcess.is_active.is_(True))
    ) or 0

    single_resource_brands = db.session.scalar(
        select(func.count())
        .select_from(Brand)
        .where(
            Brand.is_active.is_(True),
            Brand.resource_model == "SINGLE_RESOURCE",
        )
    ) or 0

    multi_resource_brands = db.session.scalar(
        select(func.count())
        .select_from(Brand)
        .where(
            Brand.is_active.is_(True),
            Brand.resource_model == "MULTI_RESOURCE",
        )
    ) or 0

    latest_roster = db.session.scalar(
        select(Roster)
        .order_by(Roster.generated_at.desc(), Roster.id.desc())
        .limit(1)
    )

    roster_data = None

    if latest_roster is not None:
        mandatory_conflicts = RosterConflict.query.filter_by(
            roster_id=latest_roster.id,
            severity="MANDATORY",
            is_resolved=False,
        ).count()

        preference_warnings = RosterConflict.query.filter_by(
            roster_id=latest_roster.id,
            severity="PREFERENCE",
            is_resolved=False,
        ).count()

        roster_data = {
            "id": latest_roster.id,
            "month": latest_roster.roster_month,
            "version": latest_roster.version,
            "status": latest_roster.status,
            "mandatory_conflicts": mandatory_conflicts,
            "preference_warnings": preference_warnings,
            "generated_at": (
                latest_roster.generated_at.isoformat()
                if latest_roster.generated_at
                else None
            ),
        }

    return jsonify({
        "data": {
            "active_employees": active_employees,
            "active_brands": active_brands,
            "active_processes": active_processes,
            "single_resource_brands": single_resource_brands,
            "multi_resource_brands": multi_resource_brands,
            "latest_roster": roster_data,
        }
    }), 200
