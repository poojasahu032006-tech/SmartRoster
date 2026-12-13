
"""Monthly roster generation, views, validation, conflicts and publishing API."""

import re
from datetime import date

from flask import Blueprint, jsonify, request
from sqlalchemy import select

from app.extensions import db
from app.api.auth import roles_required
from app.models import (
    Roster,
    RosterAllocation,
    RosterConflict,
    RosterEmployeeDay,
    RosterEmployeeSnapshot,
    RosterProcessDay,
    RosterProcessSnapshot,
)
from app.services.roster_service import (
    ManualEditRejectedError,
    PublishBlockedError,
    ResolutionInvalidError,
    RosterImmutableError,
    RosterService,
    RosterServiceError,
)

rosters_bp = Blueprint("rosters", __name__)
service = RosterService()


def serialize_roster(item):
    return {
        "id": item.id,
        "roster_month": item.roster_month,
        "version": item.version,
        "parent_roster_id": item.parent_roster_id,
        "status": item.status,
        "hard_conflict_count": item.hard_conflict_count,
        "soft_warning_count": item.soft_warning_count,
        "generated_at": item.generated_at.isoformat() if item.generated_at else None,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "generated_by": item.generated_by,
    }


def serialize_conflict(item):
    return {
        "id": item.id,
        "roster_id": item.roster_id,
        "conflict_date": item.conflict_date.isoformat(),
        "severity": item.severity,
        "conflict_type": item.conflict_type,
        "brand_id": item.brand_id,
        "brand_process_id": item.brand_process_id,
        "employee_id": item.employee_id,
        "message": item.message,
        "suggested_resolutions": item.suggested_resolutions or [],
        "is_resolved": item.is_resolved,
    }


def get_roster(roster_id):
    return db.session.get(Roster, roster_id)


def missing_roster_response():
    return jsonify({"error": "Roster not found."}), 404


def service_error_response(error):
    if isinstance(error, PublishBlockedError):
        return jsonify({"error": str(error), "type": "PUBLISH_BLOCKED"}), 409
    if isinstance(error, RosterImmutableError):
        return jsonify({"error": str(error), "type": "ROSTER_IMMUTABLE"}), 409
    if isinstance(error, ManualEditRejectedError):
        return jsonify({"error": str(error), "type": "MANUAL_EDIT_REJECTED"}), 409
    if isinstance(error, ResolutionInvalidError):
        return jsonify({"error": str(error), "type": "RESOLUTION_INVALID"}), 409
    if isinstance(error, RosterServiceError):
        return jsonify({"error": str(error)}), 400
    return jsonify({"error": str(error)}), 400


# -------------------- ROSTER GENERATION AND LISTING --------------------

@rosters_bp.get("")
def list_rosters():
    items = (
        db.session.scalars(
            select(Roster).order_by(
                Roster.roster_month.desc(),
                Roster.version.desc(),
            )
        ).all()
    )
    return jsonify({"data": [serialize_roster(x) for x in items]}), 200


@rosters_bp.post("/generate")
@roles_required("ADMIN", "MANAGER")
def generate_roster():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    roster_month = data.get("roster_month")
    if not isinstance(roster_month, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", roster_month):
        return jsonify({"error": "roster_month must use YYYY-MM format."}), 400

    generated_by = data.get("generated_by", "Operations Manager")
    if not isinstance(generated_by, str) or not generated_by.strip():
        return jsonify({"error": "generated_by must be non-empty text."}), 400

    try:
        item = service.generate_monthly_roster(
            roster_month=roster_month,
            generated_by=generated_by.strip()[:100],
        )
        return jsonify({"data": serialize_roster(item)}), 201
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)


