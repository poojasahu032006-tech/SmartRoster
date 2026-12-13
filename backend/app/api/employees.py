
"""Employees API: workforce listing, creation, and updates."""

from datetime import date

from flask import Blueprint, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Employee, Pod
from app.models.organization import ROLE_TITLES, WEEKLY_OFF_TYPES, SHIFT_TYPES
from app.scheduling.calendar_resolver import WEEKDAY_CODES
from app.api.auth import roles_required

employees_bp = Blueprint("employees", __name__)


def serialize_employee(employee):
    return {
        "id": employee.id,
        "employee_code": employee.employee_code,
        "full_name": employee.full_name,
        "email": employee.email,
        "role_title": employee.role_title,
        "pod_id": employee.pod_id,
        "pod_name": employee.pod.name if employee.pod else None,
        "weekly_off_type": employee.weekly_off_type,
        "fixed_weekly_offs": employee.fixed_weekly_offs,
        "required_weekly_offs_per_week": employee.required_weekly_offs_per_week,
        "preferred_weekly_offs": employee.preferred_weekly_offs,
        "preferred_shift": employee.preferred_shift,
        "max_daily_workload": float(employee.max_daily_workload),
        "preferred_max_brands_per_day": employee.preferred_max_brands_per_day,
        "is_rosterable": employee.is_rosterable,
        "is_active": employee.is_active,
        "joined_on": employee.joined_on.isoformat(),
        "relieved_on": employee.relieved_on.isoformat() if employee.relieved_on else None,
    }


def parse_date(value, field_name, nullable=False):
    if value is None and nullable:
        return None, None

    if not isinstance(value, str):
        return None, f"{field_name} must be an ISO date (YYYY-MM-DD)."

    try:
        return date.fromisoformat(value), None
    except ValueError:
        return None, f"{field_name} must be a valid ISO date (YYYY-MM-DD)."


def validate_employee_data(data, existing=None):
    """Validate supplied fields together with existing values for PATCH."""
    values = {
        "employee_code": existing.employee_code if existing else None,
        "full_name": existing.full_name if existing else None,
        "email": existing.email if existing else None,
        "role_title": existing.role_title if existing else None,
        "pod_id": existing.pod_id if existing else None,
        "weekly_off_type": existing.weekly_off_type if existing else "FIXED",
        "fixed_weekly_offs": existing.fixed_weekly_offs if existing else None,
        "required_weekly_offs_per_week": (
            existing.required_weekly_offs_per_week if existing else 1
        ),
        "preferred_weekly_offs": existing.preferred_weekly_offs if existing else None,
        "preferred_shift": existing.preferred_shift if existing else "GENERAL",
        "max_daily_workload": (
            float(existing.max_daily_workload) if existing else 1.00
        ),
        "preferred_max_brands_per_day": (
            existing.preferred_max_brands_per_day if existing else 2
        ),
        "is_rosterable": existing.is_rosterable if existing else True,
        "is_active": existing.is_active if existing else True,
        "joined_on": existing.joined_on.isoformat() if existing else None,
        "relieved_on": existing.relieved_on.isoformat() if existing and existing.relieved_on else None,
    }

    allowed_fields = set(values)
    unknown = set(data) - allowed_fields
    if unknown:
        return None, f"Unknown fields: {', '.join(sorted(unknown))}"

    values.update(data)

    for field in ("employee_code", "full_name", "email"):
        value = values[field]
        if not isinstance(value, str) or not value.strip():
            return None, f"{field} is required and must be a non-empty string."
        values[field] = value.strip()

    if len(values["employee_code"]) > 20:
        return None, "employee_code must be at most 20 characters."
    if len(values["full_name"]) > 120:
        return None, "full_name must be at most 120 characters."
    if len(values["email"]) > 150 or "@" not in values["email"]:
        return None, "A valid email address is required."

    if values["role_title"] not in ROLE_TITLES:
        return None, f"role_title must be one of: {', '.join(ROLE_TITLES)}."

    if values["weekly_off_type"] not in WEEKLY_OFF_TYPES:
        return None, f"weekly_off_type must be one of: {', '.join(WEEKLY_OFF_TYPES)}."

    if values["preferred_shift"] not in SHIFT_TYPES:
        return None, f"preferred_shift must be one of: {', '.join(SHIFT_TYPES)}."

    pod_id = values["pod_id"]
    if isinstance(pod_id, bool) or not isinstance(pod_id, int):
        return None, "pod_id must be an integer."
    if db.session.get(Pod, pod_id) is None:
        return None, "The selected pod does not exist."

    for field in ("fixed_weekly_offs", "preferred_weekly_offs"):
        days = values[field]
        if days is not None:
            if not isinstance(days, list):
                return None, f"{field} must be a list of weekday codes or null."
            if any(not isinstance(day, str) or day not in WEEKDAY_CODES for day in days):
                return None, f"{field} contains an invalid weekday code."
            if len(days) != len(set(days)):
                return None, f"{field} cannot contain duplicate weekdays."

    quota = values["required_weekly_offs_per_week"]
    if isinstance(quota, bool) or not isinstance(quota, int) or not 1 <= quota <= 3:
        return None, "required_weekly_offs_per_week must be an integer from 1 to 3."

    workload = values["max_daily_workload"]
    if isinstance(workload, bool) or not isinstance(workload, (int, float)):
        return None, "max_daily_workload must be a number."
    if not 0 < workload <= 1.5:
        return None, "max_daily_workload must be greater than 0 and at most 1.5."

    max_brands = values["preferred_max_brands_per_day"]
    if isinstance(max_brands, bool) or not isinstance(max_brands, int) or max_brands < 1:
        return None, "preferred_max_brands_per_day must be a positive integer."

    for field in ("is_rosterable", "is_active"):
        if not isinstance(values[field], bool):
            return None, f"{field} must be true or false."

    joined_on, error = parse_date(values["joined_on"], "joined_on")
    if error:
        return None, error

    relieved_on, error = parse_date(values["relieved_on"], "relieved_on", nullable=True)
    if error:
        return None, error

    if relieved_on and relieved_on < joined_on:
        return None, "relieved_on cannot be earlier than joined_on."

    values["joined_on"] = joined_on
    values["relieved_on"] = relieved_on

    return values, None


