
"""Public holiday and employee time-off management API."""

from datetime import date

from flask import Blueprint, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Employee, EmployeeTimeOff, PublicHoliday
from app.models.calendar import TIME_OFF_TYPES, TIME_OFF_STATUSES
from app.api.auth import roles_required

calendar_bp = Blueprint("calendar", __name__)


def parse_date(value, field_name):
    if not isinstance(value, str):
        return None, f"{field_name} must be an ISO date (YYYY-MM-DD)."
    try:
        return date.fromisoformat(value), None
    except ValueError:
        return None, f"{field_name} must be a valid date (YYYY-MM-DD)."


def serialize_holiday(item):
    return {
        "id": item.id,
        "holiday_date": item.holiday_date.isoformat(),
        "name": item.name,
        "region": item.region,
    }


def serialize_time_off(item):
    return {
        "id": item.id,
        "employee_id": item.employee_id,
        "employee_name": item.employee.full_name,
        "off_type": item.off_type,
        "start_date": item.start_date.isoformat(),
        "end_date": item.end_date.isoformat(),
        "status": item.status,
        "reason": item.reason,
    }


# -------------------- PUBLIC HOLIDAYS --------------------

@calendar_bp.get("/holidays")
def list_holidays():
    query = select(PublicHoliday).order_by(PublicHoliday.holiday_date)

    region = request.args.get("region")
    if region:
        query = query.where(PublicHoliday.region == region.strip().upper())

    items = db.session.scalars(query).all()
    return jsonify({"data": [serialize_holiday(x) for x in items]}), 200


@calendar_bp.post("/holidays")
@roles_required("ADMIN")
def create_holiday():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    name = data.get("name")
    region = data.get("region", "IN")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "Holiday name is required."}), 400
    if not isinstance(region, str) or not region.strip():
        return jsonify({"error": "Region is required."}), 400

    holiday_date, error = parse_date(data.get("holiday_date"), "holiday_date")
    if error:
        return jsonify({"error": error}), 400

    region = region.strip().upper()
    duplicate = db.session.scalar(
        select(PublicHoliday).where(
            PublicHoliday.holiday_date == holiday_date,
            PublicHoliday.region == region,
        )
    )
    if duplicate:
        return jsonify({"error": "A holiday already exists for this date and region."}), 409

    item = PublicHoliday(
        holiday_date=holiday_date,
        name=name.strip(),
        region=region,
    )
    try:
        db.session.add(item)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create holiday."}), 409

    return jsonify({"data": serialize_holiday(item)}), 201


@calendar_bp.patch("/holidays/<int:holiday_id>")
@roles_required("ADMIN")
def update_holiday(holiday_id):
    item = db.session.get(PublicHoliday, holiday_id)
    if item is None:
        return jsonify({"error": "Holiday not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    name = data.get("name", item.name)
    region = data.get("region", item.region)
    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "Holiday name is required."}), 400
    if not isinstance(region, str) or not region.strip():
        return jsonify({"error": "Region is required."}), 400

    holiday_date = item.holiday_date
    if "holiday_date" in data:
        holiday_date, error = parse_date(data["holiday_date"], "holiday_date")
        if error:
            return jsonify({"error": error}), 400

    region = region.strip().upper()
    duplicate = db.session.scalar(
        select(PublicHoliday).where(
            PublicHoliday.id != holiday_id,
            PublicHoliday.holiday_date == holiday_date,
            PublicHoliday.region == region,
        )
    )
    if duplicate:
        return jsonify({"error": "A holiday already exists for this date and region."}), 409

    item.name = name.strip()
    item.region = region
    item.holiday_date = holiday_date

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update holiday."}), 409

    return jsonify({"data": serialize_holiday(item)}), 200


@calendar_bp.delete("/holidays/<int:holiday_id>")
@roles_required("ADMIN")
def delete_holiday(holiday_id):
    item = db.session.get(PublicHoliday, holiday_id)
    if item is None:
        return jsonify({"error": "Holiday not found."}), 404

    db.session.delete(item)
    db.session.commit()
    return jsonify({"message": "Holiday deleted."}), 200


# -------------------- EMPLOYEE TIME OFF --------------------

