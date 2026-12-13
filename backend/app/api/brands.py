
"""Brands, processes, and employee process assignments API."""

from datetime import time

from flask import Blueprint, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.api.auth import roles_required
from app.models import (
    Brand,
    BrandProcess,
    Employee,
    EmployeeProcessAssignment,
    Pod,
)
from app.models.brand import (
    ASSIGNMENT_ROLES,
    OPERATING_RULES,
    PROCESS_SHIFT_TYPES,
    RESOURCE_MODELS,
)
from app.scheduling.calendar_resolver import WEEKDAY_CODES

brands_bp = Blueprint("brands", __name__)


def serialize_brand(brand):
    return {
        "id": brand.id,
        "brand_code": brand.brand_code,
        "name": brand.name,
        "pod_id": brand.pod_id,
        "pod_name": brand.pod.name if brand.pod else None,
        "resource_model": brand.resource_model,
        "holiday_region": brand.holiday_region,
        "is_active": brand.is_active,
        "process_count": len(brand.processes),
    }


def serialize_process(process):
    return {
        "id": process.id,
        "brand_id": process.brand_id,
        "brand_name": process.brand.name if process.brand else None,
        "process_name": process.process_name,
        "operating_rule": process.operating_rule,
        "custom_operating_days": process.custom_operating_days,
        "observe_public_holidays": process.observe_public_holidays,
        "shift_type": process.shift_type,
        "shift_start_time": process.shift_start_time.isoformat(),
        "shift_end_time": process.shift_end_time.isoformat(),
        "min_staff_weekday": process.min_staff_weekday,
        "min_staff_weekend": process.min_staff_weekend,
        "min_staff_holiday": process.min_staff_holiday,
        "is_active": process.is_active,
    }


def serialize_assignment(assignment):
    return {
        "id": assignment.id,
        "employee_id": assignment.employee_id,
        "employee_name": assignment.employee.full_name if assignment.employee else None,
        "brand_process_id": assignment.brand_process_id,
        "brand_id": assignment.brand_process.brand_id if assignment.brand_process else None,
        "brand_name": (
            assignment.brand_process.brand.name
            if assignment.brand_process and assignment.brand_process.brand
            else None
        ),
        "process_name": (
            assignment.brand_process.process_name
            if assignment.brand_process
            else None
        ),
        "assignment_role": assignment.assignment_role,
        "workload_weight": float(assignment.workload_weight),
        "priority_rank": assignment.priority_rank,
        "is_active": assignment.is_active,
    }


def parse_time(value, field):
    if not isinstance(value, str):
        return None, f"{field} must use HH:MM or HH:MM:SS format."
    try:
        return time.fromisoformat(value), None
    except ValueError:
        return None, f"{field} must be a valid time."


def validate_brand(data, existing=None):
    values = {
        "brand_code": existing.brand_code if existing else None,
        "name": existing.name if existing else None,
        "pod_id": existing.pod_id if existing else None,
        "resource_model": existing.resource_model if existing else None,
        "holiday_region": existing.holiday_region if existing else "IN",
        "is_active": existing.is_active if existing else True,
    }

    unknown = set(data) - set(values)
    if unknown:
        return None, f"Unknown fields: {', '.join(sorted(unknown))}."

    values.update(data)

    for field, maximum in (("brand_code", 16), ("name", 100)):
        value = values[field]
        if not isinstance(value, str) or not value.strip():
            return None, f"{field} is required."
        values[field] = value.strip()
        if len(values[field]) > maximum:
            return None, f"{field} must be at most {maximum} characters."

    if isinstance(values["pod_id"], bool) or not isinstance(values["pod_id"], int):
        return None, "pod_id must be an integer."
    if db.session.get(Pod, values["pod_id"]) is None:
        return None, "The selected pod does not exist."

    if values["resource_model"] not in RESOURCE_MODELS:
        return None, f"resource_model must be one of: {', '.join(RESOURCE_MODELS)}."

    region = values["holiday_region"]
    if not isinstance(region, str) or not region.strip() or len(region.strip()) > 20:
        return None, "holiday_region must be a non-empty string of at most 20 characters."
    values["holiday_region"] = region.strip().upper()

    if not isinstance(values["is_active"], bool):
        return None, "is_active must be true or false."

    return values, None