@employees_bp.get("")
def list_employees():
    employees = db.session.scalars(
        select(Employee).order_by(Employee.full_name.asc())
    ).all()

    return jsonify({"data": [serialize_employee(emp) for emp in employees]}), 200


@employees_bp.post("")
@roles_required("ADMIN", "MANAGER")
def create_employee():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    values, error = validate_employee_data(data)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(Employee).where(
            (Employee.employee_code == values["employee_code"])
            | (Employee.email == values["email"])
        )
    )
    if duplicate:
        return jsonify({"error": "Employee code or email already exists."}), 409

    employee = Employee(**values)

    try:
        db.session.add(employee)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create employee due to duplicate or invalid data."}), 409

    return jsonify({"data": serialize_employee(employee)}), 201


@employees_bp.patch("/<int:employee_id>")
@roles_required("ADMIN", "MANAGER")
def update_employee(employee_id):
    employee = db.session.get(Employee, employee_id)

    if employee is None:
        return jsonify({"error": "Employee not found."}), 404

    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    values, error = validate_employee_data(data, existing=employee)
    if error:
        return jsonify({"error": error}), 400

    assigned_pod = db.session.scalar(
        select(Pod).where(Pod.pod_lead_id == employee_id)
    )
    if assigned_pod and (
        values["role_title"] != "POD_LEAD"
        or values["pod_id"] != assigned_pod.id
    ):
        return jsonify({
            "error": "Remove this employee as the Pod Lead before changing their role or pod."
        }), 400

    duplicate = db.session.scalar(
        select(Employee).where(
            Employee.id != employee_id,
            (Employee.employee_code == values["employee_code"])
            | (Employee.email == values["email"]),
        )
    )
    if duplicate:
        return jsonify({"error": "Employee code or email already exists."}), 409

    for field, value in values.items():
        setattr(employee, field, value)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update employee due to a data constraint."}), 409

    return jsonify({"data": serialize_employee(employee)}), 200