@rosters_bp.get("/<int:roster_id>")
def get_roster_detail(roster_id):
    item = get_roster(roster_id)
    if item is None:
        return missing_roster_response()

    allocation_count = db.session.scalar(
        select(db.func.count(RosterAllocation.id)).where(
            RosterAllocation.roster_id == roster_id
        )
    )
    employee_count = db.session.scalar(
        select(db.func.count(RosterEmployeeSnapshot.id)).where(
            RosterEmployeeSnapshot.roster_id == roster_id
        )
    )
    process_count = db.session.scalar(
        select(db.func.count(RosterProcessSnapshot.id)).where(
            RosterProcessSnapshot.roster_id == roster_id
        )
    )

    return jsonify({
        "data": {
            **serialize_roster(item),
            "allocation_count": allocation_count or 0,
            "employee_count": employee_count or 0,
            "process_count": process_count or 0,
        }
    }), 200


# -------------------- VALIDATION, PUBLISHING AND REVISIONS --------------------

@rosters_bp.post("/<int:roster_id>/validate")
@roles_required("ADMIN", "MANAGER")
def validate_roster(roster_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    try:
        item = service.validate_roster(roster_id)
        return jsonify({
            "data": serialize_roster(item),
            "message": "Roster validation completed.",
        }), 200
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)


@rosters_bp.post("/<int:roster_id>/publish")
@roles_required("ADMIN", "MANAGER")
def publish_roster(roster_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    try:
        item = service.publish_roster(roster_id)
        return jsonify({
            "data": serialize_roster(item),
            "message": "Roster published successfully.",
        }), 200
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)


@rosters_bp.post("/<int:roster_id>/revise")
@roles_required("ADMIN", "MANAGER")
def revise_roster(roster_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    data = request.get_json(silent=True) or {}
    generated_by = data.get("generated_by", "Operations Manager")

    if not isinstance(generated_by, str) or not generated_by.strip():
        return jsonify({"error": "generated_by must be non-empty text."}), 400

    try:
        item = service.revise_published_roster(
            published_roster_id=roster_id,
            generated_by=generated_by.strip()[:100],
        )
        return jsonify({
            "data": serialize_roster(item),
            "message": "A new draft revision was created.",
        }), 201
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)


# -------------------- CONFLICTS --------------------