def validate_process(data, existing=None):
    values = {
        "brand_id": existing.brand_id if existing else None,
        "process_name": existing.process_name if existing else None,
        "operating_rule": existing.operating_rule if existing else None,
        "custom_operating_days": existing.custom_operating_days if existing else None,
        "observe_public_holidays": existing.observe_public_holidays if existing else True,
        "shift_type": existing.shift_type if existing else "GENERAL",
        "shift_start_time": existing.shift_start_time.isoformat() if existing else None,
        "shift_end_time": existing.shift_end_time.isoformat() if existing else None,
        "min_staff_weekday": existing.min_staff_weekday if existing else 1,
        "min_staff_weekend": existing.min_staff_weekend if existing else 1,
        "min_staff_holiday": existing.min_staff_holiday if existing else 0,
        "is_active": existing.is_active if existing else True,
    }

    unknown = set(data) - set(values)
    if unknown:
        return None, f"Unknown fields: {', '.join(sorted(unknown))}."

    values.update(data)

    if isinstance(values["brand_id"], bool) or not isinstance(values["brand_id"], int):
        return None, "brand_id must be an integer."
    if db.session.get(Brand, values["brand_id"]) is None:
        return None, "The selected brand does not exist."

    name = values["process_name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        return None, "process_name is required and must be at most 100 characters."
    values["process_name"] = name.strip()

    if values["operating_rule"] not in OPERATING_RULES:
        return None, f"operating_rule must be one of: {', '.join(OPERATING_RULES)}."

    days = values["custom_operating_days"]
    if days is not None:
        if not isinstance(days, list) or any(
            not isinstance(day, str) or day not in WEEKDAY_CODES for day in days
        ):
            return None, "custom_operating_days must contain valid weekday codes."
        if len(days) != len(set(days)):
            return None, "custom_operating_days cannot contain duplicates."

    if values["operating_rule"] == "CUSTOM_DAYS" and not days:
        return None, "CUSTOM_DAYS requires at least one custom operating day."

    if values["operating_rule"] != "CUSTOM_DAYS":
        values["custom_operating_days"] = None

    if not isinstance(values["observe_public_holidays"], bool):
        return None, "observe_public_holidays must be true or false."

    if values["shift_type"] not in PROCESS_SHIFT_TYPES:
        return None, f"shift_type must be one of: {', '.join(PROCESS_SHIFT_TYPES)}."

    start, error = parse_time(values["shift_start_time"], "shift_start_time")
    if error:
        return None, error
    end, error = parse_time(values["shift_end_time"], "shift_end_time")
    if error:
        return None, error
    if start == end:
        return None, "Shift start and end times cannot be identical."

    values["shift_start_time"] = start
    values["shift_end_time"] = end

    for field in ("min_staff_weekday", "min_staff_weekend", "min_staff_holiday"):
        value = values[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None, f"{field} must be a non-negative integer."

    if not isinstance(values["is_active"], bool):
        return None, "is_active must be true or false."

    return values, None


def validate_assignment(data, existing=None):
    values = {
        "employee_id": existing.employee_id if existing else None,
        "brand_process_id": existing.brand_process_id if existing else None,
        "assignment_role": existing.assignment_role if existing else None,
        "workload_weight": (
            float(existing.workload_weight) if existing else 1.0
        ),
        "priority_rank": existing.priority_rank if existing else 1,
        "is_active": existing.is_active if existing else True,
    }

    unknown = set(data) - set(values)
    if unknown:
        return None, f"Unknown fields: {', '.join(sorted(unknown))}."

    values.update(data)

    for field, model in (
        ("employee_id", Employee),
        ("brand_process_id", BrandProcess),
    ):
        value = values[field]
        if isinstance(value, bool) or not isinstance(value, int):
            return None, f"{field} must be an integer."
        if db.session.get(model, value) is None:
            return None, f"The selected {field} does not exist."

    if values["assignment_role"] not in ASSIGNMENT_ROLES:
        return None, f"assignment_role must be one of: {', '.join(ASSIGNMENT_ROLES)}."

    weight = values["workload_weight"]
    if isinstance(weight, bool) or not isinstance(weight, (int, float)):
        return None, "workload_weight must be a number."
    if not 0 < weight <= 1:
        return None, "workload_weight must be greater than 0 and at most 1."

    rank = values["priority_rank"]
    if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
        return None, "priority_rank must be a positive integer."

    if not isinstance(values["is_active"], bool):
        return None, "is_active must be true or false."

    return values, None


@brands_bp.get("")
def list_brands():
    brands = db.session.scalars(select(Brand).order_by(Brand.name)).all()
    return jsonify({"data": [serialize_brand(item) for item in brands]}), 200


@brands_bp.post("")
@roles_required("ADMIN")
def create_brand():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    values, error = validate_brand(data)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(Brand).where(
            (Brand.brand_code == values["brand_code"])
            | (Brand.name == values["name"])
        )
    )
    if duplicate:
        return jsonify({"error": "Brand code or name already exists."}), 409

    brand = Brand(**values)
    try:
        db.session.add(brand)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create brand due to a data constraint."}), 409

    return jsonify({"data": serialize_brand(brand)}), 201


@brands_bp.patch("/<int:brand_id>")
@roles_required("ADMIN")
def update_brand(brand_id):
    brand = db.session.get(Brand, brand_id)
    if brand is None:
        return jsonify({"error": "Brand not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    values, error = validate_brand(data, existing=brand)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(Brand).where(
            Brand.id != brand_id,
            (Brand.brand_code == values["brand_code"])
            | (Brand.name == values["name"]),
        )
    )
    if duplicate:
        return jsonify({"error": "Brand code or name already exists."}), 409

    for field, value in values.items():
        setattr(brand, field, value)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update brand."}), 409

    return jsonify({"data": serialize_brand(brand)}), 200


@brands_bp.get("/<int:brand_id>/processes")
def list_brand_processes(brand_id):
    if db.session.get(Brand, brand_id) is None:
        return jsonify({"error": "Brand not found."}), 404

    processes = db.session.scalars(
        select(BrandProcess)
        .where(BrandProcess.brand_id == brand_id)
        .order_by(BrandProcess.process_name)
    ).all()
    return jsonify({"data": [serialize_process(item) for item in processes]}), 200


@brands_bp.post("/<int:brand_id>/processes")
@roles_required("ADMIN")
def create_brand_process(brand_id):
    if db.session.get(Brand, brand_id) is None:
        return jsonify({"error": "Brand not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    data["brand_id"] = brand_id
    values, error = validate_process(data)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(BrandProcess).where(
            BrandProcess.brand_id == brand_id,
            BrandProcess.process_name == values["process_name"],
        )
    )
    if duplicate:
        return jsonify({"error": "This process already exists for the brand."}), 409

    process = BrandProcess(**values)
    try:
        db.session.add(process)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create process."}), 409

    return jsonify({"data": serialize_process(process)}), 201


@brands_bp.patch("/processes/<int:process_id>")
@roles_required("ADMIN")
def update_brand_process(process_id):
    process = db.session.get(BrandProcess, process_id)
    if process is None:
        return jsonify({"error": "Process not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    values, error = validate_process(data, existing=process)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(BrandProcess).where(
            BrandProcess.id != process_id,
            BrandProcess.brand_id == values["brand_id"],
            BrandProcess.process_name == values["process_name"],
        )
    )
    if duplicate:
        return jsonify({"error": "This process already exists for the brand."}), 409

    for field, value in values.items():
        setattr(process, field, value)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update process."}), 409

    return jsonify({"data": serialize_process(process)}), 200


@brands_bp.get("/assignments")
def list_assignments():
    query = select(EmployeeProcessAssignment)

    employee_id = request.args.get("employee_id", type=int)
    process_id = request.args.get("brand_process_id", type=int)

    if employee_id is not None:
        query = query.where(EmployeeProcessAssignment.employee_id == employee_id)
    if process_id is not None:
        query = query.where(
            EmployeeProcessAssignment.brand_process_id == process_id
        )

    assignments = db.session.scalars(
        query.order_by(EmployeeProcessAssignment.priority_rank)
    ).all()
    return jsonify({"data": [serialize_assignment(item) for item in assignments]}), 200


@brands_bp.post("/assignments")
@roles_required("ADMIN", "MANAGER")
def create_assignment():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    values, error = validate_assignment(data)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(EmployeeProcessAssignment).where(
            EmployeeProcessAssignment.employee_id == values["employee_id"],
            EmployeeProcessAssignment.brand_process_id == values["brand_process_id"],
        )
    )
    if duplicate:
        return jsonify({"error": "This employee is already assigned to this process."}), 409

    assignment = EmployeeProcessAssignment(**values)
    try:
        db.session.add(assignment)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create assignment."}), 409

    return jsonify({"data": serialize_assignment(assignment)}), 201


@brands_bp.patch("/assignments/<int:assignment_id>")
@roles_required("ADMIN", "MANAGER")
def update_assignment(assignment_id):
    assignment = db.session.get(EmployeeProcessAssignment, assignment_id)
    if assignment is None:
        return jsonify({"error": "Assignment not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    values, error = validate_assignment(data, existing=assignment)
    if error:
        return jsonify({"error": error}), 400

    duplicate = db.session.scalar(
        select(EmployeeProcessAssignment).where(
            EmployeeProcessAssignment.id != assignment_id,
            EmployeeProcessAssignment.employee_id == values["employee_id"],
            EmployeeProcessAssignment.brand_process_id == values["brand_process_id"],
        )
    )
    if duplicate:
        return jsonify({"error": "This employee is already assigned to this process."}), 409

    for field, value in values.items():
        setattr(assignment, field, value)

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update assignment."}), 409

    return jsonify({"data": serialize_assignment(assignment)}), 200


@brands_bp.delete("/assignments/<int:assignment_id>")
@roles_required("ADMIN", "MANAGER")
def delete_assignment(assignment_id):
    assignment = db.session.get(EmployeeProcessAssignment, assignment_id)
    if assignment is None:
        return jsonify({"error": "Assignment not found."}), 404

    db.session.delete(assignment)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not remove assignment."}), 409

    return jsonify({"message": "Assignment removed."}), 200