@calendar_bp.get("/time-off")
def list_time_off():
    query = select(EmployeeTimeOff).order_by(EmployeeTimeOff.start_date)

    employee_id = request.args.get("employee_id", type=int)
    status = request.args.get("status")

    if employee_id is not None:
        query = query.where(EmployeeTimeOff.employee_id == employee_id)
    if status:
        query = query.where(EmployeeTimeOff.status == status.strip().upper())

    items = db.session.scalars(query).all()
    return jsonify({"data": [serialize_time_off(x) for x in items]}), 200


@calendar_bp.post("/time-off")
@roles_required("ADMIN", "MANAGER")
def create_time_off():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    employee_id = data.get("employee_id")
    if isinstance(employee_id, bool) or not isinstance(employee_id, int):
        return jsonify({"error": "A valid employee_id is required."}), 400

    employee = db.session.get(Employee, employee_id)
    if employee is None:
        return jsonify({"error": "Employee not found."}), 404

    off_type = data.get("off_type")
    if off_type not in TIME_OFF_TYPES:
        return jsonify({"error": f"off_type must be one of: {', '.join(TIME_OFF_TYPES)}."}), 400

    status = data.get("status", "APPROVED")
    if status not in TIME_OFF_STATUSES:
        return jsonify({"error": f"status must be one of: {', '.join(TIME_OFF_STATUSES)}."}), 400

    start_date, error = parse_date(data.get("start_date"), "start_date")
    if error:
        return jsonify({"error": error}), 400

    end_date, error = parse_date(data.get("end_date"), "end_date")
    if error:
        return jsonify({"error": error}), 400

    if end_date < start_date:
        return jsonify({"error": "end_date cannot be before start_date."}), 400

    reason = data.get("reason")
    if reason is not None and not isinstance(reason, str):
        return jsonify({"error": "reason must be text."}), 400

    item = EmployeeTimeOff(
        employee_id=employee_id,
        off_type=off_type,
        start_date=start_date,
        end_date=end_date,
        status=status,
        reason=reason.strip()[:255] if reason else None,
    )
    try:
        db.session.add(item)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create time-off record."}), 409

    return jsonify({"data": serialize_time_off(item)}), 201


@calendar_bp.patch("/time-off/<int:time_off_id>")
@roles_required("ADMIN", "MANAGER")
def update_time_off(time_off_id):
    item = db.session.get(EmployeeTimeOff, time_off_id)
    if item is None:
        return jsonify({"error": "Time-off record not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    employee_id = data.get("employee_id", item.employee_id)
    if isinstance(employee_id, bool) or not isinstance(employee_id, int):
        return jsonify({"error": "A valid employee_id is required."}), 400
    if db.session.get(Employee, employee_id) is None:
        return jsonify({"error": "Employee not found."}), 404

    off_type = data.get("off_type", item.off_type)
    status = data.get("status", item.status)
    if off_type not in TIME_OFF_TYPES:
        return jsonify({"error": "Invalid off_type."}), 400
    if status not in TIME_OFF_STATUSES:
        return jsonify({"error": "Invalid status."}), 400

    start_date = item.start_date
    if "start_date" in data:
        start_date, error = parse_date(data["start_date"], "start_date")
        if error:
            return jsonify({"error": error}), 400

    end_date = item.end_date
    if "end_date" in data:
        end_date, error = parse_date(data["end_date"], "end_date")
        if error:
            return jsonify({"error": error}), 400

    if end_date < start_date:
        return jsonify({"error": "end_date cannot be before start_date."}), 400

    reason = data.get("reason", item.reason)
    if reason is not None and not isinstance(reason, str):
        return jsonify({"error": "reason must be text."}), 400

    item.employee_id = employee_id
    item.off_type = off_type
    item.status = status
    item.start_date = start_date
    item.end_date = end_date
    item.reason = reason.strip()[:255] if reason else None

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update time-off record."}), 409

    return jsonify({"data": serialize_time_off(item)}), 200


@calendar_bp.delete("/time-off/<int:time_off_id>")
@roles_required("ADMIN", "MANAGER")
def delete_time_off(time_off_id):
    item = db.session.get(EmployeeTimeOff, time_off_id)
    if item is None:
        return jsonify({"error": "Time-off record not found."}), 404

    db.session.delete(item)
    db.session.commit()
    return jsonify({"message": "Time-off record deleted."}), 200