@rosters_bp.get("/<int:roster_id>/conflicts")
def list_conflicts(roster_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    query = select(RosterConflict).where(
        RosterConflict.roster_id == roster_id
    ).order_by(RosterConflict.conflict_date, RosterConflict.severity)

    severity = request.args.get("severity")
    conflict_type = request.args.get("type")
    resolved = request.args.get("resolved")

    if severity:
        severity = severity.strip().upper()
        if severity not in ("MANDATORY", "PREFERENCE"):
            return jsonify({"error": "severity must be MANDATORY or PREFERENCE."}), 400
        query = query.where(RosterConflict.severity == severity)

    if conflict_type:
        query = query.where(RosterConflict.conflict_type == conflict_type.strip().upper())

    if resolved is not None:
        if resolved.lower() not in ("true", "false"):
            return jsonify({"error": "resolved must be true or false."}), 400
        query = query.where(RosterConflict.is_resolved == (resolved.lower() == "true"))

    items = db.session.scalars(query).all()
    return jsonify({"data": [serialize_conflict(x) for x in items]}), 200


@rosters_bp.post("/<int:roster_id>/conflicts/<int:conflict_id>/resolve")
@roles_required("ADMIN", "MANAGER")
def resolve_conflict(roster_id, conflict_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    conflict = db.session.scalar(
        select(RosterConflict).where(
            RosterConflict.id == conflict_id,
            RosterConflict.roster_id == roster_id,
        )
    )
    if conflict is None:
        return jsonify({"error": "Conflict not found in this roster."}), 404

    data = request.get_json(silent=True) or {}
    suggestion_index = data.get("suggestion_index", 0)

    if isinstance(suggestion_index, bool) or not isinstance(suggestion_index, int) or suggestion_index < 0:
        return jsonify({"error": "suggestion_index must be a non-negative integer."}), 400

    try:
        item = service.apply_conflict_resolution(
            roster_id=roster_id,
            conflict_id=conflict_id,
            suggestion_index=suggestion_index,
        )
        return jsonify({
            "data": serialize_roster(item),
            "message": "Conflict resolution applied and roster revalidated.",
        }), 200
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)


# -------------------- ROSTER VIEWS --------------------

@rosters_bp.get("/<int:roster_id>/view")
def roster_view(roster_id):
    item = get_roster(roster_id)
    if item is None:
        return missing_roster_response()

    level = request.args.get("level", "company").strip().lower()
    if level not in ("company", "pod", "brand", "process", "employee"):
        return jsonify({"error": "level must be company, pod, brand, process or employee."}), 400

    employee_filter = request.args.get("employee_id", type=int)
    pod_filter = request.args.get("pod_id", type=int)
    brand_filter = request.args.get("brand_id", type=int)
    process_filter = request.args.get("brand_process_id", type=int)
    date_filter = request.args.get("work_date")

    parsed_date = None
    if date_filter:
        try:
            parsed_date = date.fromisoformat(date_filter)
        except ValueError:
            return jsonify({"error": "work_date must use YYYY-MM-DD format."}), 400

    employees = {
        x.employee_id: x
        for x in db.session.scalars(
            select(RosterEmployeeSnapshot).where(
                RosterEmployeeSnapshot.roster_id == roster_id
            )
        ).all()
    }
    processes = {
        x.brand_process_id: x
        for x in db.session.scalars(
            select(RosterProcessSnapshot).where(
                RosterProcessSnapshot.roster_id == roster_id
            )
        ).all()
    }

    query = select(RosterAllocation).where(RosterAllocation.roster_id == roster_id)
    if parsed_date:
        query = query.where(RosterAllocation.work_date == parsed_date)
    if employee_filter:
        query = query.where(RosterAllocation.employee_id == employee_filter)
    if process_filter:
        query = query.where(RosterAllocation.brand_process_id == process_filter)

    allocations = db.session.scalars(query.order_by(RosterAllocation.work_date)).all()
    rows = []

    for allocation in allocations:
        employee = employees.get(allocation.employee_id)
        process = processes.get(allocation.brand_process_id)
        if employee is None or process is None:
            continue
        if pod_filter and process.pod_id != pod_filter:
            continue
        if brand_filter and process.brand_id != brand_filter:
            continue

        rows.append({
            "date": allocation.work_date.isoformat(),
            "employee_id": allocation.employee_id,
            "employee_name": employee.full_name,
            "employee_code": employee.employee_code,
            "pod_id": employee.pod_id,
            "pod_name": process.pod_name,
            "brand_id": process.brand_id,
            "brand_name": process.brand_name,
            "brand_code": process.brand_code,
            "brand_process_id": process.brand_process_id,
            "process_name": process.process_name,
            "workload_used": float(allocation.workload_used),
            "shift_start_time": allocation.shift_start_time.isoformat(),
            "shift_end_time": allocation.shift_end_time.isoformat(),
            "allocation_source": allocation.allocation_source,
            "is_backup_allocation": allocation.is_backup_allocation,
        })

    day_query = select(RosterEmployeeDay).where(
        RosterEmployeeDay.roster_id == roster_id
    )
    if parsed_date:
        day_query = day_query.where(RosterEmployeeDay.work_date == parsed_date)
    if employee_filter:
        day_query = day_query.where(RosterEmployeeDay.employee_id == employee_filter)

    employee_days = db.session.scalars(day_query).all()
    day_rows = []
    for day in employee_days:
        employee = employees.get(day.employee_id)
        if employee is None:
            continue
        if pod_filter and employee.pod_id != pod_filter:
            continue
        day_rows.append({
            "date": day.work_date.isoformat(),
            "employee_id": day.employee_id,
            "employee_name": employee.full_name,
            "employee_code": employee.employee_code,
            "pod_id": employee.pod_id,
            "day_status": day.day_status,
            "off_source": day.off_source,
            "is_manual_override": day.is_manual_override,
            "notes": day.notes,
        })

    process_day_query = select(RosterProcessDay).where(
        RosterProcessDay.roster_id == roster_id
    )
    if parsed_date:
        process_day_query = process_day_query.where(
            RosterProcessDay.work_date == parsed_date
        )
    if process_filter:
        process_day_query = process_day_query.where(
            RosterProcessDay.brand_process_id == process_filter
        )

    process_days = db.session.scalars(process_day_query).all()
    process_day_rows = []
    for day in process_days:
        process = processes.get(day.brand_process_id)
        if process is None:
            continue
        if pod_filter and process.pod_id != pod_filter:
            continue
        if brand_filter and process.brand_id != brand_filter:
            continue
        process_day_rows.append({
            "date": day.work_date.isoformat(),
            "brand_id": process.brand_id,
            "brand_name": process.brand_name,
            "brand_process_id": day.brand_process_id,
            "process_name": process.process_name,
            "is_operating": day.is_operating,
            "closed_reason": day.closed_reason,
            "holiday_name": day.holiday_name,
            "required_min_staff": day.required_min_staff,
        })

    return jsonify({
        "data": {
            "roster": serialize_roster(item),
            "level": level,
            "allocations": rows,
            "employee_days": day_rows,
            "process_days": process_day_rows,
        }
    }), 200


# -------------------- MANUAL CHANGES AND UNAVAILABILITY --------------------

@rosters_bp.post("/<int:roster_id>/manual-edit")
@roles_required("ADMIN", "MANAGER")
def manual_edit(roster_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    try:
        work_date = date.fromisoformat(data.get("work_date", ""))
    except (TypeError, ValueError):
        return jsonify({"error": "work_date must use YYYY-MM-DD format."}), 400

    brand_process_id = data.get("brand_process_id")
    employee_id = data.get("employee_id")
    action = data.get("action")

    if isinstance(brand_process_id, bool) or not isinstance(brand_process_id, int):
        return jsonify({"error": "A valid brand_process_id is required."}), 400
    if isinstance(employee_id, bool) or not isinstance(employee_id, int):
        return jsonify({"error": "A valid employee_id is required."}), 400
    if action not in ("ADD", "REMOVE", "REPLACE"):
        return jsonify({"error": "action must be ADD, REMOVE or REPLACE."}), 400

    replace_employee_id = data.get("replace_employee_id")
    if replace_employee_id is not None and (
        isinstance(replace_employee_id, bool) or not isinstance(replace_employee_id, int)
    ):
        return jsonify({"error": "replace_employee_id must be an integer."}), 400

    reject_on_mandatory = data.get("reject_on_mandatory", False)
    if not isinstance(reject_on_mandatory, bool):
        return jsonify({"error": "reject_on_mandatory must be true or false."}), 400

    try:
        item = service.apply_manual_cell_edit(
            roster_id=roster_id,
            work_date=work_date,
            brand_process_id=brand_process_id,
            action=action,
            employee_id=employee_id,
            replace_employee_id=replace_employee_id,
            reject_on_mandatory=reject_on_mandatory,
        )
        return jsonify({
            "data": serialize_roster(item),
            "message": "Manual roster change saved and validated.",
        }), 200
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)


@rosters_bp.post("/<int:roster_id>/unavailability")
@roles_required("ADMIN", "MANAGER")
def mark_unavailable(roster_id):
    if get_roster(roster_id) is None:
        return missing_roster_response()

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    employee_id = data.get("employee_id")
    if isinstance(employee_id, bool) or not isinstance(employee_id, int):
        return jsonify({"error": "A valid employee_id is required."}), 400

    try:
        start_date = date.fromisoformat(data.get("start_date", ""))
        end_date = date.fromisoformat(data.get("end_date", ""))
    except (TypeError, ValueError):
        return jsonify({"error": "start_date and end_date must use YYYY-MM-DD format."}), 400

    if end_date < start_date:
        return jsonify({"error": "end_date cannot be before start_date."}), 400

    reason = data.get("reason")
    if reason is not None and not isinstance(reason, str):
        return jsonify({"error": "reason must be text."}), 400

    try:
        item = service.mark_employee_unavailable(
            roster_id=roster_id,
            employee_id=employee_id,
            start_date=start_date,
            end_date=end_date,
            reason=reason,
        )
        return jsonify({
            "data": serialize_roster(item),
            "message": "Employee marked unavailable. Roster has been revalidated.",
        }), 200
    except Exception as error:
        db.session.rollback()
        return service_error_response(error)
