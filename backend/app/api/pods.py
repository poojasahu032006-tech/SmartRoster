
"""Pods API: list, create, and update operational pods."""

from flask import Blueprint, jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Employee, Pod
from app.api.auth import roles_required

pods_bp = Blueprint("pods", __name__)


def serialize_pod(pod):
    return {
        "id": pod.id,
        "name": pod.name,
        "description": pod.description,
        "pod_lead_id": pod.pod_lead_id,
        "pod_lead_name": pod.lead.full_name if pod.lead else None,
        "employee_count": len(pod.employees),
        "brand_count": len(pod.brands),
    }


@pods_bp.get("")
def list_pods():
    pods = db.session.scalars(
        select(Pod).order_by(Pod.name.asc())
    ).all()

    return jsonify({"data": [serialize_pod(pod) for pod in pods]}), 200


@pods_bp.post("")
@roles_required("ADMIN")
def create_pod():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400

    name = data.get("name")
    description = data.get("description")

    if not isinstance(name, str) or not name.strip():
        return jsonify({"error": "Pod name is required."}), 400

    name = name.strip()

    if len(name) > 100:
        return jsonify({"error": "Pod name must be at most 100 characters."}), 400

    if description is not None and not isinstance(description, str):
        return jsonify({"error": "Description must be a string or null."}), 400

    existing = db.session.scalar(
        select(Pod).where(Pod.name == name)
    )
    if existing:
        return jsonify({"error": "A pod with this name already exists."}), 409

    pod = Pod(
        name=name,
        description=description.strip() if description else None,
    )

    try:
        db.session.add(pod)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not create pod. Check for duplicate data."}), 409

    return jsonify({"data": serialize_pod(pod)}), 201


@pods_bp.patch("/<int:pod_id>")
@roles_required("ADMIN")
def update_pod(pod_id):
    pod = db.session.get(Pod, pod_id)

    if pod is None:
        return jsonify({"error": "Pod not found."}), 404

    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A non-empty JSON object is required."}), 400

    if "name" in data:
        name = data["name"]

        if not isinstance(name, str) or not name.strip():
            return jsonify({"error": "Pod name must be a non-empty string."}), 400

        name = name.strip()

        if len(name) > 100:
            return jsonify({"error": "Pod name must be at most 100 characters."}), 400

        duplicate = db.session.scalar(
            select(Pod).where(Pod.name == name, Pod.id != pod_id)
        )
        if duplicate:
            return jsonify({"error": "A pod with this name already exists."}), 409

        pod.name = name

    if "description" in data:
        description = data["description"]

        if description is not None and not isinstance(description, str):
            return jsonify({"error": "Description must be a string or null."}), 400

        pod.description = description.strip() if description else None

    if "pod_lead_id" in data:
        lead_id = data["pod_lead_id"]

        if lead_id is None:
            pod.pod_lead_id = None
        else:
            if isinstance(lead_id, bool) or not isinstance(lead_id, int):
                return jsonify({"error": "pod_lead_id must be an integer or null."}), 400

            employee = db.session.get(Employee, lead_id)

            if employee is None or employee.pod_id != pod.id:
                return jsonify({
                    "error": "Pod Lead must be an existing employee in this pod."
                }), 400

            if employee.role_title != "POD_LEAD":
                return jsonify({
                    "error": "Selected employee must have the POD_LEAD role."
                }), 400

            pod.pod_lead_id = employee.id

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Could not update pod due to a data constraint."}), 409

    return jsonify({"data": serialize_pod(pod)}), 200
